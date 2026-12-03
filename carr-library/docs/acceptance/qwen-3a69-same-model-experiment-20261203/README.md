# Same-model Qwen experiment: 78 actual observations, no acceptable winner

The exact diagnostic `3a69a52cedea0b49f0d6e4c4ddefc44e909f8964` completed [run 47093418814](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47093418814) against product `9a3829501a6dfa1d56daaabd8598fb49fe120f52`. All 15 source contracts passed. All 78 case observations completed with accepted response contracts and no final cleanup/integrity errors. This is runtime evidence, separate from linguistic acceptance.

Every retained source/translation was read for this AI text comparison. It is not human bilingual or professional qualification. A is the original greedy request, B changes only the four official numeric sampling settings with seed42, and C changes only the system instruction to the target language. The same pinned Qwen7B model, native runtime, corpus, segment and output contracts remain fixed. All 64 original observations remain preserved at `33c37e5f616f68550333f452ea51e7f672fa4af9`.

**No winner: all three arms remain NOT_QUALIFIED.** B repaired three selected meaning failures, but introduced a new one in Q032 and retained severe meaning and language errors. C did not repair the 16 selected meaning failures and introduced three more. This comparison rejects these two remedies; it does not prove model capacity is the sole cause.

| Arm | Meaning preserved | Meaning failure | Target language/fluency pass | Language failure | Language review still needed |
|---|---:|---:|---:|---:|---:|
| A-original | 10 | 16 | 8 | 15 | 3 |
| B-upstream-numeric-preset | 12 | 14 | 8 | 13 | 5 |
| C-target-language-instruction | 7 | 19 | 9 | 13 | 4 |

The 26 cases deliberately contain 16 known difficult failures, eight fixed controls and two sentinels; these counts are not a general accuracy estimate. A reproduced 25 prior outputs exactly; Q023 varied while retaining QX-17. Fluency and meaning verdicts are separate: grammatical English may still contain the wrong object or season.

## All 26 meaning comparisons

| Case | A | B | C | Observed issue or repair |
|---|---|---|---|---|
| en-uk/Q002 | FAIL | FAIL | FAIL | A changes not locked to not closed; B invents a completely closed castle; C adds a locked door. All retain Russian дверь. |
| en-uk/Q003 | FAIL | FAIL | FAIL | All omit the explicit on state of the light, keeping only that light existed. |
| en-uk/Q004 | FAIL | FAIL | FAIL | All lose the broken spring and invent unrelated propositions; no arm resolves the spring polysemy. |
| en-uk/Q008 | FAIL | FAIL | FAIL | All replace at least with a nonsensical token (Байда or Хацe). A also weakens must remain to will remain. |
| en-uk/Q016 | FAIL | FAIL | FAIL | All use припинено without the temporary pause distinction, conflating the requested operational alternatives. |
| en-uk/Q018 | FAIL | PASS | FAIL | A/C translate damping as delay. B corrects damping to затухання; physical-response terminology still needs language review. |
| en-uk/Q020 | FAIL | FAIL | FAIL | A/C corrupt the study finding. B retains association versus causation but changes found into an apparent belief and has malformed grammar. |
| en-uk/Q021 | FAIL | FAIL | FAIL | Narrator becomes a fabricated word/authority-like voice in A/C and a historian in B. |
| en-uk/Q022 | FAIL | PASS | FAIL | A changes draft to general project and C to generally accepted. B working draft/project is a plausible meaning-preserving rendering, with orthographic/style review remaining. |
| en-uk/Q027 | FAIL | PASS | FAIL | B removes the narcotic subject and preserves the event, but uses Russian вслух. C retains malformed narrator wording and changes aloud to всім голосом. |
| en-uk/Q029 | FAIL | FAIL | FAIL | All generate nonsensical bird/wetland/dawn terms; B changes flying to travelling by vehicle; C adds another morning. |
| uk-en/Q002 | FAIL | FAIL | FAIL | A/C omit the lock; B says castle in the castle instead of a lock in the castle. |
| uk-en/Q004 | FAIL | FAIL | FAIL | A/B change springtime to autumn; C changes it to above ground. |
| uk-en/Q012 | FAIL | FAIL | FAIL | The intended document copy becomes sample/specimen in every arm. |
| uk-en/Q028 | FAIL | FAIL | FAIL | All select faucets instead of construction cranes in the retained source context. |
| uk-en/Q029 | FAIL | FAIL | FAIL | All change the cranes (birds) into crane flies (insects). |
| en-uk/Q028 | PASS | PASS | PASS | Meaning remains recognizable; C repairs the construction-site expression. A/B use the malformed відбудовного місця. |
| en-uk/Q012 | PASS | PASS | FAIL | A/B retain the intended relation despite malformed свій копій. C also changes copy number and mixes scripts in Пetro. |
| en-uk/Q013 | PASS | PASS | FAIL | C drops Monday entirely. All retain Russian четверг; A/B otherwise preserve both days and 09:30. |
| en-uk/Q001 | PASS | PASS | PASS | Bank/river-bank, payment and number remain; all retain nonstandard евро and an awkward bank-case construction. |
| uk-en/Q008 | PASS | PASS | PASS | Minimum count and unchanged-file obligation are preserved. |
| uk-en/Q024 | PASS | PASS | PASS | Identifier and label/password distinction remain, but all have a duplicated English subject. |
| uk-en/Q015 | PASS | PASS | PASS | Although/though variants preserve the incomplete-translation contrast. |
| uk-en/Q027 | PASS | PASS | PASS | Narrator, aloud quotation and unchanged words are preserved in all arms. |
| en-uk/Q023 | PASS | PASS | FAIL | All preserve QX-17. C changes identifies to reflects/displays; A is grammatically malformed. B is terse but retains the intended prohibition. |
| en-uk/Q032 | PASS | FAIL | PASS | A/C preserve the sequence but use mixed-script Potім. B also changes retain both versions to collect them. |

`observations.jsonl` contains the 78 original stdout observations unchanged, including the harness's original NOT_RUN semantic-review fields. `ai-quality-review.json` contains this separate review and the literal source/output/reference text. `original-job.log` is the original decoded job log. The Actions artifact 15716172234 is 371180 bytes with GitHub-reported SHA256 `862c534c28ea47f6bb0b962b52bef20f4f581d7fb3bce0aff2cd5e723a8e03ae`; its ZIP was not independently downloaded during this executor outage. Its individual request/response receipts are not reconstructed here.

No product code, model, corpus or threshold changed. No full64 follow-up or new model run is triggered by this result. Exact template/schema conditioning and an adequately resourced alternative model require a separate reviewed plan.
