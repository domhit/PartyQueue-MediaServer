# Architektur

PartyQueue ist maßgeblich für Party, Queue, Wünsche, Voting, Skip und nächste Video-ID. MediaServer verarbeitet nur Aufträge, verwaltet den Cache und liefert HLS.

1. yt-dlp löst Metadaten/SponsorBlock auf und lädt die vollständige Quelle (anonym, gegebenenfalls Cookie-Fallback).
2. Ein Downloader und ein Encoder arbeiten parallel, mit zwei Pipeline-Slots.
3. FFmpeg erstellt H.264/AAC mit etwa 2-s-HLS-Segmenten. Auf CT108: VAAPI-Zero-Copy-Decode/Scale/Encode. SponsorBlock-Cuts via ffconcat sind in diesem Modus näherungsweise; Software-Baseline bleibt für Diagnose verfügbar.
4. Ab 15 Sekunden vorbereiteten Segmenten `READY_PARTIAL`; nach vollständiger Validierung `READY_FULL`. Die HLS-Live-Playlist wird fortlaufend aus Segmenten des ausgewählten Titels gespeist.
5. Ein gemeinsamer Stream kann von mehreren VLC-/Browser-Clients gelesen werden, ohne garantierte Frame-Synchronität.

`POST /api/flush` bricht aktive Arbeiten ab, wartet auf deren Ende und räumt Session-Dateien auf. Cache-Budget ist advisory; ein tmpfs-Limit begrenzt echte Speicherbelegung.
