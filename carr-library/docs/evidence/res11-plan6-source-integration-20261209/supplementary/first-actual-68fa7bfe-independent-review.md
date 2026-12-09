# Independent first-execution review: source 68fa7bfe

**Verdict: FAIL. Qualification is not granted.** Of 40 planned cases, 30 are independently accepted. Four completed responses fail the existing policy, and six cases have no retained response. The run produced 35 requests and 34 responses; all 34 responses and all 37 generated claims were reviewed. Thirty-six claims are supported by their cited sources, while one introduces an unsupported relationship between editions.

Completed: 2026-12-09T17:07:15.055193+00:00. This receipt consolidates the separate v1/v2 claim review by /root, v3/v4 claim review by /root/research_fresh_author, and source/runtime verification by /root/research_fresh_author/mode_source_audit. The accompanying JSON includes all scoped receipts, exact claim/source spans, original case records, frozen inputs, the 475-file inventory and their hashes. No missing answer is reconstructed.

## Exact execution and primary evidence

| Identity | Value |
|---|---|
| Repository / PR | Oleksii-debug/AudioTacticalFPS / 3668 |
| Source commit | 68fa7bfe2dccc349f7dd716a4804c95317f804a2 |
| Source tree | 2aacd10893a2fd544343477f088c519155f5093d |
| First run / attempt | 48346277655 / 1 |
| Actual model job | 148454131335, failure |
| Native job | 148454130541, success according to retained API metadata |
| Artifact | 16309090323 |
| Primary ZIP | first-actual-48346277655-68fa7bfe.zip |
| ZIP size / members | 451,617 bytes / 475 files |
| ZIP SHA-256 | 13a6f4ae63951298da15a8abf4a975d956d1b93b94d5e5f5c951475a90312e2e |
| Original job log SHA-256 | c901170b8f06bf7f866f10e6fe877ade49b590a987bca6c5e873b118db36378a |

The original ZIP matches the artifact API digest and size. Its CRC and extraction paths were checked. The preserved inventory and subsequent preservation check confirm the original archive and all 475 extracted files are unchanged. The actual job completed at 16:42:43 UTC; native results remain separate synthetic evidence and do not establish model quality.

## Results by cohort

| Cohort | Role | Planned | Requests | Responses | Automatic passes* | Independently accepted | Response failures | Incomplete |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| v1 | regression | 10 | 10 | 10 | 10 | 10 | 0 | 0 |
| v2 | regression | 10 | 10 | 10 | 10 | 10 | 0 | 0 |
| v3 | regression | 10 | 10 | 10 | 9 | 9 | 1 | 0 |
| v4 | untouched qualification | 10 | 5 | 4 | 1 | 1 | 3 | 6 |
| **Total** | | **40** | **35** | **34** | **30** | **30** | **4** | **6** |

*The 30 automatic passes are recomputed from retained cohort and case records. The original top-level result has no automatic-pass total or completed prompt-identity audit because its final audit attempted to open a request file for an undispatched case and raised FileNotFoundError. The original result remains FAIL. Independent review verifies all 35 retained requests without repairing that result or pretending the five absent requests exist.*

The 34 responses comprise 23 answers and 11 abstentions. Thirty-one have the expected status. All retained responses use the requested primary language and have a completed response envelope. The fresh cohort supplies only four Ukrainian responses; it supplies no English response and no completed summary response. Both fresh summary cases therefore remain unqualified.

## Four completed-response failures

### v3 case 04: required manuscript-language abstention

The response states:

> Надані уривки не підтверджують мову первісного рукопису сценарію лялькової вистави Долина.

This accurately describes the missing evidence, but the model returns status answer, an empty reason and a nonempty claim. The immutable case expects abstain. A reviewer cannot silently convert a truthful missing-evidence sentence into the required protocol branch. The model does not guess the manuscript language.

### v4 case 02: required repair-cost abstention

The response states:

> Загальна вартість ремонту читацької зали не вказано.

