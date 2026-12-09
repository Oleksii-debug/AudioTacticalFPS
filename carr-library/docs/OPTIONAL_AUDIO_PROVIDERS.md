# Optional audio uploads

The existing API connections dialog supports two additional, explicitly reviewed
tasks. This is the original owner brief §14 integration scope; it does not replace
the local voice registry or the supplied local transcription engine.

| Task | Existing provider | Wire contract | Saved result |
| --- | --- | --- | --- |
| Voice registration | ElevenLabs, official HTTPS `/v1` endpoint | `POST /voices/add`; multipart `name`, repeated `files`, `remove_background_noise=false` | JSON `voice_id`, required `requires_verification`, optional protected library match |
| Speech transcription | OpenAI-compatible, exact selected endpoint and model | `POST /audio/transcriptions`; multipart `file`, `model`, `response_format=json`, optional two-letter ISO 639-1 `language` | JSON text and supported language/usage metadata; empty text is a completed no-speech result |

The machine-readable supported contract is
`provider_audio.audio_adapter_manifest()`, schema
`carr-provider-audio-adapters/1`. It records the formats, bounds, permission,
privacy, cancellation, retry and verification rules independently of execution
evidence. The request fingerprint uses `carr-provider-audio-task/1` and binds the
exact profile, capability, immutable sample hashes, file inventory, voice name or
language hint, and the explicit rights confirmation.

## Ordinary route

Create or select the dedicated account in **Settings → AI and API connections**.
Voice registration uses a fixed `instant-voice-cloning` profile because that
endpoint does not accept a selectable model. Transcription uses a dedicated
profile with the exact model supplied by its service. Existing text reasoning,
speech, music, sound effects and translation profiles retain their behavior.

Choose the task, confirm the right to process and transfer the recording and
voice, then select local PCM WAV files. The final review shows the exact account,
endpoint, task, upload inventory, approved cost estimate and new result file.
Both confirmations default to refusal. Opening settings or a file dialog sends
no request. No reference recording, private voice, secret or provider call is
supplied by the application.

Only complete PCM WAV is currently supported: one or two channels, 8–192 kHz,
1–4 byte PCM samples and positive frame count. Voice registration accepts up to
five files; transcription accepts one. Combined audio is at most 20 MiB, and the
JSON response is at most 4 MiB. Other formats require an explicit prior conversion
through the existing local converter. These are bounded adapter limits, not
claims about vendor maximums or voice quality.

Files are read through the existing verified local-file reader. The exact
immutable snapshot is approved; subsequent changes to the original path cannot
change the submitted bytes. Multipart filenames are generic (`sample-001.wav`),
so local directories and original filenames are not sent as headers. The full
selected WAV contents are submitted only after the final approval; they may
include metadata within the file itself.

## Outcomes and recovery

The existing Windows credential vault, profile binding, exact job approval,
durable budget ledger, DNS scope, pinned destination, TLS, framing limits,
cancellation and atomic result publication all remain in use. Multipart bodies
are sent through that same transport with bounded blocks and an exact content
length. No proxy, redirect, automatic fallback or automatic retry is added.

Before-send refusal spends nothing. A sent request whose outcome is unknown
retains its reservation across reopening and cannot replay under its old job or
operation identity. An accepted JSON response is hash-bound to one completed
ledger row. A publication failure retains the existing recoverable result path;
it must be recovered without repeating the request. Portable library backup
continues to exclude live provider credentials, profiles and spending authority.
User-selected result exports are ordinary files; they are not silently included
in a library backup when stored outside that library.

Voice registration returns an account-local provider ID; it does not attest a
usable voice or authorize synthesis. When verification is required, the result
keeps that flag. A protected library match also requires verification and is
never automatically substituted, added or synthesized. Using any returned ID in
a later speech task requires a separate selected profile and task approval.

## Qualification boundary and references

Controlled tests use public synthetic WAV bytes, an in-memory credential store
and an owned numeric-loopback HTTP peer. They qualify file identity, actual
multipart transport, refusal, cancellation, response admission, single settlement
and reopening. They do not prove a live commercial account, billing, provider
availability, speech recognition accuracy, speaker similarity or model quality.
Those outcomes require a separately authorized real service and permitted inputs.
No paid vendor call or private recording upload is part of this qualification.

Official contracts reviewed on 9 December 2026:

- [ElevenLabs IVC creation](https://elevenlabs.io/docs/api-reference/voices/ivc/create).
- [ElevenLabs SDK IVC transport](https://github.com/elevenlabs/elevenlabs-python/blob/main/src/elevenlabs/voices/ivc/raw_client.py), which submits repeated `files` parts.
- [OpenAI audio transcription](https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create).
- [OpenAI transcription response schema](https://github.com/openai/openai-python/blob/main/src/openai/types/audio/transcription.py).

The selected model remains explicit and no model substitution occurs. Service
model availability and deprecation dates are external facts, separate from this
versioned wire contract.
