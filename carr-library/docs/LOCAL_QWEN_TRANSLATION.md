# Local Qwen translation adapter

This adapter connects the existing Translation workspace to an explicitly
selected local llama.cpp server. It does not install a model, start a server,
contact a cloud provider, or change an existing Google/LibreTranslate profile.

## Reviewed runtime target

The initial target is llama.cpp b6000 with the official
Qwen2.5-7B-Instruct-GGUF Q4_K_M files at revision
293ca9a10157b0e5fc5cb32af8b636a88bede891:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf | 3993201344 | dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db |
| qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf | 689872288 | 539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a |

The previously executed director model probe used these same files and the
official llama-b6000-bin-ubuntu-x64.zip archive, SHA-256
66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5.
That director result does not qualify translation or a Windows distribution.

Sources:
- https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/293ca9a10157b0e5fc5cb32af8b636a88bede891
- https://github.com/ggml-org/llama.cpp/releases/tag/b6000
- https://github.com/ggml-org/llama.cpp/blob/b6000/tools/server/README.md
- https://github.com/ggml-org/llama.cpp/blob/b6000/src/llama-chat.cpp

## Explicit local connection

After separately preparing and reviewing those runtime/model files, start the
owned server with its model path and these options:

    llama-server --host 127.0.0.1 --port 18089 --model /absolute/path/model-00001-of-00002.gguf --alias qwen2.5-7b-instruct-q4_k_m --ctx-size 4096 --parallel 1 --chat-template chatml --no-context-shift --threads 2 --n-gpu-layers 0 --temp 0 --seed 42

In AI/API connections, select **Local Qwen 2.5 translation
(English/Ukrainian; reviewed runtime)**. Enter its explicit loopback origin,
for example http://127.0.0.1:18089. Do not append /v1. The model alias is fixed
and this profile does not accept credentials.

Open Translation, select that connection, and explicitly fetch its model
readiness. The two directions are defined by this adapter; the model metadata
does not prove language quality or model file hashes. Choose English and
Ukrainian explicitly, review the selected text, then approve it. Automatic
language detection and glossaries are unavailable in this protocol.

## Data, completion and cancellation

The ordinary source-preserving translation job, budget ledger, pause/resume
and derivative export are reused. Existing jobs and their approval hashes
remain unchanged. Qwen uses a new request identity and checkpoint version.

Each translated segment has an input upper bound of 2048 tokens, including a
64-token margin over its complete ChatML UTF-8 bytes, and a separate output
allowance of 1536 tokens. The target model uses byte-level BPE. Source boundary
whitespace, literal code, document order and original source text remain exact.
No chunk is dropped to make an input fit.

The adapter uses the same server's native /completion endpoint; b6000 exposes its
completion receipt there without enabling verbose server logging. The adapter
accepts only one complete JSON translation, an exact echoed source
prompt, no reported truncation, normal EOS from the native completion endpoint, and bounded
token counters. A changed exact identifier is rejected, never repaired.
Unsupported response metadata, extra output fields, source changes or missing
receipts stop acceptance. There is no automatic retry or provider fallback.

Stop uses the existing cancellable local HTTP transport. If transmission may
have occurred, the saved uncertain request blocks automatic repetition. A
completed job can be reopened/exported without asking the model again.

## Qualification status

The prepared adapter has synthetic loopback and source-preservation coverage.
Actual Qwen translation on the frozen bilingual corpus remains NOT_RUN at
this checkpoint. No professional translation quality is claimed. The earlier
MADLAD corpus quality failure remains recorded independently and is not
converted into a pass by this adapter.
