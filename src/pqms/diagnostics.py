"""HLS segment and timestamp diagnostics. Standard library + ffprobe."""
from __future__ import annotations
import json
import logging
from pathlib import Path
import statistics
import subprocess

LOG = logging.getLogger('pqms.diagnostics')


def inspect_hls(playlist: Path, *, label: str = '', threshold: float = 4.0):
    """Report actual segment durations and packet timestamp anomalies.

    Diagnostic only: does not modify HLS output or alter the stream.
    """
    playlist = Path(playlist)
    rows = []
    lines = playlist.read_text(encoding='utf-8').splitlines()
    for i, line in enumerate(lines[:-1]):
        if line.startswith('#EXTINF:'):
            duration = float(line.split(':', 1)[1].split(',', 1)[0])
            name = lines[i+1].strip()
            segment = playlist.parent / name
            if not segment.is_file():
                raise FileNotFoundError(segment)
            rows.append((segment, duration))
    if not rows:
        raise ValueError('No HLS segments found')
    durations = [d for _, d in rows]
    long = [(p.name, round(d, 3)) for p, d in rows if d > threshold]
    result = {
        'label': label, 'segments': len(rows),
        'duration_seconds': round(sum(durations), 3),
        'min_seconds': round(min(durations), 3),
        'mean_seconds': round(statistics.mean(durations), 3),
        'max_seconds': round(max(durations), 3),
        'over_4s': sum(d > 4 for d in durations),
        'over_threshold': long,
        'timestamp_warnings': [],
    }
    # Inspect each segment independently. Cross-segment continuity requires
    # a separate pass because HLS may legitimately reset at discontinuities.
    for path, _ in rows:
        cmd = ['ffprobe', '-v', 'error', '-show_packets',
               '-show_entries', 'packet=stream_index,pts_time,dts_time,duration_time',
               '-of', 'json', str(path)]
        probe = subprocess.run(cmd, capture_output=True, text=True)
        if probe.returncode:
            result['timestamp_warnings'].append(f'{path.name}: ffprobe failed: {probe.stderr[:160]}')
            continue
        try:
            packets = json.loads(probe.stdout).get('packets', [])
        except json.JSONDecodeError:
            result['timestamp_warnings'].append(f'{path.name}: invalid ffprobe JSON')
            continue
        last_dts = {}
        for packet in packets:
            idx = packet.get('stream_index')
            try:
                dts = float(packet['dts_time'])
            except (KeyError, TypeError, ValueError):
                continue
            if idx in last_dts and dts < last_dts[idx] - 0.002:
                result['timestamp_warnings'].append(
                    f'{path.name}: stream {idx} DTS reversed {last_dts[idx]:.3f} -> {dts:.3f}')
            last_dts[idx] = dts
    print('[HLS DIAGNOSTICS]', json.dumps(result, ensure_ascii=False), flush=True)
    return result
