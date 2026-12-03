# DONE: exact a321 Linux Piper Studio runtime

Application `a32151baa0ca9911267369e787b915b496e8ac31`, tree `463d410732642c5abf564a1df014f5decae9f1ac`, passed a fresh actual source-mode Linux Piper Studio run. The complete original report, successful log and runtime manifest are retained here. The application candidate and production files are unchanged.

## Executed behavior

All seven report phases passed with the existing kernel network-deny filter active. Three Ukrainian Piper speakers and an English Flite role produced a real bilingual scene. Save/reopen retained the exact scene; unsupported mixed-language input was rejected. The initial render produced 420,535 stereo frames at 24 kHz using four synthesis calls. Editing one line produced 426,665 frames with one additional synthesis call. Completed-render reuse and restored reuse each used zero synthesis calls.

The original audio directory was detached before restoration. The restored controller used only the restored output tree and the original audio path remained absent. The backup contains 98 payload members, 46,658,076 bytes, with archive SHA256 `b2f429f035b5863164092c4103ff673f5a6cafe8b4874a3178ae56a6d192ab66`. Harness timing was 16.448971990 seconds; the wrapper measured 16.564199568 seconds for qualification. Asset acquisition and preparation were a separate explicit step.

## Independent hash readback and original bytes

After execution, an independent reader compared 12 source files with the committed a321 tree, all 371 runtime hashes (149,270,469 bytes), FFmpeg/ffprobe hashes, 44 render-file hashes across detached and restored trees, all 98 ZIP payload members, 96 unchanged restored files and the explicitly relocated project's recorded digest. The remaining render journal was rewritten by the existing completed-render reuse path; its exact schema, run/source/duration and restored-only output were checked separately. This readback passed without running inference again.

`complete-result.json`, `qualification.log` and `runtime-manifest.json` are original bytes. `preparation.redacted.json` and `execution.redacted.json` replace only private absolute local path prefixes with explicit placeholders. `provenance.json` records original and published byte counts, SHA256 values, source Git blobs and each replacement count. Unredacted originals are retained locally. No model, runtime executable, generated audio or backup archive is published.

## Historical attempt remains FAIL

`observed-before-executor-loss.json` preserves the previously observed execution separately. Its first invocation completed six phases before `ModuleNotFoundError: No module named 'bootstrap'` at backup import. The caller had included only `src` on `PYTHONPATH`; adding the absolute project root made the existing bootstrap package importable without changing production or harness code. That historical attempt remains FAIL. A subsequent seven-phase PASS was observed before the executor was replaced, but its original full report was lost and has no invented raw digest. It is not substituted for this new fully retained execution.

This closes only the exact-source Linux Piper Studio runtime scope associated with #1395. Current-candidate Windows, installed application/NVDA, physical devices, human listening and signing keep their separate acceptance scopes.
