import argparse,json,shutil,tempfile,threading,os,signal,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from .core import Service
from .cookies import CookieManager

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
    def respond(self, code, obj):
        data=json.dumps(obj,ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass

    def authorized(self):
        import hmac
        expected=self.server.api_token
        return bool(expected and hmac.compare_digest(self.headers.get('X-API-Key',''),expected))

    def read_json(self):
        raw=self.headers.get('Content-Length')
        if raw is None or not raw.isdigit() or not 0<int(raw)<=16384:
            raise ValueError('Content-Length must be 1..16384 bytes')
        data=json.loads(self.rfile.read(int(raw)))
        if not isinstance(data,dict):raise ValueError('Expected JSON object')
        return data

    def do_POST(self):
        if urlsplit(self.path).path not in ('/api/queue','/api/play','/api/skip','/api/cookies/check','/api/cookies/upload','/api/flush','/api/next/commit','/api/next/cancel'):self.respond(404,{'error':'Not found'});return
        if not self.authorized():self.respond(401,{'error':'Unauthorized'});return
        try:
            path=urlsplit(self.path).path
            if path=='/api/cookies/check':
                self.respond(200,self.server.cookies.check());return
            if path=='/api/cookies/upload':
                length=self.headers.get('Content-Length','')
                if not length.isdigit() or not 0<int(length)<=1024*1024:
                    self.respond(413,{'error':'Cookie-Datei muss 1 bis 1048576 Bytes groß sein'});return
                try:self.respond(200,self.server.cookies.upload(self.rfile.read(int(length))))
                except (ValueError,OSError) as exc:self.respond(400,{'error':str(exc)})
                return
            if path=='/api/next/cancel':
                self.respond(200,self.server.service.cancel_next());return
            if path=='/api/flush':
                try:self.respond(200,self.server.service.flush())
                except RuntimeError as exc:self.respond(503,{'error':str(exc)})
                return
            data=self.read_json()
            if path=='/api/next/commit':
                self.respond(200,self.server.service.commit_next(data.get('current'),data.get('next')));return
            if path in ('/api/play','/api/skip'):
                ident=data.get('id')
                if not isinstance(ident,str):raise ValueError('id must be a string')
                if path=='/api/play':self.server.service.request_play(ident)
                else:self.server.service.skip(ident)
                self.respond(200,{'id':ident,'state':'requested' if path=='/api/play' else 'skipped'});return
            if not isinstance(data.get('url'),str):raise ValueError('url must be a string')
            ident=self.server.service.add(data['url'])
            self.respond(202,{'id':ident,'state':'accepted'})
        except (ValueError,json.JSONDecodeError) as exc:self.respond(400,{'error':str(exc)})

    def do_PUT(self):
        if urlsplit(self.path).path!='/api/queue/order':self.respond(404,{'error':'Not found'});return
        if not self.authorized():self.respond(401,{'error':'Unauthorized'});return
        try:
            data=self.read_json();order=data.get('ids')
            if not isinstance(order,list) or not all(isinstance(x,str) for x in order):
                raise ValueError('ids must be a list of strings')
            self.server.service.reorder(order)
            self.respond(200,{'pending_order':list(order)})
        except (ValueError,json.JSONDecodeError) as exc:self.respond(400,{'error':str(exc)})

    def do_GET(self):
        svc=self.server.service;path=urlsplit(self.path).path
        if path in ('/status','/api/status'):
            self.respond(200,svc.status());return
        if path=='/api/cookies/status':
            if not self.authorized():self.respond(401,{'error':'Unauthorized'});return
            self.respond(200,self.server.cookies.status());return
        if path=='/api/items':
            self.respond(200,svc.status()['items']);return
        if path=='/api/health':
            self.respond(200,{'ok':True,'version':'0.4.9','running':svc.running});return
        if path=='/live.m3u8':
            if not svc.started:self.send_error(503,'Preparing stream');return
            data,mime=svc.playlist(),'application/vnd.apple.mpegurl'
        elif path.startswith('/seg_') and path.endswith('.ts') and path[5:-3].isdigit():
            file=svc.live_root/path.lstrip('/')
            if not file.is_file():self.send_error(404);return
            data,mime=file.read_bytes(),'video/mp2t'
        else:self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)));self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass

    def log_message(self,fmt,*args):
        if self.path.startswith('/api/') or self.path=='/status':
            super().log_message(fmt,*args)

def main():
    p=argparse.ArgumentParser(description='PartyQueue MediaServer 0.4.9')
    p.add_argument('--port',type=int,default=8090);p.add_argument('--bind',default='0.0.0.0')
    p.add_argument('--cache');p.add_argument('--cache-gb',type=float,default=4);p.add_argument('--window',type=int,default=30)
    p.add_argument('--encoder',choices=['auto','software','qsv','vaapi'],default='auto')
    p.add_argument('--experimental-zero-copy',action='store_true')
    p.add_argument('--test-window',type=parse_window)
    p.add_argument('--prepare-only',action='store_true')
    p.add_argument('--host-controlled',action='store_true')
    p.add_argument('--headless',action='store_true')
    p.add_argument('--api-token',default=os.environ.get('PQMS_API_TOKEN',''))
    p.add_argument('--no-sponsorblock',action='store_true');p.add_argument('urls',nargs='*')
    args=p.parse_args()
    if args.experimental_zero_copy and args.encoder != "vaapi":p.error("Zero-copy requires --encoder vaapi")
    if not 1024<=args.port<=65535 or args.cache_gb<.1 or args.window<8:p.error('Invalid port/cache/window')
    for binary in ('ffmpeg','ffprobe','yt-dlp'):
        if not shutil.which(binary):p.error(binary+' not found in PATH')
    base=Path(args.cache) if args.cache else Path(tempfile.gettempdir())
    if not base.is_dir():p.error('Cache directory must exist')
    if not args.api_token and args.headless:p.error('Headless mode requires PQMS_API_TOKEN or --api-token')
    # Lock one server per cache root before removing abandoned sessions.
    lock_handle=None
    if os.name=='posix':
        import fcntl
        lock_handle=(base/'.partyqueue.lock').open('a+')
        try:fcntl.flock(lock_handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:p.error('Another MediaServer is using this cache root')
    for old in base.glob('partyqueue_v023_*'):
        if old.is_dir() and not old.is_symlink():shutil.rmtree(old)
    root=Path(tempfile.mkdtemp(prefix='partyqueue_v023_',dir=base))
    svc=Service(root,args.cache_gb,args.window,args.encoder,not args.no_sponsorblock,args.experimental_zero_copy,args.test_window,args.prepare_only,args.host_controlled)
    for url in args.urls:
        try:svc.add(url)
        except ValueError as exc:print('[INVALID]',exc)
    server=ThreadingHTTPServer((args.bind,args.port),Handler);server.service=svc;server.api_token=args.api_token;server.cookies=CookieManager()
    threading.Thread(target=server.serve_forever,daemon=True).start()
    print('Cache:',root,'\nStream: http://LAPTOP-IP:'+str(args.port)+'/live.m3u8')
    print('Commands: YouTube URL | status | order ID,ID,... | quit')
    if args.prepare_only:print('[PREPARE ONLY] No playback; completed HLS files remain until manually removed')
    stop=threading.Event()
    if args.headless:
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
        signal.signal(signal.SIGINT,lambda *_:stop.set())
    try:
        while True:
            if args.headless:
                if stop.wait(.5):break
                continue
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
        svc.running=False;server.shutdown();server.server_close();print('Stopped; session cache retained for inspection:',root)
if __name__=='__main__':main()
