# Inactive owner-wheel consumer for data-only NVDA preparation

## Result

Published code-only template commit `479b5af32061f3177f62d3e0a4efd856b9d5edb1`
is a sole-parent child of `6b689dc69c3c475cbd2165c646ae3453220d2408`, on inactive
branch `docs/nvda-pure-data-consumer-template-20261205`.
It changes only `.github/workflows/resonance-owner-wheel-nvda.yml`.
The companion `.github/scripts/admit_owner_nvda_wheel.py` is byte-identical.
The template remains unbound; no actual owner identities, consumer ref or
workflow execution were selected. Both remote control files were read back
byte-for-byte. The reviewed local code commit
`d8cf6a57534829004923ea1a45afcdc8abaa1207` and published code commit have the
identical root tree `df240aefc7333e2bee19949da50674266b9edd7d`; only Git commit
metadata differs.

The original 34-member validation archive remains unchanged, SHA256
`932d3d03f496c23892a212dff7480efae5150ad3788331bbe5ebc3c71417c8e6`.
It records the historical local d8cf6a preparation, including its original
binder metadata. The separate `publication-binding-evidence.tar.gz` contains
the final binder bound to the actual published template commit, the exact two
controls, matching-tree/remote-byte proof, updated binding instructions and
the final metadata validation. The final binder's workflow hash is unchanged.

The existing required preparation command remains byte-identical. Exact source
`758d21867c18e7dfd16884862187ff042feb7bd7` retains the required
`--source-commit`, `--installer`, `--portable` and `--log` arguments. Its optional
`--extractor` defaults strictly to `ProgramFiles/7-Zip/7z.exe`, with adjacent
`7z.dll`. It requires no additional Python dependency or 7-Zip download.
The host executable and library have their actual hashes recorded and compared
before and after extraction; they do not have a fixed reviewed version pin.
The final portable payload does have a fixed reviewed identity: 1,878 files,
341,143,584 bytes, manifest SHA256
`036a3e4ad11513ee64f347d4d3e4bcd8f21ef7783838f4bec0dfd5130eb9130f`.

## Exact changes

Three existing step bodies change, preserving step order and metadata:

1. The contracts step adds the complete
   `tests/ui/test_nvda_distribution_admission.py` module to its existing selectors.
2. The source-binding record adds the reader validator and every preparation
   helper input, including its private process-ownership imports and the
   no-replace directory publisher.
3. After the unchanged preparation command, the consumer reads the original
   receipt through the existing bounded held-input reader and strict JSON
   decoder. It retains the full original manifest receipt, records its exact
   hash and length, and reuses the final source's existing preparation and
   whole-payload validators before exposing `NVDA_EXE` to the next step.

The helper's source admission must match `PRODUCT_SOURCE_SHA`, not the separate
consumer control commit. The preparation pin, reader pin and release JSON must
agree. The metadata validator requires the precise source, portable alias,
extractor identity, settled process family, removed temporary stage, no NVDA
process started during preparation, and runtime acceptance still `NOT_RUN`.
The original manifest is checked against the fixed pin, and every actual
portable file is rehashed before native NVDA starts. A validation failure writes neither
the successful runtime identity nor the `NVDA_EXE` environment handoff.

All owner run/artifact admission, finite ZIP selection, retained original wheel,
B/I manifests, whole source/installed receipt parity, count guards, installed
origins and unchanged bytes are preserved. Action pins, permissions, triggers,
deadlines and final native EN/UK gates are unchanged. The existing final report
continues to distinguish queued speech and keyboard execution from manual use,
physical hearing and Braille.

## Verification actually performed

| Check | Actual result |
| --- | --- |
| Exact inverse workflow transformation | PASS; original template bytes reconstructed |
| Admission helper byte identity | PASS |
| YAML job/step metadata, budgets, pins, triggers and unbound identities | PASS |
| Embedded Python blocks | 6 compile successfully |
| Actual PowerShell step blocks | 7 parse successfully with existing PowerShell 7.7.0 |
| Consumer receipt/file-verifier wiring | 4 synthetic boundary tests PASS |
| Updated deterministic binder | Existing 6 tests PASS, test module byte-identical |
| Full source/native/installed product test rerun | NOT_RUN; not duplicated |
| Actual final owner or NVDA consumer execution | NOT_RUN |

The four new tests execute the actual embedded consumer Python, the real
bounded receipt reader, strict decoder and source metadata validator. Source
Git admission and complete payload/file validation are explicit synthetic
boundaries; no NVDA process, payload, extractor or wheel is fabricated as an
actual result. The tests verify correct forwarding, original receipt retention,
rejection of foreign source, failed cleanup, wrong typed no-start value,
changed alias, unknown fields, changed manifest, complete-payload rejection,
oversized receipt and duplicate JSON keys before handoff.

Commands run from this directory:

```sh
python -B verify_delta.py
python -B -m unittest -v test_preparation_bridge.py
python -B -m unittest -v test_bind_consumer.py
python -B bind_consumer.py --check-template
```

Original command output is retained in `structure-validation.log`,
`preparation-bridge-tests.log`, `binder-tests.log`, `powershell-parse.log` and
`binder-template-check.json`. `validation.json` and `source-identities.json`
contain exact file identities. `consumer-pure-data.patch` is the complete code
delta; `exact-replacements.json` reconstructs the original workflow exactly.

## Final source reception and binding

The final producer source must contain the reviewed data-only preparation
helper, its matching `nvda-runtime.json` and reader validation functions, and
the complete related contract modules. The separately owned cleanup-only
correction must also be received before qualification; the observed 758d helper
still contains the previously reported ambient-exception cleanup defect.
This template does not copy source code into its two controls or replace the
accepted Speakers endpoint route.

The actual 758d source run `47512977218`, attempt 1, was terminal FAILURE with
API `updated_at` 11:18:37 UTC. Its preparation step's success does not establish
reader/research or final installed-wheel acceptance. This preparation does not
rerun or relabel that result.

The final `bind_consumer.py` retains the earlier renderer byte-for-byte except
for the published template commit and workflow hash. It takes the original admitted
successful owner record and actual source/installed receipt counts, then emits
exactly two consumer controls plus a separate transformation JSON. It rejects
unbound/invalid identities, inconsistent counts and policy changes, and proves
all nonbinding bytes unchanged. The six-exception, 69-module, 55-pin profile is
fixed; collected/passed and source/wheel/runtime counts must come from the
actual successful final owner receipts.

```sh
python -B bind_consumer.py \
  --admission "$EVIDENCE/producer-artifact.json" \
  --counts "$EVIDENCE/actual-consumer-counts.json" \
  --output-dir "$WORK/consumer-controls" \
  --review "$WORK/consumer-review.json"
```

Copy only those two bound controls onto the actual successful final O, with O
as their sole direct parent. Do not merge this template's historical product
ancestry. Final source/run/attempt/job/workflow/count values remain deliberately
unselected. Original artifact admission and activation belong to the receiving
root, after actual evidence is available.
