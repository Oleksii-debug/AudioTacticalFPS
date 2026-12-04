# Hy-MT2 fixed-artifact EOS correction — source review

## Status and scope

This is an unreferenced source candidate on product `0e5456b0199e8e64eedb83c97972897236907889`. Its new source contracts and native behavior are **NOT_RUN**. Semantic quality remains **NOT_ACCEPTED**.

The original native run `47284224549`, Windows job `144876905966`, remains **FAIL**. Both source phases in that run passed all 62 cases, but the Windows owner refused the original GGUF header before creating the server. No readiness, inference, generated pair, or native protocol success was observed. The full original evidence is frozen in [proof 309f9d2](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/309f9d2b0194d2e86d2d8b6ffbe2c527cc92cfed). This candidate does not alter those bytes.

## Concrete original mismatch

The fixed official `HY-MT2-7B-Q8_0.gguf` is 7,981,928,896 bytes with SHA-256 `58b3ad55dd6f6fa08c695cddc34fb5f8f708a844f78ae10508071914b0ed67c0`, repository `tencent/Hy-MT2-7B-GGUF`, revision `0924f827befbb4f3db4cea8a07dc74fa94024662`. Its whole-file authentication precedes the inert header inspection.

The actual [retained header](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/309f9d2b0194d2e86d2d8b6ffbe2c527cc92cfed/carr-library/docs/evidence/hy-mt2-prospective-native-20261204/actual-6a112/windows/native-originals/metadata/gguf.json) is 7,551 bytes, SHA-256 `5bdd1cb4766dd741748919befbb285e823b03d9c5638f1fee2ffe9c1f2ea8d0a`, Git blob `bb9cfa7c3013a1045d8819fd35d6cdccc287eb14`.

| Role or set | Actual raw artifact | Required effective loaded state |
|---|---|---|
| BOS | 127958, `<\|startoftext\|>` | Same |
| EOS | 3, `$` | 127967, `<\|extra_5\|>` |
| EOT | 127960, `<\|eos\|>` | Same |
| EOM | Absent | Absent |
| Native EOG | Derived before-override set: 3, 127957, 127960 | Derived after-override set: 127957, 127960, 127967 |

Both EOG sets in this table are source-derived expectations. The failed run never loaded the native vocabulary, so neither is claimed as an observed server set.

The original base `config.json` declares EOS127960. The original `generation_config.json` declares the two stopping IDs [127960, 127967]. These exact files from base revision `125aa8a93ef1467be31637a92d434fe3fb78e15f` remain bound by the existing source lock and retained originals:

- Config: Git blob `add1ed0f3602591ef1ebd82ba46dbc6a14f71124`, SHA-256 `42ed02c39f281192535511c94be1a86a93cedca5a995ab4ad886cd36955602c0`.
- Generation config: Git blob `e2fe0cf737a266cfca1de894b1ee8d49366ebaed`, SHA-256 `56cd0974cae79f49ecaec4a02936bcabed2a4c8d8b6a780bf4a94ccbf344a78b`.
- Tokenizer config: Git blob `35aaca5bec41602707a6a10c46faa419ddb2b6ab`, SHA-256 `1fffdb809549222938f4a732645dd984c7c0b2973d592c2d01e05425274317da`.

The prospective correction is exactly:

```text
--override-kv tokenizer.ggml.eos_token_id=int:127967
```

It assigns the second official generation terminator to native EOS while preserving the already declared EOT for the first terminator. This deliberately differs from the base configuration's scalar EOS role; the complete native stopping set is the relevant server behavior. Native `<\|endoftext\|>`127957 remains an additional b6099 EOG. No claim equates the native EOG set to the two-element Hugging Face generation list.

## Exact b6099 primary-source basis

All source below was read and its Git blob checked at runtime revision `25726898e855ec6dffba227f2233a63c57184036`. The runtime archive and all 36 extracted member identities remain unchanged.

