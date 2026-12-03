# RES-09 — приймання експерименту MADLAD (2026-12-03)

DONE — виконання діагностичного експерименту та незалежна звірка отриманого ZIP. FAIL — гіпотеза, що зміна лише beam_size усуне зафіксовані суттєві помилки. Професійне людське приймання NOT_RUN. Не змінювати production beam_size на підставі цього експерименту.

- Run [47076692472](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47076692472), job 144149675580, completed SUCCESS, tested commit `71fdb5850d7b041c8a747ba288dc4e1f6f7ef4ca`. Donor PR #1601.
- [Original evidence artifact 15710358493](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47076692472/artifacts/15710358493), 30117 bytes, independently downloaded SHA-256 `02b13001826ad414ad2d1df829b7af48d965f5b94e9ea815b215d2b49a06567f` equals Actions digest. ZIP CRC PASS; tested-commit matches. Historical input archive `ea96d3c0febc1fa9c2b3482512f31f2861ed02e88355aba2a41ef97fb832d815`. Five model manifest entries identical before/after; workflow verified actual model files. Independent review did not download weights.
- Actual workflow: 8 component tests PASS (0.02s); 56 EXECUTED rows, exactly 14 cases x 4 beams. Independent read-only audit recalculated all 112 source/output UTF-8 SHA-256 values; direction, case-beam uniqueness, token counts, source invariance and finite timings checked. Local audit 17 PASS (0.08s), including 15 row mutations and ZIP tampering. No new model execution in this review.
- Eight cases have byte-identical output across all four beams. Relative to beam 2, changed outputs: beam 1 = 5, beam 4 = 2, beam 8 = 4. Total recorded inference times (not hardware benchmark): beam 2 28.113 s; beam 1 22.949 s; beam 4 29.546 s; beam 8 33.961 s.

## Review of every case across all four beams

AI bilingual review, not professional human review. Categories are case-specific observations; no population accuracy estimate. This set was selected from historical failures and controls, not an independent holdout.

| Case | Observation |
|---|---|
| en-uk/Q002/1 | All beams: "не були зачинені" conflates unlocked with not closed. |
| en-uk/Q027/1 | All beams: present "читає" instead of past "read"; beam 8 changes only phrasing. |
| en-uk/Q032/1 | All four produce Russian "Сначала проверь источник." instead of Ukrainian. |
| en-uk/Q032/2 | Beam 1 improves imperative agreement: "створіть ... збережіть"; other beams use infinitives. |
| en-uk/Q003/1 | All four correctly distinguish light (illumination) and light (weight). |
| en-uk/Q018/1 | All four need technical terminology review: "відповідь", "приглушення" instead of more precise "відгук", "демпфування". Beam 1 changes punctuation and verb, not terminology. |
| uk-en/Q001/1 | Beam 1/8 correct location "in the bank" vs beam 2/4 "to the bank"; all translate Олена as Elena instead of retaining Ukrainian identity Olena. |
| uk-en/Q011/1 | All beams: Nicholas for Микола; Kiev instead of Kyiv; date and Lviv retained. |
| uk-en/Q012/1 | All beams: Peter for Петро; Irina for Ірина. Pronoun/possession retained. |
| uk-en/Q018/1 | All beams: "echo" instead of technical "response"; damping retained. |
| uk-en/Q002/1 | All beams preserve lock/castle and unlocked distinction. |
| uk-en/Q003/1 | All beams: plural lights instead of singular light; two senses retained. |
| en-uk/quote | All beams generate Russian. Beam 1 additionally invents causal meaning ("означает, что"). Other variants have quote/punctuation issues. |
| en-uk/long-extract | Beam 1 regresses "sample" to "Збірка"; 2/4/8 retain "Вибірка". All render consistent as "незмінним"; context-specific terminology review still required. This is only an extract, not a long-document acceptance run. |

## Disposition
Retain baseline beam 2 for now; this is a conservative no-change decision, not a qualification of beam 2. Two entire Russian outputs persist at every beam width (8 of 56 evaluations). Name identity and scientific sense errors persist. Beam 1 fixes some wording but introduces a new semantic regression in this set. Neither increased beam width nor greedy decoding alone is sufficient.

Next independent experiment: vary source segment context while retaining exact source and target tags; compare both frozen failures and unseen controls with a predeclared rubric. Do not silently substitute a translation, automatically rewrite source language, or claim professional quality. Current production adapter, native Windows/NVDA, provider billing and distribution rights are not accepted by this diagnostic.
