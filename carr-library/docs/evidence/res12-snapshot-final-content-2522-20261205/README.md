# DONE — RES-12 audio snapshot source repair and portable qualification

PR: [#2522](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2522).
Final candidate: `612659a4bc030ef3002458dff7491b688b518f88`; tree `02d6d71fdd8017d84a2d17b2e2d352ae27350b45`.
Baseline: `41287d861d2d4c62085d4d04096d5d8a7d818eef`; tree `0a806f1d4e50f4eb8e3b696c41e5012473fd82a4`.

## Actual final qualification

The same **22 complete modules / 471 distinct case IDs** produced **468 PASS, 0 FAIL, 0 ERROR, 3 SKIP** on Python 3.12.16 / Linux. All three skips are the existing real-Windows FILE_BASIC_INFO cases, itemized in qualification-summary.json. No subset selector or assertion weakening was used.

- Complete snapshot-native-stamp module: **27 cases =24 PASS +3 native SKIP**. All original24 IDs are retained, plus two portable stable-stamp cases and one final-read Stop case.
- Complete publication module: **10 PASS**, including Stop during the final publication flush.
- Complete UI lifecycle module: **36 PASS**, including the real Event query propagation for both locales.
- Final raw log SHA256: `94e08420ab9d6e78ee6c5f96a337b4e7c2888875316acd7fc80c4ce731864c33`.
- Final raw XML SHA256: `b4499ad5388215b8125fee90d335d055ad33c9373c6b5f102bbbdca6a4454abe`.
- Sorted distinct case-ID SHA256: `bce520184d565bf2cc9b1ae9c7b917fa6117e331091912702a3976ad899bd1ee`.

final-source-postimages.json records all five before/after blobs. They match the original execution receipt and GitHub's exact candidate compare. The four initially reviewed code/test blobs remain unchanged; the fifth path only declares the existing publication fixture's pure stopped-flag query. Both original publication IDs, all Stop/no-target/source/cleanup assertions, and the restore branch are retained.

## Original observed defect and corrected proof

The untouched baseline has **2 FAIL**, both the original fixture's required `DID NOT RAISE ValueError`. Actual512-byte asset/cache content changes from SHA256 `33fb60ff1dcf01344f1c86dcbed4c6b0aea15f0c7ece37430f7070c598c0afc0` to `241b615e0f910daa558178eb9df0f8407a2d81e3ce57f027237563a5ae8ed449`; the ordinary identity and explicitly controlled native stamp remain equal. The actual published ZIP has valid CRC and old content.

The fixed original proof is **2 PASS**, reusing the exact #2506 callback body (fixture blob `8674e164efef58f2c37a70160ddb2d2de9923700`) and all original required rejection, source preservation, no-target/no-stage, retry and archive assertions. The final observation is after successful retry: target_exists=true and current-source bytes correctly match the archive. Both production blobs are retained exactly in the final candidate. These two proof cases are not added to the 468 whole-module passes.

baseline.* are the original files. The fixed wrapper changes observation labels/source provenance only and retains the exact fixture and assertions.

## Content and Stop behavior

After ZIP close/readback and the last mutation-capable observer, the final source inventory and every copied SHA256 are verified. Existing sha256_file bounds each file read to its admitted size plus EOF sentinel and owns only one source reader at a time. Existing _cancellation_queries preserves ordinary Event callers and explicit pure content_cancelled queries through the final inventory, reads and no-replace publication. Audio Studio explicitly passes its actual Event.is_set.

The six original performance IDs now honestly require one streamed copy plus one bounded final content read. The new Stop case sets a real Event during the actual final read and requires RenderCancelled, no target/staging residue, intact source and successful explicit retry.

Root and catalog independently approved the four original blobs. Root additionally approved the fifth-path pure-query keyword adaptation after reviewing the actual sole failure and retained assertions.

## Preserved intermediate outcomes

- affected-whole.*: initial collection error because sparse checkout omitted existing tests.storage.backup_compat_fixture. No product case ran; the existing fixture path was restored.
- workspace-capacity-interruption.json: workspace had less than the existing256MiB reserve. That attempt was interrupted with actual exit130. Its piped-output driver produced no recoverable log/XML; no case counts are inferred. Limits/assertions were not changed.
- affected-whole-capacity.*: same22 modules on adequate /tmp, **467 PASS /1 FAIL /3 native SKIP**. The sole existing backup-flush fixture supplied only a legacy arbitrary callback, so it was not polled after content settlement. The approved one-keyword adaptation explicitly supplies its already pure local stopped query.
- affected-whole-final.*: same exact471-case inventory, **468 PASS /0 FAIL/ERROR /3 native SKIP**. Adequate actual temp space is recorded before/after. Source postimages remained unchanged throughout execution.

## Scope limits

This is source-only Linux qualification. Native Windows, installed package, physical keyboard and NVDA for this candidate are **NOT_RUN**. The separate #2506 author's native diagnostic remains separate. No owner controls, workflows, producer refs or allocation changes are included. This inactive evidence branch is not an execution or release route.

Original checkpoint evidence and initial four-file diff remain preserved; final files carry the final five-path candidate. No further tests were run after the successful same-cohort result.
