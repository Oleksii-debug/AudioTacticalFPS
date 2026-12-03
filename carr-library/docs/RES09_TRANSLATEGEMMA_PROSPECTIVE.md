# Prospective TranslateGemma 12B Q6 source checkpoint

Status: source review only. Parsing, source contracts, public acquisition, actual GGUF metadata, native tokenizer, model inference and linguistic quality are NOT_RUN. No existing provider, profile, default or application source is changed.

The exact public community quant is bullerwins/translategemma-12b-it-GGUF at d7d1d8cc4ff53d4bc883ef33eae3894f07833b63, translategemma-12b-it-Q6_K.gguf, 9,660,826,944 bytes, SHA256 bb867330f19324e4c82bef96ace5ce4bdcddd1ff1c49060828e74e453f97f954. It is not represented as an official Google GGUF or a reproduced conversion; the publisher's exact official source-weight revision is unknown from the inspected card.

The previously admitted b6000 Windows CPU archive and all 36 members are reused unchanged. The new qualifier admits a whole-model hash before parsing a bounded inert GGUF header. It retains the embedded chat template without evaluating it. The explicit native server template is gemma. Native /completion receives the fixed paper Figure 3 text instruction, one user turn and the model generation turn, without a literal BOS, system message, examples, reference, JSON grammar or thinking instruction. Actual /tokenize with and without added special tokens must differ by exactly one observed BOS, with the two expected turn boundaries. The native echoed prompt must include exactly that added BOS.

Greedy decoding is frozen before output: temperature 0, neutral penalties, no repetition window, no prompt cache, one slot, context 2048, input cap 1280, output cap 768. The official cookbook's do_sample=False motivates greedy decoding; these native field values are explicitly recorded, not attributed as an official llama.cpp recipe.

The unchanged Q001-Q032 and H001-H008 pairs produce 80 known directional cases. The new T001-T008 file was frozen before any TranslateGemma inference and supplies 16 new directional cases. References/checklists never enter requests. All 96 raw requests, tokenization observations, responses, source texts, output texts, hashes and per-case receipts are retained. A refused finite response remains a visible failed case; it is not silently excluded. Overall native success requires every protocol receipt, and still leaves linguistic acceptance NOT_ACCEPTED pending independent review.

The source-only execution root is a47715fdd645d960645a41a028cae1768c399e30 (application tree 074e7a959bbdf0bfe2bc428175ab3d50964767ad). The actual setup download/reader/archive primitives and native capture-process owners are reused, with independently retained inputs through server and probe family settlement. Source before/after admission rejects changed, untracked or ignored executable material and any installed application distribution.

Licensing: the model is subject to Gemma terms, not Apache. The exact runtime licenses and a Gemma Notice are committed. Before model acquisition the qualifier retains the publisher README from its immutable revision and current official terms/policy as bounded inert public evidence, with actual raw hashes and URLs. These notices have no executable or weight-admission authority. There is no login, gated official download, account-terms click, model redistribution, installed application build, or default activation in this checkpoint.

Primary source basis:
- https://huggingface.co/bullerwins/translategemma-12b-it-GGUF/tree/d7d1d8cc4ff53d4bc883ef33eae3894f07833b63
- https://huggingface.co/google/translategemma-12b-it
- https://arxiv.org/pdf/2601.09012v3 (Figure 3 and Appendix C)
- https://github.com/google-gemini/gemma-cookbook/blob/461e9f6fd44015171ca0efdbbfe7979427da8ea3/Research/%5BTranslateGemma%5DExample.ipynb
- https://github.com/ggml-org/llama.cpp/tree/4762ad7316dcdec20016ab5985fb46a27902204d
- https://gemma.ai/resources/terms/
- https://gemma.ai/resources/prohibited-use/

The paper explicitly lists Ukrainian in the from-English table. That is not evidence of accepted Ukrainian-to-English quality. Both directions remain subject to actual original-output review.
