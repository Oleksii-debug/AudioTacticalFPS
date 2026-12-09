# Optional selected-media adapters: canonical audio and image text

This composition keeps the qualified selected-audio implementation from PR #3680.
The exact source candidate is `dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2`,
merged as `4288b97a851dbbeda5561aca6b835fab93eaac55`.
The two owning files, `provider_audio.py` and `ui/provider_audio_tasks.py`,
remain byte-identical. Their capabilities are `transcription` and
`voice_cloning`; the earlier unmerged `stt` / `voice_clone` prototypes
in PR #3682 are superseded. Their original commits and failed and successful
qualification runs remain historical evidence.

The versioned capability registry is the elected PR #3686 implementation.
The elected preference store from PR #3688 is composed separately; this
checkpoint introduces no second preference store or competing audio adapter.

## Canonical selected audio

The existing adapter accepts validated, complete PCM WAV snapshots: one sample
for transcription, or one to five for cloning, with a 20 MiB total limit.
Original local paths and filenames are never uploaded. Voice cloning uses the
dedicated `instant-voice-cloning` profile, explicit speaker/right confirmation,
a separate transmission and budget approval, and repeated multipart `files`
fields. A response remains metadata about the created voice; verification,
speaker similarity and permission to use provider output are not inferred.

Run [48323630382](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382)
qualified that exact audio candidate on Linux and Windows, including owned TCP
and Windows keyboard/NVDA journeys in English and Ukrainian. The canonical
55-case audio source module, four owned TCP cases and all existing UI cases
are preserved in this composition.

## Image text through a compatible vision model

`OcrRequest.from_path` reads one explicitly selected regular local file through
the existing guarded file snapshot. The immutable request binds the exact bytes,
media type, SHA-256, detail option and selected profile to approval. Changing the
selected file or account requires a new approval. Admission itself reads no
credential and performs no network request.

The adapter sends one selected PNG/JPEG as an image data URL to
`/chat/completions`, using the selected model, a fixed literal-transcription
instruction and `stream=false`. Embedded image instructions are untrusted.
Remote image URLs are not followed. Original filenames and paths are excluded
from the body.

Application bounds are 8 MiB, one frame, 16 million pixels and 8192 pixels per
side. Pillow verifies the declared container format. These bounds describe this
application, not a claim about a vendor's maximum limits. The capability manifest
reports the actual request fields, these bounds, response budget and local or
remote transport timeout.

The complete response is limited to 4 MiB and must be JSON with exactly one
assistant text choice and `finish_reason=stop`. The decoder rejects truncation,
filtering, refusal, tool calls, duplicate keys, nonfinite numbers, invalid UTF-8,
NUL and reflected credentials in both content and metadata. An empty string is
a valid no-visible-text result. Literal Unicode and line breaks are retained.
The text remains an unverified derivative and never becomes approved citation
evidence or silently replaces the source image.

Primary interface references:

- https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat
- https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create

## Authorization, cancellation and retention

The adapter uses the existing selected-profile approval, credential binding,
network policy and durable budget ledger. LOCAL ONLY blocks remote calls. A
compatible local service still requires explicit numeric-loopback permission.
A request that may have been submitted but yields no accepted result is
uncertain. Reopening does not retry it or select another provider automatically.
Completed response hashes and operation identities retain the ledger's existing
settlement semantics.

## Qualification scope

The OCR composition has 39 focused media/gateway source cases, three manifest
cases and 13 owned TCP cases. It preserves the canonical 57-case manifest and
55-case selected-audio modules. Locally, those source modules plus the 119-case
HTTP framing module passed in full; the five existing gateway/mode/budget
regression modules passed 77 cases, and the three owned TCP modules passed
50 cases. All counts have zero failures or skips.

The strict workflow reruns the complete selected source and owned TCP modules
on Windows and Linux against the published commit. This checkpoint does not
claim a completed combined preferences/history native journey, paid vendor
inference, private audio upload, voice or linguistic quality, an application
installer, or whole Plan 7 acceptance. Those remain separate exact-source gates.
