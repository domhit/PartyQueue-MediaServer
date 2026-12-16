# Roadmap

- v0.2.3: benchmark full QSV/VAAPI H.264 encode and 2-second HLS segments on Windows; check SponsorBlock cuts and audio playback.
- Next: verify performance on J4125 and enable compatible hardware decoding through filter graph when possible.
- Next: incremental prefetch, partial readiness and bounded RAM cache.
- Next: integrate existing PartyQueue queue snapshot and readiness-aware next-title selection, without interrupting the current video.
- Next: measure sync across two Android TVs and evaluate Media3/ExoPlayer client.
- Later: Docker/LXC, audio-only stream, local media and visualizations.

- v0.2.4: validate hardware HLS output on Xiaomi; compare QSV versus software fallback and measure segment lengths.

- v0.3.0: partial HLS readiness from a fully downloaded source. Next: bounded RAM cache, partial source download, queue-snapshot integration and multi-client sync.

- v0.3.1: RAM-first cache accounting and safe eviction. Next: strict pressure handling for running jobs, partial source download, concurrent preparation, and PartyQueue readiness adapter.
