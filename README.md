# PartyQueue MediaServer v0.3.1

**Experimental full-encoding HLS pipeline.** Independent from the existing PartyQueue backend. No second voting/guest queue is implemented; the terminal order is only a test fixture.

## New in 0.2.3

- Every title is decoded and **fully encoded to H.264/AAC**, even if YouTube supplies H.264. SmartCut/stream-copy are no longer the default pipeline.
- `auto` tries a real Intel hardware encoder self-test: QSV on Windows, VAAPI then QSV on Linux. If unavailable or the actual encoding fails, software `libx264` is used.
- SponsorBlock ranges are removed by FFmpeg trim/concat filters, followed by a continuous output timeline.
- Preserve source frame rate (CFR normalization) and source resolution (1080p preferred; no upscaling).
- Force keyframes at 2-second intervals and configure the GOP according to frame rate, aiming for 2-second HLS segments.
- Encoding telemetry: encoder, hardware encoding true/false, hardware decoding false, source codecs, fps, GOP and elapsed encoding time.
- Retain segment duration diagnostics and status endpoint.

**Important:** Hardware *encoding* is implemented. Hardware *decoding* is **not yet enabled** because FFmpeg trim/concat filters run in system memory. This is explicitly reported as `hardware_decoding: false`. On a J4125, decoding VP9 in software may still be a bottleneck; this requires benchmarking and a later optimized filter path.

## Requirements

Python 3.10+, `yt-dlp`, `ffmpeg` and `ffprobe` in PATH. No Python dependencies. Windows PowerShell 5.1 is supported for the launcher.

From the extracted project root on the Python test PC:

```powershell
.\start_windows.ps1
```

Explicit QSV:

```powershell
.\start_windows.ps1 -Encoder qsv
```

Software baseline:

```powershell
.\start_windows.ps1 -Encoder software
```

If unsigned PowerShell scripts are blocked, run directly:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m pqms.cli --encoder auto "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

In VLC on Xiaomi Android TV open `http://LAPTOP-IP:8090/live.m3u8`. Replace `LAPTOP-IP` with the laptop LAN IP. HTTP 503 until the first title is ready is expected. Terminal commands: YouTube URL, `status`, `order ID,ID,...`, `quit`.

## How to interpret logs

`[ENCODING]` includes `encoder: h264_qsv` or `h264_vaapi` and `hardware_encoding: true` if the hardware encode completed and output passed FFmpeg decoding validation. `libx264` means software. A `[HARDWARE FALLBACK]` message means a failed hardware encode was retried in software. The real self-test checks functionality, not just the encoder list.

`[HLS DIAGNOSTICS]` includes `segments`, `min_seconds`, `mean_seconds`, `max_seconds`, `over_4s` and `long_segments`. Target: mean near 2 seconds, **zero segments over 4 seconds**. This does not by itself prove absence of audio glitches; VLC playback must still be tested.

For Windows hardware activity, use Task Manager > Performance > GPU > Video Encode and Video Decode. Expect Video Encode activity during QSV; Video Decode is not guaranteed because decoding is currently software. Stream-copy and SmartCut are deliberately not used by this version.

## Storage and limitations

The default cache is the Windows temp **disk**, not RAM. An existing RAM disk can be specified using `--cache` (or `-Cache` in the launcher). Cache size only limits retained prepared segments, not in-progress downloads. Complete titles are still prepared before playback, so partial-ready prefetching is not yet implemented.

The server is LAN-only and unauthenticated: do not expose port 8090 to the internet. Temporary media directories may need manual cleanup after exit. HLS discontinuities remain at title changes; brief transitions are possible. There is no clock synchronization, audio-only output, Docker/LXC deployment, or PartyQueue adapter yet.

The package is built from the prior conversational project structure because the live GitHub `develop` branch was not accessible from the build environment. Review the Git diff before committing to avoid overwriting unrelated local changes.

## Tests

```powershell
python -m unittest discover -s tests -v
```

See `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `CHANGELOG.md`.

## v0.2.4: QSV keyframes and strict HLS acceptance

QSV now requests IDR frames (`-forced_idr 1`, `-idr_interval 0`), closed GOPs and no B-frames, in addition to the 2-second forced keyframe schedule. Hardware encoder behavior varies by driver: these options are **not a guarantee**. After encoding, the service checks the actual `#EXTINF` durations. If any segment exceeds **4.0 seconds**, the result is rejected and the same source is encoded again with `libx264`. If software output also fails validation, the item is marked `FAILED` instead of incorrectly `READY`.

The log prints `[HARDWARE FALLBACK]` with the reason and `[ENCODING]` includes `segment_validation`. For example, Slipknot's previous single 246.88-second segment must now trigger fallback rather than being published. Hardware acceleration is still **encoding only**; hardware decoding is not enabled.