| Exact source | Blob | Relevant code |
|---|---|---|
| [common/arg.cpp](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/common/arg.cpp#L2486-L2494) | `0f01bb31454a4e19cc59ccaf709423ec318b4f2f` | Lines 2486–2494 admit an explicit typed `--override-kv` argument. |
| [src/llama-model-loader.cpp](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/src/llama-model-loader.cpp#L213-L253) | `f71c40f8e3f330cc18c2dbc752d32540be029efa` | Integral `try_override` and `GKV::set`, lines 213–253, apply the INT override before ordinary metadata lookup; `get_key`, lines 381–394, supplies the per-key override. Line 680 warns that the raw metadata dump does not include overrides. |
| [src/llama-vocab.cpp](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/src/llama-vocab.cpp#L2091-L2183) | `f7e03e702ed196902932deeac9068982fe6221d4` | Lines 2091–2127 load EOS/EOT/EOM separately. Lines 2148–2183 only infer a role if it is absent, so the existing EOT remains. |
| [src/llama-vocab.cpp EOG](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/src/llama-vocab.cpp#L2295-L2363) | Same | Lines 2295–2363 reconstruct EOG from native text rules and effective EOS/EOT/EOM. `<\|endoftext\|>` is a native text rule; `<\|extra_5\|>` is not. Lines 2540–2542 test set membership. |
| [src/llama-vocab.cpp effective print_info](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/src/llama-vocab.cpp#L3181-L3207) | Same | Lines 3181–3207 emit the actual loaded BOS/EOS/EOT/EOM and full EOG set; lines 3579–3581 expose membership through `llama_vocab_is_eog`. |
| [tools/server/server.cpp](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/tools/server/server.cpp#L2422-L2427) | `a255d481a4d1c794ca4ff2f1a4cf21ae7a648bf4` | Lines 2422–2427 stop on `llama_vocab_is_eog`, setting EOS completion. Lines 505–510 apply EOG suppression only when the request selects `ignore_eos`; our fixed request remains false. |

This source supports an explicit runtime role correction without a header rewrite, runtime upgrade, EOT overwrite, custom stop string, or extra output allowance. It does not establish that inference or translation quality will pass.

## Exporter attribution is limited

The pinned [HunYuanDense converter](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/convert_hf_to_gguf.py#L7846-L7855), blob `82b005e84a8d3de5ceaaec4e42b024321f5f0a46`, delegates tokenizer.json models to `_set_vocab_gpt2` (lines 886–894). That calls [SpecialVocab](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/gguf-py/gguf/vocab.py#L98-L101), blob `7111557bfdd8c63221b5425040963299329ced38`.

SpecialVocab reads tokenizer/postprocessor data before config. Its lines 203–230 can move a configured EOS string into an EOT role when a tokenizer template ends in a different special token; lines 286–319 resolve and preserve the first role assignment. It does not read generation_config.json. That is a possible export path for differing EOS/EOT declarations. The actual artifact's exporter revision, command and full tokenizer.json were not observed here, so this record does not attribute EOS3 to that converter or assert its exact cause.

## Implementation and meaningful source coverage

The candidate changes four Python files:

1. The GGUF helper now admits only the observed raw BOS/EOS/EOT triplet, with no EOM or other declared native role. All original architecture, vocabulary, template, tensor, scalar-type and bounded-reader checks remain. It records raw and effective roles, both derived EOG sets, and the explicit EOS correction. The dollar token must be absent from effective EOG.
2. The owner command accepts exactly the one EOS override. Empty, duplicate, alternative EOS, EOT and EOM overrides are refused. Original ownership, deadline, log, held-input and cleanup paths are unchanged.
3. The complete 12-method GGUF module keeps bounded parser/cancellation and actual-log admission coverage. Its synthetic header fixture now carries the observed raw roles. Three former hypothetical absent-EOT/EOM policy methods are replaced with exact-artifact correction and refusal cases, including missing/changed EOT, added EOM, ambiguous native roles, unchanged original observations, loaded old EOS, changed loaded EOT and dollar remaining in loaded EOG.
4. The complete 14-method owner module extends the actual argv boundary and preserves every budget/environment assertion. Its command-policy method is renamed to match the EOS-only policy.

The complete 20-method integer-vector protocol and 10-method finite loopback/deadline module are unchanged, yielding the same planned 56 implementation methods and six receiver oracles, 62 total. The new code/tests have not run. A separate source-controller rebind and actual both-OS source acceptance are required before native publication.

All 96 original semantic pairs and references, exact official prompt, sampling, two CPU threads, 2048 context, 1280 input/768 output tokens, request180/readiness600/probe10800/total14400 seconds, and 10GiB file cap remain unchanged. No prior 12B/27B failure, model license conclusion, installed-product result, or quality acceptance is superseded.
