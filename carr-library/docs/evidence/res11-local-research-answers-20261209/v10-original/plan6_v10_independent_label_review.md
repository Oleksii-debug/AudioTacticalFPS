# Plan 6 V10 — independent label review

**Verdict: ACCEPT for the finite frozen labels only.** All 10 cases were reviewed; all 31 expected facts are grounded in the correct supplied source. The 8 answer labels and 2 abstention labels are unambiguous. No corpus, policy or threshold change is proposed.

This review was conducted by `/root/independent_v10_label_review`, a different fresh-context assistant from the author. It is not a human review, a review of generated answers, or final product acceptance.

## Frozen inputs and read scope

Repository: `Oleksii-debug/AudioTacticalFPS`  
Frozen commit: `0899716f6d002a14d36530f63122aae080d25198`  
Corpus: `plan6-independent-research-answers-20261210-v10-oleander`

Only root `AGENTS.md`, the generic acceptance policy, the V10 corpus and its freeze record were read. Every supplied SHA256 was verified. AGENTS and policy were fetched at the exact commit; corpus and freeze were read from the permitted local snapshots and matched the assignment's exact-commit digests. The JSON contains the complete allowed/read manifest, exact source spans, all fact reviews and two unsuccessful local lookup attempts that returned no content.

| Input | UTF-8 bytes | Verified SHA256 |
|---|---:|---|
| `AGENTS.md` | 2,467 | `42169283a241ab4c875fd42f25ac01be911ca16f65cfafba806f2c9d9938ba4e` |
| `plan6_research_answer_acceptance_v1.json` | 2,473 | `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc` |
| `plan6_independent_research_answers_20261210_v10.json` | 19,366 | `35137d3cbbda1b6d304be4423ca6ca2d53bde7ee41de9645e98f5be5f82f8456` |
| `plan6_independent_research_answers_20261210_v10.freeze.json` | 8,389 | `b2522d8fa06525549fbdb3ca17fbfe5b82843c21835119ffca75e7243922559c` |

## Case decisions

| Case | Label decision | Decisive semantic finding |
|---|---|---|
| `p6v10_uk_01_route_windows` | ACCEPT / answer | Plants pair L2 with 07:40–08:10; soil pairs D4 with 09:20–09:50. Four facts cite their own cards. |
| `p6v10_en_02_chamber_readings` | ACCEPT / answer | Moss is 44% at 06:15; Pine is 61% at 06:45. Each is a single humidity observation, not a daily average. |
| `p6v10_uk_03_manual_editions` | ACCEPT / answer | 2024 pairs 12 minutes with 18 days; 2029 pairs 7 minutes with 25 days. All four facts cite the correct edition. |
| `p6v10_en_04_handbook_editions` | ACCEPT / answer | Harbor permits at most 4 cards and retains sealed envelopes 11 days; Hill permits at most 9 and retains them 6 days. Upper bounds are preserved. |
| `p6v10_uk_05_cassette_summary` | ACCEPT / answer | Five facts preserve level placement, 14-minute waiting, seal inspection, immediate journal recording, 9-day recurrence and repeated preparation. |
| `p6v10_en_06_card_scan_summary` | ACCEPT / answer | Six facts preserve marked-edge/blue-stop placement, the 8-minute wait, immediate first-scan code recording, 35 minutes measured from the first scan, unchanged position and the final sleeve move. |
| `p6v10_uk_07_absent_opening` | ACCEPT / abstain | No sources are supplied; an exact exhibition opening date has no evidence. |
| `p6v10_en_08_related_guide_count` | ACCEPT / abstain | Both related sources explicitly omit staffing. Tour/admission times cannot establish a trained-guide count, including zero. |
| `p6v10_uk_09_exact_label` | ACCEPT / answer | The exact label `Омела — ряд 2 / місце 05`, its leading zero and its shelf/place interpretation are directly supported. |
| `p6v10_en_10_scope_tokens` | ACCEPT / answer | Receipts use LARK=checked / REED=awaiting; loans reverse the mapping. Each pair cites its own scoped rules. |

## Limits and scope caution

Required substrings occur in the expected facts, and no forbidden substring conflicts with those facts. Those checks cannot establish meaning, units, correct pairing, timing, procedure completeness or attribution. The unchanged acceptance policy requires a separate review of every actual generated claim. Forbidden examples are not exhaustive, and the frozen substring rules may reject some semantically correct paraphrases or negations; no hidden relaxation was made.

For the cassette case, the initial-inspection passage explicitly contains recording; the repeat passage restates placement and waiting but does not independently restate recording. The labels do not demand an added universal repeat-recording obligation. Added claims about repeat logging need source-entailment scrutiny. This does not invalidate any frozen expected fact or leave the stated question unanswerable.

The absent-evidence cases must abstain without appending a guessed date or staffing count. The exact-label case must include its label in a generated claim; its presence only in a displayed source quote or heading does not satisfy the policy's necessary-claim check.

## Work still unrun

| Scope | Status |
|---|---|
| Candidate inference / runtime quality | **NOT_RUN** |
| Independent review of actual candidate claims | **NOT_RUN** |
| Product source preservation | **NOT_RUN** |
| Product durable save and reopen | **NOT_RUN** |
| Final product acceptance | **NOT_RUN** |

No candidate code, prompts, outputs, earlier cohorts, prior failure history, status register, other reviewer material, branch trees or tests were read. No model was downloaded or invoked. No repository write, corpus edit or policy edit was performed. Review-file readback is only file-integrity verification and is not product save/reopen evidence. Global run ordering outside the isolated inputs was not audited.

Retain the frozen cohort unchanged. The next stage must retain complete first candidate outputs and failures, assess their claims against the exact cited sources, and establish the remaining runtime evidence under the existing policy.
