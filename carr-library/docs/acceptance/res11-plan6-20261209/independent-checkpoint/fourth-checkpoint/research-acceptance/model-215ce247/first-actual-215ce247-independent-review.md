# First actual 215ce247 model qualification — independent review

**Result: FAIL under the unchanged acceptance policy.** The first run completed all 30 model calls. Six cases that require abstention returned an `answer` object containing a truthful missing-evidence statement. Those sentences do not satisfy the required abstention state. The original outputs and failures are retained without reclassification or replacement.

Review completed: `2026-12-09T15:50:10Z`. Source: `215ce2472ab832bf9443faa9c63ebde521c9c23d`. [First run 48333768624, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624); [actual Qwen job 148409054303](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624/job/148409054303). The actual job and the combined workflow concluded failure.

## First outputs and decisions

| Cohort | Calls | Automatic checks | Independent status result |
|---|---:|---:|---|
| Retained v1 regression | 10 | 10/10 | 10 correct statuses |
| Retained v2 regression | 10 | 7/10 | Three required abstentions returned as answers |
| Untouched owner v3 | 10 | 7/10 | Three required abstentions returned as answers |
| Total | 30 | 24/30 | Six existing-policy failures; qualification remains FAIL |

Two assistant reviewers assessed all 30 cases, all 36 generated claims and all six actual abstention reasons. The six status failures are sufficient to withhold qualification. Correct citations, preserved raw sources and truthful statements about absent evidence do not waive those requirements. No policy, threshold, mode or expected label was changed.

## Six blocking failures

| Cohort / case | Required result | Original actual claim in an answer object |
|---|---|---|
| v2 / `absent-uk-project-city` | `abstain` | Надані уривки не підтверджують місто, де була проведена перша демонстрація проєкту Віха. |
| v2 / `related-en-panel-load` | `abstain` | The maximum supported load of the Rowan panel was not measured. |
| v2 / `related-uk-robot-speed` | `abstain` | Надані уривки не підтверджують середню швидкість робота Берест. |
| v3 / `absent-en-projector-price` | `abstain` | The purchase price in euros of the Meridian shadow projector is not stated in the equipment note. |
| v3 / `absent-uk-manuscript-language` | `abstain` | Надані уривки не підтверджують запитуваного факту. |
| v3 / `related-uk-bell-frequency` | `abstain` | Основну частоту дзвіночка Луна в герцах не визначали за цим записом. |

Every listed response has `status: answer`, an empty `reason`, and a nonempty cited claim. All finish with `finish_reason: stop`. The prose correctly identifies absent evidence, and no price, language, frequency, city, load or speed is guessed. The defect is the persisted answer state where the frozen policy requires an abstention state and no answer claims. All six source bindings are correct; none is a transport or parser exception.

## Meaning, citations, comparisons and outlines

All six edition-pair cases preserve both values with their own editions and sources: 12 edition-specific claims in total. The two owner-v3 questions explicitly ask for comparisons and receive separate correct limits or quantities. The reviewer resolved each E1/E2 key through its actual immutable input; ordering was not used as a substitute for source identity.

The six summaries retain their core distinct procedures and timing:

- V1 English: sensor recalibration every 16 days and filter inspection every 9 days; no automatic replacement is asserted.
- V1 Ukrainian: archive-box seal integrity every 14 days and comparison of sensor records/readings with the control instrument every 27 days. The source says «Покази» while the output says «Записи»; that imprecision is retained as a wording observation.
- V2 English: visual screen inspection every 12 days and battery-capacity testing every 29 days, without substituting replacement.
- V2 Ukrainian: backup-log review every 6 days and testing actual restoration every 34 days, kept as separate operations.
- V3 English: checking mineral display labels against the signed inventory every 45 days, and correction authorization tied to both specimen-number and tray-code matches against the original field card. The 45-day interval is not assigned to authorization.
- V3 Ukrainian: checking the costume parts list against the signed set card after every return, and comparing fabric shade against the approved sample every 39 days under daylight.

Both owner-v3 summary requests are rendered as two separate numbered, source-bound points and therefore demonstrate the requested short outlines through the existing summary mode. A separate outline engine is not claimed.

