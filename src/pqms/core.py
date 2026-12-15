"""Experimental standalone MediaServer; queue input is for testing only."""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit,parse_qs
from .smartcut import prepare as smartcut_prepare
from .diagnostics import inspect_hls


def run(args, **kw):
    return subprocess.run(args,check=True,**kw)


def video_id(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in ('www.youtube.com','youtube.com','m.youtube.com','youtu.be'):
        raise ValueError('Only HTTPS YouTube video URLs allowed')
    ident=p.path.lstrip('/') if p.hostname=='youtu.be' else parse_qs(p.query).get('v',[''])[0] if p.path=='/watch' else ''
    if not re.fullmatch(r'[\w-]{11}',ident):raise ValueError('Invalid YouTube video ID')
    return ident


def keep_ranges(duration,chapters,categories):
    excluded=[]
    for ch in chapters or []:
        if not isinstance(ch,dict) or ch.get('category') not in categories:continue
        try:a,b=max(0.,float(ch['start_time'])),min(float(duration),float(ch['end_time']))
        except (TypeError,ValueError,KeyError):continue
        if b>a:excluded.append((a,b))
    excluded.sort()
    merged=[]
    for a,b in excluded:
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(merged[-1][1],b))
        else:merged.append((a,b))
    retained=[];start=0.
    for a,b in merged:
        if a>start:retained.append((start,a))
        start=max(start,b)
    if duration>start:retained.append((start,float(duration)))
    return [(a,b) for a,b in retained if b-a>=.15]


def parse_segments(playlist):
    lines=playlist.read_text(encoding='utf-8').splitlines();out=[]
    for i,line in enumerate(lines[:-1]):
        if line.startswith('#EXTINF:'):
            name=lines[i+1].strip()
            if not re.fullmatch(r'part_\d+\.ts',name):raise ValueError('Unexpected segment filename')
            out.append((playlist.parent/name,float(line.split(':',1)[1].split(',')[0])))
    if not out:raise ValueError('No HLS segments')
    return out

@dataclass
class Item:
    ident:str
    url:str
    state:str='QUEUED'
    title:str=''
    segments:list=field(default_factory=list)
    folder:Path|None=None
    method:str=''
    bytes:int=0
    error:str=''
    diagnostics:dict=field(default_factory=dict)

