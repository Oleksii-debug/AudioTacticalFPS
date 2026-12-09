# RES-11 wire/4 — actual b6000 grammar proof

## Scope and exact source

This evidence qualifies structural decoding for the already frozen source
`a26b7887611bc7c56df898ca7ec881c2ed048d55`, service SHA-256
`4ffadb52d8f9aa33111e241b09f002d98e2cb9c046c0c03c2c6c4b13aff12e85`.
It changes no product source, parser, prompt, campaign, corpus, label or bound.
The subsequent `d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2` campaign commit has the
same service blob; this receipt is bound to the immutable source freeze itself.
No v8 cohort file was opened, no model was invoked and no workflow was launched.

The native helper compiles the **unaltered actual C++ schema converter, grammar
parser and character matcher** from clean official llama.cpp b6000 commit
`4762ad7316dcdec20016ab5985fb46a27902204d`. It loads neither a vocabulary nor
weights. An independent JSON Schema validator and the frozen application parser
also evaluate every generated case. All facts and strings are generic synthetic
fixtures, unrelated to qualification cohorts.

## Recorded result

**PASS: 13,656 distinct synthetic inputs**, each checked by the actual native
grammar, JSON Schema and application parser against its declared outcome.
The stage counts overlap and must not be added together or to product-suite counts.

| Group, in each of EN and UK | Cases per locale | Result |
| --- | ---: | --- |
| Every Boolean combination for 1–9 assessed items, both statuses, plus empty assessments | 2,046 | All declared outcomes match |
| Malformed wire controls and explicit parser-only guards | 20 | All declared outcomes match |
| 32 valid and 3 invalid source IDs crossed with 64 actual and 4 invalid span IDs, both statuses, plus full 32-source positive controls | 4,762 | All declared outcomes match |

Every all-true abstention in the exhaustive set is rejected. Every nine-item
assessment is rejected. Eight-item answers remain valid when all parts are
sufficient. Eight-item abstentions retain at most seven other parts and one
genuinely insufficient `missing` item. Supported parts can remain `true`; no
supported part is relabelled to manufacture an abstention.

The source/span matrix rejects borrowed and unknown span bindings in the native
grammar itself. It also accepts both positive controls that bind all 32 sources
and all 64 spans. Its maximum emitted JSON schema is **26,218 bytes**, within the
unchanged **65,536-byte** provider cap. The maximum-source fixture uses the
existing 24,000-byte selected-text budget. It is a structural fixture derived
from an original source object, not a separately authenticated or persisted
32-source selection.

There are four intentionally grammar-valid/parser-invalid cases: missing claim
coverage and missing citation from a jointly assessed source, in each locale.
Their recorded parser refusals confirm the existing division of responsibility.
The schema does not claim semantic correctness, complete question coverage or
all parser constraints. The separately owned reordered-span identity correction
in #3748 is neither changed nor qualified here.

`native-proof.json` records exact source and upstream hashes, executable/harness
fingerprints, each schema and native decision-output hash, counts and limitations.
`proof.log` is the complete successful stdout. `build.log` records the successful
isolated native-helper build. Executable fingerprints identify this build;
byte-identical executables across build locations or compilers are not claimed.

## Reproduce

Use this evidence-only descendant or the exact source freeze, plus a clean
checkout of the pinned official llama.cpp commit. Keep compiler outputs outside
that checkout. Use Python 3.12 with the existing source dependencies and
`jsonschema`; `environment.json` records the actual environment. Import the
application directly from source. A sparse checkout must include both
`carr-library/src` and `carr-library/bootstrap`.

From the repository root:

```bash
RESONANCE_REPO="$(pwd)"
RESONANCE_PROOF_DIR="$RESONANCE_REPO/carr-library/docs/evidence/res11-wire4-native-proof-20261209"
RESONANCE_LLAMA_SOURCE="/path/to/clean/llama-b6000"
RESONANCE_PROOF_OUTPUT="/path/to/separate/proof-output"

python -B "$RESONANCE_PROOF_DIR/build_native_probe.py" \
  --upstream "$RESONANCE_LLAMA_SOURCE" \
  --output-directory "$RESONANCE_PROOF_OUTPUT"

python -B "$RESONANCE_PROOF_DIR/prove_wire4.py" \
  --repository "$RESONANCE_REPO" \
  --upstream "$RESONANCE_LLAMA_SOURCE" \
  --native-helper "$RESONANCE_PROOF_OUTPUT/native-grammar-probe" \
  --report "$RESONANCE_PROOF_OUTPUT/reproduced.json"
```

The scripts perform no downloads or model calls. The proof refuses changed source
trees/service bytes, and the build refuses changed or mismatched upstream source.
The exact portable scripts in this directory produced the retained receipt.

Two initial fixture-setup attempts stopped before native dispatch: the sparse
checkout/import path initially omitted `bootstrap`, then a synthetic search
query exceeded the product's existing query bound. Only the proof setup was
corrected. Their original errors are retained with executor path prefixes
removed; `copy-manifest.json` binds original and public bytes. No product test
failure, quality sample, source change or model retry is hidden by those repairs.

## Acceptance boundary

This is native **structural decoder evidence only**. All semantic first-output
failures, actual-model acceptance and the whole Plan 6 gate remain governed by
their existing evidence and policy. This proof does not authorize relabelling a
cohort, retrying an inference, merging the separate parser donor, changing the
active campaign or replacing the owner's frozen source. Publishing this
evidence alone must not trigger the active model campaign again.
