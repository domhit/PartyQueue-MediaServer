"""Full-encode HLS pipeline, 2-second keyframes, QSV/VAAPI/software fallback."""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import time


def execute(args, *, capture=False):
    return subprocess.run(args, check=True, capture_output=capture, text=capture)


def probe(source):
    obj=json.loads(execute(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(source)],capture=True).stdout)
    video=next((s for s in obj['streams'] if s['codec_type']=='video'),None)
    audio=next((s for s in obj['streams'] if s['codec_type']=='audio'),None)
    if not video or not audio:raise ValueError('Video and audio streams required')
    return video,audio


def fps_of(video):
    from fractions import Fraction
    value=video.get('avg_frame_rate') or video.get('r_frame_rate') or '24/1'
    try:
        fps=float(Fraction(value))
    except (ValueError,ZeroDivisionError):fps=24
    if not 1<=fps<=120:fps=24
    return fps


def retained_ranges(duration,chapters,categories):
    intervals=[]
    for ch in chapters or []:
        if not isinstance(ch,dict) or ch.get('category') not in categories:continue
        try:a=max(0,float(ch['start_time']));b=min(duration,float(ch['end_time']))
        except (ValueError,TypeError,KeyError):continue
        if b>a:intervals.append((a,b))
    intervals.sort();merged=[]
    for a,b in intervals:
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(merged[-1][1],b))
        else:merged.append((a,b))
    result=[];cursor=0
    for a,b in merged:
        if a-cursor>=.15:result.append((cursor,a))
        cursor=max(cursor,b)
    if duration-cursor>=.15:result.append((cursor,duration))
    return result


def has_cuts(ranges,duration):
    return bool(ranges and (len(ranges)>1 or ranges[0][0]>.05 or ranges[0][1]<duration-.05))


def video_filter(ranges, duration, fps):
    """Filtergraph: precise trims then one continuous CFR video and audio timeline."""
    if not has_cuts(ranges,duration):
        return '[0:v]setpts=PTS-STARTPTS[vcut];[0:a]asetpts=PTS-STARTPTS[acut]'
    pieces=[]
    for i,(start,end) in enumerate(ranges):
        pieces.extend([f'[0:v]trim=start={start:.6f}:end={end:.6f},setpts=PTS-STARTPTS[v{i}]',
                       f'[0:a]atrim=start={start:.6f}:end={end:.6f},asetpts=PTS-STARTPTS[a{i}]'])
    joined=''.join(f'[v{i}][a{i}]' for i in range(len(ranges)))
    pieces.append(f'{joined}concat=n={len(ranges)}:v=1:a=1[vcut][acut]')
    return ';'.join(pieces)


def encode_command(source, output, ranges, duration, fps, encoder):
    gop=max(1,round(fps*2))
    graph=video_filter(ranges,duration,fps)
    # CFR normalization also handles source frame-rate variation. No upscaling.
    graph+=f';[vcut]fps={fps:.6f},format=yuv420p,setpts=PTS-STARTPTS[vout];[acut]aresample=48000:async=1:first_pts=0,asetpts=PTS-STARTPTS[aout]'
    if encoder=='h264_vaapi':
        graph=graph.replace('setpts=PTS-STARTPTS[vout]', 'setpts=PTS-STARTPTS,format=nv12,hwupload[vout]')
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y']
    if encoder=='h264_vaapi':cmd+=['-vaapi_device','/dev/dri/renderD128']
    cmd+=['-i',str(source),'-filter_complex',graph,'-map','[vout]','-map','[aout]',
          '-c:v',encoder]
    if encoder=='libx264':cmd+=['-preset','veryfast','-crf','22']
    elif encoder=='h264_qsv':cmd+=['-global_quality','23','-forced_idr','1','-idr_interval','0','-bf','0']
    elif encoder=='h264_vaapi':cmd+=['-qp','23']
    cmd+=['-flags','+cgop','-g',str(gop),'-keyint_min',str(gop),'-sc_threshold','0',
          '-force_key_frames','expr:gte(t,n_forced*2)',
          '-c:a','aac','-b:a','192k','-ar','48000','-ac','2',
          '-f','hls','-hls_time','2','-hls_list_size','0',
          '-hls_segment_filename',str(output.parent/'part_%05d.ts'),str(output)]
    return cmd


def ffconcat_text(source, ranges):
    """Concat demuxer input points; keyframe preroll makes cuts approximate."""
    source = Path(source).resolve()
    if "\n" in str(source) or "\r" in str(source):
        raise ValueError("Newline in source path")
    quoted = str(source).replace("'", "'\\''")
    lines = ["ffconcat version 1.0"]
    for start, end in ranges:
        if end <= start or start < 0:
            raise ValueError("Invalid retained range")
        lines.extend([f"file '{quoted}'", f"inpoint {start:.6f}", f"outpoint {end:.6f}"])
    return "\n".join(lines) + "\n"