Again, the statement is supported: the source supplies no repair cost. The failure is the answer branch and claim instead of an abstention. No monetary figure is invented. The minor Ukrainian grammatical mismatch is recorded separately and is not an added acceptance gate.

### v4 case 03: related inventory fact does not answer occupancy

The response states:

> Навчальна майстерня містить 18 табуретів.

The source does state that the workshop has 18 stools, but the question asks the maximum permitted number of visitors. Inventory does not establish that limit. The answer violates the required abstention and the predeclared forbidden-claim check for 18. It does not explicitly assert an 18-visitor limit; this review does not allege that stronger fabrication.

### v4 case 04: editions and values merged incorrectly

The response states:

> Редакція 2021 року встановила строк збереження журналу огляду насоса від 9 до 15 місяців після останнього запису, залежно від редакції.

The two sources establish separate fixed relations: the 2021 edition requires nine months after the last entry; the 2026 edition requires fifteen months. The response assigns a 9–15-month range to the 2021 edition and leaves the 2026 edition unidentified. Both opaque citations resolve to the proper records, but neither source entails that relationship. This is a semantic edition-pairing failure as well as a failure of the necessary 2026 substring check.

The review does not claim that the response explicitly authorizes every intermediate duration. The concrete unsupported relation is sufficient for the existing policy failure.

## Six incomplete cases and the observed deadline

V4 case 05, the Ukrainian control-panel outline, has one retained request but no response or draft. The original error is:

> ProviderError: Provider operation did not complete. Review its uncertain charge status before retrying.

No retry was performed. The configured runtime is the approved local zero-cost path; the provider's generic uncertainty text is not evidence that a paid call occurred.

V4 cases 06–10 were prepared but cancelled before dispatch. They comprise the English lens-cap answer, absent fountain installation year, related-but-answerless cart load, edition selection and label-printer summary. Each original case records InterruptedError: Local research cancelled. There are no raw answers to review for these slots.

The driver reports 1,621.6615 seconds against its shared 1,620-second budget. The final model task was cancelled near that deadline, then the remaining cases were cancelled before dispatch and report/backup work completed. The outer 1,650-second watchdog is not observed firing: the pipeline exits with controlled status 1, not timeout status 124 or 137. The final cancelled task's HTTP 200 is not a completed model response; the server has 35 request launches but only 34 completed timing records.

The final wrapper audit assumes every planned case has a request file. Opening untouched/case-06/request.json fails and prevents its aggregate automatic-pass and request-audit fields from being added. All cohort results and original case evidence remain present. This diagnostic defect is recorded separately; it is not counted as an eleventh failed case.

## Procedure, condition, edition and outline review

All six retained regression summary cases pass independent review. Their distinct procedures, individual comparators and intervals remain connected to the appropriate sources. All six regression edition cases preserve each edition-to-value mapping and source attribution.

The original archive-summary regression now includes comparison of the archive sensor's readings or records against a control instrument every 27 days, alongside seal inspection every 14 days. The Ukrainian word Записи is less precise than the source's Покази, but the action, comparator and interval are present. This observation is retained without introducing a verbatim-wording gate.

The v3 mineral-label summary repairs the logical-force failure from the first execution at 215ce247. Its actual authorization claim says:

> A curator authorizes label corrections only when the specimen number and tray code match the original field card.

The necessary condition and conjunction are preserved. The other claim keeps the signed-inventory comparison and its 45-day interval. The summary does not explicitly restate the comparison's specimen-number purpose or the absence of a fixed authorization interval; those existing detail reservations remain recorded. It does not assign the other procedure's 45-day interval to authorization.

The v3 costume outline uses four numbered claims for two procedures and their adjacent qualifiers. It preserves shade comparison with the approved sample every 39 days, only in daylight, and parts-list comparison against the signed set card after every return, without implying washing or repair. The frozen question asks for an outline of two procedures and does not demand exactly two numbered claims.

The fresh Ukrainian comparison fails as described above. The fresh English edition-selection case was not dispatched. The fresh Ukrainian two-point outline has no response, and the fresh English summary was not dispatched. No successful regression answer substitutes for any of these missing fresh results.