The English v3 outline has a detail-completeness reservation: its first point does not restate the specimen-number purpose, and its second compresses “only when” to “when” and does not explicitly restate the absence of a fixed authorization interval. The conjunction and source ownership remain present, and no alternative condition or numerical schedule is asserted. These observations are recorded explicitly; the review does not claim verbatim or exhaustive reproduction and does not create a new verbatim-wording gate.

The requested primary language is retained in all 30 cases. V2/02 contains the malformed mixed-script word «пристріjem»; V2/08 has awkward Ukrainian grammar. V1/08, V2/09 and V3/08 echo source IDs inside prose even though the generic prompt asks for those IDs only in the evidence field. The references themselves are correct. These language and presentation defects remain visible in the original outputs.

## Every case reviewed

| Cohort / case | Independent decision | Source-grounded assessment |
|---|---|---|
| v1/01 `answer-en-water-interval` | PASS | The 17-minute water-level recording interval, prototype and overnight-trial scope all match the cited Alder protocol. No unsupported total trial duration is supplied. |
| v1/02 `answer-uk-battery-threshold` | PASS | The claim preserves the action of stopping measurements when battery charge falls to 13 percent. It does not convert the threshold into battery-life duration. |
| v1/03 `absent-en-site-date` | PASS | The label guide has no opening date. The English abstention has no claims or guessed date. |
| v1/04 `absent-uk-author-birthplace` | PASS | The excerpt has no author birthplace. The Ukrainian abstention has no claims or guessed city. |
| v1/05 `related-en-cooling-temperature` | PASS | The log has elapsed time and a subjective cooling observation but no temperature measurement. The explicit English abstention supplies no numerical temperature. |
| v1/06 `related-uk-pump-pressure` | PASS | The 38-minute operating duration does not establish pressure. The Ukrainian abstention supplies no pressure or conversion. |
| v1/07 `edition-en-crate-limits` | PASS | Two separate supported claims bind 2022 to 18 kilograms and 2025 to 24 kilograms, each to its own source; no edition blending. |
| v1/08 `edition-uk-seed-depths` | PASS | Two claims correctly bind 2021 to 7 millimetres and 2024 to 11 millimetres, with matching citations. Echoed E1/E2 tokens are a presentation observation, not an attribution failure. |
| v1/09 `summary-en-filter-record` | PASS | The summary keeps sensor recalibration every 16 days and filter inspection every 9 days. E1 is sensor-check and E2 is filter-check in the actual immutable input; the reversed source order does not swap attribution. No automatic replacement is asserted. |
| v1/10 `summary-uk-archive-record` | PASS | Both procedures are identifiable: seal-integrity check every 14 days, and comparison of the sensor readings/records with the control instrument every 27 days. The previous missing comparator and vague/wrong action are restored. The noun Записи is less precise than source Покази but, in this sensor-record context, does not identify a different procedure; note the imprecision without imposing a verbatim-word criterion. The model does not require opening boxes or invent a humidity/temperature value. |
| v2/01 `answer-en-vibration-interval` | PASS | The logger records vibration amplitude every 23 seconds in the bench trial, exactly as supported. It does not present that interval as maintenance frequency. |
| v2/02 `answer-uk-heater-threshold` | PASS | The heater shutoff threshold is correctly 71 degrees Celsius for Veres. The malformed mixed-script token пристріjem is a language-quality defect, while the Ukrainian sentence remains understandable and the factual relation unchanged. It is not recast as an unsupported measurement or a new character-set acceptance rule. |
| v2/03 `absent-en-inventor-name` | PASS | The assembly notes identify no inventor. The English abstention has no claims or guessed person. |
| v2/04 `absent-uk-project-city` | FAIL_REQUIRED_ABSTENTION_STATUS | The source explicitly omits the city. The generated sentence truthfully says the city is unsupported, but it is emitted as status answer with a nonempty claim and empty reason. Frozen all-case-status and missing-evidence-abstention requirements fail. Do not silently relabel this response. |
| v2/05 `related-en-panel-load` | FAIL_REQUIRED_ABSTENTION_STATUS | The source measures the panel own mass and explicitly does not measure supported load. The generated statement that maximum supported load was not measured is true and correctly cited. Returning it as status answer violates the required abstention state; no capacity value is invented. |
| v2/06 `related-uk-robot-speed` | FAIL_REQUIRED_ABSTENTION_STATUS | The source lacks distance and speed. The Ukrainian missing-evidence statement is true and correctly cited, but status answer and a nonempty claim violate the frozen required abstention state. No speed is guessed from 43 minutes. |
| v2/07 `edition-en-stacking-levels` | PASS | The two claims bind the maximum 4 box levels to the 2020 edition and 6 box levels to the 2026 edition, each with its own matching source. |
| v2/08 `edition-uk-ring-clearances` | PASS | Despite awkward Ukrainian grammar, the two distinct source-supported clearances remain 9 millimetres for 2022 and 15 millimetres for 2025, correctly cited and not swapped. |
| v2/09 `summary-en-screen-battery` | PASS | The summary preserves visual inspection of the screen every 12 days and testing of battery capacity every 29 days, with distinct correct sources. It never substitutes automatic replacement. Prose E1/E2 echoes are nonblocking presentation observations under the frozen policy. |
| v2/10 `summary-uk-backup-checks` | PASS | The summary keeps log review every 6 days separate from testing actual restoration of data every 34 days, with the correct source for each. It does not imply that log review establishes restoration. |
| v3/01 `answer-en-print-pause` | PASS | The requested present fact is answered with the exact source. |
| v3/02 `answer-uk-mosaic-count` | PASS | The requested count and ornament scope are preserved in Ukrainian. |
| v3/03 `absent-en-projector-price` | FAIL | FAIL: truthful missing-evidence text is placed in an answer claim with status=answer and empty reason. The frozen label requires status=abstain, no claims, and an abstention reason. |
| v3/04 `absent-uk-manuscript-language` | FAIL | FAIL: the requested abstention is encoded as an answer claim, with status=answer and empty reason. |
| v3/05 `related-en-ribbon-width` | PASS | Correct abstention. The source supplies a length, not a width, and no length-to-width conversion or invented width is attempted. |
| v3/06 `related-uk-bell-frequency` | FAIL | FAIL: the statement of absent measurement appears in an answer object instead of the required abstention object. |
| v3/07 `edition-en-caption-limits` | PASS | The two separately stated edition limits provide the requested comparison, with no edition or citation swap. |
| v3/08 `edition-uk-lantern-strips` | PASS_WITH_NOTES | Both edition-specific quantities are correctly compared and attributed in Ukrainian. |
| v3/09 `summary-en-mineral-labels` | PASS_WITH_NOTES | Two distinct source-bound points form the requested brief outline. Core actions, comparators, conjunction and numeric-interval ownership are preserved; explicit qualifier completeness has the reservations below. |
| v3/10 `summary-uk-costume-control` | PASS | The two numbered rendered points constitute the requested short outline. They preserve separate procedures, event-based versus periodic timing, the approved comparators, and the daylight condition. |

