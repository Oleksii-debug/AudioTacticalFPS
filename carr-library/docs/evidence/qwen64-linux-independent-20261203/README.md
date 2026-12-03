# Actual Qwen64 Linux outputs: independent text review

The completed Linux run [47060104286](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47060104286), job 144093176737, passed its application/transport checks. Its actual translations contain material meaning errors. This exact model/profile is **not accepted for professional linguistic quality**.

Controller `ef1539b9847b812a84c30269c926474c632182c7` executed product `aed97772a227c4b3132bde36b2f9b37557f462da`. This is separate from the still-uncollected Windows64 run 47070897675 on product `6fffac9488b806f1e889b31e018329f4ae497736`.

## Primary evidence and exact derivation

- `original-job.log` is the complete decoded original job log, including timestamps and original CRLF. It is 105,818 UTF-8 bytes, SHA-256 `310df4a8e0de641ae397516b9352f4a0ee76543049dc8077bdd91500956b64c4`.
- `quality-pairs.from-job-log.jsonl` preserves the exact JSON substrings from the 64 `PUBLIC_QUALITY_PAIR` lines with `probe=frozen-64`, removing only the log timestamp/marker and replacing line delimiters with LF. The two preliminary one-case probes are excluded. No output string is edited.
- Every Q001–Q032 occurs once in each direction. All 128 source/output SHA-256 values were independently recomputed and match the logged fields. All source texts, reference translations, checklists, source hashes and paragraph counts match the existing frozen64 corpus.
- `independent-text-review.json` records an independent AI reading of every actual output. It does not overwrite the original runner's `semantic_review=NOT_RUN` or `fluency_review=NOT_RUN` fields. Human bilingual review remains NOT_RUN.
- `identity-comparison.json` records exact source/runtime identities and evidence limits. The artifact ZIP was not independently read or hashed: its 230,171-byte size and SHA-256 are explicitly GitHub metadata, not a claimed local verification.

## What the 64 outputs show

All outputs are present, declared exact identifiers are retained, and paragraph counts match. These mechanical properties do not establish meaning.

The AI triage is descriptive, not an accuracy score or a new threshold:

| Direction | Material meaning errors | Editorial/ambiguity review | No obvious material defect found |
| --- | ---: | ---: | ---: |
| English → Ukrainian | 10 | 12 | 10 |
| Ukrainian → English | 5 | 4 | 23 |

Clear examples from the original logged text:

| Case | Source meaning | Actual output problem |
| --- | --- | --- |
| EN→UK Q004 | A mechanical spring broke in spring, not winter. | `Зимою літо не приходить, але весною.` omits the mechanical event and invents a seasons proposition. |
| EN→UK Q008 | At least five files must remain unchanged. | `Байда п'ять файлів залишаться незмінними.` loses the lower bound and obligation. |
| EN→UK Q018 | Damping reduces the response. | Damping becomes `затримка` (delay). |
| EN→UK Q027 | The narrator read the quotation aloud. | The narrator becomes `Наркотик` (a narcotic). |
| UK→EN Q004 | The spring broke in spring. | The event moves to `the fall`. |
| UK→EN Q028 | Cranes near a construction site. | The machines become `faucets`. |
| UK→EN Q029 | Cranes flew over a wetland. | The birds become `Crane flies`, which are insects. |

Other findings cover lost lock/closed-state distinctions, pause/termination ambiguity, changed scientific propositions and corrupted speaker attribution. Ukrainian output also contains Russian `дверь`/`четверг`, malformed words and mixed-script `Potім`. The review checks all cases for numbers, signs, dates, identifiers, omissions, additions, tense, modality and terminology; it does not rely on an alphabet-only language detector.

Ambiguous cases remain explicit. UK→EN Q012's `sample` for `примірник` and Q022's untranslated quoted `чернетка` are editorial reviews, not declared wholesale meaning failures solely because they differ from one reference. Valid decimal comma/point changes and ordinary paraphrases are accepted.

## Comparability with the pending Windows64 and old MADLAD evidence

The translation provider, service, state, structure, transport providers and runtime probe are byte-identical between tested `aed977` and frozen `6fff`. The quality helper changes only standalone-identifier counting boundaries, not corpus input or prompts. Within `LibraryApp`, the only method-level difference is the added ISBN lookup; the separate top-level maintenance-opening helper also differs. Whole product equivalence is not asserted.

Both Qwen GGUF hashes and revision `293ca9a10157b0e5fc5cb32af8b636a88bede891` match the frozen profile. The Linux b6000 binary is a separately pinned platform archive. Windows results are not inferred from Linux; the HTTP API does not attest weight identity.

The old MADLAD64 record is not an accepted automatic fallback. It preserved some sentences that Qwen corrupts, while it had its own changed tense/names, Russian paragraph and damaged QX-17. Qwen preserves QX-17 and some names/technical terms better in this sample but introduces other material errors. These observations do not justify an overall model ranking or a success percentage.

No production code, corpus, prompt, reference, quality threshold or CI receiver changes in this evidence commit. A future correction must be general, retain this corpus unchanged, and be separately qualified; no case-specific substitutions are warranted.
