# TranslateGemma27B default-warmup control preparation

This unreferenced control binds the narrow source candidate `73d11ceb61f0c5c856eea201d0b9846e8fd050d3`, tree `45e50aea1b3cbf3eb0b89729384af0964c3ba282`. It preserves every complete source module, all six receiver oracles and the complete 96-case native protocol. Source and native execution are **NOT_RUN**. The performance effect of default warmup is unmeasured, and linguistic quality is **NOT_ACCEPTED**.

## Exact lineage and original evidence

The control is a direct child of `006ab4dcf407c610bb49293a1b97667d5c202fa8`, tree `9333cfea7247dbb51e3ebe02b77b1c249f3af470`. The selected product is a direct child of the original `9109e21627b642c02cd19df99aeb0db8939d6002`; its application source tree remains `074e7a959bbdf0bfe2bc428175ab3d50964767ad`. No canonical product, installed product or default profile is changed.

The original failed run `47237959547` and the successful read-only collector `47248278071` remain preserved at proof `945693dd08201523c27db5cb3dd4f40bb37176ae`, prefix `carr-library/docs/evidence/translategemma27b-iq3-20261204/collected-4abc/`. The full original archive is 95,702 bytes, SHA-256 `ac5e37aa16f16feb462c2356cca9041f5104028de8542c8c8300ce207d66d93c`. Independent decoding, bounded raw-deflate inflation and CRC validation matched all 42 archive members to that proof's exact blobs. The source candidate retains the verification details.

The first original `en-uk-Q001` completion timed out at 180 seconds with no response body; its probe exited 1 after 181.422 seconds and the owned family settled. The server's “prompt done” message occurs before `llama_decode` in the pinned b6000 source. It proves prompt batching was reported, not completed prefill. Its startup EOG-bias messages describe the optional bias vector; the original `ignore_eos=false` request did not activate it. No measured cause or translation-quality conclusion is inferred.

## Narrow source change

The selected product changes only the qualifier command and two portions of its existing eight-method test module. It removes `--no-warmup`, retaining b6000's default warmup within the existing readiness budget, and adds the supported `--log-prefix --log-timestamps --log-verbosity 1` options. It does not alter the model, executable, CPU backend, prompt, request, sampling, stop conditions, corpus or acceptance requirements. Default BOS/EOS warmup is not the 94-token first prompt and is not a proven performance fix.

| Product path under carr-library | Original blob | Selected blob |
|---|---|---|
| scripts/qualify_res09_translategemma_source.py | 5b8ef4ca4588ac806dfddc5bbf1d59c6ed35600c | f142039586c85e906f84a0b0efff68f55acc3cc6 |
| tests/packaging/test_res09_translategemma_source_qualification.py | a0f06f3f16adcc61a69aa9025961900b495312f7 | 3929aeb200473201606368363c22ba6888f85344 |

The accompanying `warmup-source-tests.diff` is the entire changed-test diff. All eight methods remain. Log timestamps use the pinned logger's relative system clock; they are not a monotonic performance measurement. Positive native token log entries can establish observed generation progress. Missing entries alone do not establish absence of execution, because the native logger is asynchronous. Existing log caps remain enforceable failures.

## Complete source gate

Both OS entries execute the same full modules and retain their original raw logs, exact verdicts and clean source identities:

| Complete selected product module | Cases | Selected blob |
| tests/packaging/test_res09_translategemma_protocol.py | 12 | 80c63f66148472eeced61faa44ce76a82251d268 |
| tests/packaging/test_res09_translategemma_gguf.py | 8 | 1b25eb9307cb4f7d8622a146377ae843b93f50fd |
| tests/packaging/test_res09_translategemma_source_qualification.py | 8 | 3929aeb200473201606368363c22ba6888f85344 |
| tests/loopback/test_translategemma_native_protocol.py | 7 | af168c966c4a97e846919c349463e788845dd59a |

All four modules must report exactly 35 passes, zero failures and zero skips. Separately, the unchanged complete `tests/packaging/test_translategemma_receiver.py` module (blob `8ba514dc14bccd3e80f70783c6d167c6cbd5c5a8`) must pass all six cases with no skips. This is 41 source cases per OS, not 41 modules. The third-party fixture environment and isolated CPython 3.11.18 preparation remain unchanged. No application distribution is installed.

The shared control receiver changes only its product commit/tree constants. The source manifest changes only those same two pins; groups, exact counts and every boundary remain byte-for-byte unchanged. The controller reads and executes the selected product's modules. It does not substitute the control checkout's older product-module copies.

## Staged publication

The new workflow `.github/workflows/res09-translategemma-warmup.yml` has exactly two push entrances:

1. `verification/res09-translategemma27b-warmup-source-20261204`: root publishes this entrance first, after source review. It runs the complete source gate on Linux and Windows. Its native step is excluded by an exact `github.ref` condition, so this entrance cannot acquire the translation model or run the native server.
2. `verification/res09-translategemma27b-warmup-native-20261204`: root may publish this entrance at the **identical immutable control commit** only after reviewing both complete source results. This entrance repeats all six receiver and 35 product cases. Its Windows native step additionally requires every original local source outcome to be successful.

The second entrance is a deliberate root publication boundary; no prior Actions result is inferred from a ref name, and this control introduces no cross-run token or API authority. Within the repeated matrix run, the Windows local gate still controls the native step; the previous both-OS result is reviewed before the second branch exists. The old `res09-translategemma-prospective.yml` workflow remains the exact original blob `0143994ce7b089864d39d4fc9813a8e2e14aae68` and matches neither new branch.

Permissions remain `contents: read`, checkout credentials remain disabled, and all action pins remain unchanged. No PR, dispatch, workflow_run, build or install stage is introduced. The complete 65-file inherited trigger inventory and raw on-blocks are in `warmup-trigger-audit.json`: 45 filtered push receivers match neither new branch; 20 workflows have no push receiver; no automatic downstream receiver is present. Root must check fresh branch/PR preconditions before any publication.

## Native scope and evidence

The native phase retains all original Q32/H8/T8 pairs in each direction (96 total), exact source/runtime/model identities, original HTTP requests and responses, refusal checks, complete file inventories, and positive owned-family settlement. It retains source and bounded native text evidence as an Actions artifact with separate warmup paths/names. The original receiver tests and native receipt validator are unchanged.

| Limit | Preserved value |
|---|---:|
| HTTP completion request | 180 seconds |
| Native readiness, including default warmup | 600 seconds |
| Per source suite | 600 seconds |
| Native probe | 10,800 seconds |
| Total native preparation/qualification | 14,400 seconds |
| Native CPU threads / batch threads | 2 / 2 |
| Parallel native slots | 1 |
| Context / maximum output | 2,048 / 768 tokens |
| Batch / microbatch | 128 / 64 |
| Per native log / evidence file | 4 MiB / 4 MiB |
| Total native evidence | 64 MiB |

The immutable b6000 runtime, fixed 10,716,494,592-byte IQ3_XXS model and all original quality boundaries are unchanged. A timeout, incomplete corpus, failed source case, unexpected skip, evidence-bound violation or unsettled owner still fails. A protocol pass would require all 96 cases; it would not itself establish linguistic quality or fitness for an installed product.

This preparation performs no source execution, native execution, acquisition, build, installation, ref update or PR operation.
