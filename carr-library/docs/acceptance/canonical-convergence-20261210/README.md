# Canonical / current-receiver reconciliation, 2026-12-10

## Decision and scope

The prepared tree preserves the current receiver product line, restores missing accepted canonical qualification behavior and regression coverage, and carries the historical canonical evidence at its original paths. This is a source reconciliation result. It does **not** close final installed Windows, NVDA, model/listening quality, publisher/signing or owner-delivery gates.

The runtime review started at receiver `b8c4fee783dbac91afd64aeee80769adbbb75789` against canonical `c03bda07538abcb40fefd5f7d52c33bffacfab98`. The later receiver `7e91ebe044d8d2e517700e56a521181e749d6195` was then merged in full, preserving its 44 intervening commits and 94 changed paths. Its sole conflict was an extra blank line before the identical canonical media-deadline test; the function is present once. No receiver product changes were replaced with historical versions.

Prepared code before adding this review receipt: `11dd42035c7b9ee222482670b466663e99288f3b`; tree `7139e9be14c6920507190526cf20bb715c9aac8a`. The final publication commit/tree must be reported separately because embedding its own hash would be circular. Root owns remote publication and exact-tree CI; this worker made no remote write.

## Why a manual semantic merge was required

Git reports two common bases, `dace07e9b5388e0e3989e8a1d6fa43a0a0a8d088` and `e1d03a189ee6f2fdd8e9f8c67a35de3f8a7f8baf`. A recursive virtual-base merge requested unavailable historical promisor objects (`0790cbc3bfb5f34641764c3ebd2da9407a4a1dad` / `51a0e33f103d3ce4bd97440e3afb406edeabd21d`). The explicit conservative base `dace07e9` produced conflict tree `e5d83ed9fd3cceb32b3a0aa7fdf484b29e5e7dc1`, with 235 conflict paths. That conflict-marker tree was never staged as a product candidate.

Review used endpoint blobs, function AST inventories, exact changed assertions, focused execution and independent packaging/test/workflow consumer reviews. AST equality is an inventory aid, not a proof of semantic equivalence. There was no blanket ours/theirs resolution.

## Material decisions

| Area | Resolution |
| --- | --- |
| Runtime source | 196 canonical-changed Python paths: 93 exact in the frozen receiver, 102 diverged with later accepted work, one only reordered equal dictionary entries. Of 673 canonical-changed functions, 532 are AST-identical, 140 changed on both branches, and the sole renamed definition is represented by the current section-boundary helper. `runtime-decisions.json` gives the blob IDs and rationale for all 63 conservative conflict/clean-delta paths. |
| Clean runtime merge regressions | Reject a second older portable-sync dictionary that would overwrite current translations, nine duplicate transcription keys, and an engine-label reorder with identical values. |
| Qualification behavior | Restore canonical DER/diagnostic parity, matched ASR duration and finite aggregates, exact transcription-export inventory recheck, and optional normalized CER. Preserve current stronger real-Piper timeline/PCM, explicit voice runtime, bilingual playback and native NVDA shutdown observers. |
| Canonical tests | Restore three absent modules and missing scenarios for translation catalogs/seams/replay, exact source-fragment freezing, OCR blank frames, SQLite commit recovery and staged-health cancellation. Use the actual studio parser/controller from canonical, replacing a stale fake controller fixture. Preserve current exact HTML semantics, literal partition policy and voice cache revisions. |
| Already stronger tests | Four NVDA names are now WM_CLOSE scenarios; the portable CPU affinity fixture already parameterizes both actual workers; Qwen handoff already covers exact profile and actual settings-window destruction. Do not duplicate their old expectations. |
| Independent guard review | All 60 changed-assertion rows were reviewed separately: 51 current contracts justified, eight rows in seven modules restored, one bulk-selector row restored by the harness commit. This adds exact deadline/cancel reason, publication identity, retained lease inode/receipt, second-round content audit, legacy catalogue and stream-closure checks. |
| Packaging | Four conflicting packaging modules retain all material canonical guards plus current bounded wheel/metadata inventories, private diagnostics and exact bootstrap/source checks. See the independent carry receipt. |
| Qualification consumers | Keep each frozen focused-cohort helper paired with its current inline workflow/tests. The canonical alternative assumes an older fixed product and new mandatory owner arguments. Restore the actual defect directly: both active spelling SBOM calls now pass the existing pinned dependency inventory to the required three-argument function. |
| Selector inventories | Restore all 243 canonical bulk selector occurrences including the three missing extensions. Historical 7505-case/489-file and other frozen pins remain historical bindings; they are not final candidate results. The reviewed final-regressions workflow collects and executes the current full modules explicitly. |
| History and guides | Retain 564 existing objects: 533 canonical documentation additions, 28 OCR history/probe files, and three reviewed guide updates describing RIS fidelity, correct setup routes and bounded large-library pagination. Historical PASS/DONE records keep their original source scope. Current status records and coordination prompts retain their current authority. |
| Current receiver carry | The latest accepted Alt+A fix was already in the live receiver. Its explanatory comment and current labels are preserved; the duplicate donor contributes only its review receipt. The RichEdit change is composed with the accepted language explanations and keeps complete long text readable. |

