# Changelog

## 0.2.0 (development prototype)

- Modular Python service with isolated media preparation and HTTP delivery.
- 1080p H.264/AAC preferred formats, stream-copy for compatible sources.
- Optional QSV/VAAPI encoding with software fallback.
- SponsorBlock time-range processing and virtual retained timeline.
- Per-video segment cache and basic eviction, read-only status endpoint.
- Unit tests, architecture and roadmap documentation.

**Not yet tested end-to-end on the user's Windows/Android TV environment.**

## 0.1.0

- Original experimental dynamic HLS stream and terminal URL queue.
- Demonstrated three videos in order on Xiaomi Android TV via VLC.

## 0.2.1 (experimental SmartCut)

- Keyframe-aware SponsorBlock cut planning: reencode short cut-boundary GOPs with libx264; stream-copy the intact interior H.264/AAC portions.
- FFmpeg concat remux to HLS and full decode validation; automatic fallback to the v0.2 full-transcode path if SmartCut fails.
- Fix missing `chapters: null` metadata (`NoneType` error).
- Add SmartCut unit test and local synthetic media test.