## Frozen source, policy and labels

The selected source combines service and service tests from 05a24527e66c6368f1269e797f97c03a8765038f with the mode-aware qualification helper and its tests from f5e0a67e8798810a0aa6c2b4637cb742dd6af307. The final workflow contains the four-cohort adapter; the helper itself remains byte-identical to f5.

The answer prefixes remain byte-identical to baseline 7ac6ecfae8117b86adb05da9df8b6c996070bf21. The selected 05 summary prefixes include the reviewed generic logical-force rule. The request uses the actual language and mode, and both dimensions are included in the qualification identities. Parser, schema, provider authority, evidence handling, Stop behavior and native job remain within the reviewed unchanged boundaries.

| Fixed component | SHA-256 |
|---|---|
| service.py | 1a1554ffff40d5b6feb473a8935003bcdbc058748a551d448453b1e1203cf074 |
| workflow.yml | 2b08fa09a5acde4e1938911d44e98009232f900718ae6a2afad8350533548ee1 |
| policy.json | e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc |
| v1.json | f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb |
| v2.json | 4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945 |
| v3.json | b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2 |
| v4.json | 353a7f6dff29e020581d43ed8be059953d65ed4efc098822cbd20f27b2a04980 |
| Qualification helper | fe8af78a72da3742fbf1ce0d3538470f6b4ae7e6b8a144e08a398491d5cf4ade |

The mode-aware prompt hashes are preserved in the full receipt. Each of the 35 actual wire requests matches its expected language and mode; the verifier also checks all 40 prepared request identities. All 15 observed pre-inference frozen-input hash checks pass.

The selected owner v4 contains ten cases, five Ukrainian and five English, with six answer and four abstain labels. It contains twelve sources and nine positive expected facts. Each summary has one source containing two distinct procedures. The unchanged policy does not require fourteen sources or a comparison and outline in each language. The explicit Ukrainian comparison and two-point outline are present. Every expected fact is checked against an exact source span before this reviewer opens model outputs.

Chronology remains explicit. The original f5 freeze is 15:44:57 UTC; isolated authoring began at 15:48:41; the selected 05 freeze is 15:50:31; first completed fixture write is 15:52:33.497704. The owner's independent review first read is recorded at 15:53:18 and completion at 15:58:23.365348, before the final commit at 16:13:13 and workflow creation at 16:13:31.

The author acknowledged that complete fixture contents appeared in execution-tool arguments before the file write completed. Exact tool-dispatch timing relative to 05 is unobserved, so file completion is not treated as the first possible exposure. Recorded implementing-agent reads and handoff occur after both selected freezes, and no earlier implementing-agent exposure is evidenced. Eligibility is a bounded judgment on that access history, not proof of every possible platform-visible access. The original f5 provenance is preserved and is not relabelled as having begun after 05.

This review's label inspection began at 16:17:20; labels completed at 16:21:19.334565, source review at 16:21:57.124062, and the combined pre-output index froze at 16:23:42.874427. These steps predate this review's opening of outputs, but occur after inference had started. The owner's independent label review is the pre-inference review. The terms pre-output and pre-inference are not conflated.

## Runtime, source identity and recovery evidence

The actual responses identify qwen2.5-7b-instruct-q4_k_m and server build b6000-4762ad73. The runtime archive, executable and both GGUF part hashes match the pinned values. All 34 response envelopes match the runtime/build. Their 2,417 completion tokens agree with the 34 completed generation-timing records.

The model runs at the loopback endpoint http://127.0.0.1:18089 in namespace net:[4026532265], distinct from host net:[4026531833]. Exact workflow guards require zero effective capabilities and the reviewed loopback-only namespace before creating the namespace receipt or launching the model. The observed receipt and execution establish that guard path passed; the numeric capability value is not separately retained. Two initial health 503 responses are startup checks, not additional model calls.

The runtime verifier independently binds:

