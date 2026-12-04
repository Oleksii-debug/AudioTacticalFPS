# TranslateGemma27B IQ3_XXS: one prospective offline experiment

Status: **source prepared; native experiment not run; quality NOT_ACCEPTED**.

## Question and unchanged comparator

Can a larger translation model reduce the semantic failures of the exact 12B Q6_K experiment while meeting the same CPU, context, request and overall bounds?

The comparator is product `214c15dcb5e4ecf9b13caf9da7e202b013561140`, control `f28a53a3d7b69b70e5108eaa3d4a0488ec15acee`, run 47194059534, Windows job 144567114133. It completed all 96 native protocol cases. The retained independent semantic review found eight decisive content changes and two paragraph losses; protocol success did not establish translation quality. Original evidence remains at `d709821e2f63297bf91a04afa46944d62d4ea07b`, under `carr-library/docs/evidence/translategemma-prospective-20261203/actual-f28/windows/`. Nothing in this experiment rewrites it.

The candidate changes the model and the necessary fixed identity/62-layer metadata admission. All 64 original cases, 16 previous holdout cases and 16 further frozen cases remain byte-identical. Prompt, language codes, sampling, tokenizer/BOS checks, runtime archive and all 36 native file hashes, owned-process cleanup, retained input rehashes and original-pair evidence stay unchanged. References are never sent to the model. The complete 35 source contracts and six receiver oracles still precede acquisition.

## Why this candidate is bounded and worth measuring

[Google's model card](https://huggingface.co/google/translategemma-27b-it) reports aggregate improvements from 12B to 27B: WMT24++ MetricX 3.60 to 3.09 and COMET 83.5 to 84.4, plus WMT25 MQM 7.94 to 5.86. This supplies a capacity hypothesis for the observed errors in sense, names and tense. Those evaluations do not measure Ukrainian performance of this quantization. IQ3_XXS is strongly compressed and could lose the larger model's advantage. The publisher describes this quant as lower quality.

The earlier bullerwins 27B files exceeded the unchanged 10 GiB per-file cap. This separate [publisher's immutable pointer](https://huggingface.co/mradermacher/translategemma-27b-it-i1-GGUF/raw/8f9add8abb6e225774a4a25d1a86c79a76e57293/translategemma-27b-it.i1-IQ3_XXS.gguf) identifies **10716494592 bytes**, SHA256 `04d71c3305c00b31ed367f509678cfdead487aac809421ef11a99c5a91e04fea`. It falls below the cap of 10737418240 bytes by 20923648 bytes. Its upload revision is `8f9add8abb6e225774a4a25d1a86c79a76e57293`; the [inspected card](https://huggingface.co/mradermacher/translategemma-27b-it-i1-GGUF/raw/cfd0eeb71f384d79f07a33d3cb7b2a096e969e62/README.md) is `cfd0eeb71f384d79f07a33d3cb7b2a096e969e62`. This is a community Gemma-licensed quantization of `google/translategemma-27b-it`. The inspected card does not publish an exact upstream revision or calibration-data identity, and conversion has not been reproduced.

[GitHub's standard public Windows runner](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) advertises 4 CPUs, 16 GB RAM and 14 GB SSD. The existing command limits native inference to **2 threads and 2 batch threads, no GPU, context 2048, batch 128, ubatch 64, parallel 1**. The selected weights, runtime archive, expanded runtime, bundled notices and 512 MiB reserve require 11306041622 bytes in the existing free-space preflight. The public notices have a separate aggregate byte cap of 2162688 bytes; actual acquisition keeps the existing ongoing free-space checks.

A file fitting the cap does not prove runtime memory or speed. Native peak RAM, startup time and per-request latency remain unmeasured. The same request 180 s, readiness 600 s, probe 10800 s and total 14400 s limits decide feasibility. Private hosted runners are not selected: their advertised 8 GB RAM is below the weight file size.

## Backend evidence and runtime decision

The exact existing llama.cpp source `4762ad7316dcdec20016ab5985fb46a27902204d` (b6000) has [Gemma3 62-layer/27B handling](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/src/llama-model.cpp), [IQ3_XXS type support](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/ggml/include/ggml.h), and its [CPU vector dot implementation](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/ggml/src/ggml-cpu/ggml-cpu.c). These source facts justify trying the pinned artifact. They do not establish that this exact GGUF has already loaded.

The bounded GGUF observation remains inert. Admission requires Gemma3 with 62 layers and the same tokenizer/control constraints; the previous 48-layer model is explicitly rejected by the candidate fixture. Any incompatible metadata, startup failure, timeout, original-output failure or unsettled process retains a failing result. The experiment does not change limits to obtain a pass.

## Interpretation

Every original output must be retained and independently reviewed against its original source under the existing unchanged quality requirements. Review covers all 96 pairs, including the earlier failures in unlocked/closed, job sense, names, invented circumstances, silent/unnoticed, endorsement/evidence, counterfactual tense, physical placement and paragraph preservation. Improvement on those examples alone is insufficient if other cases regress.

Protocol success continues to emit `quality_acceptance: NOT_ACCEPTED` and `linguistic_quality: NOT_REVIEWED`. This experiment does not install or register a provider, change a saved default, call a remote inference service, build an application, update canonical source, or certify the later installed product. A root-reviewed immutable source/control pair is required before any executable reference is published.

`candidate-metadata.json` records the exact observed metadata and the distinctions between source-verified facts and unmeasured runtime behavior.
