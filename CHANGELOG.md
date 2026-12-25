# Changelog

## 0.4.9 (development)

- Authenticated next-track commit/cancel API; host selects the successor.
- Skip and flush invalidate the commitment; HLS discontinuities retained.

## 0.4.8

- Authenticated POST /api/flush: cancels active playback and preparation, waits for writers, clears HLS segments and cache items; preserves cookies and settings. Returns 503 on timeout.

## 0.4.7
- Normalize typographic and ASCII contractions in YouTube bot-auth detection.
- Expose selected playback ID for recovery diagnostics.

## 0.4.6
- Per-video auth_method ANONYMOUS / COOKIE_FALLBACK / PENDING exposed in status.

## 0.4.5
- Anonymous-first yt-dlp with authenticated fallback, useful download errors, daily cookie check and secure upload API.

## 0.4.4
- Bound completed PLAYED/SKIPPED status records to 40; keep pending, active, failed and unavailable diagnostics.
- Requeue previously played, skipped or evicted media for fresh preparation.
- No changes to VAAPI or download/encode concurrency.

## 0.4.1
- Playback position and media duration in /api/status; host-controlled replays reprepare media.
- Prioritized pending preparation order; existing VAAPI Zero-Copy and HLS kept.

## 0.4.0
- LAN HTTP API: POST /api/queue, PUT /api/queue/order, GET /api/status, /api/items, /api/health.
- Authenticated mutation via X-API-Key; headless mode and systemd service template.
- Startup cleanup of abandoned session directories with single-instance lock.
- Zero-copy VAAPI is the CT108 deployment default; baseline remains selectable.
- Existing incremental HLS, SponsorBlock, cache accounting and diagnostic modes retained.

## 0.3.1
- Whole-cache filesystem accounting, including downloads and live segments.
- Safe eviction of completed low-priority cached titles; protect active/partial items.
- Cache pressure reporting through `/status` and log.
- Document RAM disk/tmpfs requirement for a hard storage limit.


## 0.3.0
- Incremental HLS encoding and READY_PARTIAL after 15 seconds of prepared media.
- Continue appending segments while playback runs.
- Preserve QSV/VAAPI/software fallback and <=4-second segment validation.
- Add partial readiness telemetry and integration tests.
- Source download and cache remain disk-backed and whole-file.


## 0.2.4
- QSV IDR/closed-GOP settings and two-second keyframe requests.
- Validate actual HLS segment durations before READY; reject segments >4 seconds.
- Retry with libx264 when QSV/VAAPI output fails segment validation.
- Mark video FAILED if software output also fails validation.


## 0.2.3
- Full H.264/AAC re-encoding pipeline by default, replacing SmartCut and stream copy.
- Intel QSV/VAAPI real self-test, software fallback and encoding telemetry.
- Two-second keyframe forcing and frame-rate-aware GOP.
- SponsorBlock virtual cuts, continuous timeline and existing HLS diagnostics.
- Hardware decoding not yet enabled; still needs performance validation on J4125.

## 0.2.2
- HLS segment length and DTS diagnostics.

## 0.2.1
- Experimental SmartCut, `chapters: null` fix.

## 0.2.0
- Modular resolver/cache/stream service, 1080p preference, SponsorBlock time ranges.

## 0.1.0
- Dynamic HLS PoC with VLC on Xiaomi Android TV.
