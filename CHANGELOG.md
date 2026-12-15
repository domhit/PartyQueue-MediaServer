# Changelog

## v0.2.2 (experimental)
- Read-only HLS segment length and DTS diagnostic reporting, also exposed through `/status`.
- Full standalone package with README and tests.
- SmartCut and `chapters: null` fix retained.

## v0.2.1
- Keyframe-aware SmartCut with encoded cut boundaries and copied interior ranges.
- Software fallback on invalid SmartCut output.
- Missing SponsorBlock chapter metadata fix.

## v0.2.0
- Modular resolver/preparation/cache and HLS service; 1080p preference, stream-copy, optional QSV/VAAPI, SponsorBlock time ranges.

## v0.1.0
- Dynamic HLS proof of concept; VLC playback on Xiaomi Android TV.
