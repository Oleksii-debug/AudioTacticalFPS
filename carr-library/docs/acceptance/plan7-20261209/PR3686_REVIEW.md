# Independent capability-manifest acceptance review

## Verdict and exact source

PASS for the passive versioned capability-record scope of original Plan 7. No blocking correctness or API-compatibility discrepancy was established in the inspected source. This does not mark the whole plan or its separate preferences/UI/adapter execution work complete.

Reviewed source commit `5e7840a0ea0c5ff31116cc4110b1cb93a293cfb4`, tree `425410b42abada575cec1293ed4f76971aec1001`, PR #3686. The published successor `68f974e294b15627feb3ae401b3c4e960206f81a`, tree `4c16a97d8c459aace3db75b67a3f67a5fd7179e0`, changes only `docs/PROVIDER_CAPABILITIES.md`; the qualified module, tests and workflow remain byte-identical.

The actual source and downloaded receipts were independently read. No new tests, workflow runs, providers, models, registry schemas or execution authority were created by this review. The claim was published in PR comment 7554824823 before the review.

## Interface compatibility

| Coordinated caller family | Preserved contract |
| --- | --- |
| manifest_for / manifests_for_profile / supported_capabilities | Exact profile revalidation; one fresh record or records in declared profile-capability order; inventory derived from admitted adapter profiles. |
| SCHEMA / capability_record / profile_capabilities / voice_capability_record | SCHEMA is the same individual-record schema; the first two functions are direct aliases of the implementation above; the voice helper describes an already supplied existing engine Voice. |
| provider_capability_manifest / profile_capability_records | One aggregate registry schema and the same profile-record function via direct alias; no second record format. |

Only exact integer manifest version 1 is admitted. Unknown versions, wrong profile types, profile mutation that violates current admission, undeclared profile capabilities and unknown newly declared adapter capabilities refuse. The registration-aware inventory does not invent an `stt` alias.

The exact base has no `transcription_remote.py` and does not admit an ElevenLabs transcription profile. The optional helper is therefore not advertised or reached by its inventory. No execution or integration acceptance is inferred for that absent adapter. The published #3680 OpenAI-compatible transcription and ElevenLabs voice-registration routes use their existing `transcription` and `voice_cloning` names.

The coordinated preferences implementation was not part of this source receipt. Preserving its announced callable interfaces is verified here; its later actual UI/default/override composition remains a separate integration result.

## Truthfulness against actual owners

| Scope | Source comparison |
| --- | --- |
| Generic API requests | MAX_REQUEST 512 KiB, text UTF-8 256 KiB and response 128 MiB agree with providers. Local chat response 4 MiB and 600-second total budget are separate from the ordinary 120-second request budget. I/O timeout is bounded by 30 seconds and remaining total time. |
| Local planning | The separate LocalPlanRequest record preserves JSON-object format, LOCAL_ONLY, explicit loopback approval, zero budget/estimate and one call. It does not widen generic LLM permission. |
| ElevenLabs TTS/music/SFX | Existing routes, exact model/voice fields, 3–600 integer seconds and 4100 music characters, and 1–30 integer seconds for SFX match constructor and wire admission. Requested MPEG bytes are not presented as verified codec or acoustic quality. |
| Google/local translation | Current routes, 5000-character request limit, 1 MiB response limit, language-discovery semantics and Google v3 same-location glossary/OAuth behavior match current owners. |
| Hy-MT3 background | Only the exact existing model alias gets the distinct context route/request, English–Ukrainian directions, 16 KiB selected-text and 2 KiB background bounds. Generic local translator records do not acquire this operation. |
| Qwen | Existing native protocol, fixed English/Ukrainian directions, exact rendered UTF-8 prompt plus 64-token reserve against 2048 allowance, 1536 output allowance and 4096 context are preserved. No generic 5000-character promise or source detection is added. |
| Published audio owner dc07cd3 | The registry delegates the actual `provider_audio.audio_adapter_manifest()` only when the gateway exports the same request class and admits the exact profile. Routes, rights confirmation, one transcription file versus five voice samples, 20 MiB combined PCM WAV data, request overhead, 4 MiB response bound, supported channels/rates/sample widths and verification-required voice behavior match the existing adapter. |
| Local Voice | Existing supplied controls, language declarations, revision, availability reason and terms are preserved. Shared 8000-character / 256 MiB PCM ceilings are explicitly upper bounds; a selected engine may impose smaller limits. Shared rate/pitch/volume ranges match engine admission. |