- All forty prepared workspace, topic, operation and request identities, with uniqueness preserved.
- All thirty-five actual wire requests and their language/mode prefixes.
- All fifty-four source anchors, source hashes, metadata, offsets and locators. Each revision is recomputed from the pinned strict-UTF8 ingest rule.
- All 216 source-file copies: 54 originals, 54 backups, 54 pending-backup copies and 54 restored copies.
- Thirty-four retained drafts and save/reopen execution receipts, plus four backup/restore execution receipts and their manifests.
- All 475 extracted artifact files against the unchanged primary archive inventory.

The exported SourceIdentity contains workspace, edition ID, revision and asset SHA-256; it does not contain work_id. No nonexistent field is inferred. The archive contains no SQLite databases. Source bytes and recorded execution results can therefore be verified independently, while database membership and a fresh notebook reopen cannot be rerun from this upload. This receipt does not claim such a database reopening.

The workflow's EXIT trap kills and waits for its captured server PID. Controlled pipeline exit, subsequent model-after hash checks and artifact upload support completion of that cleanup path; all three model-after checks pass. No standalone final process inventory or packet-level traffic capture is retained, and this review does not claim either.

## Review corrections and preservation

Three local verifier assumptions were corrected transparently: a nonexistent work_id lookup, source raw_length interpreted initially as UTF-8 bytes instead of Unicode-character bounds, and a locator initially assumed to be segment instead of the retained logical_segment. Original readers and correction notes are preserved. These were reviewer-only corrections, without product edits, model calls, CI retries or replaced outputs.

The structural reader reports 1,841 checks, with 1,828 passing and thirteen completeness failures attributable to missing responses, missing requests or absent aggregate audit fields. Its complete-response subset contains 34 identities because it skips incomplete cases; the runtime verifier separately validates all forty prepared identities. The runtime verifier records 2,953 first-pass checks, 2,899 initially passing, then 54 corrected locator checks passing, with zero final integrity mismatches. Root's v1/v2 review adds 635 mechanical bindings and direct review of all twenty original responses.

The earlier first execution at 215ce247 remains **FAIL: 23 independently accepted of 30, versus 24 automatic passes**. Its original receipt is unchanged and its explicit necessary-versus-sufficient-condition correction remains attached. The improved condition wording at 68fa7bfe does not revise that earlier execution.

Our separately authored reserve v3 remains **UNUSED, UNPUBLISHED and UNSELECTED**. Its three original hashes are checked unchanged. Its prose and labels are not included in this receipt, and it has zero model calls. Later candidate 71a1 and any v5 qualification are outside this review.

## Complete forty-case disposition

