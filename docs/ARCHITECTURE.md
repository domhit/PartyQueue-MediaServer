# Architecture

PartyQueue owns guest requests, voting, final playback order, repeat prevention and selection of the next playable video. MediaServer only resolves, downloads, prepares, caches, reports readiness and streams. The terminal queue is a PoC fixture and must not become a second PartyQueue.

Pipeline: yt-dlp metadata and SponsorBlock ranges -> 1080p-preferred H.264/AAC download -> ffprobe -> stream copy, SmartCut or full encode -> per-title HLS segment cache -> live HLS rolling playlist -> VLC.

SmartCut copies keyframe-aligned interior ranges, encodes cut-boundary GOPs and remuxes pieces. HLS discontinuities separate titles. v0.2.2 diagnostics report segment durations and within-segment DTS regressions. Diagnostics are observational and must not affect output.

Future: incremental segment readiness, RAM-first cache with hard bounds, PartyQueue-supplied ready fallback (never wait for an unready title), shared playback clock and audio-only stream. Target deployment is Docker or LXC on Proxmox J4125, with optional VAAPI/QSV and OPNsense resource isolation.
