# Restored historical queue pin-failure replay

This is bounded old-data evidence for #4196, not current installed or native audio acceptance.

Use a new empty scratch folder; copy these scripts into it. Obtain the historical wheel from [the exact Linux artifact](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49199833949/artifacts/16715140965); verify archive and wheel hashes in receipt.json and unpack three separate copies (historical, base, fixed). Overlay **only** audio/managed.py, audio/player.py, ui/playback_controls.py and audio/playback_processing.py from exact base 106930d7 into base and fixed; replace only playback_processing.py in fixed from c43285c0. Use paths within carr_library. The historical package tree reconstructs exactly to 52a2637065fe37bd844a98f3741156ee075b191d.

For prior_pin_fixture.py, copy candidate c43285c0's tests/audio/test_playback_processing.py (the replay imports only its failed_pin_observation helper, equivalent to the original isolated fixture excerpt); do not select the module's tests. Use Python 3.13.5 with pytest and declared runtime dependencies, and an available reviewed local FFmpeg. Commands from the scratch folder:

    PYTHONPATH=$PWD/historical python -B write_old.py
    ARM=base PYTHONPATH=$PWD/base PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -q -s test_old_queue_pin.py --junitxml=base.xml
    ARM=fixed PYTHONPATH=$PWD/fixed PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -q -s test_old_queue_pin.py --junitxml=fixed.xml

The generator creates only synthetic local data; it removes only its newly created historical-library directory and restores six independent roots from the real historical backup. Do not run against user data. IDs, backup digests and timings vary across runs; compare against the generated receipt. Baseline expected 3 FAIL due to secondary OSError, fixed expected 3 PASS with unchanged original hashes, preserved bookmark/cursor, explicit fresh prepare/play mapping and zero residual stages/leases. The device is simulated. No claim of physical playback or NVDA. Original stdout and JUnit hashes retained in receipt. No new product CI dispatch.