The audio comparison uses the exact previously inspected #3680 source `dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2`, provider_audio blob `596c5052bda46109fdda070548d234ca938ec85f` and providers blob `c198843530e2188f28c2fb6b1a26c062ba13782e`. The earlier 150-case composed execution is retained as separately reported owner evidence, not counted as a new independent execution here. Exact 5e CI exercises registration absence on its base; later common composition must retain the existing registration-aware contracts.

## Passive behavior and permission boundaries

Source reading and the existing actual contract tests agree: lookups do not construct ProfileStore, BudgetLedger, a vault or a transport, resolve endpoints, discover voices, synthesize or contact services. Returned records contain profile identity/fingerprint but no opaque credential reference or secret value. Each call returns fresh record data.

Modes describe the existing gateway: local translation remains LOCAL_ONLY with zero reservation; generic remote profiles permit only explicit APPROVED_REMOTE/HYBRID execution; loopback approval stays explicit. The global LOCAL_ONLY default denies a remote call until separately approved. No record constructs JobApproval or changes task/profile hashes, credentials, the durable ledger or budget grants.

Prices, model/language availability, model files, voice quality, actual vendor execution and universal output rights are not asserted. The records distinguish client cancellation from server cancellation, local operation identity from provider idempotency, explicit estimates from bills, and buffered responses from streaming. Retry, fallback, polling and rate-limit scheduling are not silently promised.

## Independently consumed primary evidence

Run [48326896174](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48326896174) is successful at exact 5e source. Both primary job logs and both downloaded ZIP contents were independently consumed. Each OS reports 108 tests plus 54 subtests, zero failures or skips: capability 57; gateway 18 plus 4 subtests; controller 7 plus 50 subtests; locale 26. The four complete suite summaries are present in each retained source.txt.

| OS | Job | Artifact | ZIP SHA256 |
| --- | --- | --- | --- |
| Windows 2022 | 148384367733 | 16297490599 | 5cbcccedad88ae2c4420ce208abb79a055a44db9b434c25fb97b6bc0c8089c9c |
| Ubuntu 24.04 | 148384368446 | 16295578301 | 1d829366b2f514d447528b155ffc9498f380ce9aa054f7e0e7af598227a3ac4a |

Both tested-commit.txt files equal exact 5e. Both imported-source receipts were checked against independently retrieved source bytes, including Git blob and SHA256 computation:

- provider_capabilities.py: blob `e9edfa06fbf6a3599f4fd2c907a747b900206f0b`; SHA256 `2a16c7026e2c74b6c54842de62f05a21107f2ef9a491bb2053d517c84298dfa5`.
- providers.py: blob `e4ebd6494b267e3c4e1c6c12ae9d71c71cb7966f`; SHA256 `0d57c522ec96a359ffd212ffffa1e2e7ac0876f9992b29cdc4bc58e2b3cabef2`.

The retained receipts explicitly mark actual provider calls, native UI and application installation NOT_RUN. The result supports receiving this passive registry, including its unchanged-source documentation successor, into the final compatible Plan 7 composition. It does not independently accept future preference routing or absent adapter execution.

## References and retained local receipts

- [PR 3686](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3686).
- [Exact registry source](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/5e7840a0ea0c5ff31116cc4110b1cb93a293cfb4/carr-library/src/carr_library/provider_capabilities.py).
- [Review claim](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3686#issuecomment-7554824823).
- [Published audio owner](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3680).

The two unmodified ZIPs and machine-readable independent-verification.json are retained beside this report in `pr3686-evidence/`. Git-derived source bytes used for hash comparison are in `pr3686-source/`.
