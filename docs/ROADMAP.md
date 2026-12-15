# Roadmap

- **v0.1.0:** First dynamic HLS PoC, three-title VLC test on Xiaomi.
- **v0.2.0:** Modular media/cache/stream service, 1080p preference, stream-copy, optional hardware encode, SponsorBlock virtual cut ranges, readiness API, unit tests.
- **Next:** Incremental source/segment preparation; readiness based on 15+ seconds playable ahead; bounded RAM cache including in-progress downloads; dynamic queue snapshot adapter from existing PartyQueue.
- **Next:** Two-TV synchronization measurement and playback-clock design; evaluate Media3/ExoPlayer client against VLC.
- **Later:** Docker/LXC with Intel VAAPI/QSV and tmpfs, parallel audio-only output, optional local videos and FLAC/MP3 visualizations.

Release gate before calling the system production-ready: continuous multi-hour playback, no queue reorder interruptions, <1 second measured transition gaps across mixed frame rates/codecs, no unbounded cache growth, no regression to PartyQueue v4.5.1 or SmartTube v1.1.0, and verified audio/video synchronization on actual devices.
