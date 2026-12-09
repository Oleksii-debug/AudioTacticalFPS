# Versioned provider capability records

`provider_capabilities.capability_manifest(profile, capability=None)` describes
only the client adapter and the capabilities explicitly selected on a validated
`ProviderProfile`. `capability_summary(profile)` provides readable selection
information. Both functions are read-only: they do not discover services, read
settings or credentials, load engines, send a request, reserve money or authorize
execution. A manifest is a fresh JSON-compatible dictionary.

## Versions and scope

The manifest schema is `resonance.provider-capabilities/1`. Each selected task
has a local descriptor identifier and descriptor version. These version the
Resonance description, not a provider release or an installed model. Typed
requests that have no explicit schema/version field report `request_schema:
null`; the record does not invent a wire field. Google v2/v3 and ElevenLabs v1
are separately identified as API versions. Qwen uses its existing
`qwen2.5-translation-native-chatml/1` request protocol. Selected-audio STT uses the
existing `resonance.elevenlabs-selected-pcm/1` fingerprint schema and
`resonance.optional-stt-result/1` result schema.

The six adapter IDs remain `openai-compatible`, `elevenlabs`,
`google-translation-v2`, `google-translation-v3`, `libretranslate-local`, and
`qwen-local-translation`. ElevenLabs STT is a dedicated capability/profile on
`elevenlabs`. The Hy-MT3 background route is an explicit variant on the selected
`libretranslate-local` profile. Neither is counted as another installed adapter.
A profile name, chosen model alias, adapter count or language-list response does
not prove model installation, service availability, model identity, language
quality, commercial rights or price.

## What the records state

| Contract | Input admitted by this client | Output and boundary |
| --- | --- | --- |
| Compatible LLM | UTF-8 text up to 262144 bytes; serialized request up to 512 KiB | One assistant text choice in non-streaming JSON. Supplied completion reason must be `stop`; tool/function calls are refused. Local responses: 4 MiB; remote responses: 128 MiB. |
| ElevenLabs generation | Selected text and model; TTS requires a bounded voice ID. Music prompt ≤4100 characters, requested duration 3–600 seconds. Effects request 1–30 seconds. | `audio/mpeg` is requested. The gateway retains bounded returned bytes and does not independently verify codec, duration, listening quality or voice rights. |
| Google v2/v3 | Plain-text translation chunks ≤5000 characters; explicit source or auto detection | Bounded JSON and decoded text ≤200000 characters. Language inventory is unknown until an explicitly authorized query. V3 glossary requires matching project/non-global location and explicit source. |
| Local LibreTranslate | Explicit numeric loopback, no credentials; plain-text chunks ≤5000 characters | Selected service declares directional language pairs. That declaration does not attest models or server egress. Exact Hy-MT3 alias additionally admits EN↔UK background requests, with text ≤16384 UTF-8 bytes and background ≤2048 UTF-8 bytes. |
| Local Qwen | Explicit EN↔UK; rendered prompt UTF-8 bytes +64 reserve ≤2048 | Exact native completion receipt; output ≤1536 tokens and total context ≤4096. Model alias and `/v1/models` declaration are not a weights certificate. No automatic source detection. |
| ElevenLabs selected-audio STT | Dedicated Scribe v2 profile; one selected PCM WAV, mono/stereo, width 1–4 bytes, 8–192 kHz, 0.1–600 seconds, file and canonical copy ≤16 MiB | Metadata-free PCM copy with generic filename; multipart ≤16 MiB+8192. JSON response ≤4 MiB; transcript ≤2 MiB. No webhook, URL fetch, diarization or timing qualification. Original audio stays unchanged. |

Translation response bytes are bounded at 1 MiB. Transport budgets are 600
seconds for local LLM/translation POST operations and 120 seconds for remote
operations and ordinary discovery; individual socket I/O uses at most 30
seconds. These are client transport budgets, not provider speed promises or
instantaneous cancellation guarantees. Total remote prices and actual billing
remain unknown; the ledger stores explicitly approved estimates. Local
translation uses zero remote reservation without a claim about runtime costs.

Cancellation is cooperative and closes the local transport when checked. A
request that was submitted but has no accepted completion remains uncertain;
its reservation is not automatically released and it is not retried. The user
must review/reconcile it before continuing that job. Stop cannot certify
provider-side cancellation or a refund. Historical saved/moved receipts grant no
execution permission. New data submission still requires the existing exact
profile/request approval and mode checks.

## Verification

`tests/e2e/test_provider_capabilities.py` compares records with actual typed
request admission, request routes/schema constants and transport budgets. It
checks byte/character limits, direction and background restrictions, audio
request bounds, the current LLM completion guard, the selected PCM STT path,
JSON isolation, unsupported selections, absence of credentials/endpoints, and
no discovery/vault/settings/write/network/process effects. These are client
contract checks. They do not claim a new real cloud request or model run.
