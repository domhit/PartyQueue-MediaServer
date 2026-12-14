#!/usr/bin/env python3
"""PartyQueue experimental dynamic HLS stream. Python 3.10+, yt-dlp, ffmpeg.
LAN-only prototype. Downloads full videos into a temporary folder on disk.
"""
import argparse
import collections
import http.server
import json
import math
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse

class State:
    def __init__(self, root, max_segments):
        self.root = root
        self.max_segments = max_segments
        self.lock = threading.Lock()
        self.segments = collections.deque()
        self.next_id = 0
        self.discontinuities_before = 0
        self.active = 'Vorbereitung'
        self.errors = []
        self.running = True
        self.finished = False
        self.started = False
        self.pending = queue.Queue()
        self.prefetched = queue.Queue(maxsize=2)
        self.last_activity = time.monotonic()

    def playlist(self):
        with self.lock:
            segs = list(self.segments)
            seq = segs[0][0] if segs else self.next_id
            maxdur = max([s[1] for s in segs] + [2.0])
            lines = ['#EXTM3U', '#EXT-X-VERSION:3', '#EXT-X-TARGETDURATION:' + str(math.ceil(maxdur)),
                     '#EXT-X-MEDIA-SEQUENCE:' + str(seq),
                     '#EXT-X-DISCONTINUITY-SEQUENCE:' + str(self.discontinuities_before)]
            for ident, duration, discontinuity in segs:
                if discontinuity:
                    lines.append('#EXT-X-DISCONTINUITY')
                lines += [f'#EXTINF:{duration:.6f},', f'seg_{ident:07d}.ts']
            if self.finished:
                lines.append('#EXT-X-ENDLIST')
            return ('\n'.join(lines) + '\n').encode('utf-8')

    def append(self, source, duration, discontinuity):
        with self.lock:
            ident = self.next_id
            self.next_id += 1
            destination = self.root / f'seg_{ident:07d}.ts'
            shutil.move(str(source), str(destination))
            self.segments.append((ident, duration, discontinuity))
            self.last_activity = time.monotonic()
            while len(self.segments) > self.max_segments:
                old = self.segments.popleft()
                if old[2]:
                    self.discontinuities_before += 1
                try:
                    (self.root / f'seg_{old[0]:07d}.ts').unlink()
                except FileNotFoundError:
                    pass
            return ident


def download_worker(state):
    while state.running:
        try:
            url = state.pending.get(timeout=0.5)
        except queue.Empty:
            continue
        if url is None:
            break
        folder = Path(tempfile.mkdtemp(prefix='source_', dir=state.root))
        output = folder / 'video.%(ext)s'
        cmd = ['yt-dlp', '--no-config', '--no-playlist', '-f',
               'bv*[height<=720][vcodec^=avc1]+ba[acodec^=mp4a]/b[height<=720]/best',
               '--merge-output-format', 'mp4', '-o', str(output), url]
        print('[DOWNLOAD]', url, flush=True)
        try:
            subprocess.run(cmd, check=True)
            files = [p for p in folder.iterdir() if p.suffix.lower() in ('.mp4', '.mkv', '.webm')]
            if not files:
                raise RuntimeError('Keine Videodatei gefunden')
            items = encode_clip(state, files[0], folder)
            state.prefetched.put((url, items, folder))
            print('[READY]', url, flush=True)
        except Exception as exc:
            print('[DOWNLOAD ERROR]', exc, flush=True)
            state.errors.append(str(exc))
            shutil.rmtree(folder, ignore_errors=True)
        finally:
            state.pending.task_done()


def encode_clip(state, filepath, folder):
    segment_folder = folder / 'hls'
    segment_folder.mkdir()
    playlist = segment_folder / 'index.m3u8'
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(filepath),
           '-vf', 'fps=24,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
           '-g', '48', '-keyint_min', '48', '-sc_threshold', '0',
           '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2',
           '-f', 'hls', '-hls_time', '2', '-hls_list_size', '0',
           '-hls_segment_filename', str(segment_folder / 'part_%05d.ts'), str(playlist)]
    print('[ENCODE]', filepath.name, flush=True)
    subprocess.run(cmd, check=True)
    text = playlist.read_text(encoding='utf-8')
    items = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith('#EXTINF:') and i + 1 < len(lines):
            duration = float(line.split(':', 1)[1].split(',', 1)[0])
            name = lines[i+1].strip()
            if not name.endswith('.ts'):
                raise RuntimeError('Unerwarteter HLS-Segmentname')
            items.append((segment_folder / name, duration))
    if not items:
        raise RuntimeError('FFmpeg erzeugte keine HLS-Segmente')
    return items


