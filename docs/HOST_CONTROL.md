# Host-controlled mode (experimental)

Add `--host-controlled` to MediaServer systemd ExecStart. Requires the existing X-API-Key for all write operations. `POST /api/queue` `{ "url": "https://www.youtube.com/watch?v=..." }` prepares a video; `POST /api/play` `{ "id": "..." }` selects it when ready; `POST /api/skip` `{ "id": "..." }` skips only the matching current/requested video. In host-controlled mode, prepared items never auto-play. The existing standalone behavior is unchanged without the flag.

Experimental: do not deploy without first testing skip, completion, and restarts on develop.
