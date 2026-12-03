# Original bounded OmniVoice inference and durable phase observations

The original consumer `ebcbcd347169a47deede3031434c0b76f59e9caa` ran at Actions run `47156170468`. Its complete 142-case source gate passed. The exact public Ukrainian Piper profile then produced the reference WAV and its verified24kHz conversion successfully. The separate OmniVoice native child exceeded its unchanged600-second allowance. Its phase was not recorded by that version, and the existing runner did not return its captured stdout/stderr buffers after the timeout. The evidence must therefore remain a timeout with native phase NOT_OBSERVED.

Original primary source log:100554UTF8 bytes, SHA256 `611d630da1858d2642e7b43fe1eebd5238baea1d7cd54f56f64a6e3f100d81b1`. Original native log:341453UTF8 bytes, SHA256 `da36eb14645fa87c5f27625f056dd638df865506956f548e1ff060522cd26739`. The literal original emitted result and both full logs are durable at evidence commit `a18cc74b0c9346277806983e27050cb125242f3c`, under `docs/evidence/omnivoice-cpu-inference-20261203/actual-ebcb`.

This follow-up adds bounded durable observations immediately before and after the worker's input admission, actual ABI/library/language calls, model initialization, reference extraction, synthesis, cleanup callbacks, final input readback and PCM publication. Every record is flushed and fsynced before the next operation. It records only phase names, the actual worker PID, monotonically ordered sequence and elapsed time. No private input, executable selection, native pointer or model content is included.

The original owner and600-second timeout are unchanged. The parent reads and hashes the phase file only after the existing owned command has settled, while its real model/input scopes remain retained. A killed worker can leave an incomplete final record: the original bytes and complete preceding records are preserved, and that tail cannot become completion. A phase observation never grants model/runtime/PCM admission. The existing full child receipt, native ABI, input and actual WAV checks remain necessary. Phase read, write, close and reporting errors preserve the original native error.

All original142 cases remain. Five worker boundary cases cover flushed real-file observations, incomplete records, record/schema/byte bounds, native allocation cleanup under observer failure, and primary-error preservation; one parent case covers actual retained phase bytes and observation only after the owning call returns or raises, including secondary observation/record failure. The same five complete modules now contain148 cases.

Producer run/head/artifact/DLL identities, exact public models, public Piper reference, one-CPU/no-AVX baseline, eight synthesis steps, seed19, all native memory guards and raw producer two-build equality remain unchanged. This source does not increase any deadline, regenerate a DLL, register a product runtime, or claim a successful native utterance. Corrected source/native execution is NOT_RUN until its own actual run.

## Native-result and journal-error ordering

The native return value and any callback failure are now checked before the
RETURN journal write. RETURN records that the C function returned; it does not
admit its result. A failed native result stays the primary exception if the
subsequent RETURN write also fails, and the outer worker records failure.
The existing focused method now covers NULL initialization, nonzero extraction,
nonzero synthesis and the actual ctypes callback-error path together with a
RETURN write fault. Every allocated native owner is released exactly once.
All 148 source cases and the 600-second native deadline remain unchanged.
This follow-up is source-reviewed only until its own gate executes.
