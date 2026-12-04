# RES-09: EuroLLM-9B Q4_K_M diagnostic

Candidate only — no production routing change, no application install, no private text or paid inference. Base 46ce0629059e2d20ea540fd05fafd2c8074cc831. Reuse the exact strict direct probe from 55cb28f9ed068ccc04242c56330b5c43e90b2071 (Git blob 9c891d0337ddc7d89db2a8009632c3448eb294cf); substitute the three candidate identity constants and use the exact model-specific echo. Keep the 64 frozen public source rows, same generation settings and llama.cpp b6000. The exact 9B ChatML echo is BOS + unchanged request; the 1.7B space-inserting transform is not accepted. The initial run 47324634604 retained 64 raw responses but rejected every receipt because the 9B tokenizer has add_space_prefix=false. Archive 15837194105 SHA256 6eaa952cd01df464966f255a1b0bcb327448d9a2ef91878f978623a04a5897e1. Preserve that FAIL; post-run hashes were not executed. This child reruns the same corpus for full post-run checks. The donor stays unchanged.

- Upstream card: https://huggingface.co/utter-project/EuroLLM-9B-Instruct — English and Ukrainian declared, Apache-2.0 declared; original repository has access conditions. We do not access the gated original.
- Public quantization card: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF
- File and pointer: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/blob/main/EuroLLM-9B-Instruct-Q4_K_M.gguf and https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/raw/main/EuroLLM-9B-Instruct-Q4_K_M.gguf
- File upload commit: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/commit/f111d6373575ce0852edc1451ff0a2204dfc27f6
- Expected bytes 5582838496, SHA256 785a3b2883532381704ef74f866f822f179a931801d1ed1cf12e6deeb838806b. Metadata pin only; actual bytes checked during provisioning and again after successful inference. Pinned raw pointer unavailable in web reader; download must fail closed if mismatch.
- Quantization provenance, distribution clearance, professional language quality, native Windows, OS egress isolation and installed application NOT_ACCEPTED/NOT_RUN. The candidate changes size AND quantization; not a controlled parameter-count experiment.

Original synthetic contracts: 4 unittest methods PASS. New exact-echo regression is to be executed by CI. This does not claim new inference or professional acceptance.

