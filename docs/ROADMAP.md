# Roadmap

- v0.2.2: Instrument HLS segment lengths and timestamp anomalies, preserve SmartCut and 1080p.
- Next: Investigate long keyframe intervals and reproducible audio dropouts before changing the muxer.
- Next: Incremental source download/segmentation, partial readiness and bounded RAM cache.
- Next: Adapter to existing PartyQueue's queue snapshot/readiness decisions, never interrupt current video and never wait for unready next title.
- Next: Two-TV synchronization measurement and Media3/ExoPlayer client evaluation.
- Later: Docker/LXC on Proxmox J4125, Quick Sync/VAAPI benchmarking, audio-only stream and optional local media.
