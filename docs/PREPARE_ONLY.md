# Diagnosemodus: Prepare-only

`--prepare-only` lädt und encodiert Videos ohne Live-Wiedergabe. Mit `--test-window START:END` lässt sich ein Abschnitt untersuchen. Beispiel auf CT108:

`LIBVA_DRIVER_NAME=iHD PYTHONPATH=src python -m pqms.cli --encoder vaapi --experimental-zero-copy --prepare-only --test-window 360:450 --cache /var/cache/partyqueue --cache-gb 4`

Dieser Modus ist für lokale Diagnosen, nicht für den PartyQueue-Produktivbetrieb. Dateien bleiben bis zum manuellen Aufräumen erhalten. Keine zweite Instanz im selben Cache starten.
