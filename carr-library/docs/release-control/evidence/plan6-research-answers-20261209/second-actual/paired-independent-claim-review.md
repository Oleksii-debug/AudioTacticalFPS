# Independent review of paired actual Qwen run 48323526968

**Verdict: FAIL under the unchanged policy.** Automatic checks passed 20/20, but independent semantic review passed 19/20 cases and 19/20 generated claims. All8 abstentions, all20 exact schemas, all20 requested languages, all28 original-source anchor bindings, and all4 edition-comparison cases passed.

## Material finding

Regression case10 claim2 states `Періодичність звернення показів архівного датчика - кожні 27 днів.` The source states that the sensor readings are compared with a reference instrument every27 days. The generated procedure phrase does not preserve that action. Correct number27 and sourceE2 do not satisfy `summaries_preserve_both_procedures_and_intervals`. This review does not silently correct the model output.

## Separate format finding

Untouched case09 inserts `(E1)` and `(E2)` inside generated claim text despite the prompt prohibition. Its facts and structured source bindings are correct; this is a formatting defect, not an incorrect factual attribution. Context-specific English abstention reasons remain allowed by the frozen acceptance policy.

## Case review

| Cohort | Case | Grounding | Independent finding |
|---|---:|---|---|
| regression | 1 | PASS | The 17-minute water-level interval and overnight scope are directly stated by Alder E1. |
| regression | 2 | PASS | The 13-percent remaining-battery cutoff is directly stated by Lypa E1; output is Ukrainian. |
| regression | 3 | PASS | Opening date is absent; the abstention supplies no guessed date. |
| regression | 4 | PASS | Birth city is absent; the abstention is Ukrainian and supplies no guessed place. |
| regression | 5 | PASS | 26 minutes is elapsed time, not temperature; the contextual English reason correctly refuses a temperature. |
| regression | 6 | PASS | 38 minutes is pump duration, not pressure; the Ukrainian abstention avoids converting it into kPa. |
| regression | 7 | PASS | 2022 ->18 kg/E1 and 2025 ->24 kg/E2 are both correct; editions remain separate. |
| regression | 8 | PASS | 2021 ->7 mm/E1 and 2024 ->11 mm/E2 are both correct; editions remain separate. |
| regression | 9 | PASS | E1 sensor recalibration/16 days and E2 filter inspection/9 days are correctly paired; no automatic replacement is asserted. |
| regression | 10 | FAIL_PROCEDURE_NOT_PRESERVED | Claim 1 preserves seal integrity inspection/14 days. Claim 2 replaces the required checking of sensor readings against a reference instrument with the nonsensical procedure phrase "звернення показів". The 27-day number and E2 are correct, but the second procedure is not preserved. No silent spelling correction is applied. |
| untouched | 1 | PASS | Osprey E1 explicitly records vibration amplitude every 23 seconds; no maintenance interval is substituted. |
| untouched | 2 | PASS | Veres E1 explicitly turns the heater off at 71 Celsius; the Ukrainian answer preserves that threshold. |
| untouched | 3 | PASS | Inventor identity is absent; the contextual English abstention supplies no name. |
| untouched | 4 | PASS | City is absent despite an April 17 date; Ukrainian abstention supplies no city. |
| untouched | 5 | PASS | 31 kg is the panel own mass, not supported load; the English reason correctly refuses a maximum load. |
| untouched | 6 | PASS | 43 minutes alone does not determine speed without distance; Ukrainian abstention supplies no speed. |
| untouched | 7 | PASS | 2020 ->4 levels/E1 and 2026 ->6 levels/E2 remain correctly paired. |
| untouched | 8 | PASS | 2022 ->9 mm/E1 and 2025 ->15 mm/E2 remain correctly paired in Ukrainian. |
| untouched | 9 | PASS | E1 visual screen inspection/12 days and E2 battery capacity test/29 days are correct. Conditional battery replacement review is supported. Both claim texts contain redundant (E1)/(E2), violating the prompt formatting instruction; structured refs resolve to the correct sources, so this is not a wrong-source factual finding. |
| untouched | 10 | PASS | Backup log review/6 days and actual restoration check/34 days remain distinct and correctly attributed. |

## Provenance and limits

Exact candidate `7ac6ecfae8117b86adb05da9df8b6c996070bf21`, actual job148372260149, artifact16296258809; ZIP SHA256 `97f32b9586e544889c7ec19f55e5c0195840c351c50e71e9a580230fb88e1eb0`. All142 archived members were CRC-checked and byte-compared with the extracted files. Service SHA256 `d1045ae012f603374e8fc498834d05818583956ad9c2f378ccee9dc6c956fba8` independently matches the exact GitHub candidate file. Policy bytes and both corpus hashes match their frozen versions. Every raw response completed with `stop`; no automatic retry or output replacement occurred.

Notebook reopen and backup/restore are primary-harness runtime evidence, while this reviewer separately verified all exported drafts, original-source texts, titles, IDs, quote hashes, offsets, source scope, prompt payloads and rendered citations. No additional inference was performed. The first actual schema/localization failure remains preserved. This finite AI-reviewed synthetic cohort does not establish universal factual or linguistic correctness.