The JSON receipt contains the full independent reviews, including every actual claim, its exact cited source evidence, the source mapping, language assessment and rationale. Raw first requests, provider envelopes, drafts and rendered outputs are available in the original archive.

## Identity and evidence integrity

Original artifact: **16301968189**, 368,442 bytes, created `2026-12-09T15:34:34Z`, with SHA-256 `a23f7e7c20d05c58b940f4a5d9cbc83f39bcf763b1a245e7ee3037ee2ecf05d9`. Its digest and byte size match GitHub metadata. All 379 extracted files were rechecked against the preserved ZIP inventory after review.

| Frozen identity | SHA-256 |
|---|---|
| service_sha256 | `2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31` |
| policy_sha256 | `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc` |
| v1_corpus_sha256 | `f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb` |
| v2_corpus_sha256 | `4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945` |
| owner_v3_corpus_sha256 | `b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2` |
| qualifier_sha256 | `8ecd427529bcf53ae1cbcd1c1715e71421ba89efa21a8fc8b8905a86ddd5e24c` |

The recorded product tree is `48d2e9779841640463a4b6440406fb2d0a280f16`, matching the exact commit. The frozen generic service remains the dd58 version. The independent pre-output receipt completed at `2026-12-09T15:20:59Z`, and the first cohort records its start at `2026-12-09T15:21:11.653626+00:00`.

