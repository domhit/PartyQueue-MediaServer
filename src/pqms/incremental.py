"""Publish completed HLS segments while FFmpeg is still encoding.

The source is downloaded first. No segment is exposed until FFmpeg has
committed it to the HLS playlist. A bounded live-ahead threshold protects
against starting a title with too little prepared media.
"""
from __future__ import annotations
import subprocess
import time
from pathlib import Path
from .encoding import probe, fps_of, select_encoder, encode_command, validate_hls, ffconcat_text, zero_copy_command, has_cuts


def completed_segments(playlist: Path):
    if not playlist.is_file():
        return []
    try:
        lines=playlist.read_text(encoding='utf-8').splitlines()
        out=[]
        for i,line in enumerate(lines[:-1]):
            if line.startswith('#EXTINF:'):
                duration=float(line.split(':',1)[1].split(',')[0])
                name=lines[i+1].strip()
                if not name.startswith('part_') or not name.endswith('.ts'):
                    raise ValueError('Unexpected segment filename')
                path=playlist.parent/name
                if not path.is_file() or path.stat().st_size==0:
                    break
                out.append((path,duration))
        return out
    except (OSError,ValueError,IndexError):
        return []


def encode_incrementally(source,output,duration,ranges,requested,work,on_progress,
                         *,min_ready=15.0,poll_interval=.2,zero_copy=False,cancel_event=None):
    """Call on_progress(list, complete=False) as segments appear.

    Hardware fallback is safe only before partial output is published.
    After publication an encoder failure raises instead of replacing the
    already consumed timeline.
    """
    output.parent.mkdir(parents=True,exist_ok=True)
    work.mkdir(parents=True,exist_ok=True)
    video,audio=probe(source);fps=fps_of(video)
    selected,reason=select_encoder(requested,work)
    if zero_copy and selected != "h264_vaapi":raise RuntimeError("Zero-copy requires VAAPI")
    candidates=[selected]+(['libx264'] if selected!='libx264' else [])
    errors=[]
    for candidate in candidates:
        for file in output.parent.glob('part_*.ts'):
            file.unlink(missing_ok=True)
        output.unlink(missing_ok=True)
        if zero_copy and candidate=='h264_vaapi':
            concat=None
            if has_cuts(ranges,duration):
                concat=work/'retained.ffconcat'
                concat.write_text(ffconcat_text(source,ranges),encoding='utf-8')
            command=zero_copy_command(source,output,fps,concat)
        else:
            command=encode_command(source,output,ranges,duration,fps,candidate)
        start=time.monotonic();published=False;seen=0
        # FFmpeg is the only writer. This thread only reads finalized playlist entries.
        with (work/'ffmpeg.log').open('w',encoding='utf-8') as log:
            process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=log)
            while process.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    process.terminate()
                    try:process.wait(timeout=2)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                    raise RuntimeError('Flush cancelled FFmpeg')
                available=completed_segments(output)
                if len(available)>seen:
                    seen=len(available)
                    # Validate every segment before it can be advertised.
                    if any(d>4.0 or d<=0 for _,d in available):
                        process.terminate()
                        try:process.wait(timeout=5)
                        except subprocess.TimeoutExpired:process.kill();process.wait()
                        break
                    if sum(d for _,d in available)>=min_ready:
                        on_progress(available,False)
                        published=True
                time.sleep(poll_interval)
            code=process.wait()
        available=completed_segments(output)
        try:
            if code!=0:
                raise RuntimeError(f'FFmpeg exit {code}: {(work/"ffmpeg.log").read_text(errors="replace")[-500:]}')
            stats=validate_hls(output,max_seconds=4.0)
            # Full decode validation is performed before READY_FULL.
            if cancel_event is not None and cancel_event.is_set():raise RuntimeError('Flush cancelled validation')
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-xerror',
                            '-i',str(output),'-map','0:v:0','-map','0:a:0','-f','null','-'],check=True)
            on_progress(available,True)
            return {'encoder':candidate,'hardware_encoding':candidate!='libx264',
                    'hardware_decoding':bool(zero_copy and candidate=='h264_vaapi'),'pipeline':'vaapi-zero-copy' if zero_copy and candidate=='h264_vaapi' else 'baseline','cuts_approximate':bool(zero_copy and has_cuts(ranges,duration)),'fps':round(fps,3),'gop':round(fps*2),
                    'elapsed_seconds':round(time.monotonic()-start,2),
                    'selection_reason':reason,'fallback':bool(errors),
                    'video_source_codec':video['codec_name'],'audio_source_codec':audio['codec_name'],
                    'segment_validation':stats}
        except (ValueError,RuntimeError,subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
            if published:
                raise RuntimeError('Encoder failed after partial segments were published: '+str(exc)) from exc
            if zero_copy or candidate=='libx264':raise
            print('[HARDWARE FALLBACK]',candidate,'-> libx264:',str(exc)[:200],flush=True)
    raise RuntimeError('No encoder succeeded')
