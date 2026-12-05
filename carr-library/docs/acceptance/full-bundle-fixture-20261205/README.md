# Full-bundle metadata fixture correction — 5 December 2026

## 1. Exact identity and limited scope

The active PR test-only child is `980addec8fd351c1b2bb7957b5e9a402676b35c0`, whose sole parent is canonical owner `995dfdb74761146a0601be25c520ddd82dd0987b`. The single code change is `carr-library/tests/packaging/test_full_bundle_evidence.py`, blob `35246069ae9a22f3b0d409af211607af82b8744a`. No application, packaging, lock, workflow, or owner control file changes.

All 6,022 other tracked entries and modes, all 566 production entries, the 561 exact payload entries of fresh source64bbc wheel SHA256 `0196a0dbc2d03e7e34d4c69c7532ec3ce79f099ec3fc24529f4581a08c0ad732`, all 317 independently collected module blobs, and all three owner controls remain identical to canonical O. Canonical O remains the sole producer identity; this child does not inherit or claim an owner success.

## 2. Original observed failure and correction

Original PR C `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba` integrated run 47528112753, attempt 1, job 145699083549 failed in this single module after 276 other whole suites passed. The fixture still looked for inline metadata and ordering strings in the workflow, although the actual operations had already moved to `.github/scripts/carr_windows_full_bundle.ps1`. The full original job log, run/jobs metadata and artifact 15938761598 ZIP are preserved unchanged.

The corrected fixture reads the actual helper. Its ordering test proves that the workflow dot-sources that exact helper once, checks assembly/capture/install ordering and the retained seal assertions in that helper, and retains installer and whole-module selector assertions against the actual workflow. Every original assertion literal, case, function name, argument and decorator remains; nine other function ASTs are unchanged. No production code was changed.

## 3. Actual qualification and independent review

The exact public final child completed its original strict normal source route: `python -I -B scripts/ci_check.py --jobs 2 tests/packaging/test_full_bundle_evidence.py`. All 12 original cases passed with zero failures and zero skips. Original log SHA256: `24e5da5c501665a1ca1b1af61391c301b8c51dee4b9a118e5dbdc74c7df10426`.

The initial inactive child `0b98b66b319054d3129d8878ffbb663999573d57` produced 11 PASS / 1 FAIL because one legacy Unicode CLI selector also lived in the extracted helper. That failed attempt and its original log are retained. The final correction was independently reviewed and all remaining locators were checked before the successful 12-case run.

Root's independent final admission, static review, and primary PR-only activation receipt are included. The PR moved to the final child using an expected-head fast-forward update. The canonical owner ref and its active run were not changed or restarted. An independent scope review confirms that this module is absent from canonical owner's 317 collection and every actual owner command.

## 4. Acceptance boundary and archive

The local 12-case result proves the source CI fixture. It does not claim Windows installation, a produced artifact, a successful canonical owner run, or success of the newly triggered required PR checks. Those actual run identities and outcomes must be admitted separately. Earlier failures remain attributed to their original commits.

`manifest.json` binds every archived original and proof by size and SHA256. `original-evidence.zip` contains those exact files, including original C failure and the initial failed correction. No private repository, model or private join content is included.
