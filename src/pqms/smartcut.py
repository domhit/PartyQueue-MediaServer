"""Experimental keyframe-aware cuts: copy interiors, encode only boundary GOPs.

This is a best-effort H.264/AAC pipeline. Each piece is MPEG-TS; the final
concat demuxer remuxes them into one HLS output. Codec parameter changes at
piece boundaries can be problematic on some decoders, so output is decoded
and the caller can fall back to full transcoding.
"""
from __future__ import annotations
import bisect
import json
from pathlib import Path
import subprocess


def execute(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def keyframes(source: Path):
    result = execute(['ffprobe','-v','error','-select_streams','v:0',
                      '-skip_frame','nokey','-show_frames',
                      '-show_entries','frame=best_effort_timestamp_time',
                      '-of','json',str(source)])
    values = []
    for frame in json.loads(result.stdout).get('frames', []):
        try:
            values.append(float(frame['best_effort_timestamp_time']))
        except (KeyError, ValueError, TypeError):
            pass
    return sorted(set(values))


def plan_parts(ranges, keys, min_copy=1.5, eps=.04):
    """Plan (start, end, encode) pieces for retained ranges.

    Copy is permitted only between source keyframes. Cut edges are encoded.
    """
    parts = []
    for start, end in ranges:
        if end - start <= eps:
            continue
        left = bisect.bisect_left(keys, start - eps)
        right = bisect.bisect_right(keys, end + eps) - 1
        first = keys[left] if left < len(keys) else end
        last = keys[right] if right >= 0 else start
        first = max(start, first)
        last = min(end, last)
        if first >= last or last-first < min_copy:
            parts.append((start, end, True))
            continue
        if first-start > eps:
            parts.append((start, first, True))
        parts.append((first, last, False))
        if end-last > eps:
            parts.append((last, end, True))
    return parts


def prepare_smartcut(source: Path, retained, output: Path, work: Path,
                     segment_seconds=2, min_copy=1.5):
    """Produce HLS output. Returns number of reencoded/copied pieces.

    No cuts -> caller should use ordinary stream copy instead.
    """
    work.mkdir(parents=True, exist_ok=True)
    keys = keyframes(source)
    parts = plan_parts(retained, keys, min_copy=min_copy)
    if not parts:
        raise ValueError('No retained media')
    pieces = []
    for idx, (start, end, encode) in enumerate(parts):
        dest = work / f'piece_{idx:04d}.ts'
        # Input seeking is accurate for encoded pieces; copy pieces start on keyframes.
        cmd = ['ffmpeg','-hide_banner','-loglevel','error','-y',
               '-ss',f'{start:.6f}','-i',str(source),'-t',f'{end-start:.6f}',
               '-map','0:v:0','-map','0:a:0']
        if encode:
            cmd += ['-c:v','libx264','-preset','veryfast','-crf','20',
                    '-pix_fmt','yuv420p','-c:a','aac','-b:a','160k']
        else:
            cmd += ['-c','copy']
        cmd += ['-mpegts_flags','+resend_headers','-f','mpegts',str(dest)]
        execute(cmd)
        if not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError('Empty segment piece')
        pieces.append(dest)
    concat_file = work / 'concat.txt'
    # All paths are generated within our private temp directory.
    concat_file.write_text(''.join(f"file '{p.as_posix()}'\n" for p in pieces), encoding='utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    execute(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0',
             '-i',str(concat_file),'-map','0:v:0','-map','0:a:0','-c','copy',
             '-f','hls','-hls_time',str(segment_seconds),'-hls_list_size','0',
             '-hls_segment_filename',str(output.parent / 'part_%05d.ts'),str(output)])
    # Decode the output fully to catch timestamp/bitstream errors. Some players
    # can still display glitches even when FFmpeg decodes successfully.
    execute(['ffmpeg','-hide_banner','-v','error','-xerror','-i',str(output),
             '-map','0:v:0','-map','0:a:0','-f','null','-'])
    return {'encoded_pieces':sum(p[2] for p in parts),
            'copied_pieces':sum(not p[2] for p in parts),
            'encoded_seconds':sum(b-a for a,b,e in parts if e),
            'copied_seconds':sum(b-a for a,b,e in parts if not e)}