**Performance trade-off:** Disabling B-frames for QSV may reduce compression efficiency or image quality at the same bitrate. This is a diagnostic reliability setting and can be tuned after hardware validation. A software fallback is expected to cost more CPU.

## v0.3.0: incremental HLS preparation (experimental)

The **source is still fully downloaded first**, but FFmpeg now prepares HLS segments incrementally. The MediaServer reads only finalized segments from FFmpeg's playlist. After **15 seconds of prepared media** it reports `READY_PARTIAL`, allowing playback before the entire title has finished encoding. New segments are appended while the title plays; after full validation it becomes `READY_FULL`. `/status` exposes `prepared_seconds` and `complete` for each video.

The 0.2.4 QSV/VAAPI/software selection, two-second GOP controls and strict maximum four-second HLS segment validation remain. A hardware encoder can fall back to software **before** partial segments are published. After partial publication, an encoder failure cannot safely replace already played data; it is reported as a failure instead. This is a prototype, not a guarantee of uninterrupted playback if encoding falls behind the player.

**Limitations:** YouTube download is not yet streaming/partial. In-progress downloads and encoding output are not covered by a hard RAM quota. Preparation currently uses one worker. The console order remains only a test fixture, not the actual PartyQueue integration. Future versions must introduce a readiness-aware PartyQueue adapter, strict cache limits, parallel preparation and a no-wait ready fallback. This release is intended for testing on the i7 PC, not deployment next to OPNsense yet.


## v0.3.1: RAM-first cache management (experimental)

The server now accounts for **all files** in its cache directory (source downloads, FFmpeg output, prepared HLS segments, and the rolling live window). `/status` exposes `cache.used_bytes`, `limit_bytes`, `remaining_budget_bytes`, `filesystem_free_bytes`, and `over_budget`.

Before starting a new download, the server evicts completed, non-playing titles when over budget. It prefers non-queue items, then the most distant pending titles. The current title, selected next title, and any partially prepared or in-progress item are **never evicted**. Played media is removed when no longer in use. The local console order remains only a test fixture, not PartyQueue voting.

**Important distinction:** `--cache-gb` is an *advisory software budget*, not a hard memory or disk quota. An in-progress yt-dlp download or FFmpeg job can temporarily exceed it. For an actual hard RAM cap, use a **pre-existing quota-limited RAM disk on Windows or `tmpfs` on Linux** and point `--cache` at it. The application does not create a RAM disk and does not disable OS swap. The cache is still disk-backed by default.

Windows PowerShell, with an existing RAM disk mounted at `R:`:

```powershell
.\start_windows.ps1 -Cache 'R:\partyqueue' -CacheGB 4 -Encoder qsv
```

For Proxmox Linux LXC/Docker, use a 4-8 GiB tmpfs mount and separate CPU/memory constraints so OPNsense is protected. Do not run the production service until the filesystem-full and memory-pressure behavior is tested.

**Still pending:** partial YouTube source download (currently complete first), concurrent download/encoding workers, guaranteed uninterrupted fallback when no prepared title is ready, actual PartyQueue adapter, synchronization and audio-only output.


### v0.4.0 LAN API and headless deployment
See `docs/DEPLOY_CT108.md`. API mutations require `X-API-Key`. The HLS stream remains LAN-only.


### v0.4.2 YouTube authentication
Export cookies from an account with legitimate access as a Netscape cookies.txt file, store outside the repository (for example /etc/partyqueue-youtube-cookies.txt), chmod 600, and set PQMS_YOUTUBE_COOKIES to that absolute path in the systemd environment file. Restart partyqueue-media. Some recurring content warnings may still be inaccessible. Do not commit cookies.


## Pipeline update (develop)
MediaServer 0.4.3: one downloader and one encoder run concurrently, with two in-flight slots. PartyQueue 4.7.4: synchronizes preparation order on vote and admin priority changes; keeps two ready base titles as reserve when possible. Restart both services after deployment.

### v0.4.4
Completed PLAYED/SKIPPED entries are bounded to the 40 most recent in /api/status; unavailable and failed items remain for diagnosis. Repeated IDs can be requeued after cache deletion.


### Cookies (0.4.5)
Default downloads are anonymous; only explicit age/login failures retry once with cookies. Set `PQMS_YOUTUBE_COOKIES=/etc/partyqueue-youtube-cookies.txt`. Authenticated endpoints: GET `/api/cookies/status`, POST `/api/cookies/check`, POST `/api/cookies/upload` (raw Netscape text, <=1 MiB). All require `X-API-Key`. A background check runs every 24 hours against `_EVKy35L7MM`. Ensure the service user can replace the cookie file in its parent directory.

`/api/status` reports `auth_method` per item (`ANONYMOUS`, `COOKIE_FALLBACK`, `PENDING`). This is independent of the encoder `method`.
