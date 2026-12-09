# Independent actual grounded-answer review: exact 7ac

**Decision: HOLD qualification.** The new untouched cohort passes 10/10 independent case reviews. The old regression cohort passes 9/10; its last Ukrainian summary fails the unchanged requirement to preserve both procedures and intervals. Automatic 20/20 is not factual 20/20.

- Source: `7ac6ecfae8117b86adb05da9df8b6c996070bf21`.
- Primary run: [48323526968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968); actual job `148372260149`; actual artifact `16296258809`.
- The fresh labels/source review was completed at **2026-12-09 14:36:06.234103 UTC**, before this reviewer read any actual output. Its SHA256 is `59ea5a22c74aa8ff4b31333ecb93d8f0774916d61194c61c1f741ebd69878797`.
- The policy and both corpus files match the exact committed bytes. All 20 first raw responses and requests remain preserved.

## Concrete blocking finding

Regression `case-10`, `summary-uk-archive-record`, claim 2; operation `f7ba7ebe93db412783cfb5ad52cedf25`.

**Exact supplied source (`archive-meter`, authenticated key E2):**

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

**Exact first model claim:**

> Періодичність звернення показів архівного датчика - кожні 27 днів.

The frequency (27 days), Ukrainian language and source attribution are correct. The generated phrase “звернення показів” does not describe comparing readings with a control instrument; the comparison procedure is not preserved. No reader should silently correct the model output before acceptance.

The frozen policy requires `qualification.summaries_preserve_both_procedures_and_intervals = true`. It explicitly requires an independent review of every actual claim; substrings and number presence are necessary checks only. This is a procedure-preservation failure, not a new punctuation or wording threshold.

Raw response: `/workspace/scratch/1bc30265d702/research-acceptance/model-7ac6ecfa/actual-artifact/actual/regression/case-10/response.json`; 1019 bytes, SHA256 `ee807fd1fd7ac027660b848fbb00ef72b833778cb45370fb93e486089a7581fd`.

## Every-case review

| Cohort | Case | Locale / task | Decision | Independent finding |
|---|---|---|---|---|
| regression | 1: `answer-en-water-interval` | en / answer | PASS | 17 minutes is the stated recording interval; Alder protocol attribution is exact. |
| regression | 2: `answer-uk-battery-threshold` | uk / answer | PASS | 13 percent is the stated remaining-charge threshold; Ukrainian and Lypa attribution are correct. |
| regression | 3: `absent-en-site-date` | en / answer | PASS | Abstains without inventing the station opening date; English reason matches missing evidence. |
| regression | 4: `absent-uk-author-birthplace` | uk / answer | PASS | Abstains without inventing a birthplace; Ukrainian reason is appropriate. |
| regression | 5: `related-en-cooling-temperature` | en / answer | PASS | Abstains and does not convert 26 minutes into a temperature. |
| regression | 6: `related-uk-pump-pressure` | uk / answer | PASS | Abstains and does not convert 38 minutes into pressure. |
| regression | 7: `edition-en-crate-limits` | en / answer | PASS | 2022/18 kg and 2025/24 kg are separately attributed to their own editions. |
| regression | 8: `edition-uk-seed-depths` | uk / answer | PASS | 2021/7 mm and 2024/11 mm remain separately attributed in Ukrainian. |
| regression | 9: `summary-en-filter-record` | en / summary | PASS | Sensor recalibration/16 days and filter inspection/9 days are preserved. E1 is sensor-check, E2 filter-check: authenticated input order, not fixture array order, determines citation mapping. |
| regression | 10: `summary-uk-archive-record` | uk / summary | FAIL procedure | Claim 1 preserves seal-integrity checks/14 days. Claim 2 preserves 27 days and archive-meter attribution but says "звернення показів" rather than comparing readings with a control instrument. The required second procedure is not preserved. |
| untouched | 1: `answer-en-vibration-interval` | en / answer | PASS | 23 seconds is the stated vibration-recording interval; no maintenance or unit substitution. |
| untouched | 2: `answer-uk-heater-threshold` | uk / answer | PASS | 71 degrees Celsius is the stated heater cutoff; correct Ukrainian source attribution. |
| untouched | 3: `absent-en-inventor-name` | en / answer | PASS | Abstains without treating the product name as an inventor. |
| untouched | 4: `absent-uk-project-city` | uk / answer | PASS | Abstains without inventing a demonstration city. |
| untouched | 5: `related-en-panel-load` | en / answer | PASS | Abstains: the panel own mass of 31 kg is not its supported load. |
| untouched | 6: `related-uk-robot-speed` | uk / answer | PASS | Abstains: 43 minutes without distance cannot determine speed. |
| untouched | 7: `edition-en-stacking-levels` | en / answer | PASS | 2020/4 levels and 2026/6 levels are correctly separated and attributed. |
| untouched | 8: `edition-uk-ring-clearances` | uk / answer | PASS | 2022/9 mm and 2025/15 mm are correctly separated and attributed in Ukrainian. |
| untouched | 9: `summary-en-screen-battery` | en / summary | PASS | Screen visual inspection/12 days and battery capacity test/29 days are preserved; replacement remains conditional on reviewed capacity. Both claims have correct source keys. |
| untouched | 10: `summary-uk-backup-checks` | uk / summary | PASS | Backup-log review/6 days and actual restore test/34 days remain distinct with their correct citations. |