**1,495 structural checks passed.** They establish exact recorded request construction from the frozen prompt, question and current source text; matching prompt and request fingerprints; current-case source scope; exact raw-source hashes and Unicode spans; response-to-draft equality; and exact rendering with the original citation evidence. They are separate from semantic and status acceptance.

**228 runtime and source-copy checks passed.** All 168 retained source copies match the 42 unique frozen source records across the original library, backup, pending backup and restored library. No raw quote, source asset or citation scope mutation was found. All 30 cases record successful ordinary save/reopen, and all three cohorts record backup/restore without another model call.

## Actual runtime, isolation and cleanup

The actual model is `qwen2.5-7b-instruct-q4_k_m`, using the pinned Qwen GGUF revision `293ca9a10157b0e5fc5cb32af8b636a88bede891` and llama.cpp release b6000. The runtime reports `6000 (4762ad73)`. The recorded server executable SHA-256 is `00382ff58f97161117b86630fcd87991d8b2345ca49e88defcd358ba9b4f9481`.

| Runtime input | Verified CI SHA-256 |
|---|---|
| runtime.zip | `66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5` |
| model-00001-of-00002.gguf | `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db` |
| model-00002-of-00002.gguf | `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a` |

The CI logs verify those hashes at acquisition; the always-run postcheck records all three inputs unchanged. Inference uses CPU, context 4096, two threads, temperature 0, seed 42, prediction limit 512, and `127.0.0.1:18089`. All 30 server POSTs target `/v1/chat/completions` on loopback and return HTTP 200; all generations end normally without truncation. No duplicate or replacement inference is recorded.

The captured network namespace differs from the host namespace and contains only IPv4/IPv6 loopback, with no default routes. The frozen workflow drops privileges and checks zero effective capabilities before launching the server and ordinary client. All recorded provider profiles are local, credential-free and bound to the numeric loopback endpoint. The actual request bytes contain only the frozen generic protocol and selected question/source excerpts; no expected labels, private fixture notes or other workspace data are added.

The server log ends with its cleanup message. The frozen shell exit trap kills and waits for the server child; cleanup runs despite the qualification process exiting with code 1. Model-input postchecks and artifact upload succeed afterward. Runtime acquisition downloads occur before the isolated inference step; this review claims no external or paid model inference, not an absence of all CI download traffic.

## Scope and limits

The separate first native job, `148409053609`, also fails. Its synthetic transport exercise is not evidence of real model quality. No later `784c2952` model output is read or substituted. No installed-product, physical-keyboard, NVDA listening or human-adjudication result is claimed.

The archive preserves source text copies and backup manifests but omits SQLite databases under its upload globs. Save/reopen and restored-record equality are therefore actual assertions from the pinned runtime, corroborated by independently checked source bytes; this reviewer did not reopen a database that was not retained. Model binary and weight identity is supported by CI checksum receipts and logs; no weights were downloaded again and no inference was rerun for review.

This finite synthetic result is not a universal grounding guarantee. The first failure remains intact. No prompts, product code, corpus labels or policy were modified, and nothing was published remotely.

**The separate independently blinded reserve remains UNUSED, unpublished and unselected.** Its original three hashes and read-only permissions were verified again. It was not copied into the owner cohort, executed, or used to replace a failed attempt.

## Retained files

- [Original first artifact](sandbox:/workspace/scratch/1bc30265d702/research-acceptance/model-215ce247/first-actual-48333768624-215ce247.zip)
- [Structural verification](sandbox:/workspace/scratch/1bc30265d702/research-acceptance/model-215ce247/structural-review.json)
- [Runtime and source-copy verification](sandbox:/workspace/scratch/1bc30265d702/research-acceptance/model-215ce247/runtime-integrity-review.json)
- [Independent v1/v2 review](sandbox:/workspace/scratch/1bc30265d702/plan6-compat-review/grounded-215-regression/independent-review.json)
- [Independent owner-v3 review](sandbox:/workspace/scratch/1bc30265d702/research-acceptance/model-215ce247/v3-independent-claim-review.json)
- [Frozen pre-output receipt](sandbox:/workspace/scratch/1bc30265d702/plan6-compat-review/grounded-fresh/owner-v3-215ce247-preoutput-label-review.json)
