# Experimental VAAPI zero-copy video path

Target branch: `experiment/vaapi-zero-copy`. Based on stable v0.3.1.
The video path is hardware decode -> scale_vaapi -> h264_vaapi, with no CPU
video filter or hwdownload. Audio still uses AAC software encoding.

The FFconcat demuxer is used for SponsorBlock retained ranges with inpoint/outpoint.
**This is not frame-accurate cutting.** H.264 inter-frame dependencies can cause
preroll, overlapping timestamps, wrong cuts, audio sync issues or duplicated
frames. Do not merge this into develop unless the cuts are manually checked.

This experiment forces 1920x1080, assumes 16:9 source, and preserves source
frame rate. Other aspect ratios may stretch; do not deploy broadly.

Baseline:
```
PYTHONPATH=src python -m pqms.cli --encoder vaapi --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```
Experimental:
```
PYTHONPATH=src python -m pqms.cli --encoder vaapi --experimental-zero-copy --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```
Run separately, one encoding at a time. Compare Korn and a video with actual
SponsorBlock cuts; check HLS validation, total output duration, video and audio
at every cut, CPU load, encoding time, and playback. If FFmpeg fails, the item
is marked FAILED instead of silently switching to a different pipeline.
Keep develop on v0.3.1. Do not expose port 8090 outside trusted LAN.