def broadcast_worker(state):
    first = True
    while state.running:
        try:
            url, items, folder = state.prefetched.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            state.active = url
            print(f'[PLAY] {url} ({len(items)} Segmente)', flush=True)
            # Schedule HLS segments at wall-clock speed, preserving a live edge.
            target = time.monotonic()
            for index, (path, duration) in enumerate(items):
                if not state.running:
                    break
                state.append(path, duration, discontinuity=(not first and index == 0))
                state.started = True
                target += duration
                delay = target - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            first = False
            print('[NEXT READY]', flush=True)
        except Exception as exc:
            print('[STREAM ERROR]', exc, flush=True)
            state.errors.append(str(exc))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
            state.prefetched.task_done()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        state = self.server.state
        path = urllib.parse.urlsplit(self.path).path
        if path == '/live.m3u8':
            if not state.started:
                self.send_error(503, 'Stream wird vorbereitet')
                return
            data = state.playlist()
            mime = 'application/vnd.apple.mpegurl'
        elif path == '/status':
            data = json.dumps({'active': state.active, 'queued': state.pending.qsize(),
                               'ready': state.prefetched.qsize(), 'segments': state.next_id,
                               'errors': state.errors[-3:]}, ensure_ascii=False).encode()
            mime = 'application/json'
        elif path.startswith('/seg_') and path.endswith('.ts') and path[5:-3].isdigit():
            f = state.root / path.lstrip('/')
            if not f.is_file():
                self.send_error(404)
                return
            data = f.read_bytes()
            mime = 'video/mp2t'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        if not self.path.startswith('/seg_') and self.path != '/live.m3u8':
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8090)
    ap.add_argument('--cache', help='Optionaler Cache-Ordner, z.B. RAM-Disk R:\\partyqueue')
    ap.add_argument('--window', type=int, default=20, help='Anzahl HLS-Segmente im Livefenster')
    ap.add_argument('urls', nargs='*', help='YouTube-URLs in Startreihenfolge')
    args = ap.parse_args()
    for name in ('yt-dlp', 'ffmpeg'):
        if shutil.which(name) is None:
            ap.error(f'{name} nicht im PATH gefunden')
    if args.port < 1024 or args.port > 65535 or args.window < 6:
        ap.error('Port 1024..65535 und Fenster >= 6 erforderlich')
    root = Path(tempfile.mkdtemp(prefix='partyqueue_hls_', dir=args.cache))
    state = State(root, args.window)
    for url in args.urls:
        state.pending.put(url)
    threads = [threading.Thread(target=download_worker, args=(state,), daemon=True),
               threading.Thread(target=broadcast_worker, args=(state,), daemon=True)]
    for thread in threads:
        thread.start()
    server = http.server.ThreadingHTTPServer(('0.0.0.0', args.port), Handler)
    server.state = state
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f'Cache: {root}')
    print(f'URL: http://LAPTOP-IP:{args.port}/live.m3u8')
    print('Weitere Titel: YouTube-URL eingeben + Enter; Ende: Ctrl+C')
    print('HINWEIS: Bei jedem Titelwechsel HLS-Discontinuity; nahtlos NICHT garantiert.')
    try:
        while True:
            url = input('Queue> ').strip()
            if url:
                parsed = urllib.parse.urlsplit(url)
                if parsed.scheme != 'https' or parsed.hostname not in ('www.youtube.com', 'youtube.com', 'youtu.be', 'm.youtube.com'):
                    print('Nur HTTPS-YouTube-URLs erlaubt')
                else:
                    state.pending.put(url)
                    print('[QUEUED]', url)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        state.running = False
        server.shutdown()
        # Do not delete while worker processes are still running.
        print(f'Gestoppt. Cache ggf. manuell entfernen: {root}')

if __name__ == '__main__':
    main()
