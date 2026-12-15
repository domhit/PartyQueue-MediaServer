"""LAN-only standalone test interface; not a second PartyQueue backend."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import tempfile
import threading
from urllib.parse import urlsplit
from .core import Service

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        svc = self.server.service
        path = urlsplit(self.path).path
        if path == '/live.m3u8':
            if not svc.started:
                self.send_error(503, 'Preparing first title')
                return
            data, mime = svc.playlist(), 'application/vnd.apple.mpegurl'
        elif path == '/status':
            data, mime = json.dumps(svc.status(), ensure_ascii=False).encode(), 'application/json'
        elif path.startswith('/seg_') and path.endswith('.ts') and path[5:-3].isdigit():
            file = svc.live_root / path[1:]
            if not file.is_file():
                self.send_error(404)
                return
            data, mime = file.read_bytes(), 'video/mp2t'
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
        if self.path == '/status':
            super().log_message(fmt, *args)


def main():
    p = argparse.ArgumentParser(description='PartyQueue MediaServer 0.2.1 experimental HLS server')
    p.add_argument('--port', type=int, default=8090)
    p.add_argument('--bind', default='0.0.0.0', help='Bind address; LAN only, no authentication')
    p.add_argument('--cache', help='Existing RAM disk / tmpfs path; defaults to system temp (disk!)')
    p.add_argument('--cache-gb', type=float, default=4)
    p.add_argument('--window', type=int, default=30, help='Number of live HLS segments retained')
    p.add_argument('--encoder', choices=('auto', 'software', 'qsv', 'vaapi'), default='auto')
    p.add_argument('--no-sponsorblock', action='store_true')
    p.add_argument('urls', nargs='*')
    args = p.parse_args()
    if not 1024 <= args.port <= 65535 or args.cache_gb < .1 or args.window < 8:
        p.error('Port 1024..65535, cache >= 0.1 GB, window >= 8')
    for binary in ('ffmpeg', 'ffprobe', 'yt-dlp'):
        if shutil.which(binary) is None:
            p.error(f'{binary} not found in PATH')
    base = Path(args.cache) if args.cache else Path(tempfile.gettempdir())
    if not base.is_dir():
        p.error('Cache directory must exist (RAM disk is not created automatically)')
    root = Path(tempfile.mkdtemp(prefix='partyqueue_v02_', dir=base))
    svc = Service(root, limit_gb=args.cache_gb, window=args.window,
                  encoder=args.encoder, sponsor=not args.no_sponsorblock)
    for url in args.urls:
        try:
            svc.add(url)
        except ValueError as exc:
            print('[INVALID]', exc)
    server = ThreadingHTTPServer((args.bind, args.port), Handler)
    server.service = svc
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print('Cache:', root)
    print(f'Stream: http://LAPTOP-IP:{args.port}/live.m3u8')
    print(f'Status: http://LAPTOP-IP:{args.port}/status')
    print('Commands: HTTPS YouTube URL | status | order ID,ID,... | quit')
    try:
        while True:
            line = input('MediaServer> ').strip()
            if line == 'quit':
                break
            if line == 'status':
                print(json.dumps(svc.status(), indent=2, ensure_ascii=False))
            elif line.startswith('order '):
                try:
                    svc.reorder([x.strip() for x in line[6:].split(',')])
                    print('[ORDER UPDATED]')
                except ValueError as exc:
                    print('[INVALID ORDER]', exc)
            elif line:
                try:
                    print('[ADDED]', svc.add(line))
                except ValueError as exc:
                    print('[INVALID]', exc)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        svc.running = False
        server.shutdown()
        print('Stopped. Temporary cache may require manual cleanup:', root)

if __name__ == '__main__':
    main()
