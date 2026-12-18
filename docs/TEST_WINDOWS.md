# Experimental test windows

`--test-window START:END` takes original source seconds, **not** output time.
It intersects the window with the normal SponsorBlock retained intervals;
thus all actual SponsorBlock cuts inside the window are preserved.
The full source is still downloaded first. No new video encoding is performed
outside the retained intervals in the baseline; FFconcat may decode preroll.
The `[TEST WINDOW]` log prints the retained source ranges and their expected
positions in the shortened output. Both pipelines accept the same flag.

LTT dense cuts: `--test-window 360:450` (expected ~53.87 s).
Dell microcut A: `--test-window 271.43:291.64` (~20 s).
Dell microcut B: `--test-window 437.34:459.15` (~20 s).

Baseline:
```
PYTHONPATH=src python -m pqms.cli --encoder vaapi --test-window 360:450 --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```
Zero-copy:
```
LIBVA_DRIVER_NAME=iHD PYTHONPATH=src python -m pqms.cli --encoder vaapi --experimental-zero-copy --test-window 360:450 --cache /var/cache/partyqueue --cache-gb 4 --port 8090
```

Do not run both on port 8090 simultaneously. This mode is experimental;
FFconcat cuts may have keyframe preroll and A/V timing differences.
Keep the full HLS validation and manually inspect every transition.
