# PartyQueue MediaServer

Experimental, standalone media-streaming service for a future PartyQueue integration. The long-term goal is to prepare YouTube music videos ahead of playback, serve a shared video stream to multiple TVs, and eventually support synchronized audio-only clients and local media.

**Current release: v0.1.0 (proof of concept).** This is a prototype, not a production-ready or synchronized PartyQueue replacement. The existing PartyQueue backend remains responsible for requests, votes, queue order, and playback policy.

## What v0.1.0 does

- Resolves and downloads YouTube videos using `yt-dlp`.
- Transcodes each video with FFmpeg to 720p H.264 video and AAC audio.
- Prepares short HLS (`.ts`) segments and publishes a live playlist at `/live.m3u8`.
- Accepts additional YouTube URLs through the server console while streaming.
- Serves the same HLS playlist to multiple HTTP clients.
- Keeps a rolling window of stream segments and exposes basic status at `/status`.

**Observed in the initial test:** three requested titles played in the correct order in VLC on a Xiaomi Android TV, with a short black-frame/audio interruption at title changes. Playback over 2.4 GHz 802.11n Wi-Fi was smooth. These observations do not establish multi-device synchronization or a guaranteed transition time.

## Requirements

- Python 3.10 or newer
- FFmpeg and `ffprobe` available on `PATH`
- `yt-dlp` available on `PATH`
- Network access to YouTube
- VLC or another HLS-capable player on the receiving device

No third-party Python packages are required for v0.1.0.

On Windows, verify the tools in PowerShell:

```powershell
py --version
ffmpeg -version
yt-dlp --version
```

## Quick start (Windows / PowerShell)

Place `partyqueue_dynamic_hls.py` in this repository, then run:

```powershell
py .\partyqueue_dynamic_hls.py `
  "https://www.youtube.com/watch?v=jRGrNDV2mKc" `
  "https://www.youtube.com/watch?v=FdBqOCS8LmM"
```

The server listens on TCP port **8090** by default. On a TV in the same trusted LAN, open this network stream in VLC:

```text
http://LAPTOP-IP:8090/live.m3u8
```

Replace `LAPTOP-IP` with the Windows computer's LAN IPv4 address. If Windows Firewall blocks the connection, allow inbound TCP 8090 **only from the trusted LAN**. The playlist may initially return HTTP 503 while the first video is being prepared; retry after the server reports that segments are available.

While the server is running, enter another full YouTube URL at its `Queue>` prompt to add a test item. This console queue exists **only for the standalone PoC** and will not be developed into a second PartyQueue voting or scheduling system.

Basic status endpoint:

```text
http://LAPTOP-IP:8090/status
```

Stop the server with Ctrl+C.

## Cache and storage warning

**v0.1.0 is not RAM-only.** It downloads source files and creates HLS segments in a temporary directory on the host filesystem. The script prints that directory at startup. Check and remove leftover temporary data after the server has stopped; it does not currently guarantee cleanup. To use an existing RAM disk, specify its directory:

```powershell
py .\partyqueue_dynamic_hls.py --cache R:\partyqueue "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

The `--cache` argument changes the temporary directory; it **does not create** a RAM disk. Ensure the chosen RAM disk has sufficient capacity. Do not commit downloaded media or generated segments to Git.

## Limitations

- Video preparation currently downloads and transcodes complete titles before playback; it is not yet an incremental, zero-copy pipeline.
- The PoC uses 720p output, not the planned 1080p preference.
- Every new title starts a separate HLS timeline with a discontinuity marker. Brief decoder/audio interruptions are possible.
- No SponsorBlock filtering or virtual skip-segment timeline yet.
- No synchronized playback clock or drift correction between clients.
- No audio-only stream, local media library, REST control API, or PartyQueue backend integration.
- No authentication, TLS, rate limiting, or production hardening. **Do not expose port 8090 to the internet.**
- Queue edits are append-only in this PoC; there is no guest voting, reprioritization, or protected-current-track scheduling.
- Live segments have a finite retention window; clients that fall too far behind may need to reconnect.

## Planned architecture (v0.2+)

Keep the media service independent from PartyQueue and deployable on Windows for development and later in Docker or LXC on Proxmox.

1. **Resolver:** dynamically prefer 1080p and compatible H.264/AAC streams; use alternative codecs where appropriate.
2. **Cache:** RAM-first source and segment caches, separate from queue order, with capacity limits and eviction rules. Preserve the currently playing title.
3. **Transcode manager:** prefer remux/stream copy; use Intel Quick Sync via QSV/VAAPI when transcoding is needed and available; provide a software fallback.
4. **SponsorBlock:** store skip ranges as metadata and build a virtual playback timeline instead of permanently altering source media.
5. **Segment pipeline:** prepare titles early and publish playable segments incrementally.
6. **Playback adapter:** accept readiness-aware playback decisions from the existing PartyQueue backend. Never interrupt the current video, and never stall the stream waiting for an unprepared title.
7. **Synchronization:** measure client offsets, then evaluate an Android TV Media3/ExoPlayer client and a common playback clock; add an audio-only output later.

**Responsibility boundary:** PartyQueue remains the sole authority for requests, votes, ordering, repeat prevention, and choosing the next playable item. MediaServer resolves, prepares, caches, and serves media and reports readiness. The v0.1 console queue is only a temporary testing mechanism.

## Safety and rights

Use only content you are permitted to access and process, and respect the terms and rights associated with each media source. Keep private recordings on private infrastructure. Never commit authentication cookies, credentials, signed media URLs, or downloaded content.

## Version history

- **v0.1.0:** First dynamic HLS streaming proof of concept, tested with VLC on Android TV.
