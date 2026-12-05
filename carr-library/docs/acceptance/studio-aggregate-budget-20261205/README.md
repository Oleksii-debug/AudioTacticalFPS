# Studio aggregate deadline correction — 5 December 2026

## 1. Exact observed unfinished scope

Old PR C `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba` Studio run 47528112805, attempt 1, job 145699083345 started at 14:04:55 UTC. Its source phase began at 14:26:03 and was cancelled at 15:34:55: exactly 5,400 seconds after job start, matching the existing 90-minute aggregate job allowance. The job became terminal CANCELLED at 15:35:00. All thirteen preceding reported steps succeeded.

The original retained artifact 15940140502 is 91,073 bytes, SHA256 `3fef80e40e5fc847ff81b67497fda6bbb7709a495fe40351c95cfc55a81d5f42`. All 34 members and their CRCs/hashes were independently checked. The actual source collection contained 28,949 cases with no oversized Windows test IDs. Its last completed ordinal was 19,936 (5.375 seconds); ordinal 19,937 started `tests/audio/test_res04_mp3_gapless.py::test_only_affected_completed_exports_change_identity_without_resynthesis`. Therefore 9,013 collected ordinals had not completed at the cutoff.

No source JUnit report was emitted. Two full decoded-log requests returned `Transport closed`; those exact errors are preserved. The artifact and run/job metadata establish the unfinished aggregate scope, but do not establish all completed case outcomes or a source PASS. The cancellation remains attributed to its original head and run.

## 2. Exactly one changed field

Code child `70fb26ae2cac8bca0a3583f19dc70c360cf1db37` has sole parent `980addec8fd351c1b2bb7957b5e9a402676b35c0` and root tree `0249b8a76da2177e10cd73dad617995e38e742a3`. Only `.github/workflows/carr-audio.yml` changes: `jobs.windows-audio.timeout-minutes` is 90 → 180. The new blob is `fb41045e4ce4f6926d236a6f533bfaf8ad24c291`, 21,104 bytes, SHA256 `feab8e0c377d415fb411592fb4c46fd7201139b66ecc4c027101d3ac1332e246`.

The full inverse restores every original workflow byte. All 6,022 other tracked entries/modes, all original tests, selector arguments/order, source parallelism, authored steps, individual step allowances, and long-audio enablement remain unchanged. The separate reader job retains its original 20-minute allowance. `faulthandler_timeout=90` remains a diagnostic stack-output interval, not a per-case kill deadline. No source worker policy or product deadline changes.

The canonical owner remains `995dfdb74761146a0601be25c520ddd82dd0987b`; its three control files and running producer are unchanged. This CI-only child is not a new canonical artifact producer.

## 3. Finite sizing and the remaining installed stage

The observed preceding work consumed 1,268 seconds. The source phase consumed 4,132 seconds for 19,936 completed ordinals. If the remaining cases have the same mean duration, the full source phase projects to 6,000.06 seconds, making preceding work plus source approximately 121.13 minutes. The 180-minute aggregate allowance leaves 3,531.94 seconds, approximately 58.87 minutes, for remaining work and variation.

This is a preparation estimate, not a measured final duration, an upper bound or a success claim. The actual remaining installed command is unchanged: `python -I -m carr_library --self-test`, followed by propagation of its actual nonzero exit. Its nine synthetic checks cover original import, scoped search, exact quotation, workspace isolation, saved research, reopen persistence, an academic reading list, bibliography export, and backup/restore. The final authored step preserves the existing audio evidence; setup-python and checkout cleanup follow. These remaining stages have no separately declared step timeout and remain bounded by the aggregate job allowance. There is no additional corpus or model execution in this remaining installed stage.

## 4. Review and original evidence

Root and an independent reviewer accepted the exact field change and finite sizing. Full public commit/ref/workflow readback matches the prepared bytes. The archive retains original run/job metadata, all original artifact bytes, collection and progress markers, access errors, before/after workflow files, byte-inverse proof, independent review and root admission. The primary PR-only activation receipt and all six original UTF-8 API responses are included. Their first run-list was empty; actual later executions require their own metadata. No previous result is transferred to the corrected child.

Only an actual completed corrected Studio run can close this scope. The existing original C cancellation, source outcome uncertainty, and pending final owner/consumer acceptance remain explicit. `manifest.json` binds every archived member and the complete ZIP by size and SHA256.
