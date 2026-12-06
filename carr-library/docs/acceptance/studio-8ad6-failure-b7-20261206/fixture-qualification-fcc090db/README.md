# Studio duration fixture qualification originals

This evidence packet preserves the already completed whole-module qualification for `tests/audio/test_res08_duration_disclosure.py`. It adds no test run or receiving gate.

The separately published source-only receiver is `1a0cdac85bee2d0f9bafd8258059818efa454c92`, a sole child of source `f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6`. Its only change adds two assignments to the existing dialog fixture: an explicit English frame and the real bound `MediaConversionDialog._t` method. The corrected fixture Git blob is `fcc090dbe46e5f763d28398c2e158c00914654e8`; the original is `9d20f354ce4aecc366700ad7c771d607de035dd3`. All 11 assertion ASTs and all 18 ordered case IDs are preserved.

## Retained outcomes

| Execution | Passed | Failed | Errors / skipped |
| --- | ---: | ---: | ---: |
| Original Windows Studio module at source 8ad6 | 12 | 6 | 0 / 0 |
| Local Linux baseline against exact f8bb inputs | 12 | 6 | 0 / 0 |
| Local Linux corrected fixture | 18 | 0 | 0 / 0 |

The local environment used CPython 3.12.16 and pytest 9.0.2. Both runs used the same 18 ordered Windows case IDs. The baseline reproduced the six original failure messages. Each run retained identical before/after maps of 569 materialized inputs, with only the fixture differing between runs. The existing production translation/report methods ran with the explicit English frame and existing Mock controls. No native GUI execution is claimed.

**Corrected native Windows: NOT_RUN.** Linux success is not a replacement for the eventual current Windows result.

## Contents

`qualification-originals.zip` retains exact original stdout, JUnit XML, outcome receipts, commands, environment metadata, all input maps, the qualification runner, patch, both fixture images, original Windows IDs and all four independent review receipts. `manifest.json` lists the exact byte count, SHA-256 and Git blob of every member and records the archive CRC and byte readback checks. The `reviews/` directory exposes unchanged copies of the same four receipts for convenient reading.

The two failed import-preparation logs are retained under their original names. They record missing `py` and `filelock` support before test-case execution; the successful environment preflight is also retained. They are not additional baseline test runs.

The previous five files in the parent evidence directory, including original artifact 15966746260, remain byte-identical. Their commit is `0f4f475ef84f450f4af7dbdbf3960bf81d1cd64d`; archive SHA-256 is `d05183e73c3bcd64ba219848a5df27843e4bf0b05597321c0731d91f08c29e9b`. This child adds only this evidence folder and preserves every existing source/runtime/test byte. It does not activate a source, owner or consumer.