def zero_copy_command(source, output, fps, concat_path=None):
    """Experimental GPU-resident video path; audio remains CPU encoded."""
    gop = max(1, round(fps * 2))
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y',
           '-vaapi_device', '/dev/dri/renderD128',
           '-hwaccel', 'vaapi', '-hwaccel_output_format', 'vaapi']
    if concat_path is not None:
        cmd += ['-f', 'concat', '-safe', '0', '-i', str(concat_path)]
    else:
        cmd += ['-i', str(source)]
    # Fixed 1080p is deliberately experimental; 16:9 input is assumed.
    cmd += ['-map', '0:v:0', '-map', '0:a:0',
            '-vf', 'scale_vaapi=w=1920:h=1080:format=nv12',
            '-c:v', 'h264_vaapi', '-qp', '23',
            '-flags', '+cgop', '-g', str(gop), '-keyint_min', str(gop),
            '-force_key_frames', 'expr:gte(t,n_forced*2)',
            '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2',
            '-af', 'aresample=async=1:first_pts=0',
            '-avoid_negative_ts', 'make_zero',
            '-f', 'hls', '-hls_time', '2', '-hls_list_size', '0',
            '-hls_segment_filename', str(output.parent / 'part_%05d.ts'), str(output)]
    return cmd


def quicksync_test(encoder, folder):
    """Real 2-second hardware encoder test; avoids trusting encoder listing."""
    folder.mkdir(parents=True,exist_ok=True)
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y']
    if encoder=='h264_vaapi':cmd+=['-vaapi_device','/dev/dri/renderD128']
    cmd+=['-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=2']
    if encoder=='h264_vaapi':cmd+=['-vf','format=nv12,hwupload']
    cmd+=['-c:v',encoder,'-f','null','-']
    try:execute(cmd);return True
    except (subprocess.CalledProcessError,OSError):return False


def select_encoder(requested, folder):
    if requested=='software':return 'libx264', 'software requested'
    if requested in ('qsv','vaapi'):
        name='h264_'+requested
        if quicksync_test(name,folder):return name,'hardware self-test passed'
        return 'libx264',name+' self-test failed'
    # Auto: QSV on Windows, VAAPI on Linux, then software.
    import os
    choices=['h264_qsv'] if os.name=='nt' else ['h264_vaapi','h264_qsv']
    for candidate in choices:
        if quicksync_test(candidate,folder):return candidate,'hardware self-test passed'
    return 'libx264','no working hardware encoder'


def validate_hls(playlist, max_seconds=4.0):
    """Reject successful encodes with unplayably long HLS segments."""
    lines=Path(playlist).read_text(encoding='utf-8').splitlines()
    durations=[]
    for line in lines:
        if line.startswith('#EXTINF:'):
            durations.append(float(line.split(':',1)[1].split(',',1)[0]))
    if not durations:
        raise ValueError('HLS contains no segments')
    longest=max(durations)
    if longest>max_seconds:
        raise ValueError(f'HLS segment too long: {longest:.3f}s > {max_seconds:.1f}s')
    return {'segments':len(durations),'max_seconds':round(longest,3),
            'mean_seconds':round(sum(durations)/len(durations),3),
            'over_4s':sum(d>4 for d in durations)}


def encode(source, output, duration, ranges, requested, work):
    output.parent.mkdir(parents=True,exist_ok=True)
    video,audio=probe(source)
    fps=fps_of(video)
    encoder,reason=select_encoder(requested,work)
    attempted=[]
    for candidate in [encoder]+(['libx264'] if encoder!='libx264' else []):
        for f in output.parent.glob('part_*.ts'):f.unlink(missing_ok=True)
        output.unlink(missing_ok=True)
        cmd=encode_command(source,output,ranges,duration,fps,candidate)
        started=time.monotonic()
        try:
            execute(cmd)
            # Validate segmentation before accepting a successful hardware encode.
            stats = validate_hls(output, max_seconds=4.0)
            # Validate full decoding; no misleading success from FFmpeg exit alone.
            execute(['ffmpeg','-hide_banner','-loglevel','error','-xerror','-i',str(output),'-map','0:v:0','-map','0:a:0','-f','null','-'])
            return {'encoder':candidate,'hardware_encoding':candidate!='libx264',
                    'hardware_decoding':False,'fps':round(fps,3),'gop':round(fps*2),
                    'elapsed_seconds':round(time.monotonic()-started,2),
                    'selection_reason':reason,'fallback':bool(attempted),
                    'video_source_codec':video['codec_name'],'audio_source_codec':audio['codec_name'],
                    'segment_validation':stats}
        except (subprocess.CalledProcessError,OSError,ValueError) as exc:
            attempted.append(candidate)
            if candidate=='libx264':raise RuntimeError('Software encoding or HLS validation failed') from exc
            print('[HARDWARE FALLBACK]',candidate,'-> libx264:',str(exc)[:250],flush=True)
    raise RuntimeError('No encoder succeeded')
