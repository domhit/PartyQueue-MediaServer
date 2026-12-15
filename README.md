# PartyQueue MediaServer v0.2.2

Experimental, independent YouTube-to-HLS media service. This is a **full standalone project**, not a patch. The existing PartyQueue backend remains the only authority for votes, requests, order and repeat prevention. The console order is **test-only**.

## Changes in v0.2.2

- Per-video HLS diagnostics: minimum, mean and maximum segment duration, number of segments over 4 seconds, segment names/durations and within-segment DTS regressions.
- Diagnostics appear in `[HLS DIAGNOSTICS]` log output and in `/status` under each video's `diagnostics` field.
- The diagnostics are read-only and never block preparation if ffprobe fails.
- Preserves experimental SmartCut: copies keyframe-aligned H.264/AAC ranges, encodes short SponsorBlock cut boundaries with `libx264`, validates the result and falls back to full transcoding on failure.
- Fixes missing `chapters: null` metadata.
- Preserves 1080p format preference, optional QSV/VAAPI encoding, cached segments and multi-client HLS delivery.

## Windows setup

Requires Python 3.10+, `ffmpeg`, `ffprobe`, `yt-dlp` on PATH. No external Python packages required. On the **Python test PC**, from the extracted project root:

```powershell
.\start_windows.ps1
```

If PowerShell execution policy blocks unsigned scripts, run Python directly:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m pqms.cli "https://www.youtube.com/watch?v=jRGrNDV2mKc"
```

Open VLC on Xiaomi Android TV: `http://LAPTOP-IP:8090/live.m3u8` (replace LAPTOP-IP with your LAN address). Initially HTTP 503 is expected until the first title is ready. Console commands: paste a YouTube watch URL, `status`, `order ID,ID,...`, or `quit`.

Tests (on the Python PC):

```powershell
python -m unittest discover -s tests -v
```

## Diagnostic output

Look for `[HLS DIAGNOSTICS]` after `[SMARTCUT]` / `[PREPARE]`. For each title the JSON includes:

- `segments`, `duration_seconds`, `min_seconds`, `mean_seconds`, `max_seconds`
- `over_4s`, `over_threshold` with segment names and lengths
- `timestamp_warnings` for within-segment DTS regressions

Long segments are **not proof** of an audio dropout. DTS checks do not diagnose every possible PTS issue or cross-segment discontinuity. Compare the reported segments with repeatable VLC dropouts. In copy mode HLS segments may be longer than the requested two seconds because the original keyframes are far apart.

## Hardware encode/decode

- `copy`: no video encoding or decoding.
- `smartcut`: unchanged GOPs copied, boundary pieces encoded with **software `libx264`**.
- `libx264`: software encoding.
- `h264_qsv`: Intel Quick Sync encoder requested (`-Encoder qsv` in `start_windows.ps1`).
- `h264_vaapi`: Linux VAAPI encoder requested (requires `/dev/dri/renderD128`).
- `libx264 fallback`: hardware encoding failed, software used.

A selected hardware encoder does **not** prove hardware decoding; the current pipeline does not explicitly configure hardware decoding. Check Windows Task Manager > GPU > Video Encode/Decode or, later on Proxmox, `intel_gpu_top` and `vainfo`. Stream copy is preferable to either encoder when compatible.

## Cache and deployment limitations

Default cache uses the Windows temporary **disk**, not RAM. Use `--cache` with an existing RAM disk or Linux tmpfs. The `--cache-gb` limit applies to prepared cached segments, not transient downloads or live segments. Temporary directories may need manual cleanup after stopping.

Preparation remains whole-title. There is no partial-ready segment scheduling, bounded in-progress download memory, client clock synchronization, audio-only output, Docker/LXC package, or real PartyQueue adapter yet. The live stream may pause if no prepared title is available. HLS discontinuities may produce short black frames or audio gaps.

**LAN only:** no authentication, TLS or rate limiting. Do not expose port 8090 to the internet. Use only media you are permitted to access and process.

See `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, and `CHANGELOG.md`.
