"""Standalone media preparation and HLS delivery; no PartyQueue voting logic."""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass,field
import json,math,queue,re,shutil,subprocess,threading,time,os
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from .cookies import needs_auth
from .encoding import retained_ranges
from .incremental import encode_incrementally
from .cache import usage, evict_to_budget


def video_id(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in ('www.youtube.com','youtube.com','m.youtube.com','youtu.be'):
        raise ValueError('Only HTTPS YouTube video URLs')
    ident=p.path.lstrip('/') if p.hostname=='youtu.be' else parse_qs(p.query).get('v',[''])[0] if p.path=='/watch' else ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',ident):raise ValueError('Invalid YouTube ID')
    return ident


def segments(playlist):
    lines=playlist.read_text(encoding='utf-8').splitlines();out=[]
    for i,line in enumerate(lines[:-1]):
        if line.startswith('#EXTINF:'):
            name=lines[i+1].strip()
            if not re.fullmatch(r'part_\d+\.ts',name):raise ValueError('Unexpected segment path')
            out.append((playlist.parent/name,float(line.split(':',1)[1].split(',')[0])))
    if not out:raise RuntimeError('No HLS segments')
    return out


def diagnose(segs):
    durations=[d for _,d in segs]
    return {'segments':len(segs),'min_seconds':round(min(durations),3),
            'mean_seconds':round(sum(durations)/len(durations),3),
            'max_seconds':round(max(durations),3),
            'over_4s':sum(d>4 for d in durations),
            'long_segments':[(p.name,round(d,3)) for p,d in segs if d>4]}

def intersect_window(ranges,window,duration):
    if window is None:return ranges
    a,b=window
    if not 0<=a<b<=duration+0.001:raise ValueError('Test window outside video')
    result=[(max(a,x),min(b,y)) for x,y in (ranges or [(0,duration)])]
    return [(x,y) for x,y in result if y-x>=0.001]

def window_mapping(ranges):
    result=[];t=0.0
    for a,b in ranges:
        result.append({'source_start':round(a,3),'source_end':round(b,3),'output_start':round(t,3),'output_end':round(t+b-a,3)})
        t+=b-a
    return result

@dataclass
class Item:
    ident:str
    url:str
    state:str='QUEUED'
    title:str=''
    folder:Path|None=None
    segments:list=field(default_factory=list)
    bytes:int=0
    method:str=''
    auth_method:str='PENDING'
    encoding:dict=field(default_factory=dict)
    diagnostics:dict=field(default_factory=dict)
    error:str=''
    prepared_seconds:float=0.0
    complete:bool=False
    duration_seconds:float=0.0

class Service:
    def __init__(self,root,cache_gb=4,window=30,encoder='auto',sponsor=True,zero_copy=False,test_window=None,prepare_only=False,host_controlled=False):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.live_root=self.root/'live';self.live_root.mkdir(exist_ok=True)
        self.limit=int(cache_gb*1024**3);self.window=window;self.encoder=encoder;self.sponsor=sponsor;self.zero_copy=zero_copy;self.test_window=test_window;self.prepare_only=prepare_only
        self.host_controlled=host_controlled;self.requested=None;self.committed_next=None;self.skip_generation=0
        self.lock=threading.RLock();self.items={};self.order=[];self.current=None;self.selected=None
        self.live=deque();self.sequence=0;self.discontinuities_before=0;self.started=False;self.running=True
        self.todo=queue.Queue();self.scheduled=set();self.cache_warning=False;self.play_position=0.0;self.play_duration=0.0
        self.encode_todo=queue.Queue()
        self.flushing=False;self.flush_epoch=0;self.cancel_event=threading.Event()
        self.active_downloads=0;self.active_encodes=0
        self.terminal_limit=40
        self.pipeline_slots=threading.BoundedSemaphore(2)
        threading.Thread(target=self._encode_loop,daemon=True).start()
        threading.Thread(target=self._prep_loop,daemon=True).start()
        if not self.prepare_only:threading.Thread(target=self._play_loop,daemon=True).start()

    def _cookies(self):
        path=os.environ.get('PQMS_YOUTUBE_COOKIES','').strip()
        return ['--cookies',path] if path and Path(path).is_file() else []

    def flush(self, timeout=30):
        """Cancel the active session and wait for writers before deleting cached files.

        Fail closed on timeout: no new work is accepted until a later flush succeeds.
        """
        with self.lock:
            self.flushing=True
            self.cancel_event.set()
            self.flush_epoch+=1
            self.skip_generation+=1
            self.requested=None
            self.committed_next=None
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            with self.lock:
                idle=(not self.active_downloads and not self.active_encodes
                      and self.current is None and self.selected is None)
            if idle:break
            time.sleep(.05)
        else:
            raise RuntimeError('Flush timeout: preparation or playback still active')
        with self.lock:
            # Invalidate any stale queue entries already fetched by worker threads.
            self.items.clear();self.order.clear();self.scheduled.clear()
            for jobs in (self.todo,self.encode_todo):
                while True:
                    try:jobs.get_nowait();jobs.task_done()
                    except queue.Empty:break
            self.live.clear();self.started=False;self.sequence=0
            self.discontinuities_before=0;self.play_position=0.0;self.play_duration=0.0
            self.current=None;self.selected=None;self.requested=None
            # Only cache directories managed by this service are deleted.
            for path in self.root.glob('item_*'):
                if path.is_dir():shutil.rmtree(path)
            for path in self.live_root.glob('seg_*.ts'):
                path.unlink()
            self.cancel_event=threading.Event()
            self.flushing=False
            return {'ok':True,'current':None,'pending_order':[],'items':0}

    def add(self,url):
        ident=video_id(url)
        with self.lock:
            if self.flushing:raise ValueError('MediaServer is flushing')
            if ident not in self.items:self.items[ident]=Item(ident,url)
            item=self.items[ident]
            if item.state in ('PLAYED','SKIPPED','EVICTED'):
                # A played item has been removed from cache; prepare it again.
                item=Item(ident,url);self.items[ident]=item
            if ident not in self.order and ident!=self.current:self.order.append(ident)
            if item.state in ('QUEUED','EVICTED') and ident not in self.scheduled:
                item.state='PENDING';self.scheduled.add(ident);self.todo.put((self.flush_epoch,ident))
        return ident

    def reorder(self,ids):
        with self.lock:
            if self.flushing:raise ValueError('MediaServer is flushing')
            if len(ids)!=len(set(ids)) or set(ids)!=set(self.order):raise ValueError('Specify each pending ID exactly once')
            self.order=list(ids)

    def request_play(self, ident):
        with self.lock:
            if self.flushing:raise ValueError('MediaServer is flushing')
            if not self.host_controlled:raise ValueError('Host control is not enabled')
            if ident not in self.items:raise ValueError('Unknown video ID')
            if self.current == ident:return
            if self.current is not None or self.selected is not None:raise ValueError('Another video is playing; skip first')
            if self.items[ident].state in ('FAILED','PLAYED','EVICTED'):
                raise ValueError('Video not playable')
            self.requested=ident

    def commit_next(self, current, following):
        """Host-authorized one-shot transition. Never select from the server queue."""
        with self.lock:
            if self.flushing or not self.host_controlled:
                raise ValueError('Host control unavailable')
            if self.current != current or current == following:
                raise ValueError('Current video mismatch')
            item=self.items.get(following)
            if not item or item.state != 'READY_FULL' or not item.complete or not item.segments:
                raise ValueError('Next video must be fully prepared')
            self.committed_next=(current,following)
            return {'ok':True,'current':current,'next':following}
    def cancel_next(self):
        with self.lock:
            self.committed_next=None
            return {'ok':True}
    def skip(self, expected):
        with self.lock:
            if not self.host_controlled:raise ValueError('Host control is not enabled')
            if self.current != expected and self.requested != expected:
                raise ValueError('Current video mismatch')
            self.skip_generation += 1
            self.committed_next=None
            self.requested=None
            if self.current is None:
                self.order=[x for x in self.order if x!=expected]
            return expected

    def _prep_loop(self):
        while self.running:
            try:job_epoch,ident=self.todo.get(timeout=.3)
            except queue.Empty:continue
            # Select the highest-priority pending job at each idle worker boundary.
            with self.lock:
                candidates=[(job_epoch,ident)]
                while True:
                    try:candidates.append(self.todo.get_nowait())
                    except queue.Empty:break
                candidates.sort(key=lambda x:self.order.index(x[1]) if x[1] in self.order else len(self.order)+1)
                job_epoch,ident=candidates.pop(0)
                for waiting in candidates:
                    self.todo.put(waiting)
                    self.todo.task_done()
            self.pipeline_slots.acquire()
            handed_off=False;active=False
            try:
                with self.lock:
                    if self.flushing or job_epoch!=self.flush_epoch or ident not in self.items:
                        continue
                    self.active_downloads+=1;active=True
                    cancel=self.cancel_event
                # Proactive eviction before the next download. In-flight writers
                # remain protected; the external RAM-disk quota is the hard bound.
                self.evict()
                with self.lock:
                    stats=usage(self.root,self.limit)
                    if stats['remaining_budget_bytes']<min(128*1024*1024,self.limit//4):
                        raise RuntimeError('Cache budget exhausted; no safe eviction available')
                with self.lock:
                    if ident not in self.order and ident!=self.current and ident!=self.requested:
                        continue
                    item=self.items[ident]
                context=self._download(item,cancel)
                if cancel.is_set():raise RuntimeError('Flush cancelled download')
                self.encode_todo.put((ident,item,context,job_epoch,cancel))
                handed_off=True
            except Exception as exc:
                with self.lock:
                    target=self.items.get(ident)
                    if target is None or self.flushing or job_epoch!=self.flush_epoch:
                        continue
                    msg=str(exc).lower()
                    target.state=('UNAVAILABLE' if any(x in msg for x in ('video unavailable','private video','has been removed','not available anymore','does not exist','blocked due to the claimed content','copyright')) else 'AUTH_REQUIRED' if any(x in msg for x in ('sign in to confirm your age','age-restricted','age restricted','inappropriate for some users','not a bot')) else 'FAILED')
                    target.error=str(exc)[:600]
                    target.retry_after=time.time()+600 if target.state=='FAILED' else 0
                print('[FAILED]',ident,str(exc),flush=True)
            finally:
                if active:
                    with self.lock:self.active_downloads-=1
                if not handed_off:
                    with self.lock:self.scheduled.discard(ident)
                    self.pipeline_slots.release()
                self.todo.task_done()

    def _encode_loop(self):
        while self.running:
            try:ident,item,context,job_epoch,cancel=self.encode_todo.get(timeout=.3)
            except queue.Empty:continue
            active=False
            try:
                with self.lock:
                    if self.flushing or job_epoch!=self.flush_epoch or ident not in self.items:
                        continue
                    self.active_encodes+=1;active=True
                self._encode(item,context,cancel)
            except Exception as exc:
                with self.lock:
                    if not self.flushing and job_epoch==self.flush_epoch:
                        item.state='FAILED';item.error=str(exc)[:600];item.retry_after=time.time()+600
                print('[ENCODE FAILED]',ident,str(exc),flush=True)
            finally:
                with self.lock:
                    if active:self.active_encodes-=1
                    self.scheduled.discard(ident)
                self.pipeline_slots.release()
                self.encode_todo.task_done()

    def _run_metadata(self,args,**kwargs):
        proc=subprocess.run(args,**{**kwargs,'check':False})
        if proc.returncode:
            raise RuntimeError((proc.stderr or 'yt-dlp metadata failed')[-600:])
        return proc

    def _download(self,item,cancel=None):
        folder=self.root/('item_'+item.ident);folder.mkdir(exist_ok=True);item.folder=folder
        fmt='bv*[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=1080]+ba/b[height<=1080]'
        cookies=self._cookies()
        def run(args):
            proc=subprocess.Popen(['yt-dlp','--no-config',*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            while True:
                if cancel is not None and cancel.is_set():
                    proc.terminate()
                    try:proc.communicate(timeout=2)
                    except subprocess.TimeoutExpired:proc.kill();proc.communicate()
                    raise RuntimeError('Flush cancelled yt-dlp')
                try:
                    out,err=proc.communicate(timeout=.25)
                    break
                except subprocess.TimeoutExpired:continue
            proc=type('Result',(),{'returncode':proc.returncode,'stdout':out,'stderr':err})()
            if proc.returncode:
                # Last diagnostic lines, not the entire command or cookie contents.
                lines=[line.strip() for line in (proc.stderr or '').splitlines() if line.strip()]
                errors=[line for line in lines if 'ERROR:' in line]
                raise RuntimeError((errors[-1] if errors else (lines[-1] if lines else 'yt-dlp exited with code '+str(proc.returncode)))[:600])
            return proc
        def attempt(auth):
            opts=cookies if auth else []
            item.state='RESOLVING'
            meta=json.loads(run([*opts,'--no-playlist','--dump-single-json','--skip-download','--sponsorblock-mark','all',item.url]).stdout)
            item.title=meta.get('title') or item.ident
            duration=float(meta.get('duration') or 0);item.duration_seconds=duration
            item.state='DOWNLOADING'
            run([*opts,'--no-playlist','-f',fmt,'--merge-output-format','mkv','-o',str(folder/'source.%(ext)s'),item.url])
            return meta,duration
        item.auth_method='ANONYMOUS'
        try:meta,duration=attempt(False)
        except RuntimeError as exc:
            if not cookies or not needs_auth(str(exc)):raise
            # Clean any partial anonymous files before the one authenticated retry.
            for f in folder.glob('source.*'):
                if f.is_file():f.unlink()
            item.auth_method='COOKIE_FALLBACK'
            meta,duration=attempt(True)
        sources=[p for p in folder.glob('source.*') if p.suffix.lower() in ('.mkv','.mp4','.webm')]
        if not sources:raise RuntimeError('Source file not found')
        return sources[0],meta,duration,folder

    def _encode(self,item,context,cancel=None):
        source,meta,duration,folder=context
        item.state='PREPARING'
        chapters=meta.get('sponsorblock_chapters') or [c for c in (meta.get('chapters') or []) if isinstance(c,dict) and c.get('category')]
        cats={'sponsor','selfpromo','interaction','music_offtopic','intro','outro'}
        ranges=retained_ranges(duration,chapters,cats) if self.sponsor and duration else []
        if self.sponsor and chapters and not ranges:raise RuntimeError('SponsorBlock removes entire video')
        if self.test_window is not None:
            ranges=intersect_window(ranges,self.test_window,duration)
            if not ranges:raise RuntimeError('No retained media in test window')
            print('[TEST WINDOW]',item.ident,json.dumps({'source_window':self.test_window,'retained':window_mapping(ranges),'expected_seconds':round(sum(b-a for a,b in ranges),3)}),flush=True)
        hls=folder/'hls';hls.mkdir(exist_ok=True);output=hls/'index.m3u8'
        def progress(available, complete):
            with self.lock:
                item.segments=list(available)
                item.prepared_seconds=sum(d for _,d in available)
                item.bytes=sum(p.stat().st_size for p,_ in available)
                item.complete=complete
                if not complete and item.prepared_seconds>=15 and item.state=='PREPARING':
                    item.state='READY_PARTIAL'
                    print('[READY_PARTIAL]',item.ident,round(item.prepared_seconds,2),'seconds',flush=True)
        work=folder/'hwcheck';work.mkdir(exist_ok=True)
        item.encoding=encode_incrementally(source,output,duration,ranges,self.encoder,work,progress,zero_copy=self.zero_copy,cancel_event=cancel)
        item.method=item.encoding['encoder']
        print('[ENCODING]',item.ident,json.dumps(item.encoding),flush=True)
        item.segments=segments(output);item.diagnostics=diagnose(item.segments)
        print('[HLS DIAGNOSTICS]',item.ident,json.dumps(item.diagnostics),flush=True)
        item.bytes=sum(p.stat().st_size for p,_ in item.segments)
        # Keep source until active playback finishes; no in-flight file removal.
        if item.state!='PLAYING':
            for p in folder.glob('source.*'):p.unlink(missing_ok=True)
        with self.lock:
            if item.state not in ('PLAYING','PLAYED'):item.state='READY_FULL'
        self.evict()
        print('[READY]',item.ident,len(item.segments),'segments',flush=True)

    def evict(self):
        with self.lock:
            removed=evict_to_budget(self.root,self.limit,self.items,self.order,self.current,self.committed_next[1] if self.committed_next else self.selected)
            if removed:print('[CACHE EVICT]',','.join(removed),flush=True)
            stats=usage(self.root,self.limit)
            if stats['over_budget']:
                print('[CACHE PRESSURE] In-flight/active media protected; use a quota-limited RAM disk for hard enforcement',flush=True)
            return stats

    def _play_loop(self):
        while self.running:
            with self.lock:
                if self.flushing:ident=None
                elif self.host_controlled and self.requested is None and self.committed_next:
                    previous,following=self.committed_next
                    self.committed_next=None
                    ident=following if self.items.get(following) and self.items[following].state=='READY_FULL' else None
                elif self.host_controlled:ident=self.requested if self.items.get(self.requested) and self.items[self.requested].state in ('READY_PARTIAL','READY_FULL') else None
                else:ident=next((x for x in self.order if self.items[x].state in ('READY_PARTIAL','READY_FULL')),None)
                if ident:
                    if ident in self.order:self.order.remove(ident)
                    self.requested=None;self.selected=ident
            if not ident:time.sleep(.2);continue
            with self.lock:
                item=self.items[ident];self.current=ident;self.selected=None;item.state='PLAYING';generation=self.skip_generation;self.play_position=0.0;self.play_duration=sum(d for _,d in item.segments) if item.complete else item.duration_seconds
            print('[PLAY]',ident,item.title,flush=True)
            target=time.monotonic()
            index=0
            while self.running:
                with self.lock:
                    if generation!=self.skip_generation:break
                    if index<len(item.segments):
                        path,duration=item.segments[index]
                    elif item.complete or item.state=='FAILED':
                        break
                    else:
                        path=None
                if path is None:
                    time.sleep(.1)
                    continue
                # Source files are retained until encoding finishes and playback ends.
                index+=1
                with self.lock:
                    seq=self.sequence;self.sequence+=1
                    shutil.copyfile(path,self.live_root/f'seg_{seq:08d}.ts')
                    self.live.append((seq,duration,index==1 and seq>0));self.started=True
                    while len(self.live)>self.window:
                        old=self.live.popleft()
                        if old[2]:self.discontinuities_before+=1
                        (self.live_root/f'seg_{old[0]:08d}.ts').unlink(missing_ok=True)
                with self.lock:self.play_position+=duration
                target+=duration;time.sleep(max(0,target-time.monotonic()))
            with self.lock:
                item.state='SKIPPED' if generation!=self.skip_generation else ('PLAYED' if item.complete else 'FAILED')
                item.bytes=0;item.segments=[];self.current=None;self.play_position=0.0;self.play_duration=0.0
            if item.folder and item.complete:shutil.rmtree(item.folder,ignore_errors=True)

    def playlist(self):
        with self.lock:
            seq=self.live[0][0] if self.live else self.sequence
            target=math.ceil(max([x[1] for x in self.live]+[2.]))
            lines=['#EXTM3U','#EXT-X-VERSION:3',f'#EXT-X-TARGETDURATION:{target}',f'#EXT-X-MEDIA-SEQUENCE:{seq}',f'#EXT-X-DISCONTINUITY-SEQUENCE:{self.discontinuities_before}']
            for ident,dur,disc in self.live:
                if disc:lines.append('#EXT-X-DISCONTINUITY')
                lines.extend([f'#EXTINF:{dur:.6f},',f'seg_{ident:08d}.ts'])
            return ('\n'.join(lines)+'\n').encode()

    def status(self):
        with self.lock:
            terminal=[k for k,v in self.items.items() if v.state in ('PLAYED','SKIPPED') and k not in self.order and k!=self.current and k!=self.requested and k not in self.scheduled]
            for k in terminal[:-self.terminal_limit]:
                del self.items[k]
            cache_stats=usage(self.root,self.limit)
            return {'version':'0.4.9','prepare_only':self.prepare_only,'host_controlled':self.host_controlled,'requested':self.requested,'committed_next':self.committed_next[1] if self.committed_next else None,'selected':self.selected,'cache':cache_stats,'current':self.current,'play_position_seconds':round(self.play_position,2),'play_duration_seconds':round(self.play_duration,2),'pending_order':list(self.order),
                    'cache_bytes':sum(x.bytes for x in self.items.values()),'cache_limit_bytes':self.limit,
                    'items':{k:{'state':v.state,'title':v.title,'method':v.method,'auth_method':v.auth_method,'encoding':v.encoding,
                                'segments':len(v.segments),'prepared_seconds':round(v.prepared_seconds,2),
                                'complete':v.complete,'duration_seconds':round(v.duration_seconds,2),'error':v.error,'diagnostics':v.diagnostics} for k,v in self.items.items()}}
