import argparse,json,shutil,tempfile,threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from .core import Service

def parse_window(value):
    import math
    try:
        parts=value.split(':')
        if len(parts)!=2:raise ValueError()
        a,b=map(float,parts)
        if not math.isfinite(a) or not math.isfinite(b) or not 0<=a<b:raise ValueError()
        return (a,b)
    except ValueError:raise argparse.ArgumentTypeError('Expected START:END in seconds')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        svc=self.server.service;path=urlsplit(self.path).path
        if path=='/live.m3u8':
            if not svc.started:self.send_error(503,'Preparing stream');return
            data,mime=svc.playlist(),'application/vnd.apple.mpegurl'
        elif path=='/status':data,mime=json.dumps(svc.status(),ensure_ascii=False).encode(),'application/json'
        elif path.startswith('/seg_') and path.endswith('.ts') and path[5:-3].isdigit():
            file=svc.live_root/path.lstrip('/')
            if not file.is_file():self.send_error(404);return
            data,mime=file.read_bytes(),'video/mp2t'
        else:self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def log_message(self,fmt,*args):
        if self.path=='/status':super().log_message(fmt,*args)

def main():
    p=argparse.ArgumentParser(description='PartyQueue MediaServer 0.3.1 full hardware encoding')
    p.add_argument('--port',type=int,default=8090);p.add_argument('--bind',default='0.0.0.0')
    p.add_argument('--cache');p.add_argument('--cache-gb',type=float,default=4);p.add_argument('--window',type=int,default=30)
    p.add_argument('--encoder',choices=['auto','software','qsv','vaapi'],default='auto')
    p.add_argument('--experimental-zero-copy',action='store_true')
    p.add_argument('--test-window',type=parse_window)
    p.add_argument('--prepare-only',action='store_true')
    p.add_argument('--no-sponsorblock',action='store_true');p.add_argument('urls',nargs='*')
    args=p.parse_args()
    if args.experimental_zero_copy and args.encoder != "vaapi":p.error("Zero-copy requires --encoder vaapi")
    if not 1024<=args.port<=65535 or args.cache_gb<.1 or args.window<8:p.error('Invalid port/cache/window')
    for binary in ('ffmpeg','ffprobe','yt-dlp'):
        if not shutil.which(binary):p.error(binary+' not found in PATH')
    base=Path(args.cache) if args.cache else Path(tempfile.gettempdir())
    if not base.is_dir():p.error('Cache directory must exist')
    root=Path(tempfile.mkdtemp(prefix='partyqueue_v023_',dir=base))
    svc=Service(root,args.cache_gb,args.window,args.encoder,not args.no_sponsorblock,args.experimental_zero_copy,args.test_window,args.prepare_only)
    for url in args.urls:
        try:svc.add(url)
        except ValueError as exc:print('[INVALID]',exc)
    server=ThreadingHTTPServer((args.bind,args.port),Handler);server.service=svc
    threading.Thread(target=server.serve_forever,daemon=True).start()
    print('Cache:',root,'\nStream: http://LAPTOP-IP:'+str(args.port)+'/live.m3u8')
    print('Commands: YouTube URL | status | order ID,ID,... | quit')
    if args.prepare_only:print('[PREPARE ONLY] No playback; completed HLS files remain until manually removed')
    try:
        while True:
            line=input('MediaServer> ').strip()
            if line=='quit':break
            if line=='status':print(json.dumps(svc.status(),indent=2,ensure_ascii=False))
            elif line.startswith('order '):
                try:svc.reorder([x.strip() for x in line[6:].split(',')])
                except ValueError as exc:print('[INVALID ORDER]',exc)
            elif line:
                try:print('[ADDED]',svc.add(line))
                except ValueError as exc:print('[INVALID]',exc)
    except (KeyboardInterrupt,EOFError):pass
    finally:
        svc.running=False;server.shutdown();print('Stopped; clean temp cache after workers exit:',root)
if __name__=='__main__':main()
