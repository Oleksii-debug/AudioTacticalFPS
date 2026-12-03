# Full public Qwen64 source qualification

This receiver uses the immutable composed product
151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1, tree
8c323afbca5249e9065c9db45b605db93c450c3b. Its setup, pinned model/runtime
inputs, provider, TranslationService, probe and unchanged corpus are byte-identical
to live 38d14c5. No production module is modified here.

The existing Windows local-model smoke runs Q023 and Q032 in both directions.
That four-response setup check remains useful and untouched. This separate
receiver invokes the already shipped full probe without --case: all 32 frozen
cases in English→Ukrainian and all 32 in Ukrainian→English. It uses the real
configured local provider, exact response parser, persisted receipts, interruption/
reopen and structured export checks already implemented by that probe.

## Execution boundary

The control and product checkouts are independent, immutable and clean, including
ignored executable files. The controller is the existing pinned Windows x64
CPython 3.11.18. Only explicitly pinned third-party dependencies are installed into
its isolated virtual environment. The application distribution remains absent.
No wheel, application bundle or installer is built or installed.

The existing setup_local_model helper verifies the unchanged llama.cpp b6000
archive, its complete native inventory, two Qwen2.5-7B Q4_K_M GGUF shards and
notices. It owns the fixed numeric-loopback listener and retains verified files
until its actual native process family settles. Its callback runs the full probe
in a separate owned child with a 7200-second execution limit. Callback failure
first settles any retained corpus cleanup owner, then unwinds the existing server owner; a secondary cleanup/diagnostic failure cannot replace the original probe failure. The complete Windows job has a 200-minute
bound, with a 140-minute runtime step so ordinary setup, native cleanup and artifact
preservation are separate from the 7200-second inference allowance.

The exact prepared runtime manifest, raw GET/POST responses, exact originals, translated/structured exports, both
32-case review sheets, request/source/response hashes, actual per-direction and
whole-run times, native token counts and the original bounded server diagnostics
are retained. No model weights or temporary library are uploaded. The existing
adapter's response_fields do not contain a timings object; this receiver preserves
its actual fields rather than changing the provider protocol to invent one.

APPLICATION_PATH_PASS means all 64 execution cases and retained evidence passed.
Linguistic, semantic and fluency review remain NOT_REVIEWED/NOT_RUN. The receiver
does not certify translation quality, native desktop/NVDA behavior, an installed
application, or an operating-system network sandbox.

## Source contracts

The new 17-method receiver module uses visibly synthetic wire fixtures and the real
unchanged corpus/capture functions. It rejects partial/four-case reports, missing
or reordered directions, changed source/export/review/raw responses, a false
quality claim, duplicate callback/incorrect owner and unsettled cleanup. It also
checks first-error preservation if both evidence finalization steps fail.

Five complete existing modules run with the repository strict runner. Numeric
loopback is allowed only for the two modules already in its allowlist; the corpus
contracts run offline. There are no skip exemptions or selection filters.

Source execution, real model execution and linguistic review are NOT_RUN at
candidate creation while the executor is unavailable. Static review is not a
substitute for a later actual run. The receiver-audit.json records the exact 62
inherited workflow blobs and the fresh unique branch-only trigger. No ref or PR
is created by this candidate.
