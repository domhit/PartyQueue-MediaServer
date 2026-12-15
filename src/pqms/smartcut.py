"""Experimental keyframe-aware SponsorBlock cutting with validated fallback."""
import bisect
import json
from pathlib import Path
import subprocess


def call(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def keyframes(source):
    data=json.loads(call(['ffprobe','-v','error','-select_streams','v:0','-skip_frame','nokey','-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(source)]).stdout)
    return sorted({float(f['best_effort_timestamp_time']) for f in data.get('frames',[]) if f.get('best_effort_timestamp_time') not in (None,'N/A')})


def plan_parts(ranges, keys, min_copy=1.5, eps=.04):
    parts=[]
    for start,end in ranges:
        if end-start<=eps: continue
        left=bisect.bisect_left(keys,start-eps)
        right=bisect.bisect_right(keys,end+eps)-1
        first=max(start,keys[left]) if left<len(keys) else end
        last=min(end,keys[right]) if right>=0 else start
        if first>=last or last-first<min_copy:
            parts.append((start,end,True));continue
        if first-start>eps:parts.append((start,first,True))
        parts.append((first,last,False))
        if end-last>eps:parts.append((last,end,True))
    return parts


def prepare(source, ranges, output, work):
    work.mkdir(parents=True,exist_ok=True)
    parts=plan_parts(ranges,keyframes(source))
    if not parts:raise ValueError('No playable ranges')
    pieces=[]
    for i,(a,b,encode) in enumerate(parts):
        dst=work/f'piece_{i:04d}.ts'
        cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-ss',f'{a:.6f}','-i',str(source),'-t',f'{b-a:.6f}','-map','0:v:0','-map','0:a:0']
        cmd+=['-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k'] if encode else ['-c','copy']
        call(cmd+['-mpegts_flags','+resend_headers','-f','mpegts',str(dst)])
        pieces.append(dst)
    concat=work/'concat.txt'
    concat.write_text(''.join("file '"+str(p.as_posix())+"'\n" for p in pieces),encoding='utf-8')
    output.parent.mkdir(parents=True,exist_ok=True)
    call(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-map','0:v:0','-map','0:a:0','-c','copy','-f','hls','-hls_time','2','-hls_list_size','0','-hls_segment_filename',str(output.parent/'part_%05d.ts'),str(output)])
    call(['ffmpeg','-hide_banner','-loglevel','error','-xerror','-i',str(output),'-map','0:v:0','-map','0:a:0','-f','null','-'])
    return {'encoded_seconds':sum(b-a for a,b,e in parts if e),'copied_seconds':sum(b-a for a,b,e in parts if not e)}
