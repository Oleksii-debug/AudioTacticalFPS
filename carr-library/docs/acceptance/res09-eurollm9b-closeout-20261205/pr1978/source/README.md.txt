# RES-09: EuroLLM-9B Q4_K_M diagnostic

Candidate only — no production routing change, no application install, no private text or paid inference. Base 46ce0629059e2d20ea540fd05fafd2c8074cc831. Reuse the exact strict direct probe from 55cb28f9ed068ccc04242c56330b5c43e90b2071 (Git blob 9c891d0337ddc7d89db2a8009632c3448eb294cf); only substitute the three candidate identity constants. Keep the 64 frozen public source rows, same generation settings and llama.cpp b6000. The expected ChatML echo is intentionally not relaxed: compatibility is to be measured, not presumed.

- Upstream card: https://huggingface.co/utter-project/EuroLLM-9B-Instruct — English and Ukrainian declared, Apache-2.0 declared; original repository has access conditions. We do not access the gated original.
- Public quantization card: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF
- File and pointer: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/blob/main/EuroLLM-9B-Instruct-Q4_K_M.gguf and https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/raw/main/EuroLLM-9B-Instruct-Q4_K_M.gguf
- File upload commit: https://huggingface.co/bartowski/EuroLLM-9B-Instruct-GGUF/commit/f111d6373575ce0852edc1451ff0a2204dfc27f6
- Expected bytes 5582838496, SHA256 785a3b2883532381704ef74f866f822f179a931801d1ed1cf12e6deeb838806b. Metadata pin only; actual bytes checked during provisioning and again after successful inference. Pinned raw pointer unavailable in web reader; download must fail closed if mismatch.
- Quantization provenance, distribution clearance, professional language quality, native Windows, OS egress isolation and installed application NOT_ACCEPTED/NOT_RUN. The candidate changes size AND quantization; not a controlled parameter-count experiment.

Local synthetic contracts: 4 unittest methods PASS using exact donor blob. This does not claim inference.

