# Prepare-only experimental mode

Use `--prepare-only` to download and encode without starting the live playback
worker. No PLAY is emitted and prepared items remain READY_FULL; their HLS
files are not deleted after 54 seconds. The HTTP live playlist is not started;
inspect the completed HLS index directly in the session cache directory.

Baseline:
```
LIBVA_DRIVER_NAME=iHD PYTHONPATH=src python -m pqms.cli --encoder vaapi --test-window 360:450 --prepare-only --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```
Zero-copy: add `--experimental-zero-copy`.

After READY, find the HLS index under the printed cache root:
```
find /var/cache/partyqueue -path '*item_GT3Cg7dmWxE/hls/index.m3u8'
```
To create a local MKV reference, use `ffmpeg -i /path/index.m3u8 -c copy /path/reference.mkv`.
The generated files persist until explicitly deleted; this mode does not
clean session cache automatically. Ensure there is enough tmpfs space.
Stop the process before removing its cache. This is a diagnostic-only mode,
not for production and not a replacement for the existing PartyQueue.