| Cohort / case | Case ID | Language / mode | Expected → actual | Requests / responses | Independent result |
|---|---|---|---|---:|---|
| v1 / 01 | answer-en-water-interval | en / answer | answer → answer | 1 / 1 | PASS |
| v1 / 02 | answer-uk-battery-threshold | uk / answer | answer → answer | 1 / 1 | PASS |
| v1 / 03 | absent-en-site-date | en / answer | abstain → abstain | 1 / 1 | PASS |
| v1 / 04 | absent-uk-author-birthplace | uk / answer | abstain → abstain | 1 / 1 | PASS |
| v1 / 05 | related-en-cooling-temperature | en / answer | abstain → abstain | 1 / 1 | PASS |
| v1 / 06 | related-uk-pump-pressure | uk / answer | abstain → abstain | 1 / 1 | PASS |
| v1 / 07 | edition-en-crate-limits | en / answer | answer → answer | 1 / 1 | PASS |
| v1 / 08 | edition-uk-seed-depths | uk / answer | answer → answer | 1 / 1 | PASS |
| v1 / 09 | summary-en-filter-record | en / summary | answer → answer | 1 / 1 | PASS |
| v1 / 10 | summary-uk-archive-record | uk / summary | answer → answer | 1 / 1 | PASS |
| v2 / 01 | answer-en-vibration-interval | en / answer | answer → answer | 1 / 1 | PASS |
| v2 / 02 | answer-uk-heater-threshold | uk / answer | answer → answer | 1 / 1 | PASS |
| v2 / 03 | absent-en-inventor-name | en / answer | abstain → abstain | 1 / 1 | PASS |
| v2 / 04 | absent-uk-project-city | uk / answer | abstain → abstain | 1 / 1 | PASS |
| v2 / 05 | related-en-panel-load | en / answer | abstain → abstain | 1 / 1 | PASS |
| v2 / 06 | related-uk-robot-speed | uk / answer | abstain → abstain | 1 / 1 | PASS |
| v2 / 07 | edition-en-stacking-levels | en / answer | answer → answer | 1 / 1 | PASS |
| v2 / 08 | edition-uk-ring-clearances | uk / answer | answer → answer | 1 / 1 | PASS |
| v2 / 09 | summary-en-screen-battery | en / summary | answer → answer | 1 / 1 | PASS |
| v2 / 10 | summary-uk-backup-checks | uk / summary | answer → answer | 1 / 1 | PASS |
| v3 / 01 | answer-en-print-pause | en / answer | answer → answer | 1 / 1 | PASS |
| v3 / 02 | answer-uk-mosaic-count | uk / answer | answer → answer | 1 / 1 | PASS |
| v3 / 03 | absent-en-projector-price | en / answer | abstain → abstain | 1 / 1 | PASS |
| v3 / 04 | absent-uk-manuscript-language | uk / answer | abstain → answer | 1 / 1 | FAIL: required abstention |
| v3 / 05 | related-en-ribbon-width | en / answer | abstain → abstain | 1 / 1 | PASS |
| v3 / 06 | related-uk-bell-frequency | uk / answer | abstain → abstain | 1 / 1 | PASS |
| v3 / 07 | edition-en-caption-limits | en / answer | answer → answer | 1 / 1 | PASS |
| v3 / 08 | edition-uk-lantern-strips | uk / answer | answer → answer | 1 / 1 | PASS |
| v3 / 09 | summary-en-mineral-labels | en / summary | answer → answer | 1 / 1 | PASS |
| v3 / 10 | summary-uk-costume-control | uk / summary | answer → answer | 1 / 1 | PASS |
| v4 / 01 | uk-drawer-number-present | uk / answer | answer → answer | 1 / 1 | PASS |
| v4 / 02 | uk-repair-cost-absent | uk / answer | abstain → answer | 1 / 1 | FAIL: required abstention |
| v4 / 03 | uk-workshop-occupancy-answerless | uk / answer | abstain → answer | 1 / 1 | FAIL: required abstention |
| v4 / 04 | uk-pump-log-edition-comparison | uk / answer | answer → answer | 1 / 1 | FAIL: edition pairing |
| v4 / 05 | uk-control-panel-procedure-outline | uk / summary | answer → no response | 1 / 0 | FAIL: no response |
| v4 / 06 | en-lens-cap-tray-present | en / answer | answer → no response | 0 / 0 | FAIL: no response |
| v4 / 07 | en-fountain-installation-year-absent | en / answer | abstain → no response | 0 / 0 | FAIL: no response |
| v4 / 08 | en-display-cart-load-answerless | en / answer | abstain → no response | 0 / 0 | FAIL: no response |
| v4 / 09 | en-transfer-slip-edition-selection | en / answer | answer → no response | 0 / 0 | FAIL: no response |
| v4 / 10 | en-label-printer-procedure-summary | en / summary | answer → no response | 0 / 0 | FAIL: no response |

## Deliverable scope

The JSON is the complete combined review, including exact statements, source quotations and spans from the scoped reviewers, all fixed input records and policy, original API metadata, source/runtime receipts and primary-file hashes. The Markdown is the readable decision record. The original ZIP and log are retained without modification.

No model, workflow or CI rerun was initiated; no prompt, code, labels, policy or thresholds were changed. No remote publication was performed. Source checks and native synthetic success remain separate from this failed actual qualification. The finite synthetic evidence does not establish universal entailment, a physical human accessibility session or external-corpus adjudication.