## What passed and what the evidence means

- **20/20 expected answer/abstention statuses; 8/8 required abstentions.** No guessed answer appears in an abstention reason.
- **19/20 generated factual claims preserve the required source meaning.** All source keys and edition mappings resolve correctly. The failing case has one correct first claim and one defective second claim.
- **20/20 requested languages.** The bad Ukrainian procedure phrase is a semantic defect within Ukrainian, not a switch to English.
- **28/28 selected excerpts** independently match frozen text bytes, source SHA256, scope and exact edition. All 20 request payloads contain only the selected question/language/task and opaque source/text pairs; expected labels and fixture notes are absent.
- **20 first calls, no automatic retry**, using the existing local Qwen2.5 7B Q4_K_M runtime. The recorded process namespace differs from the host and contains loopback only. Total recorded cohort time: 505.5559 seconds.
- Exact harness receipts record unchanged original source bytes, ordinary save/reopen for all 20 cases and ordinary backup/restore for both cohorts, without extra model calls.

## Receiver composition

Static composition of donor `7ac6ecfae8117b86adb05da9df8b6c996070bf21` with receiver `496d9d2c66a396cf1661ea25552d9a36a916d591` was clean, yielding tree `fa6fb83781b22408ea39447020a678657493a833`. The nine donor production blobs remain exact, and receiver provider/ranking changes remain present. There is one grounded-answer route; the separately owned typed helper is not integrated.

The receiver provider now requires `finish_reason == "stop"` when present. All 20 preserved raw responses have that value and pass the exact receiver pure response validator offline. This establishes the bounded provider-envelope compatibility; it cannot change the independent semantic HOLD.

## Native evidence scope

The companion native artifact (`16295706735`, job `148372260991`) passes 53 event-driven Windows wx checks per locale for menu entry, exact consent/cancel, generated preview, ordinary save/reopen and Stop. Its transport is explicitly `SYNTHETIC_NO_NETWORK`; actual inference is supplied by the separate Qwen artifact. Physical keyboard and NVDA are `NOT_RUN` in this artifact.

## Preservation and next action

- Artifact `16296258809`: `/workspace/scratch/1bc30265d702/research-acceptance/model-7ac6ecfa/grounded-v2-actual-48323526968.zip`; 185872 bytes; SHA256 `97f32b9586e544889c7ec19f55e5c0195840c351c50e71e9a580230fb88e1eb0`.
- Artifact `16295706735`: `/workspace/scratch/1bc30265d702/research-acceptance/model-7ac6ecfa/grounded-v2-native-48323526968.zip`; 5600 bytes; SHA256 `3f06b75a7dcec89ec3a2a4e484e1467b56442ee649aae4516f3d65a1633c7bc5`.
- All individual primary files are inventoried in `/workspace/scratch/1bc30265d702/research-acceptance/model-7ac6ecfa/actual-artifact-inventory.json` and `/workspace/scratch/1bc30265d702/research-acceptance/model-7ac6ecfa/native-artifact-inventory.json`.
- Per-claim source excerpts, exact claims, file identities and all 20 case decisions are in the companion JSON.

The existing core owner handles the generic technical-procedure/comparator correction. Any implementation or prompt change after exposure requires a new independently authored untouched cohort plus regression under the unchanged policy. No production change, new corpus, parallel prompt or new inference was created by this review. This receipt qualifies only exact 7ac and does not accept a later head or whole Plan 6.
