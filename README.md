# PartyQueue MediaServer v0.2.0

Independent experimental HLS streaming service, intended for future integration with the existing PartyQueue backend. **This is not a replacement for PartyQueue or SmartTube.** The backend remains responsible for votes, requests, order, repeat prevention, and next-title selection.

## What's new since v0.1.0

- Modular Python package with a separate media preparation/cache engine and HTTP delivery.
- yt-dlp format preference: **up to 1080p H.264 + AAC**, fallback to other available formats.
- FFmpeg **stream copy** for compatible H.264/AAC sources without SponsorBlock cuts; software encoding only when necessary.
- Optional `--encoder qsv` or `--encoder vaapi` for experimental Intel hardware encoding, with software fallback on encoder failure.
- SponsorBlock ranges requested as metadata (`--sponsorblock-mark all`) and converted to retained time intervals. The original media is not permanently modified; cuts are applied during segment preparation.
- Cache entries are keyed by YouTube video ID, independent of test playback order. Reordering does not discard prepared segments.
- Cache size limit and eviction of lower-priority prepared titles. Played titles are removed.
- HLS playlist and read-only JSON readiness status. Multiple VLC clients can connect.
- Unit tests for YouTube URL validation and SponsorBlock range handling.

## Requirements

- Python 3.10+ (tested syntax and unit tests on Linux/Python; Windows runtime requires local validation)
- `yt-dlp`, `ffmpeg`, `ffprobe` on PATH
- An HLS player such as VLC

No external Python dependencies are required.

## Start on Windows (PowerShell)

From the extracted project directory:

```powershell
py -m pip install -e .
partyqueue-mediaserver --cache-gb 4 `
  "https://www.youtube.com/watch?v=jRGrNDV2mKc" `
  "https://www.youtube.com/watch?v=FdBqOCS8LmM"
```

Alternative without installation:

```powershell
$env:PYTHONPATH = "$PWD\src"
py -m pqms.cli "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

In VLC on the Xiaomi, open:

```text
http://LAPTOP-IP:8090/live.m3u8
```

Replace `LAPTOP-IP` with the Windows computer's LAN IP. Restrict firewall access to your trusted LAN. The URL may return HTTP 503 until the first title is ready.

While running, use the terminal:

- Paste a YouTube watch URL to add a test title.
- `status` shows preparation status, stream method, cache use and pending order.
- `order VIDEO_ID,VIDEO_ID` reorders **all pending IDs**, excluding the currently playing title.
- `quit` stops the service.

Status API: `http://LAPTOP-IP:8090/status` (read-only). There is **no PartyQueue REST integration yet**.

## Hardware encoding

Default `--encoder auto` currently uses software encoding for incompatible formats, and `-c copy` for compatible sources. For experimental Intel Quick Sync on Windows:

```powershell
partyqueue-mediaserver --encoder qsv "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

For Linux with a working `/dev/dri/renderD128` VAAPI device:

```bash
partyqueue-mediaserver --encoder vaapi 'https://www.youtube.com/watch?v=jRGrNDV2mKc'
```

Hardware acceleration is **not guaranteed** merely because FFmpeg lists an encoder. Check actual driver support, performance, and image output. A failed hardware encoding attempt retries with `libx264`. The H.264/AAC stream-copy path does not need Quick Sync.

## Cache behavior

By default, data is written to the operating system's **temporary directory on disk**. This is **not RAM-only**. To use an existing Windows RAM disk or Linux tmpfs:

```powershell
partyqueue-mediaserver --cache R:\partyqueue --cache-gb 4 "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

The directory must already exist. The cache limit controls retained prepared segment data; it is **not a strict bound on in-progress downloads, FFmpeg temporary output, or the live window**. For production, a filesystem quota/container memory limit and disk-free checks will be needed.

The media source file is deleted after successful HLS preparation; prepared segments remain cached until played or evicted. Incomplete/failed downloads and stopped sessions can leave temporary data. The service prints its cache path for manual cleanup after stopping.

## SponsorBlock

The server reads SponsorBlock chapter metadata through yt-dlp and prepares a virtual playback timeline. Default excluded categories: `sponsor`, `selfpromo`, `interaction`, `music_offtopic`, `intro`, `outro`. Precise cuts require transcoding, since arbitrary time boundaries are not necessarily keyframes. Disable with `--no-sponsorblock`.

Note: Category metadata depends on the current yt-dlp/YouTube response. Check the output with real videos; the presence and accuracy of SponsorBlock annotations are not guaranteed.

## Known limitations and safety

- **Preparation is still whole-title, not incremental.** A video becomes `READY_FULL` only after its complete download and segmentation. This is an architectural v0.2 step, not yet the final segment-by-segment prefetch design.
- One preparation worker; background download/encode may take time. The playback worker skips titles that are not ready, but if none is ready the live feed can stall. A production PartyQueue adapter must provide a ready fallback before the current title ends.
- The test console order is not a voting/queue system. It exists solely to exercise the future adapter boundary.
- Per-title HLS discontinuities may produce a short black frame or audio gap. The goal is <1 second, **not yet a verified guarantee**.
- No synchronized clock or drift correction, no audio-only output, no local media source, and no Docker/LXC deployment yet.
- No authentication, TLS or rate limiting. Bind only to a trusted LAN. **Never expose this test service to the internet.**
- Cache eviction currently discards the farthest prepared title when over limit; it will be re-prepared when needed in a future iteration. Do not rely on unlimited cache.
- HLS segment length is a target (2 seconds); in copy mode it depends on source keyframes.
- Only process media you have the rights and permission to access; respect source terms. Do not commit signed media URLs, cookies or downloaded media.

## Development and tests

```powershell
py -m unittest discover -s tests -v
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ROADMAP.md](docs/ROADMAP.md), and [CHANGELOG.md](CHANGELOG.md).

### Optional launcher without pip installation

From PowerShell in the extracted folder:

```powershell
.\start_windows.ps1
```

This uses the two sample URLs and the system temporary directory. To select an existing RAM disk:

```powershell
.\start_windows.ps1 -Cache 'R:\partyqueue' -Encoder qsv
```

## Experimental SmartCut update (v0.2.1)

For H.264/AAC sources with SponsorBlock cuts, the server now **attempts** to encode only the short pieces surrounding cut boundaries and to stream-copy the intact keyframe-aligned interiors. It uses `ffprobe` to find keyframes, FFmpeg to produce short MPEG-TS pieces, and the concat demuxer to generate the HLS output. The log shows `[SMARTCUT]` with encoded and copied seconds, or `[SMARTCUT FALLBACK]` if the optimized path fails.

This is experimental: concatenating original H.264 and libx264-produced GOPs can cause codec-parameter transitions, timestamp discontinuities, frame loss or player-specific glitches. FFmpeg decode validation is performed, but **VLC/Android TV visual and audio verification remains essential**. On failure, the original full-transcode path is used. Non-H.264/AAC input continues through the full-transcode path. SmartCut currently uses software libx264 at the boundaries even when QSV/VAAPI is selected; hardware encoding remains available for full-transcode fallback.

For the first validation, compare a video with SponsorBlock cuts against `--no-sponsorblock` and check both cut boundaries and the final duration. A fully working SmartCut is not yet a guarantee of frame-accurate, glitch-free transitions.
