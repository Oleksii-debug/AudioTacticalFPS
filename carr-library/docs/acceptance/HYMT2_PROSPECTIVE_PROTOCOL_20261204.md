# Prospective Hy-MT2 native token protocol

Prepared source only. These twenty complete inert contracts have not run. No model is acquired, executed, registered or made the application default by this donor.

## Exact prospective inputs and scope

The intended model is official tencent/Hy-MT2-7B-GGUF revision0924f827befbb4f3db4cea8a07dc74fa94024662, HY-MT2-7B-Q8_0.gguf,7,981,928,896 bytes, SHA25658b3ad55dd6f6fa08c695cddc34fb5f8f708a844f78ae10508071914b0ed67c0. Official small metadata is selected at tencent/Hy-MT2-7B revision125aa8a93ef1467be31637a92d434fe3fb78e15f. The independent read-only inspector still must retain and authenticate those original metadata bytes, licenses, pointer and exact runtime member inventory before a native pipeline is finalized.

The complete unchanged96-directional-pair corpus remains scripts/res09_quality_cases.py, Git blob38e65befbed5872258cb8a0da12fa882f98d9a25. The prior TranslateGemma12B semantic failures and27B request-time failure remain original failures. This module does not alter or import their protocol and does not transfer acceptance.

## Protocol decisions

The default English instruction uses the official Hy-MT2 card wording and full target-language names. Its single-user template is exactly startoftext + instruction/source content + extra_0. There is no system message, reference translation, case ID, glossary, example, thinking prefix or whitespace normalization. Source and target validation currently admits the two experimental EN/UK directions only; this is an experiment scope, not a product language cap.

Native /tokenize explicitly receives add_special=false, parse_special=true and with_pieces=false. The actual resulting vector must contain exactly one initial startoftext token and one final extra_0 token, with no EOS or system-turn marker and no invalid or excess IDs. Both metadata and IDs are strictly typed. BOS127958, EOS127960 and vocabulary128167 match the fixed official configuration; actual extra-marker identities must come from the original inspected model metadata.

Completion receives the admitted integer token vector. The exact b6099 server utility routes a pure integer array directly to the completion tokens, without automatic BOS/EOS insertion or a second text-tokenization decision. The returned processed prompt must equal the complete official rendered text byte-for-byte. The original request, runtime alias, complete EOS termination, sampling, token counts, limits and exact source identifier multiset are checked. This is protocol admission; it is not a semantic translation metric.

The official7B temperature0.7/top_p0.6/top_k20/repetition_penalty1.05 are selected. Seed42 and min_p0 are explicit. repeat_last_n2048 applies the repetition penalty to the complete bounded context rather than silently retaining a zero-length penalty window. Existing request180s, readiness600s,2CPU,2048context,1280input,768output,10800s probe,14400s total and10GiB model-file limits remain unchanged in the prospective surrounding controller. This helper enforces its token/response limits; it does not claim to enforce external process/time/memory ownership by itself.

## Primary source inspected

- [Official Hy-MT2 model card](https://huggingface.co/tencent/Hy-MT2-7B/blob/main/README.md), observed at head125aa8a; immutable raw-byte admission remains pending the inspector.
- [Official selected template](https://huggingface.co/tencent/Hy-MT2-7B/blob/125aa8a93ef1467be31637a92d434fe3fb78e15f/chat_template.jinja).
- [b6099 server API](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/tools/server/README.md), Git blob87cef75730afbf55a26bb122384d6bfda6eb40c8.
- [b6099 token input routing](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/tools/server/utils.hpp), Git blobf3dfc8225da4dfb8651121b6d813c735c84e7dcf.
- [b6099 completion result](https://github.com/ggml-org/llama.cpp/blob/25726898e855ec6dffba227f2233a63c57184036/tools/server/server.cpp), Git bloba255d481a4d1c794ca4ff2f1a4cf21ae7a648bf4.

The unit fixture's extra_0=40 and extra_4=41 values are deliberately synthetic and explicitly labelled. They are never represented as actual model IDs. The helper and its tests contain no model/HTTP/process execution. There is no workflow or execution branch in this donor.

## Pinned API admission corrections

The independent review against b6099 commit 25726898e855ec6dffba227f2233a63c57184036 found two receipt gaps. The helper now requires native `/models` metadata to declare strict integer `n_vocab=128167` and `n_embd=4096`, in addition to its existing BPE/context constraints. A successful completion must retain exactly the eight base timing fields emitted by this server when speculative decoding is not configured. Both timing token counts must equal the admitted completion counts; the other six fields must be finite nonnegative numbers with booleans refused. The existing complete model and timing methods include altered, missing, extra and wrong-type refusal cases. The module remains exactly twenty methods. These are prepared source changes: source execution, native runtime execution and translation quality remain NOT_RUN / NOT_ACCEPTED.
