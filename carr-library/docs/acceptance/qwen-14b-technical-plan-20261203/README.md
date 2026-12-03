# Next translation candidate: exact 14B plan, not execution acceptance

**Status: proposed only. No model has been downloaded, no new inference run has been triggered, and no product source has changed.** The complete 78-observation same-model experiment and its 26 paired meaning reviews remain in the parent proof checkpoint `6582aaef2f42e33b983cd4d74bec135bce765fb1`.

## What the completed experiment established

All 26 selected source pairs were reviewed across A (original), B (official numeric sampling preset) and C (target-language system instruction). Meaning failures were 16, 14 and 19 respectively; the deliberately difficult selection is not an estimate of general translation accuracy. None is a suitable winner. B repaired some lexical errors but introduced a different retention error; C introduced additional errors without resolving the original difficult cases. Both directions still contained serious meaning changes. All 78 observed case outputs and the original 64 remain preserved without repair.

The exact source adapter is `9a3829501a6dfa1d56daaabd8598fb49fe120f52:carr-library/src/carr_library/assistant/translation_qwen.py`, SHA256 `c3c990ad025cea208ed647fc547d7653e9c942a49368caca8759230f9c9968ce`. Its no-tools ChatML rendering matches the corresponding branch of the [official tokenizer configuration](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/acbd96531cda22292a3ceaa67e984955d3965282/tokenizer_config.json). The [exact b6000 native server](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/tools/server/server.cpp) tokenizes the supplied native `/completion` prompt directly. It does not apply the separate chat-completions template a second time. The actual response receipts retained each full prompt and complete EOS, with no accepted input or output truncation.

The schema permits one nonempty arbitrary Unicode string; it does not encode vocabulary substitutions. No concrete source corruption, double template or truncation explains the observed failures. JSON-format conditioning has not been experimentally isolated, so it remains a possible contributor. Limited model capability is a plausible explanation, not a proven diagnosis.

## Candidate and compatibility

Use the official [Qwen2.5-14B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF) Q4_K_M weights at immutable upload revision `2b6a96d780143b4e8e3b970394e39e3774551f29`. The three exact official LFS pointer sizes and SHA256 values are in `plan.json`; their total is 8,988,110,496 bytes. These are metadata observations, not hashes of a newly downloaded model.

The official [14B architecture configuration](https://huggingface.co/Qwen/Qwen2.5-14B-Instruct/blob/76ca6ba7b68f0cc64f2e888467ab9c0ba671f4e3/config.json) uses the same `qwen2` family already supported by the selected b6000 runtime. This makes it a bounded candidate for the existing native stack; loading this exact 14B GGUF still requires actual validation. A larger parameter count is not evidence that Ukrainian quality will pass.

The diagnostic must declare `qwen2.5-14b-instruct-q4_k_m`. The current product adapter is intentionally bound to the 7B alias and must not be tricked by serving 14B under that name. A diagnostic validator can reuse the established transport, prompt, response fields and owner while explicitly binding the different model. It must not mutate the imported product adapter or advertise actual TranslationService/installed acceptance.

## Resource budget

| Item | Planned amount | Evidence boundary |
| --- | ---: | --- |
| Three Q4_K_M shards | 8.3708 GiB | Exact official pointer sizes |
| f16 K/V cache at 4096 tokens | 0.75 GiB | Derived from 48 layers, eight K/V heads, 128 head width, K and V, two bytes each |
| Runtime/scratch headroom | About 2 GiB | Planning allowance, not measured RSS |
| Host admission | At least 12 GiB available RAM and 12 GiB free disk | Must read the actual host before acquisition and again before launch |
| Server address-space ceiling | 14 GiB | Bounded failure if the measured runtime cannot fit |
| Controller ceiling | 512 MiB | No model tensors in the controller |
| CPU affinity | Two permitted cores | Same bounded CPU ownership as the previous run |

Use a public Linux runner in the [documented 16 GB class](https://docs.github.com/en/actions/reference/runners/github-hosted-runners); do not assume that advertised capacity equals current free memory. A private 8 GB runner is insufficient for this plan. Keep the existing mmap behavior and `--override-tensor .*=CPU` to avoid the earlier repack-copy pressure. There is one model process, no co-resident 7B model, no duplicate weight cache, and no deletion of unrelated files. Actual memory, startup time and complete cleanup must be retained.

## Proposed one-run comparison

After source review, run the unchanged 64-case bilingual corpus once: 32 English-to-Ukrainian and 32 Ukrainian-to-English cases, with the original source, IDs, directions and reference material unchanged. Change only the model bytes and explicit model identity. Retain original arm A prompt/framing, greedy settings, seed 42, JSON schema, source splitter, 2048-token input allowance, 1536-token output allowance and 4096 context. This isolates the model change more clearly than another combined prompt/sampling adjustment.

Before acquisition, source contracts must check all 64 original pair hashes, the distinct alias, unchanged request fields, admission limits and process cleanup. Before the first request, verify all three downloaded shard hashes and exact selected runtime bytes, inspect the real loaded model metadata, prove the owned child bound the selected loopback endpoint, and require readiness plus liveness. Preserve the existing 180-second startup, 120-second request and 1800-second inference deadlines within a 60-minute job; do not silently extend a failed budget.

For every response retain the actual request and full native receipt, require the exact model alias and prompt, complete EOS, bounded tokens and identifier fidelity. Preserve refusals and errors. Do not retry, post-edit, repair dictionary words or discard hard cases. Rehash the original model/runtime and source after settlement. The runtime completion label remains `NOT_QUALITY_REVIEWED` until every pair is compared for meaning, tense, names, quantities and target-language correctness.

If the 14B candidate proves suitable on the unchanged complete corpus, the subsequent product change must introduce a distinct typed model profile and fingerprint, then qualify the real TranslationService, user setup/start and installed Windows flow. Neither 7B evidence nor this proposed diagnostic can substitute for those steps. If the candidate still changes meaning, retain that failure and reassess the backend without weakening the corpus or the acceptance rules.