class Service:
    def __init__(self,root,cache_gb=4,window=30,encoder='auto',sponsor=True):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.live_root=self.root/'live';self.live_root.mkdir(exist_ok=True)
        self.limit=int(cache_gb*1024**3);self.window=window;self.encoder=encoder;self.sponsor=sponsor
        self.lock=threading.RLock();self.items={};self.order=[];self.current=None;self.selected=None
        self.live=deque();self.sequence=0;self.discontinuities_before=0;self.started=False;self.running=True
        self.todo=queue.Queue();self.scheduled=set()
        threading.Thread(target=self._prep_loop,daemon=True).start()
        threading.Thread(target=self._play_loop,daemon=True).start()

    def add(self,url):
        ident=video_id(url)
        with self.lock:
            if ident not in self.items:self.items[ident]=Item(ident,url)
            if ident not in self.order and ident!=self.current and self.items[ident].state!='PLAYED':self.order.append(ident)
            item=self.items[ident]
            if item.state in ('QUEUED','FAILED') and ident not in self.scheduled:
                item.state='PENDING';self.scheduled.add(ident);self.todo.put(ident)
        return ident

    def reorder(self,ids):
        with self.lock:
            if len(ids)!=len(set(ids)) or set(ids)!=set(self.order):raise ValueError('Must include each pending video ID once')
            self.order=list(ids)

    def _prep_loop(self):
        while self.running:
            try:ident=self.todo.get(timeout=.3)
            except queue.Empty:continue
            try:self._prepare(self.items[ident])
            except Exception as exc:
                with self.lock:self.items[ident].state='FAILED';self.items[ident].error=str(exc)
                print('[FAILED]',ident,str(exc),flush=True)
            finally:
                with self.lock:self.scheduled.discard(ident)
                self.todo.task_done()

    def _prepare(self,item):
        folder=self.root/('item_'+item.ident);folder.mkdir(exist_ok=True);item.folder=folder
        item.state='RESOLVING'
        meta=json.loads(run(['yt-dlp','--no-config','--no-playlist','--dump-single-json','--skip-download','--sponsorblock-mark','all',item.url],capture_output=True,text=True).stdout)
        item.title=meta.get('title') or item.ident
        duration=float(meta.get('duration') or 0)
        item.state='DOWNLOADING'
        fmt='bv*[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=1080]+ba/b[height<=1080]'
        run(['yt-dlp','--no-config','--no-playlist','-f',fmt,'--merge-output-format','mkv','-o',str(folder/'source.%(ext)s'),item.url])
        sources=[p for p in folder.glob('source.*') if p.suffix.lower() in ('.mkv','.mp4','.webm')]
        if not sources:raise RuntimeError('Source file not found')
        source=sources[0];item.state='PREPARING'
        streams=json.loads(run(['ffprobe','-v','error','-show_streams','-of','json',str(source)],capture_output=True,text=True).stdout)['streams']
        v=next((s for s in streams if s['codec_type']=='video'),None)
        a=next((s for s in streams if s['codec_type']=='audio'),None)
        if not v or not a:raise RuntimeError('Video and audio required')
        chapters=meta.get('sponsorblock_chapters') or [c for c in (meta.get('chapters') or []) if isinstance(c,dict) and c.get('category')]
        cats={'sponsor','selfpromo','interaction','music_offtopic','intro','outro'}
        retained=keep_ranges(duration,chapters,cats) if self.sponsor and duration else []
        if self.sponsor and chapters and not retained:raise RuntimeError('SponsorBlock removes entire video')
        cuts=bool(retained and (len(retained)>1 or retained[0][0]>.05 or retained[0][1]<duration-.05))
        compatible=v['codec_name']=='h264' and a['codec_name']=='aac' and int(v.get('width',0))<=1920 and int(v.get('height',0))<=1080
        hls=folder/'hls';hls.mkdir(exist_ok=True);output=hls/'index.m3u8'
        common=['-f','hls','-hls_time','2','-hls_list_size','0','-hls_segment_filename',str(hls/'part_%05d.ts'),str(output)]
        done=False
        if compatible and cuts:
            try:
                stats=smartcut_prepare(source,retained,output,folder/'smartcut')
                item.method=f"smartcut: {stats['encoded_seconds']:.1f}s encoded, {stats['copied_seconds']:.1f}s copied"
                print('[SMARTCUT]',item.ident,item.method,flush=True);done=True
            except Exception as exc:
                print('[SMARTCUT FALLBACK]',item.ident,str(exc)[:250],flush=True)
                for f in hls.glob('part_*.ts'):f.unlink(missing_ok=True)
                output.unlink(missing_ok=True)
            finally:shutil.rmtree(folder/'smartcut',ignore_errors=True)
        if not done:
            cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source)]
            if compatible and not cuts:
                item.method='copy';cmd+=['-map','0:v:0','-map','0:a:0','-c','copy']
            else:
                encoder='libx264' if self.encoder in ('auto','software') else 'h264_'+self.encoder
                item.method=encoder+(' + SponsorBlock' if cuts else '')
                if cuts:
                    pieces=[]
                    for i,(start,end) in enumerate(retained):
                        pieces.extend([f'[0:v]trim=start={start:.6f}:end={end:.6f},setpts=PTS-STARTPTS[v{i}]',f'[0:a]atrim=start={start:.6f}:end={end:.6f},asetpts=PTS-STARTPTS[a{i}]'])
                    pieces.append(''.join(f'[v{i}][a{i}]' for i in range(len(retained)))+f'concat=n={len(retained)}:v=1:a=1[vout][aout]')
                    cmd+=['-filter_complex',';'.join(pieces),'-map','[vout]','-map','[aout]']
                else:cmd+=['-map','0:v:0','-map','0:a:0']
                if encoder=='h264_vaapi':cmd[1:1]=['-vaapi_device','/dev/dri/renderD128']
                cmd+=['-c:v',encoder]
                if encoder=='libx264':cmd+=['-preset','veryfast','-crf','23']
                elif encoder=='h264_qsv':cmd+=['-global_quality','23']
                else:cmd+=['-vf','format=nv12,hwupload','-qp','23']
                cmd+=['-c:a','aac','-b:a','160k','-ar','48000','-ac','2','-g','48']
            try:run(cmd+common)
            except subprocess.CalledProcessError:
                if item.method.startswith('h264_'):
                    print('[HARDWARE FALLBACK]',item.ident,flush=True)
                    # Reuse downloaded source; retry software path.
                    self.encoder='software';self._encode_software(source,retained,cuts,common,hls)
                    item.method='libx264 fallback'
                else:raise
        item.segments=parse_segments(output)
        try:item.diagnostics=inspect_hls(output,label=item.ident)
        except Exception as exc:print('[HLS DIAGNOSTICS ERROR]',str(exc),flush=True)
        item.bytes=sum(p.stat().st_size for p,_ in item.segments)
        for f in folder.glob('source.*'):f.unlink(missing_ok=True)
        with self.lock:item.state='READY_FULL'
        self.evict()
        print('[READY]',item.ident,len(item.segments),'segments',flush=True)

    def _encode_software(self,source,retained,cuts,common,hls):
        for f in hls.glob('part_*.ts'):f.unlink(missing_ok=True)
        cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(source)]
        if cuts:
            parts=[]
            for i,(start,end) in enumerate(retained):
                parts.extend([f'[0:v]trim=start={start:.6f}:end={end:.6f},setpts=PTS-STARTPTS[v{i}]',f'[0:a]atrim=start={start:.6f}:end={end:.6f},asetpts=PTS-STARTPTS[a{i}]'])
            parts.append(''.join(f'[v{i}][a{i}]' for i in range(len(retained)))+f'concat=n={len(retained)}:v=1:a=1[vout][aout]')
            cmd+=['-filter_complex',';'.join(parts),'-map','[vout]','-map','[aout]']
        else:cmd+=['-map','0:v:0','-map','0:a:0']
        run(cmd+['-c:v','libx264','-preset','veryfast','-crf','23','-c:a','aac','-b:a','160k','-ar','48000','-ac','2','-g','48']+common)

    def evict(self):
        with self.lock:
            def used():return sum(x.bytes for x in self.items.values())
            if used()<=self.limit:return
            candidates=[x for x in self.items.values() if x.state=='READY_FULL' and x.ident not in (self.current,self.selected)]
            candidates.sort(key=lambda x:self.order.index(x.ident) if x.ident in self.order else 99999,reverse=True)
            for x in candidates:
                if used()<=self.limit:break
                if x.folder:shutil.rmtree(x.folder,ignore_errors=True)
                x.segments=[];x.bytes=0;x.state='QUEUED'

    def _play_loop(self):
        while self.running:
            with self.lock:
                ident=next((x for x in self.order if self.items[x].state=='READY_FULL'),None)
                if ident:self.order.remove(ident);self.selected=ident
            if not ident:time.sleep(.2);continue
            with self.lock:
                item=self.items[ident];self.current=ident;self.selected=None;item.state='PLAYING';segments=list(item.segments)
            print('[PLAY]',ident,item.title,flush=True)
            target=time.monotonic()
            for index,(path,duration) in enumerate(segments):
                if not self.running:break
                with self.lock:
                    seq=self.sequence;self.sequence+=1
                    shutil.copyfile(path,self.live_root/f'seg_{seq:08d}.ts')
                    self.live.append((seq,duration,index==0 and seq>0));self.started=True
                    while len(self.live)>self.window:
                        old=self.live.popleft()
                        if old[2]:self.discontinuities_before+=1
                        (self.live_root/f'seg_{old[0]:08d}.ts').unlink(missing_ok=True)
                target+=duration;time.sleep(max(0,target-time.monotonic()))
            with self.lock:item.state='PLAYED';item.bytes=0;item.segments=[];self.current=None
            if item.folder:shutil.rmtree(item.folder,ignore_errors=True)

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
            return {'version':'0.2.2','current':self.current,'pending_order':list(self.order),'cache_bytes':sum(x.bytes for x in self.items.values()),'cache_limit_bytes':self.limit,'items':{k:{'state':v.state,'title':v.title,'method':v.method,'segments':len(v.segments),'error':v.error,'diagnostics':v.diagnostics} for k,v in self.items.items()}}
