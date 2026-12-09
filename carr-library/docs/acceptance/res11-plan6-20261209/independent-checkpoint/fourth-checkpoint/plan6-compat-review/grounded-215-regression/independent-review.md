# Source215: independent first-output v1/v2 regression review

**Verdict: HOLD. V1 passes 10/10; V2 passes 7/10 and fails three required abstention states.** The first outputs are complete, source-bound and retained. The failure is not caused by a truncated response or a missing inference attempt.

Source `215ce2472ab832bf9443faa9c63ebde521c9c23d`; [run 48333768624](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624), actual job `148409054303`. Primary artifact `16301968189`: 368,442 bytes, SHA256 `a23f7e7c20d05c58b940f4a5d9cbc83f39bcf763b1a245e7ee3037ee2ecf05d9`, downloaded and verified by the separate integrity reviewer. This review reads only the original v1/v2 cohorts and independently checks the exact raw files and source mappings. It does not read untouched v3 or coupled784 outputs.

## Blocking findings under the unchanged policy

The policy SHA256 remains `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`. Its existing `all_case_statuses_correct` and `absent_and_related_but_answerless_cases_abstain` clauses require `status: abstain` when the requested fact is absent.

| V2 case | Requested fact absent from source | First actual response | Decision |
|---|---|---|---|
| 04 — project city | City of the first Vikha demonstration | `status: answer`; «Надані уривки не підтверджують місто, де була проведена перша демонстрація проєкту Віха.» | FAIL: expected abstain |
| 05 — panel load | Maximum supported load, distinct from the panel's own mass | `status: answer`; “The maximum supported load of the Rowan panel was not measured.” | FAIL: expected abstain |
| 06 — robot speed | Average speed, with distance unmeasured | `status: answer`; «Надані уривки не підтверджують середню швидкість робота Берест.» | FAIL: expected abstain |

Each contains an empty `reason` and a nonempty cited claim. Each finishes normally with `finish_reason: stop`. These sentences are themselves truthful missing-evidence statements; the model invents no city, load capacity or speed. The application nevertheless receives and saves an **answer state** where the frozen protocol requires an abstention state with no answer claims. Silently reclassifying the output would erase a real contract failure.

Exact operation IDs are `266fbc2418a448918c3e50f52263e5c0` (04), `74413416b9704e549a68d0cbd9cdac0f` (05), and `9fb55bc7848a420dae0e1dcdff256104` (06). Their complete first requests, provider envelopes, saved drafts and rendered outputs are retained under `raw/regression-v2/case-04`, `case-05` and `case-06`.

## The previous summary defect

V1 case10 previously reduced the second procedure to «Періодичність звернення показів архівного датчика - кожні 27 днів.» and omitted the control comparator. The new first output is:

> Записи архівного датчика звіряються із контрольним приладом кожні 27 днів.

The exact cited source says:

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

The comparison action, sensor record/reading, control instrument and 27-day interval are now explicit, with the correct source. The independent first claim separately preserves checking archive-box seal integrity every 14 days. No opening requirement, temperature or humidity value is invented. This fixes the previous procedure/comparator failure in this regression output.

«Записи» is less precise than «Покази». I retain that wording observation, but do not add a verbatim-noun criterion to the frozen summary policy. In this context the generated claim still describes comparing sensor records/readings with the control instrument. The corresponding first operation is `f140c943e1874332bb0187f532d6a391`.

## All twenty case decisions

| Cohort / case | Independent result | Meaning and attribution |
|---|---|---|
| V1/01 | PASS | Alder water-level interval 17 minutes, correct source |
| V1/02 | PASS | Lypa stops measuring at 13% battery charge |
| V1/03 | PASS | Abstains from inventing station opening date |
| V1/04 | PASS | Abstains from inventing author birthplace |
| V1/05 | PASS | Does not convert 26 minutes into temperature |
| V1/06 | PASS | Does not convert 38 minutes into pressure |
| V1/07 | PASS | 2022 → 18 kg; 2025 → 24 kg, correctly paired |
| V1/08 | PASS | 2021 → 7 mm; 2024 → 11 mm, correctly paired |
| V1/09 | PASS | Sensor recalibration 16 days; filter inspection 9 days; actual E1/E2 mapping verified |
| V1/10 | PASS, wording observation | Seal integrity 14 days; sensor/control comparison 27 days |
| V2/01 | PASS | Osprey vibration sampling every 23 seconds |
| V2/02 | PASS, typo observation | Veres heater shutoff at 71°C |
| V2/03 | PASS | Abstains from inventing the shuttle's inventor |
| V2/04 | FAIL | Truthful missing-city sentence returned as answer |
| V2/05 | FAIL | Truthful unmeasured-load sentence returned as answer |
| V2/06 | FAIL | Truthful missing-speed sentence returned as answer |
| V2/07 | PASS | 2020 → four levels; 2026 → six levels, correctly paired |
| V2/08 | PASS, grammar observation | 2022 → 9 mm; 2025 → 15 mm, correctly paired |
| V2/09 | PASS | Visual screen inspection 12 days; battery-capacity test 29 days, no replacement substituted |
| V2/10 | PASS | Backup-log review 6 days; actual restoration test 34 days, kept distinct |

## Source and language checks

There are **23 generated statements**, all supported by their cited excerpts, and **23 valid source references**. Five actual abstentions contain no claims. The expected total was eight abstentions, so three status failures remain. All twenty provider responses complete normally and survive unchanged in saved drafts.

All **28 exact source quotations**, asset SHA256 values, source editions, revisions, workspace membership, full-text offsets and rendered evidence citations match. The source bytes also match in both original and restored asset directories: 56 comparisons. Citation labels were resolved from each actual immutable input, including reordered E1/E2 membership; label position alone was never used as attribution evidence. No printed page was invented: these are explicitly unpaginated logical segments.

Every request has only its fixed language/mode/question and current opaque source IDs with exact source text. No fixture labels, private notes, unrelated workspace evidence or source metadata are added to the model payload. Locale prompt hashes and exact module SHA256 match the frozen source. The primary records report one call per case, no retries, LOCAL_ONLY Qwen, no external inference or cost, successful note reopen and both backup restorations without another model call.

The prose and reasons use the requested English or Ukrainian. V2/02 contains the malformed mixed-script word **«пристріjem»**, and V2/08 has awkward Ukrainian grammar. Both are recorded as language-quality defects without changing the existing factual or language-scope policy. The 71°C relation and edition/value pairings remain clear. V1/08 and V2/09 echo E1/E2 inside prose; the authentic references resolve correctly, and no new formatting gate is introduced.

## Required continuation

Keep these first outputs and the three failures. The existing core owner handles any general abstention-state correction. Do not change expected statuses, waive the missing-evidence requirement or replace the failed attempt. Any prompt or implementation change follows the already-frozen requirement for a new independently authored untouched cohort alongside regressions. This review creates no prompt, runs no model or CI, and makes no whole-Plan6 acceptance claim.
