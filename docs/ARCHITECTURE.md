# Architecture

The existing PartyQueue remains authoritative for guest wishes, voting, ordering, repeat prevention, and choosing a ready next title. MediaServer only resolves, downloads, prepares, caches, reports readiness and streams. Its local terminal queue is for testing only.

v0.2.3 pipeline: yt-dlp metadata/SponsorBlock -> <=1080p source download -> ffprobe -> decode and FFmpeg trim/concat SponsorBlock ranges -> CFR H.264 full encode (QSV/VAAPI/software) + AAC -> forced 2-second keyframes -> HLS segments -> rolling live playlist -> VLC.

Hardware encode is optional and self-tested; hardware decode is not enabled due to CPU-based trim/concat filter graph. Full encoding simplifies GOP and timestamp continuity but does not eliminate client buffering or decoder issues. Source frame rate is preserved when practical; source resolution is not upscaled.

Deployment target: Proxmox J4125, Linux Docker or LXC with Intel media device access and tmpfs, subject to OPNsense CPU/memory protection. Future: partial-ready segment preparation, bounded RAM, PartyQueue adapter, shared playback clock and audio-only stream.


v0.3.0 separates complete source download from incremental encoding. Completed HLS segments can be played once 15 seconds are ready; encoding continues in the background. The cache is still disk-backed by default, and source downloads are not incremental.


v0.3.1: cache accounting covers the entire cache root, including source downloads and in-progress output. Eviction only targets READY_FULL items not currently playing/selected; partial or in-progress media is protected. The software budget is advisory; a quota-limited RAM disk/tmpfs is required to bound real writes.
