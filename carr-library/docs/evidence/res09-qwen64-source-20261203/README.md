# Full public Qwen64 source qualification

This receiver uses the immutable composed product
6fffac9488b806f1e889b31e018329f4ae497736, tree
4d920dd3f5137a07e6265ed3152fcb1c846d3bf4. Its setup, pinned model/runtime
inputs, provider, TranslationService, probe and unchanged corpus are byte-identical
to live 38d14c5. No production module is modified here.

The existing Windows local-model smoke runs Q023 and Q032 in both directions.
That four-response setup check remains useful and untouched. This separate
receiver invokes the already shipped full probe without --case: all 32 frozen
cases in English→Ukrainian and all 32 in Ukrainian→English. It uses the real
configured local provider, exact response parser, persisted receipts, interruption/
reopen and structured export checks already implemented by that probe.

## Windows fixture correction and retained first attempt

The selected product is a direct child of 151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1.
Its only changed file is tests/packaging/test_local_model_setup.py: the three
existing invalid-health payloads now have short explicit parameter IDs
(loading-status, duplicate-status, oversize-health). The oversized response body,
duplicate-key refusal and all original assertions remain unchanged. Application
source tree 40a55a68e9c79778dbc0ba639e64a004b87e3378, setup/runtime/provider and
the complete 64-case corpus are byte-identical to the original 151 selection.

The actual earlier Windows setup run 47045105402, job 144042811815, on
aa0bd37b620d221e12865e6e549de98dba2e94d1 reported 59 passed tests and 8 passed
subtests, then one setup and one teardown error because the automatic oversized
parameter ID made PYTEST_CURRENT_TEST exceed Windows' 32767-character limit.
The [original failure receipt](prior-windows-fixture-failure.json) retains that
exact source and artifact identity; it establishes a test-fixture failure and no
native model result. The short IDs are adopted unchanged from blob
9545eb4e94160ad83ca00bcc597aed4f50c7b277.

The original full64 receiver control 37f403b3db1e51fbe186f643ebcc53228f43e776 selected 151 and created
[run 47065778926](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47065778926).
That run was still queued when this correction was prepared. Its identity and
eventual results remain attributed to that original control/product pair.
Corrected source contracts, model execution and linguistic review remain
NOT_RUN/NOT_REVIEWED until an actual corrected run completes.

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
inherited workflow blobs and the unchanged branch-only trigger. The existing
published 37f attempt is retained above; this correction candidate moves no ref
and creates no PR.
