# Research wire/5 source candidate

This is a representation correction and a source-validation receipt. It is not
an actual-model quality PASS and does not close Plan6.

The production base is public `d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2`.
Only `src/carr_library/research/local_answers.py` changes in the production tree.
The existing wire/4 campaign, its frozen datasets, policy, workflow, original
requests and responses are unchanged. A new protocol must bind this new source
explicitly before any successor qualification.

## Observed mechanism and narrow correction

The frozen typed provider serializer sorts JSON keys recursively. Its canonical
wire/4 response schema therefore places `assessment.missing` before
`assessment.parts`, despite the source construction order. The official
llama.cpp b6000 server converter iterates required object properties in their
serialized order. In that grammar, choosing `missing:null` commits to the
answer branch: the remaining assessment items must be sufficient and status
must be answer. Abstention remains legal before that choice. This establishes
the mechanical consequence of the early choice, not why a model chose null or
whether a different representation will produce correct answers.

Wire/5 renames that internal list to `assessment.checks`, so canonical key order
places the factual checklist before `missing`. It keeps the same two branches:
one to eight true checks and null missing for an answer; zero to seven checks
and one false missing item for abstention. The total limit remains eight.

Each wire/5 claim contains only prose and one-based `covers` indices. The parser
authenticates every assessment source and exact span, validates distinct integer
coverage indices and full checklist coverage, then derives each claim's unique
source union in original selected-source order. The removed model-generated
claim evidence array was redundant with that union. Supplying it as an extra
field now rejects the response; the parser never repairs it. Stored drafts still
use `carr-research-draft/1` with explicit application-derived source references.

All product limits, source-span construction, request approval/fingerprints,
global canonical serialization, model/runtime, abstention rules and semantic
acceptance policy are unchanged. Prompt edits name the new fields and explain
application-derived claim references; they add no case-specific rules.

## Primary converter evidence

The official b6000 tag resolves to
`4762ad7316dcdec20016ab5985fb46a27902204d`:

- [Server JSON schema converter](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/common/json-schema-to-grammar.cpp): `ordered_json` and required-property iteration preserve serialized property order.
- [Official Python converter](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/examples/json_schema_to_grammar.py): SHA-256 `a97eb7f567de7eff8e3a9ba682274bbae300fcdd74cd898da33e82abd07b58c1`; used with default property ordering, no reference fetches and no modifications.
- [Server request handling](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/tools/server/utils.hpp) and [chat grammar handling](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/common/chat.cpp) carry the supplied ordered schema to that converter.

`converter-validation.json` records actual canonical typed schemas from the
frozen wire/4 implementation and this candidate, using synthetic input only.
The input budget is 24,000 bytes for both the one-source and 32-source checks.

| Shape | Wire/4 schema bytes / rules | Wire/5 schema bytes / rules |
| --- | ---: | ---: |
| One source, 63 spans | 4,455 / 83 | 4,353 / 80 |
| 32 sources, 64 spans | 26,182 / 641 | 25,902 / 638 |

Both wire/5 branches emit `checks` before `missing`. The schema limit remains
65,536 bytes and the output budget remains 1,536 tokens. Generated wire/5 schema
and grammar files are preserved alongside the converter receipt. To reproduce a
grammar with an unmodified official converter checked against the hash above:

```sh
python /path/to/official-b6000-json-schema-to-grammar.py synthetic-32-sources-wire5.schema.json > reproduced.gbnf
sha256sum reproduced.gbnf
```

Expected SHA-256:
`ccebe253cc0af1a4f00f251bae9495c27dfad214a666635907bcfce7dc09c93b`.
This is converter validation, not a server inference or model-quality result.

## Source validation and explicit remaining gates

`source-validation.json` records the exact source/test hashes, command, every
module result and the original full log hash. `source-tests-first.txt.gz` losslessly preserves
the first complete run without replacing failed output.

- The directly affected provider schema, provider capability, local answer and
  qualification suites passed: **233 tests, zero failures or skips**.
- The full existing 22-module gate ran **734 tests: 692 passed, 42 failed, zero
  skipped**. Twenty modules passed completely. This is not a full-gate PASS.
- The historical wire/4 campaign suite passed 64 tests and failed 41. Its auditor
  deliberately requires wire/4 and reconstructs the exact typed request with
  the bound product implementation. Wire/5 correctly fails that old binding.
  The old campaign and its tests remain unchanged; a successor protocol and
  its complete gate must be prepared after public source freeze.
- One existing backup/reading-state PDF test failed before extraction with
  `ResourceTimeout`: the shared broker could not reserve its unchanged 1 GiB
  disk requirement; the host had 666 MiB free. The other 53 tests in that module
  passed. The limit was not relaxed and this first failure is retained.
- The native smoke fixture was adapted to wire/5. Windows-native execution on
  this candidate is **NOT_RUN** locally and remains a required successor gate.
- Actual target-model calls from this source correction: **zero**. Prior
  wire/4 first failures retain their original status. Independent post-freeze
  holdout authoring, review and first inference remain separate requirements.

Existing regression coverage still rejects forged or repeated sources/spans,
unknown fields, absent or duplicate coverage, boolean/string/out-of-range
indices, status/sufficiency disagreement and omitted requested components.
New regressions inspect canonical provider field order, reject even authentic
redundant claim evidence, verify overlapping source unions and selected-source
order, and reject an unknown assessment source. Existing save/reopen/restore
tests continue to exercise unchanged stored schema/1.
