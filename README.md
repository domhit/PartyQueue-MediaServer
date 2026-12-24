# PartyQueue MediaServer 0.4.8

LAN-basierter HLS-MediaServer für PartyQueue. PartyQueue steuert Partys, Wünsche, Votes, Titelwahl und Skip; dieser Dienst lädt YouTube-Medien mit yt-dlp, wendet SponsorBlock-Schnitte an, encodiert über FFmpeg und stellt einen gemeinsamen HLS-Stream bereit.

## Produktionsmodus auf CT108

Debian 13 LXC auf Proxmox J4125, Intel iHD/VAAPI, 4-GiB-tmpfs unter `/var/cache/partyqueue`. Der Dienst läuft mit `--host-controlled --headless --encoder vaapi --experimental-zero-copy`. Siehe [CT108-Deployment](docs/DEPLOY_CT108.md).

- HLS: `http://MEDIASERVER:8090/live.m3u8` (LAN, ohne Client-Authentifizierung).
- Status: `GET /api/status`, Health: `GET /api/health`.
- Authentifizierte Steuerung mit `X-API-Key`: Queue, Reihenfolge, Play, Skip und `POST /api/flush`.
- Ein Downloader und ein Encoder arbeiten parallel; maximal zwei Pipeline-Slots. `READY_PARTIAL` nach mindestens 15 Sekunden vorbereiteten Segmenten, anschließend `READY_FULL`.
- Cache-Limit ist beratend; tatsächliche Begrenzung erfolgt durch das separate tmpfs. Abgespielte Dateien werden entfernt, abgeschlossene Statusdatensätze auf 40 begrenzt.

## Flush und Cookies

`POST /api/flush` stoppt die aktuelle Wiedergabe, bricht laufende Download-/Encoding-Arbeit ab, wartet auf die Writer und leert HLS-Session/Cache. Cookies und Konfiguration bleiben erhalten. Bei Timeout HTTP 503 und keine Freigabe neuer Arbeit, bis ein erfolgreicher Flush folgt.

Downloads erfolgen zunächst anonym. Nur bei expliziten Alters-/Login-Problemen wird einmalig der Cookie-Fallback genutzt. `PQMS_YOUTUBE_COOKIES` verweist auf eine Netscape-Datei außerhalb des Repositories. Cookie-Status, manuelle Prüfung und Upload (max. 1 MiB) benötigen API-Key; automatische Prüfung alle 24 Stunden.

## Grenzen und Tests

Die VAAPI-Zero-Copy-SponsorBlock-Schnitte können an Schnittgrenzen Näherungen erzeugen; Software-Encoding bleibt ein alternativer Testpfad. HLS-Clients teilen einen Stream, sind jedoch nicht bildgenau synchron. Auf der Nutzerhardware wurde die Kombination mit PartyQueue 4.7.11 über 12 Stunden mit bis zu vier wechselnden Clients sowie gezieltem Flush während Download/Encoding getestet.

Tests: `PYTHONPATH=src python -m unittest discover -s tests -v`. Weitere Details in [Architektur](docs/ARCHITECTURE.md), [Host-Steuerung](docs/HOST_CONTROL.md) und [Roadmap](docs/ROADMAP.md).
