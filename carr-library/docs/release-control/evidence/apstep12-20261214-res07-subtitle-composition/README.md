# APSTEP 12 — RES-07 subtitle composition

This evidence is a scoped Linux replay, not an installed/native product qualification or an accepted CEU. Exact baseline and donor blobs are bound in receipt.json. Download the original archive from https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49194582904/artifacts/16712115607. In a fresh Linux environment with Python 3.13.5 and pytest 9.0.2, save it as /tmp/res-apstep12/archive.zip. Verify the archive SHA256 in receipt.json, ZIP CRC, the inner wheel SHA256 and RECORD entries; extract only the wheel into /tmp/res-apstep12/wheel. Copy the two evidence scripts into /tmp/res-apstep12 and run:

```sh
cd /tmp/res-apstep12
python compose.py
PYTHONPATH=/tmp/res-apstep12/baseline OLD_PROJECT=/tmp/res-apstep12/old.json PYTHONDONTWRITEBYTECODE=1 python test_combined_subtitles.py
for v in baseline read export combined; do
  PYTHONPATH=/tmp/res-apstep12/$v OLD_PROJECT=/tmp/res-apstep12/old.json MODULE_REPORT=/tmp/res-apstep12/$v-modules.json PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q test_combined_subtitles.py --tb=short > "$v.log" 2>&1
  echo "$v exit=$?"
done
```

Expected: baseline 6/11, read 9/8, export 12/5, union 17/0 (PASS/FAIL). Preserve failures; do not claim new native acceptance. The test scripts use the actual package, not replacement save/load/export implementations. Only deterministic fault observations are substituted. Compare all actually imported product modules with the current source tree before accepting any successor. #4181/#4183 remain existing owner lanes; retain both independent selectors and tests. No product merge, new CI or final package is requested by this evidence.
