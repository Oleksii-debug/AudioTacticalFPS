# P8 development/ordinary parity: bounded source-only diagnosis

## Result

**DIAGNOSTIC COMPLETE; NO REPRODUCED WRAPPER CONTRACT DEFECT; NO PRODUCTION PATCH.** The original ordinary run remains FAIL with 23 of 384 prediction differences and 12 qualification failures. This review makes no new model call and supplies no replacement quality outcome.

Development source: `f4e0052574ac093ae83183fc533265a815c8dcd2`, [run 48492342637](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48492342637).

Ordinary source: `2e855b2d8e508af237b3d2542f870d8b8510292a`, [run 48499847329](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48499847329).

## Contract comparison

| Concern | Independently observed result |
| --- | --- |
| Model revision, derived weights and tokenizer resource identity | The complete sealed model manifests and manifest identity match in the two original receipts. Both after-use resource verifications succeeded. |
| Causal ABI and pinned runtime versions | Same 59-input, two-logit graph contract; ONNX Runtime 1.32.0, tokenizers 0.23.3, NumPy 2.3.5. The ordinary route additionally uses the existing FastEmbed 0.9.1 whole-query stage. |
| Tokenization and prompt | `semantic_p8.py` is byte-identical across the two sources. Both callers use the same `P8PairScorer` and complete prefix/body/suffix `encode_pair` implementation; no wrapper-specific normalization, prompt, padding or truncation branch was found. This is a source comparison, not observation of ordinary native input IDs. |
| Pooling and normalization | The P8 scorer consumes raw final no/yes logits and computes the same binary64 yes-minus-no difference. No wrapper pooling or logit normalization is added. The inherited whole-query embedding/cache/window modules are byte-identical. |
| Threshold and calibration | The exact binary64 midpoint remains `-0x1.d2ecd30000000p+2`. The ordinary profile binds the original development selection and protocol. No cutoff or epsilon is changed by this review. |
| Product text and admission plumbing | A diagnostic ordinary `LibraryApp.search` run using the frozen original cosines/logits reproduced all 384 expected development decisions. The 95 calls reaching its inert pair boundary contained exactly the frozen query and source strings and matching SHA-256 values. |

`source-comparison.json` records nine identical module blob pairs, including the scorer, registry, inherited rank/cache, source windows, lexical integration, profiles and application. `receipt-contract-comparison.json` records the independent comparisons of the two original model receipts. `source-bindings.json` binds all 615 extracted tracked runtime/bootstrap files to their exact ordinary-source Git blobs and SHA-256 digests.

The observed differences are not confined to a cutoff boundary. For example, original scope 53 had development score -4.556484222412109 above cutoff -7.29570460319519 but ordinary search rejected it; scope 266 had -9.64694595336914 below cutoff but ordinary search admitted it. These are preserved development scores and ordinary admission outcomes, not newly measured ordinary logits. A boundary epsilon cannot be justified from this evidence.

## Diagnostic limits

`replay_recorded_boundary.py` executes the real ordinary application/import/search/admission code with an inert embedding engine and inert pair scorer. It supplies recorded whole-query cosines and recorded pair scores. It explicitly substitutes synthetic single-window token coverage, disables the diagnostic embedding cache, and blocks native ranker/scorer construction and network connections. It neither loads a real tokenizer nor runs an ONNX operator. It checks wrapper/source-text behavior under those declared assumptions; it does not establish actual token-ID, CPU/kernel, floating-point or native numerical parity.

The original ordinary replay deliberately installed zero score observers and retained no per-pair raw native input-ID/logit transcript. Consequently these original receipts cannot identify the actual numerical/input source of the 23 differences. No CPU/kernel explanation is claimed. No source-specific correction is justified by the bounded evidence available here. The original owner must retain the failure while completing the existing parity/quality protocol; this review introduces no new acceptance gate or fresh cohort.

The first local diagnostic setup attempts encountered a missing extracted `bootstrap` package and then an unreviewed local filelock 3.20.1. No application replay or model inference completed in either attempt. The exact bootstrap source was extracted and the project's required filelock 3.29.0 installed in the isolated review environment before the recorded successful diagnostic. Defusedxml is 0.7.1. These were local review-environment issues, not changes to product behavior or the original Windows result.

## Reproduce without a model

Use the project's source dependencies and an exact checkout of ordinary source `2e855b2d8e508af237b3d2542f870d8b8510292a`. The original two ZIPs are in this evidence directory's parent. From a separate scratch directory, run:

```bash
python replay_recorded_boundary.py \
  --source-root /path/to/ordinary-checkout/carr-library \
  --artifacts /path/to/d0712-native-source-20261210
```

The script writes `recorded-boundary-result.json` beside itself. Its reported 384 matching decisions are explicitly an inert recorded-score diagnostic. The original native outcome is still the separate 23/384 mismatch list in that report.

## Read-only ownership check

The existing runtime adapter is [PR #3876](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3876), lane `RES11_D12_P8_RUNTIME_8780_20261210`, restricted to its two adapter/test files. Its comment list was empty at this check. The ordinary branch still pointed to `2e855b2d8e508af237b3d2542f870d8b8510292a` from 07:55 UTC. [PR #3892](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3892) actively owns permanent resource preparation under `RES12_P8_PERMANENT_RESOURCE_20261210`; that scope does not claim a parity repair. No separate current public claim or corrective patch specifically addressing the 23 differences was found in the inspected PRs, branch and control state. The existing RES-11 ordinary-runtime owner remains the appropriate recipient of this diagnosis; no competing model campaign was started.
