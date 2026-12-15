"""Media preparation, cache, and live HLS output. No PartyQueue voting logic."""
from __future__ import annotations
import collections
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


def run(args, **kw):
    return subprocess.run(args, check=True, **kw)


def parse_hls(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for i, line in enumerate(lines[:-1]):
        if line.startswith("#EXTINF:"):
            name = lines[i+1].strip()
            if not re.fullmatch(r"part_\d+\.ts", name):
                raise ValueError("Unexpected HLS segment name")
            out.append((path.parent / name, float(line.split(":", 1)[1].split(",")[0])))
    if not out:
        raise RuntimeError("No HLS segments produced")
    return out


def safe_url(url):
    from urllib.parse import urlsplit, parse_qs
    try:
        p = urlsplit(url)
        if p.scheme != "https" or p.hostname not in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
            return False
        if p.hostname == "youtu.be":
            return bool(re.fullmatch(r"/[A-Za-z0-9_-]{11}", p.path))
        return p.path == "/watch" and bool(re.fullmatch(r"[A-Za-z0-9_-]{11}", parse_qs(p.query).get("v", [""])[0]))
    except Exception:
        return False


def yt_id(url):
    from urllib.parse import urlsplit, parse_qs
    p = urlsplit(url)
    return p.path.lstrip("/") if p.hostname == "youtu.be" else parse_qs(p.query)["v"][0]


def keep_ranges(duration, sponsor_chapters, categories):
    """Build retained time intervals, merging overlapping sponsor ranges."""
    excluded = []
    for ch in sponsor_chapters:
        cat = ch.get("category")
        if cat not in categories:
            continue
        a, b = ch.get("start_time"), ch.get("end_time")
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            continue
        a, b = max(0., float(a)), min(float(duration), float(b))
        if b > a:
            excluded.append((a, b))
    excluded.sort()
    merged = []
    for a, b in excluded:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    retained = []
    start = 0.
    for a, b in merged:
        if a > start:
            retained.append((start, a))
        start = max(start, b)
    if duration > start:
        retained.append((start, float(duration)))
    return [(a, b) for a, b in retained if b-a >= 0.15]


@dataclass
class Item:
    video_id: str
    url: str
    state: str = "QUEUED"
    title: str = ""
    bytes: int = 0
    segments: list = field(default_factory=list)
    duration: float = 0.
    method: str = ""
    error: str = ""
    folder: Path | None = None
    created: float = field(default_factory=time.monotonic)


class Service:
    def __init__(self, root: Path, limit_gb=4, window=30, encoder="auto", sponsor=True):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.limit = int(limit_gb * 1024**3)
        self.window = window
        self.encoder = encoder
        self.sponsor = sponsor
        self.lock = threading.RLock()
        self.items = {}
        self.order = []  # test playback order only, no voting or guest logic
        self.current = None
        self.selected = None
        self.segment_id = 0
        self.discontinuities_before = 0
        self.live = collections.deque()
        self.live_root = root / "live"
        self.live_root.mkdir(exist_ok=True)
        self.running = True
        self.started = False
        self.prep_queue = queue.Queue()
        self.prep_pending = set()
        self.prep_thread = threading.Thread(target=self._prep_loop, daemon=True)
        self.play_thread = threading.Thread(target=self._play_loop, daemon=True)
        self.prep_thread.start()
        self.play_thread.start()

    def add(self, url):
        if not safe_url(url):
            raise ValueError("Only HTTPS YouTube watch URLs supported")
        ident = yt_id(url)
        with self.lock:
            if ident not in self.items:
                self.items[ident] = Item(ident, url)
            if ident not in self.order and ident != self.current:
                self.order.append(ident)
            self._schedule(ident)
        return ident

    def _schedule(self, ident):
        item = self.items[ident]
        if item.state in ("QUEUED", "FAILED") and ident not in self.prep_pending:
            item.state = "PENDING"
            self.prep_pending.add(ident)
            self.prep_queue.put(ident)

    def reorder(self, ids):
        """Test adapter; a future PartyQueue integration supplies ordered IDs."""
        with self.lock:
            if len(ids) != len(set(ids)) or set(ids) != set(self.order):
                raise ValueError("Must specify each pending video ID exactly once")
            self.order = list(ids)

    def _prep_loop(self):
        while self.running:
            try:
                ident = self.prep_queue.get(timeout=.5)
            except queue.Empty:
                continue
            try:
                self._prepare(self.items[ident])
            except Exception as exc:
                with self.lock:
                    self.items[ident].state = "FAILED"
                    self.items[ident].error = str(exc)
                print("[FAILED]", ident, exc, flush=True)
            finally:
                with self.lock:
                    self.prep_pending.discard(ident)
                self.prep_queue.task_done()

    def _prepare(self, item):
        with self.lock:
            item.state = "RESOLVING"
        folder = self.root / ("item_" + item.video_id)
        folder.mkdir(exist_ok=True)
        item.folder = folder
        # yt-dlp resolves YouTube access itself, avoiding raw googlevideo URL 403s.
        metadata = run(["yt-dlp", "--no-config", "--no-playlist", "--dump-single-json", "--skip-download",
                        "--sponsorblock-mark", "all", item.url], capture_output=True, text=True)
        info = json.loads(metadata.stdout)
        item.title = info.get("title", item.video_id)
        item.duration = float(info.get("duration") or 0)
        with self.lock:
            item.state = "DOWNLOADING"
        # Prefer 1080p AVC/AAC. Do not silently choose 4K. Fallback to other video codecs.
        fmt = "bv*[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=1080]+ba/b[height<=1080]"
        run(["yt-dlp", "--no-config", "--no-playlist", "-f", fmt, "--merge-output-format", "mkv",
             "-o", str(folder / "source.%(ext)s"), item.url])
        sources = [p for p in folder.glob("source.*") if p.suffix.lower() in (".mkv", ".mp4", ".webm")]
        if not sources:
            raise RuntimeError("Source media missing")
        source = sources[0]
        with self.lock:
            item.state = "PREPARING"
        probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(source)],
                               capture_output=True, text=True).stdout)
        streams = probe["streams"]
        video = next((s for s in streams if s["codec_type"] == "video"), None)
        audio = next((s for s in streams if s["codec_type"] == "audio"), None)
        if not video or not audio:
            raise RuntimeError("Both video and audio required")
        chapters = info.get("sponsorblock_chapters") or [c for c in (info.get("chapters") or []) if c.get("category")]
        categories = {"sponsor", "selfpromo", "interaction", "music_offtopic", "intro", "outro"}
        keep = keep_ranges(item.duration, chapters, categories) if self.sponsor and item.duration else []
        has_cuts = bool(keep and (len(keep) != 1 or keep[0][0] > .05 or keep[0][1] < item.duration - .05))
        if self.sponsor and chapters and not keep:
            raise RuntimeError("SponsorBlock would remove entire video")
        hls = folder / "hls"
        hls.mkdir(exist_ok=True)
        output = hls / "index.m3u8"
        common = ["-f", "hls", "-hls_time", "2", "-hls_list_size", "0", "-hls_segment_filename",
                  str(hls / "part_%05d.ts"), str(output)]
        copy_ok = (not has_cuts and video["codec_name"] == "h264" and audio["codec_name"] == "aac"
                   and int(video.get("width", 0)) <= 1920 and int(video.get("height", 0)) <= 1080)
        # SmartCut tries stream-copy between keyframes and reencodes only cut edges.
        # If validation fails, fall back to the existing full-transcode path.
        if has_cuts and video["codec_name"] == "h264" and audio["codec_name"] == "aac":
            from .smartcut import prepare_smartcut
            try:
                stats = prepare_smartcut(source, keep, output, folder / "smartcut")
                item.method = (f"smartcut: {stats['encoded_seconds']:.1f}s encoded, "
                               f"{stats['copied_seconds']:.1f}s copied")
                print("[SMARTCUT]", item.video_id, item.method, flush=True)
                shutil.rmtree(folder / "smartcut", ignore_errors=True)
                self._finish(item, folder, hls, output)
                return
            except Exception as exc:
                print("[SMARTCUT FALLBACK]", item.video_id, str(exc)[:400], flush=True)
                shutil.rmtree(folder / "smartcut", ignore_errors=True)
                for old in hls.glob('part_*.ts'):
                    old.unlink(missing_ok=True)
                output.unlink(missing_ok=True)
        if copy_ok:
            item.method = "copy"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                   "-map", "0:v:0", "-map", "0:a:0", "-c", "copy"] + common
        else:
            encoder = self._encoder()
            item.method = encoder + (" + SponsorBlock" if has_cuts else "")
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
            if has_cuts:
                # Accurate virtual cut timeline; encoding needed around arbitrary boundaries.
                vparts, aparts = [], []
                for n, (a, b) in enumerate(keep):
                    vparts.append(f"[0:v]trim=start={a:.6f}:end={b:.6f},setpts=PTS-STARTPTS[v{n}]")
                    aparts.append(f"[0:a]atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-STARTPTS[a{n}]")
                joined = ''.join(f"[v{n}][a{n}]" for n in range(len(keep)))
                filt = ';'.join(vparts + aparts + [f"{joined}concat=n={len(keep)}:v=1:a=1[vout][aout]"])
                cmd += ["-filter_complex", filt, "-map", "[vout]", "-map", "[aout]"]
            else:
                cmd += ["-map", "0:v:0", "-map", "0:a:0"]
            # No upscaling; preserve native <=1080p resolution and frame rate.
            cmd += ["-c:v", encoder]
            if encoder == "libx264":
                cmd += ["-preset", "veryfast", "-crf", "23"]
            elif encoder == "h264_qsv":
                cmd += ["-global_quality", "23"]
            elif encoder == "h264_vaapi":
                # VAAPI requires an explicit hardware device and NV12 frames.
                cmd[1:1] = ["-vaapi_device", "/dev/dri/renderD128"]
                cmd += ["-vf", "format=nv12,hwupload", "-qp", "23"]
            cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-g", "48"] + common
        print("[PREPARE]", item.video_id, item.method, flush=True)
        try:
            run(cmd)
        except subprocess.CalledProcessError:
            if item.method.startswith("h264_"):
                print("[FALLBACK] hardware encoder failed; retry software", flush=True)
                self.encoder = "software"
                return self._prepare_retry(item, source, has_cuts, keep, common, hls)
            raise
        self._finish(item, folder, hls, output)

    def _prepare_retry(self, item, source, has_cuts, keep, common, hls):
        # Avoid retrying the download after a hardware encoding failure.
        for p in hls.glob("part_*.ts"):
            p.unlink()
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
        if has_cuts:
            parts = []
            for n, (a, b) in enumerate(keep):
                parts += [f"[0:v]trim=start={a:.6f}:end={b:.6f},setpts=PTS-STARTPTS[v{n}]",
                          f"[0:a]atrim=start={a:.6f}:end={b:.6f},asetpts=PTS-STARTPTS[a{n}]"]
            parts += [''.join(f"[v{n}][a{n}]" for n in range(len(keep))) +
                      f"concat=n={len(keep)}:v=1:a=1[vout][aout]"]
            cmd += ["-filter_complex", ';'.join(parts), "-map", "[vout]", "-map", "[aout]"]
        else:
            cmd += ["-map", "0:v:0", "-map", "0:a:0"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-g", "48"] + common
        item.method = "libx264 fallback"
        run(cmd)
        self._finish(item, item.folder, hls, hls / "index.m3u8")

    def _encoder(self):
        if self.encoder == "software":
            return "libx264"
        if self.encoder in ("qsv", "vaapi"):
            return "h264_" + self.encoder
        # On Windows, QSV only when explicitly requested; Linux VAAPI opt-in.
        return "libx264"

    def _finish(self, item, folder, hls, output):
        segs = parse_hls(output)
        total = sum(p.stat().st_size for p, _ in segs)
        with self.lock:
            item.segments = segs
            item.bytes = total
            item.state = "READY_FULL"
        # Original media can be discarded once prepared; cache is segment-based.
        for p in folder.glob("source.*"):
            p.unlink(missing_ok=True)
        self.evict()
        print("[READY]", item.video_id, len(segs), "segments", flush=True)

    def evict(self):
        with self.lock:
            def size():
                return sum(it.bytes for it in self.items.values())
            if size() <= self.limit:
                return
            # Never evict current or already selected title; evict farthest pending first.
            candidates = [it for it in self.items.values() if it.state == "READY_FULL"
                          and it.video_id not in (self.current, self.selected)]
            candidates.sort(key=lambda it: self.order.index(it.video_id) if it.video_id in self.order else 999999, reverse=True)
            for it in candidates:
                if size() <= self.limit:
                    break
                if it.folder:
                    shutil.rmtree(it.folder, ignore_errors=True)
                it.bytes = 0
                it.segments = []
                it.state = "QUEUED"

    def _play_loop(self):
        while self.running:
            with self.lock:
                ready = next((ident for ident in self.order if self.items[ident].state == "READY_FULL"), None)
                if ready:
                    self.order.remove(ready)
                    self.selected = ready
            if not ready:
                time.sleep(.2)
                continue
            with self.lock:
                item = self.items[ready]
                self.current = ready
                self.selected = None
                item.state = "PLAYING"
                segments = list(item.segments)
            print("[PLAY]", ready, item.title, flush=True)
            target = time.monotonic()
            first = True
            for path, duration in segments:
                if not self.running:
                    break
                with self.lock:
                    ident = self.segment_id
                    self.segment_id += 1
                    dest = self.live_root / f"seg_{ident:08d}.ts"
                    # Copy rather than move so cache survives until playback finishes.
                    shutil.copyfile(path, dest)
                    self.live.append((ident, duration, first and ident > 0))
                    self.started = True
                    while len(self.live) > self.window:
                        old = self.live.popleft()
                        if old[2]:
                            self.discontinuities_before += 1
                        (self.live_root / f"seg_{old[0]:08d}.ts").unlink(missing_ok=True)
                first = False
                target += duration
                time.sleep(max(0., target - time.monotonic()))
            with self.lock:
                item.state = "PLAYED"
                item.segments = []
                item.bytes = 0
                self.current = None
            if item.folder:
                shutil.rmtree(item.folder, ignore_errors=True)

    def playlist(self):
        with self.lock:
            segments = list(self.live)
            seq = segments[0][0] if segments else self.segment_id
            target = math.ceil(max([s[1] for s in segments] + [2.]))
            lines = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}",
                     f"#EXT-X-MEDIA-SEQUENCE:{seq}",
                     f"#EXT-X-DISCONTINUITY-SEQUENCE:{self.discontinuities_before}"]
            for ident, duration, disc in segments:
                if disc:
                    lines.append("#EXT-X-DISCONTINUITY")
                lines += [f"#EXTINF:{duration:.6f},", f"seg_{ident:08d}.ts"]
            return ('\n'.join(lines) + '\n').encode()

    def status(self):
        with self.lock:
            return {"version": "0.2.1", "current": self.current, "pending_order": list(self.order),
                    "cache_bytes": sum(it.bytes for it in self.items.values()), "cache_limit_bytes": self.limit,
                    "items": {k: {"state": v.state, "title": v.title, "segments": len(v.segments),
                                  "method": v.method, "error": v.error} for k, v in self.items.items()}}
