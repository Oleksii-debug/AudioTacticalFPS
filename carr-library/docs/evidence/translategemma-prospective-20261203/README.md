# TranslateGemma prospective qualification — 2026-12-03

This is a source research checkpoint, not a model-quality result. No weight, application or inference process was downloaded or executed during this research.

## Decision

Prepare the public community **TranslateGemma 12B Q6_K** as a separate prospective diagnostic. It is a task-specific alternative to the rejected general Qwen profiles. Its 9,660,826,944-byte weight is about 9.00 GiB, 44% larger than the measured Qwen3 Q6 weight; actual RAM and time remain unmeasured. The 4B Q8 alternative is 4,130,417,472 bytes/about 3.85 GiB and must receive its own explicit qualification if selected. No automatic model fallback is proposed.

The exact artifact records and all evidence boundaries are in research.json. A content hash identifies the downloaded quantization; it does not establish a reproduced conversion from exact official source weights. The inspected publisher card identifies the Google base but supplies neither its immutable weight revision nor a conversion recipe.

## Publisher contract and Ukrainian limits

[Google's model card](https://huggingface.co/google/translategemma-12b-it) requires one user content object with source and target language codes. The [technical report, Figure3](https://arxiv.org/pdf/2601.09012v3) recommends its fixed generic translation prompt. The official [cookbook](https://github.com/google-gemini/gemma-cookbook/blob/461e9f6fd44015171ca0efdbbfe7979427da8ea3/Research/%5BTranslateGemma%5DExample.ipynb), blob 246f0f80, uses greedy generation. The card documents a 2,048-token input context.

Appendix C lists Ukrainian under training **from English**, not in its two-direction English table. Thus EN→UK has specific training evidence; UK→EN remains an independent empirical question. The full original gated Jinja body was not accessed. No login or license-acceptance action occurred.

The public community files retain the **Gemma** license, not Apache 2.0. The [current official terms](https://ai.google.dev/gemma/terms) cover derivatives regardless of distribution source and specify downstream agreement, use-restriction, notice and modification obligations. They are retained as part of the prospective source/license record, with no claim of Google endorsement.

## Existing fixed runtime

Exact llama.cpp b6000 / 4762ad73 already implements Gemma3, including 34-layer 4B and 48-layer 12B, the SPM tokenizer and native completion. Relevant complete source blobs were independently read and are listed in research.json.

The native completion path adds special tokens. A prompt containing a literal BOS can therefore duplicate BOS. The prospective preflight must compare actual tokenizer results with exactly one BOS plus the user/end/model turn sequence. It must also explicitly select the supported gemma server template; the unrecognized TranslateGemma template must not silently become chatml.

This source compatibility is not a successful GGUF load. Full model authentication, bounded metadata/template observation, actual one-BOS tokenization and finite resource checks precede every corpus request.

## Prospective gate

Keep the complete frozen 80 cases unchanged and add a separately frozen fresh 16, balanced across directions, before any inference. Use the publisher prompt, explicit languages and one fixed greedy configuration without hints or references. Retain every original request, response, timing and hash, actual source/model/runtime identity, and positive child-family cleanup.

Source contracts and real loopback cases must pass before acquisition. Every translation receives an independent meaning review; successful HTTP or process completion is not linguistic acceptance. No installed profile or default is activated by this checkpoint.

Public fixed-model acquisition is authorized within the existing user scope. Official gated download, account sign-in and account-terms clicks remain excluded. The candidate controller/workflow must be reviewed before root publication.