## Executed local verification

`local-verification.json` records every attempt and SHA-256 of its raw JUnit. The four committed JUnit reports retain the meaningful original failures and their bounded reruns.

- The ten runtime compatibility modules initially produced 1180 PASS and two failures. Both failing real isolated workers lacked `filelock`; they were not product assertion failures. The full 40-case backup module passed after the pinned dependency was made available to the isolated interpreter.
- The first restored-test run exposed stale donor fixtures. Current HTML renders reviewed inline code semantically, current literal capture keeps identifier punctuation in one exact literal, worker runtime selection uses admitted manifests and separate worker/path, native settings handoff waits for actual destruction, and native voice cache identities have advanced. Corrections changed fixtures/expectations to the already accepted contracts, not runtime behavior.
- The restored set then produced 714 PASS and eight old cache-identity literal failures. After those exact literals were bound to accepted revisions, the complete runtime-union and native-probe unit modules passed: 44 parent cases plus 43 subtests.
- Overlaying only reruns of the same testcase identity gives **1936 distinct passing parent cases, zero remaining failures and zero skips** in this worker's scoped evidence. JUnit's suite `tests` field includes pytest subtests; parent counts are the actual `testcase` elements.
- The independent guard restoration passed **145 + 478 + 96 = 719 parent cases** across seven complete modules. Its separate JSON and three JUnit receipts are included. These are source/fixture claims with their exact reviewed commits, not a complete repository audit.

Linux native Tesseract blank-frame cases in the scoped restoration ran successfully. Windows UIA/RichEdit and native NVDA did not run locally. Local Python was 3.12; dependencies include pytest 9.0.2, filelock 3.29.0, defusedxml 0.7.1, platformdirs 4.10.0, securesystemslib 1.6.0 and TUF 7.0.1. System cryptography 50.0.0 versus locked 50.0.2, and pypdf 6.21.4 versus locked 7.1.1, remain explicit local environment differences. CI uses the reviewed dependency route.

## Required final composition gate

The existing `res15-final-regressions-source.yml` is extended only for the exact integration branch. It preserves its original source cohort, two operating systems and 30-minute job budget, and adds the actual changed full modules, approved loopback suites, independent guard modules, Linux native document adapters and Windows pinned wx/comtypes RichEdit EN/UK observation. Its native observation must pass on the final remote source before product intake. Local scoped results from an earlier frozen receiver do not substitute for that run.

No final product, installed build, NVDA speech, native voice quality, production publisher or final delivery is marked DONE by this receipt. Current release-control prerequisites remain open until their own exact evidence is accepted.

## Review files

- `runtime-decisions.json`: all material runtime decisions and canonical/frozen/live-prepared blob identities.
- `nonruntime-conflict-decisions.json`: each non-runtime conflict path and rejected stale coordinator/selector/workflow changes.
- `independent-assertion-review.json`: all 60 changed-assertion decisions and guard commits.
- `retained-document-objects.json`: exact existing canonical/history object inventory; these are reused blobs, not newly generated history.
- `local-verification.json`, the four local JUnit files, three independent JUnit files and `restored-selectors.json`: execution scope and outcomes.
- `carr-library/docs/cloud-tasks/res13-d17-receiver-review-20261210.json` and `carr-library/docs/cloud-tasks/canonical-workflow-consumer-review-20261210.json`: independent packaging and active workflow-consumer reviews (paths relative to `carr-library/docs`).
