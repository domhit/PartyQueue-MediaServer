# Roadmap und Entwicklungsstand

## Umgesetzt bis 0.4.9

- Vollständige H.264/AAC-HLS-Aufbereitung, SponsorBlock, Segmentvalidierung und Hardware-Fallback.
- Inkrementelles HLS mit `READY_PARTIAL` / `READY_FULL` und RAM-Cache-Buchhaltung.
- VAAPI-Zero-Copy auf CT108; ein paralleler Downloader und Encoder.
- PartyQueue-gesteuerte Queue, Prioritäten, Play und Skip; wiederholte Video-IDs.
- Anonymer Download mit Cookie-Fallback, 24-h-Cookie-Check und Host-Upload.
- Authentifizierter Flush für Partyende/-wechsel.

## Offen / optional

- Langfristige Client-Synchronisation über unterschiedliche Geräte (derzeit keine Frame-Synchronität).
- Bessere Netzwerkfehlerdiagnose bei gelegentlichen Order-Sync-Verbindungsabbrüchen.
- Optional Audio-only, lokale Medien, weitere Encoder-/Schnittoptimierung.
- Eigenständiges PartyQueue-Produkt ist ein separates Projekt, nicht Bestandteil von 0.4.9.
