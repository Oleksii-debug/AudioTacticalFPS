# Independent favorites source and native qualification

This review accepts the exact remote commit `220a3e8d5467832c6686bc1697914eedb3322d9f`, tree `8cee94cec470cd8dc1cd7e47bb0155b17817a041`. It does not automatically qualify a later composition or close the whole plan.

## Actual results

- Source run `48429049354`: 501 distinct printed passing case IDs in each of Linux and Windows, across the same ten complete modules. The strict runner records zero failures and skips. The artifact ZIPs retain logs and exact commit/source/test trees; they do not retain XML.
- Native run `48429049457`: both English and Ukrainian product UI journeys pass. Each records 613 check events: 318 retained director events and 295 favorites events. These are repeated operational checks, not 613 distinct tests.
- All 27 speech assertions per locale bind to the original transcript's real `synth_speech` records, owned NVDA PID, selected eSpeak driver and current product process focus. They include all 19 director assertions and all eight new favorites assertions. Generated speech records are never substituted.
- All 320 loaded product module hashes, the native probe/support/observer hashes, runtime pins, 508 complete native contract cases per locale, and seven favorite fixture artifacts per locale were checked.
- Retained documents independently show versions 2 → 4 → 4 → 2, one → one → two → two clips, exact rights/provenance/recipe and clip controls, distinct reused clip identity, removal of only favorite metadata, and byte-identical retained PCM.
- Each owned NVDA process exits normally with code 0 and no forced termination. The owned temporary audio endpoint is removed.

Both consoles contain 13 Windows exception diagnostics, and NVDA logs contain DEBUGWARNING entries. These originals remain intact. Each loopback receipt reports one discontinuity and zero timestamp errors; speaker/process identity and human listening are not established. Product UI locales are English and Ukrainian; NVDA's own UI remains English, with its selected `en` or `uk` voice respectively.

## Deliverables

`independent-review.json` records the exact decision, counts, source hashes and limits. `origin.json` preserves the primary GitHub run/job/artifact metadata. `native-text-evidence.zip` contains 80 byte-exact selected entries from the two original native artifacts; `native-text-manifest.json` binds each entry to its original artifact ID, archive digest, entry name, length, CRC and SHA256.

The public text archive excludes all WAV/PCM files, copied Python/plugin source, bytecode and unrelated addon-store caches. Its sorted entries use fixed ZIP timestamps, file modes and compression settings; two independently assembled copies were byte-identical. The original native ZIP files contain those excluded payloads and are private working inputs, not public deliverables.

The earlier four failed jobs at `05dc2340` remain preserved in the existing `ci-correction` evidence. Their missing-FFmpeg source failures, both 475-check speech failures and secondary shutdown timeouts are not rewritten as successes.

## Reproduce the receipt verification

Use the existing project source-test environment. Place `en-original.zip`, `uk-original.zip`, `linux-original.zip`, `windows-original.zip` and `origin.json` in an evidence directory. Then run:

```bash
python -B verify-originals.py --repository /path/to/repository --source-checkout /path/to/exact-220-source-checkout --directory /path/to/evidence
```

The source checkout must have the exact accepted tree. The verifier reads receipts and source; it runs no test suite, native UI, model, application build, installation or remote mutation.

Physical keyboard use, physical listening, installed-application qualification, production synthesis and model inference remain `NOT_RUN`. The native fixture proves same-project save/use/remove/reopen; cross-project reuse and backups are source-suite coverage. Whole-plan and subsequent-composition acceptance remain separate.
