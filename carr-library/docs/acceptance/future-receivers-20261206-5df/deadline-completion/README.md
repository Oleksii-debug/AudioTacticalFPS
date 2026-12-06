# CARR shared deadline completion — retained originals

**DONE: local archive verified.** This packet retains the exact finished correction based on source `d6678390a033f63452f77255c66375340cb70ba7`, root `6721bd5dfd03836f3e7daaa25a55c6c2cf5b44c8`. It preserves the original qualification and does not create another test run, source election, Git write or remote activation.

## Archive identity

- File: `qualification-originals.zip`
- Bytes: 712589
- SHA256: `3b76dce2f48d9e833fd16853178f10e342007078e4d85e540c69a1ebb55bfb09`
- Git blob: `3aa021f66d4d26374bc6e010f92d27860fb14efc`
- Members: 30 regular files; uncompressed bytes: 4053774.

`manifest.json` pins every member by actual bytes, SHA256 and Git blob. ZIP CRC, safe unique names, NFC/casefold uniqueness, decompressed bytes and unchanged local originals were verified. The full primary Git tree response and all 816 source-preimage input records are retained unchanged. Source working copies, temporary test directories and `__pycache__` are excluded.

## Exact finished correction

Five scalar replacements affect four existing files: Windows job 165→180 minutes; existing bundle step 60→75 minutes; its absolute UTC deadline +60→+75 minutes; bulk admission maximum 3600→4500 seconds; and the existing upper-bound test stamp 4_600_001→5_500_001. All four retained inverse-restored files match their original preimages byte-for-byte.

The exact qualified postimages are:

- `.github/scripts/carr_windows_full_bundle.ps1` — `d8b031e05912ecd36533b2682b437d0f84ce4d4c`.
- `.github/workflows/carr-windows.yml` — `b148a883ed41e05c91e57664b03c211e6ae3b2ad`.
- `carr-library/scripts/installed_bulk_qualification.py` — `2968687123c4b15c807d61d4417d0413ddec647a`.
- `carr-library/tests/packaging/test_installed_bulk_qualification.py` — `d8f6ac7eff5204aa4f0d5365e80c78a2715486f1`.

## Retained qualification

The existing complete `tests/packaging/test_installed_bulk_qualification.py` ran once through unchanged strict driver `31dc0af937c946d2cca84ba129e4897b1713968d`: **28 PASS / 0 FAIL / 0 ERROR / 0 SKIP**, exit 0, **3.724 seconds**. Its original stdout additionally reports **45 passed subtests**; these are not 45 additional parent test IDs. All 28 existing IDs remain. The 816 input before/after maps are byte-identical and include all 544 current source plus 22 bootstrap files and required support.

Original command, environment, stdout, stderr, XML, execution and input maps remain under `evidence/fixed-whole-module/`. No baseline rerun or new cases were added. This is Linux source qualification only; Windows/installed/native acceptance remains **NOT_RUN**.

- Qualification receipt: `qualification-review.json`, SHA256 `63492c96d81b4c9ee6aaeb063ab46469df41090f754295e58ee8d9762be92d09`.
- Root independent review: `root-independent-review.json`, 3,404 B, SHA256 `6e315d63c09a028358ffcf06cc356dfd41915fa4a3fd6642a9304e80e78ac7dc`.
- Patch: `candidate.patch`; exact inverse: `inverse.patch` and `inverse-restored/`.

## Separate count composition

This deadline packet retains **A7332 / B153 / total7485**, all **243 selector occurrences** with their original order and duplicates, the **60-second cleanup reserve**, one shared absolute deadline, two workers, fail-fast and cleanup behavior. **638 owns the separate RIFF B153→B173 composition.** That independent count delta is not applied to these qualified postimages or retroactively attributed to this original execution. Local coordinated receiving continues independently of archive publication.
