# CT108: Debian 13 / Proxmox

**Ziel:** CT108 auf J4125, Intel iHD (`/dev/dri/renderD128`), 4-GiB-tmpfs `/var/cache/partyqueue`, LAN-Port 8090. Keine direkte Internetfreigabe.

1. `ffmpeg`, `ffprobe`, `yt-dlp` und Python-Umgebung bereitstellen; VAAPI-Zugriff prüfen.
2. `/etc/partyqueue-media.env` mit `PQMS_API_TOKEN` (zufälliger Schlüssel, z. B. `openssl rand -hex 32`) und optional `PQMS_YOUTUBE_COOKIES=/etc/partyqueue-youtube-cookies.txt` erstellen; Dateirechte `0600`.
3. `deploy/partyqueue-media.service` nach `/etc/systemd/system/` kopieren und Arbeitsverzeichnis/venv-Pfad anpassen.
4. `systemctl daemon-reload`, `systemctl enable --now partyqueue-media`, `systemctl status partyqueue-media`.
5. `curl http://127.0.0.1:8090/api/health` prüfen (`0.4.8`), danach PartyQueue-Host mit URL/Token konfigurieren.

Der systemd-Dienst muss `--host-controlled` verwenden, sonst wird `/api/play` abgelehnt. Nur eine Instanz pro Cache-Root; vorhandener Lock verhindert parallelen Betrieb. `journalctl -u partyqueue-media -f` zeigt Diagnosemeldungen.

`POST /api/flush` erfordert `X-API-Key`; 503 bedeutet, dass noch ein Worker/Playback aktiv ist. Cache nicht manuell während laufender Jobs löschen. HLS und Status sind im LAN ohne Authentifizierung erreichbar; für externen Zugriff TLS und Zugriffskontrolle vorschalten.
