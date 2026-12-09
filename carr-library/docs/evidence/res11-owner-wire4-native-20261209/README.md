# Canonical grouped wire /4 — bounded native grammar proof

**PASS_SOURCE_STRUCTURAL_ONLY.** Exact canonical source
[`a26b7887611bc7c56df898ca7ec881c2ed048d55`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/a26b7887611bc7c56df898ca7ec881c2ed048d55)
produced the expected native b6000 and parser decision for **68/68 synthetic
cases**: 17 structural variants across English/Ukrainian and answer/summary.
There were 32 accepts, 36 rejections, and no native stderr.

This verifies the grouped schema itself, separately from the superseded
missing-only-list donor. It uses no model, provider transport, corpus fixtures,
or new qualification cohort. It does not establish factual answer quality.
**D12-B and the whole Plan 6 remain IN_PROGRESS.**

## Exact source and runtime

| Binding | Identity |
| --- | --- |
| Canonical source commit | `a26b7887611bc7c56df898ca7ec881c2ed048d55` |
| Source tree | `1b5108f4f1456e8392b1c4463f7061334bc50b28` |
| `local_answers.py` blob | `ebf954cf0e535ad835e798e203794ac0bfa25323` |
| Wire | `carr-research-draft/4`, `grouped_source_span_ids` |
| llama.cpp source | b6000, `4762ad7316dcdec20016ab5985fb46a27902204d` |
| Official runtime ZIP SHA-256 | `66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5` |
| Materialized native input SHA-256 | `715d42f691f55d6dbf34533db237d29669d4ffe9f34bf711edabe8447176926f` |

`source-binding.json` records exact runtime source, both schema hashes and all
four locale/mode prompt hashes. `receipt.json` records the source/test/campaign
blob identities, pinned converter, library and driver hashes, raw evidence
hashes, and native command. The source/test/campaign identities do not claim
that the existing test suites were run again.

The coordinator separately verified that later head
`d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2` has the same runtime blob. This
identifies the same grammar implementation only; this receipt does not assess
that entire candidate, other files, UI, or model quality.

## Matrix and result

Every row below ran in all four locale/mode contexts. Each raw case has a
unique ID; mode contexts use their separately hashed actual prompt while
sharing the same locale-specific response schema. These are structural test
variants, not 68 independently authored factual qualification examples.

| Structural variant | Native grammar and canonical parser |
| --- | --- |
| Supported answer from one source | Accept |
| Supported answer with joint-source evidence in one part | Accept |
| Abstention with only a missing item (`sufficient=false`) | Accept |
| Supported part plus a separate missing part | Accept |
| Several missing parts, including the required missing item | Accept |
| All-true abstention with `missing=null` | Reject |
| Abstention whose missing item is marked true | Reject |
| Answer containing a missing false item | Reject |
| Answer with a false supported part | Reject |
| Answer with exactly eight parts | Accept |
| Answer with nine parts | Reject |
| Abstention with seven parts plus one missing item | Accept |
| Abstention with eight parts plus one missing item | Reject |
| Abstention with eight missing parts in total | Accept |
| Answer with zero parts | Reject |
| Answer binding another source's span to its stated source | Reject |
| Missing item binding another source's span to its stated source | Reject |

The result confirms that the canonical grouped design permits supported parts
alongside missing evidence, excludes the contradictory all-true abstention,
binds span choices to their source, and preserves the total eight-item bound.
No concrete native incompatibility was observed in this bounded matrix.
Duplicate/semantic/quality coverage beyond this matrix is not inferred.

## Raw evidence and reproduction

- `schemas.json`: the two exact response schemas, keyed by their canonical
  SHA-256. The schema is not repeated in each committed case.
- `cases.jsonl`: all 68 raw document strings, schema hashes, unique IDs and
  expected native/parser decisions.
- `native-results.jsonl`, `native-stderr.log`: direct native validator output.
- `parser-results.jsonl`: canonical `_parse` decisions and rejection reasons.
- `prepare_native_cases.py`: exact-source loader and bounded synthetic matrix.
- `validate_schema.cpp`, `build_native_proof.sh`: model-free native validator
  and reproducible build against the pinned source/runtime.
- `source-binding.json`, `receipt.json`: exact identities, hashes and limits.

The native driver is the already verified b6000 character-level validator.
It uses the exact pinned C++ JSON-schema converter and official `libllama.so`,
consumes the complete UTF-8 output, and requires a completed grammar stack.
No vocab or model is loaded. Parser and grammar checks are independent of any
model response and do not rewrite or retry outputs.

With the project's Python environment, the exact a26b commit available in
the repository, the pinned llama.cpp checkout and official runtime extracted,
run from `carr-library`:

```bash
proof=docs/evidence/res11-owner-wire4-native-20261209
bash "$proof/build_native_proof.sh" /path/to/llama-source /path/to/runtime/build/bin /path/to/native-output
PYTHONPATH=src:. python "$proof/prepare_native_cases.py" .. /path/to/native-output
/path/to/native-output/validate_schema /path/to/native-output/native-input.json
```

The helper materializes the full native input from the exact schemas and
synthetic cases. Its retained hash above binds the actual executed input;
the large repeated-schema input need not be committed.

## Relationship to prior evidence

The previous donor's **189 tests and 206 native checks were not repeated or
transferred**. Its 16 frozen evidence files remain unchanged. The immutable
[integration note](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/14921b986b03a0b6f9aa9de33ad1fa5bf3ecb1fb/carr-library/docs/evidence/res11-abstention-schema-20261209/INTEGRATION_STATUS.md)
records that donor as supplemental source evidence and a superseded variant.

This new receipt closes only the concrete missing native-grammar check for
the canonical grouped source. The historical first70 failures, their 58/70
automatic result, independent quality obligations, old-consent transitions,
and historical-abstention backup/restore review findings retain their own
status. There is **no new model-quality PASS or plan-completion claim**.
