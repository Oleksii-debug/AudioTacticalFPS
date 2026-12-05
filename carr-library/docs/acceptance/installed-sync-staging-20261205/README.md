# Installed sync fixture staging correction

## 1. Exact code change

Inactive code commit `d76bd1505d4b05924d78652051b29a357a200320` is a sole child of canonical owner `ec5903c2f8613d1c1b4c3f55ad05784ec645731f`. It changes only `carr-library/scripts/installed_sync_probe.py` to blob `19f879d8fa9a8630552f896d9afcb05fb06555e0`. All other 6,022 entries and modes are unchanged. The full remote file and graph readbacks match the reviewed local bytes.

The probe now stages the four existing test-only package/helper files required by the composed sync module and uses the existing installed importlib/temporary-test-path convention. It retains all three earlier helpers. It stages no application source and collects the same entire sync directory. Its installed-origin and full Python-byte guards, offline policy, phase accounting, no-adverse-result checks and 480-second bound remain byte-identical after the two exact changes are inverted.

## 2. Original failure and actual correction qualification

The original exact-C Windows run 47528112847, attempt 1, job 145699083219 failed at installed snapshot transfer with `ModuleNotFoundError: No module named tests`. Its original API metadata, complete decoded log and original artifact 15936677234 are retained. The unmodified probe independently reproduced that collection failure against the ordinary installed wheel.

The corrected full probe actually completed with 408 collected and 408 passed, no failed/skipped cases or deselection, in 68.21 seconds. Its unchanged installed guard verified all 489 declared Python files before execution. This is Linux component acceptance against the retained ordinary wheel whose actual runtime bytes match C and O. It does not claim that a final Windows owner or its future artifact has passed.

## 3. Host resource diagnosis and preserved failures

Two earlier corrected full probes reached their unchanged 480-second limit after production resource admission refused heavy work. Both original failures remain FAIL. The shared workspace had been reclaimed, but the actual temporary tests used separate `/tmp` device 39, with only 825,892,864 free bytes. The earlier mirror-only free-space check therefore measured the wrong filesystem.

The successful run changed only host temporary placement: inherited TMPDIR selected an owned workspace directory on device 65040, verified by the actual child interpreter's tempfile.gettempdir() before execution. It had 2,674,905,088 free bytes, above the unchanged 1,879,048,192-byte production reserve requirement. No product code, policy or deadline was changed for this retry. Completed generated fixtures were then reclaimed; every original evidence file was rehashed and preserved.

## 4. Evidence and limits

`manifest.json` hashes every original member of `original-evidence.zip`, including baseline and both failed corrected runs, the bounded first-failure trace, successful full-run log and receipt, exact executed-input pins, byte inverse, independent root review, remote publication readbacks and retained-wheel environment provenance. The future final-source Windows sibling and canonical owner remain separate actual acceptance gates. No active branch was advanced and no CI run was triggered by this publication.
