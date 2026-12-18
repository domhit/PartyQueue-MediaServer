# VAAPI decode A/B experiment (J4125, CT 108)

Branch target: `experiment/vaapi-hwdecode`. Base: v0.3.1. Do not merge until validated.

The `--decode-mode software` baseline keeps CPU decoding and VAAPI encoding.
`--decode-mode vaapi` requests VAAPI hardware frames, downloads them to CPU
for SponsorBlock trim/concat/fps, then uploads to VAAPI for H.264 encoding.
This is **not** a zero-copy pipeline. No source files or production service are changed.

Stop the current server first. For each run, use the same URL and settings:

```
PYTHONPATH=src python -m pqms.cli --encoder vaapi --decode-mode software --cache /var/cache/partyqueue --cache-gb 4 --port 8090
PYTHONPATH=src python -m pqms.cli --encoder vaapi --decode-mode vaapi --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```

Run separately, not simultaneously. Compare `[ENCODING]` elapsed_seconds,
ffmpeg_cpu_seconds, ffmpeg_cpu_percent_one_core, ffmpeg_peak_rss_mib,
segment_validation, and playback. CPU metrics are sampled from Linux /proc
and are approximate, especially for short tasks. Track host CPU and OPNsense
latency concurrently; load average alone does not prove VM interference.
Hardware-decoding flag denotes a successful FFmpeg run with VAAPI decode
requested; driver-level utilization requires host GPU monitoring.
If VAAPI fails before publication, existing software encoder fallback applies.
After READY_PARTIAL failure remains fatal, as in v0.3.1.
