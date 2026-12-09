# Preserved baseline failure — native incremental backup

**FAIL — retained without rewriting.** Exact source `01691ea24ea919b76aff8083a7fa489ac06ec506`, tree `95f9d2495bf7be839a805df9704dc2be660519aa`, [run 47421489654](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47421489654), **attempt 2**, job `145360420734`, completed with failure at `2026-12-04T21:17:28Z`.

Step 10, **Exercise installed native incremental backup and independent restoration**, failed while running the original installed-wheel smoke. [native-incremental.txt](native-incremental.txt) is the original **1290-byte** artifact member, copied byte for byte with its original line endings. It reports `status=FAIL`, `mode=installed-wheel`, `checks=[]`, and:

```text
wxAssertionError
C++ assertion "IsModal()" failed at ..\..\src\msw\dialog.cpp(196) in wxDialog::EndModal(): EndModal() called for non modal dialog
```

The native environment was Windows / CPython 3.11.9 / wx 4.2.4 (wxWidgets 3.2.8). The receipt retains exact hashes for its five loaded application modules. Earlier source/installed recovery, installed snapshot transfer and actual native encrypted publication/restoration steps succeeded; those results do not turn the failed incremental step into a pass.

The receipt contains no traceback or phase marker. This evidence establishes the assertion and failed gate; it does not independently establish whether its original cause was application behavior or probe event timing. No checks were recorded, which is not a claim that no preparatory or native action ran.

## Originals and integrity

- [backup-before-01691ea.zip](backup-before-01691ea.zip): original [artifact 15891370668](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47421489654/artifacts/15891370668), **27,472 bytes**, SHA-256 `e60aef75031e429e19fb5df0ef08e85cff62d8ace5cbfcb11a1d52899ad45120`.
- All **7** original members were independently read and hashed. The raw ZIP retains them all; only the failing native receipt is copied separately.
- Failing receipt SHA-256: `b4f704b13dd0a59c990d32d139935888ae803d41c856d3be4e304da5d89dc6b7`.
- [github/run.json](github/run.json), [github/jobs.json](github/jobs.json) and [github/artifacts.json](github/artifacts.json) are exact API response captures binding the source, attempt, failed job/step and original artifact digest.
- [failure-index.json](failure-index.json) is a derived index. [entry-manifest.json](entry-manifest.json) contains every original ZIP member hash and every packet-file hash except its own.

[Receiving issue #2149](https://github.com/Oleksii-debug/AudioTacticalFPS/issues/2149) and successor [run 47429102492](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47429102492) are separate. A later successful result must retain its own source identity and original evidence; this baseline remains **FAIL**. This packet makes no successor verdict and no manual NVDA, physical keyboard/media or power-loss acceptance claim.
