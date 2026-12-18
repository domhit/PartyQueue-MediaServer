# CT 108 headless deployment (Debian 13)

The API and HLS stream are LAN-only. Never forward port 8090 to the Internet
without separate authentication, authorization, TLS, and rate limiting.
The API key protects mutations only; GET status and stream are LAN-readable.

Generate a key with `openssl rand -hex 32` and put it in a root-owned
`/etc/partyqueue-media.env` as `PQMS_API_TOKEN=...` (chmod 600).

Install the provided `deploy/partyqueue-media.service` in `/etc/systemd/system/`.
Adjust User/Group and WorkingDirectory if using a dedicated service account.
Ensure that account has write access to `/var/cache/partyqueue` and GPU
access to `/dev/dri/renderD128`. For first test root is used as in CT108.

```
systemctl daemon-reload
systemctl enable --now partyqueue-media
journalctl -u partyqueue-media -f
```

Set CT108 to start on boot on host t800 with `pct set 108 -onboot 1`.
A single-process lock prevents two instances sharing the same cache root.
At startup, abandoned `partyqueue_v023_*` directories are removed.
Do not place manually preserved diagnostic files inside those directories.

## API

```
curl http://192.168.0.158:8090/api/health
curl -H 'X-API-Key: YOUR_TOKEN' -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=jRGrNDV2mKc"}' \
  http://192.168.0.158:8090/api/queue
curl http://192.168.0.158:8090/api/status
curl http://192.168.0.158:8090/api/items
curl -X PUT -H 'X-API-Key: YOUR_TOKEN' -H 'Content-Type: application/json' \
  -d '{"ids":["FdBqOCS8LmM"]}' http://192.168.0.158:8090/api/queue/order
```

The API order is only the test preparation order; existing PartyQueue remains
authoritative. One live stream is shared among clients, not synchronized.
The current playback loop begins on READY_PARTIAL and is not client-driven.
