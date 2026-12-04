# Hy-MT2 caller source contracts — 2026-12-04

This unreferenced source checkpoint completes four whole prospective modules: the unchanged 20 protocol contracts from 0e9d1466206c94a110d23d028ef56147786e95dd, 12 inert GGUF/native-EOG contracts, 14 source/acquisition/ordinary-owned-process contracts, and 10 numeric-loopback contracts. Planned total: 56. No source test, model download, native process, application build/install, or linguistic acceptance is claimed.

The model/runtime/metadata lock and all 17 retained small original inputs remain exactly those in checkpoint c85915c56731b360bbf07316f49c8bd54ba32385 and accepted inspector proof 052c9960be2ebd0af49e3f90ddc22ef297c34d5d. All 96 historical directional cases, official prompt, sampling, two-thread/2048-context/180-second-request/600-second-readiness/10800-second-probe/14400-second-total budgets remain unchanged.

## Absolute transport deadline

The parent review found that an urllib per-operation timeout could outlive the absolute 180-second request budget. The revised probe uses one numeric IPv4 loopback socket and the pinned CPython 3.11.18 HTTPResponse parser. A borrowed RawIOBase reader recomputes the remaining absolute allowance before every actual recv, including status/header parsing. Connect/send use the remaining allowance too. After header parsing, every read, EOF, and successful completion, the same absolute deadline is checked. Observed body bytes are retained before a late-read refusal; response, reader and actual socket cleanup preserve the first error.

Finite loopback fixtures use an injected two-second limit with individually shorter delayed header/body segments; a complete delayed sequence takes three seconds. They check that the operation stops within the original combined limit, retains any received prefix, and never marks the response complete. A separate actual local-read fixture models a scheduling pause after data/EOF and requires refusal before a complete receipt. These are ordinary bounded fixtures, with no deliberate crash or unsafe memory activity.

## Original native debug bytes

Pinned b6099 server.cpp logs individual token pieces at debug level, which can contain an incomplete UTF-8 sequence. Loaded token-role admission now scans the original raw bytes for only the fixed ASCII print_info rows and decodes only each matched token piece. Original stderr bytes/hash remain exact. The whole native EOG/default-role comparison is unchanged. One inert case retains a nonmatching invalid-UTF8 debug row.

## Required import dependency

Current setup_local_model.py imports carr_library.assistant.translation_qwen through the real assistant initializer; that initializer imports service and state, whose eager FileLock import requires filelock. An independent full direct-import closure read found no other eager third-party dependency for these selected helpers. The qualification requirements retain the exact existing current0c filelock==3.29.0 two-hash entry from packaging/windows-cp311.lock, blob70203838a49053d37fb3f3edc79bcdf223a40f4b. The forthcoming isolated gate will install that one pinned wheel with --no-deps --only-binary --require-hashes and retain its environment identity; it will not bypass the real package initializer.

The source-first receiver, six complete evidence oracles, exact manifest and fresh literal workflow remain a separate pending control checkpoint. Native execution remains NOT_RUN and quality NOT_ACCEPTED.
