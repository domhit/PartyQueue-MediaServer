# Architecture and responsibility boundary

## Ownership

**Existing PartyQueue** owns guest requests, voting, ordering, repeat prevention, and final next-track selection. **MediaServer** owns resolution, media preparation, SponsorBlock time ranges, cache, HLS delivery and readiness reporting. It must never interrupt the currently playing title because a guest reordered the queue.

The v0.2 terminal `order` command is only a local test adapter, not a replacement for PartyQueue.

## Pipeline in v0.2

1. Resolve metadata and SponsorBlock chapters via yt-dlp.
2. Download the preferred <=1080p H.264/AAC streams, falling back to other available codecs.
3. Probe codecs with ffprobe.
4. If H.264/AAC and no cuts, remux with `-c copy`. Otherwise transcode using software or explicitly selected Intel QSV/VAAPI.
5. Generate per-title HLS segments, retain them by video ID, and delete the original download.
6. A separate scheduler emits cached segments into a live HLS playlist. A discontinuity is signaled at each title boundary.
7. `/status` exposes readiness and cache use. `/live.m3u8` and segment endpoints are read-only.

## Future v0.3+ integration contract (not implemented)

- PartyQueue supplies an ordered snapshot of video IDs and current playing ID.
- MediaServer reports `RESOLVING`, `DOWNLOADING`, `PREPARING`, `READY_PARTIAL`, `READY_FULL`, `FAILED` and estimated time to readiness.
- PartyQueue selects a ready next title near transition time. Never block a transition waiting for download; fall back to another ready title as instructed by PartyQueue.
- Freeze the committed next transition only when needed for stable delivery; ideally use a readiness-aware deadline rather than a fixed 10-second lock.
- Prefetch as many pending titles as memory and CPU permit; retain already prepared titles after reorder.
- Cache evicts played and non-queue items first, then distant pending items. Current and committed-next are protected.
- Client synchronization requires a shared clock and measured output latency, not merely one shared HLS URL.

## Deployment target

Windows development, then Linux Docker or Proxmox LXC on J4125. Quick Sync/VAAPI device access must be validated on the target; OPNsense resource reserves take priority. Use tmpfs for RAM-only media cache, with hard memory/CPU limits and private LAN firewall rules.
