# Optional voice-cloning and image-text adapters

This adds the missing external media request types from owner brief section 14
and V3-11. The ordinary local voice and Tesseract routes remain independent.
The adapters use the existing selected-profile approval, credential binding,
network policy and durable budget ledger. They perform no network access at
import, profile selection, file selection or request construction.

## Selected-file and authorization contract

`VoiceSample.from_path`, `VoiceCloneRequest.from_path` and
`OcrRequest.from_path` read only an explicitly selected ordinary local file
through the existing `security._files.read_bytes` snapshot guard. Request data
is immutable. Its size, SHA-256, media type, original basename, selected profile
and options enter the review fingerprint. Subsequent replacement of the local
file does not change the already reviewed bytes. Selecting a different file,
account, model, voice name or image detail requires a different approval.

Voice cloning additionally requires exact `rights_confirmed=True`, representing
the user's right and the speaker's consent to clone those selected recordings.
This acknowledgement does not authorize network transmission or spending.
LOCAL ONLY continues to block external requests; a local compatible service
still requires explicit loopback permission. Existing operation IDs retain
complete or uncertain states across reopen and cannot silently replay.

## ElevenLabs Instant Voice Cloning

The documented route is `POST /v1/voices/add` with multipart form data, a
name and audio files; authentication uses the selected account's API credential.
The adapter supports WAV and MP3, 1–10 selected samples, with a 25,000,000-byte
total application limit. Each upload uses an anonymous `sample-N.ext`
filename. The original filename and local directory are absent from the wire.
The profile's `ivc` marker describes this adapter; it is not a selectable
model parameter sent to the endpoint.

The decoded result retains `voice_id`, `requires_verification` and any
protected-library match. A match with a contradictory false verification flag
is refused. Creation does not prove that the voice can be used, that verification
is complete or that a clone sounds accurate. No automatic synthesis follows.

Primary references:

- https://elevenlabs.io/docs/api-reference/voices/ivc/create
- https://elevenlabs.io/docs/eleven-api/guides/how-to/voices/instant-voice-cloning

## Image text through a compatible vision model

The documented Chat Completions format supports an image data URL in a user
message. The adapter sends one selected PNG/JPEG to `/chat/completions`
with the selected vision-capable model, fixed literal-transcription instruction,
`stream=false` and an explicit detail setting. It never follows a remote
image URL. Default `auto` is suitable for the generic compatible interface;
availability of other detail levels depends on the selected model.

Application bounds are 8 MiB, one frame, 16 million pixels and 8192 pixels per side.
The existing Pillow dependency verifies the container and its declared format.
These conservative limits are distinct from vendor-wide or model-specific limits.

A complete response must contain one text choice with `finish_reason=stop`;
truncation, filtering, tool calls, refusal and ambiguous JSON are rejected. An
empty string is a valid explicit no-visible-text result. Literal text is
preserved, including Unicode and line breaks. It remains an unverified derivative:
no quotation approval, language-quality claim or source replacement occurs.

Primary references:

- https://developers.openai.com/api/docs/guides/images-vision?api-mode=chat
- https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create

## Response and recovery boundaries

The gateway requires an appropriate JSON content type and bounds complete raw
responses to 64 KiB for clone metadata or 4 MiB for image text. Decoders reject
duplicate keys, nonfinite numbers, invalid UTF-8/NUL, excessive structure,
unexpected result shapes and credential reflection in both output and metadata.
The durable ledger retains the exact raw-response checksum. A request that may
have been submitted but does not produce an accepted result remains uncertain;
the adapter never retries or attempts another provider automatically.

## Qualification scope

The focused source suite parses actual multipart bytes independently, decodes
the exact image data URL, checks immutable file review, refusal and verification
handling, and exercises the real gateway and durable SQLite settlement with
controlled response fixtures. The owned OCR TCP suite uses the production direct
transport to one test-owned numeric-loopback port and rejects other DNS/connect
destinations. It includes cancellation after upload, malformed or oversized
responses, credential reflection, completed reopen and uncertain no-replay.

The execution host became unavailable during preparation. After reconnection,
the two focused suites completed on Python 3.12.16 with pytest 9.0.2 and Pillow 13.0.0:
**72 PASS, 0 FAIL/ERROR/SKIP**, 1.178 seconds, 2026-12-09T14:36:12Z. Command:

```text
PYTHONPATH=src:<pinned-test-dependencies> python -m pytest -q tests/e2e/test_provider_media.py tests/loopback/test_provider_media_wire.py
```

Exact Git blobs: gateway dd9dca31ce93856f09b0fa164f67f9cf4f826852;
shared multipart/STT c23f5a827df38c62b09123f3fff9c97fd3bb1b28;
media module cb8d024d63ce2f7ea1155063d8dd416150a3cc8c;
media contracts 4eb42d4f0d51315f431e289b02fe9cf860e3f73d;
owned OCR TCP bcdefe692c25f33d9b39498cf1e8b2271c4e690c.
Original JUnit SHA-256:
0129e85e4adbe96561f74cf333c29ec7be3f322aa368713a4e94db649fb9183a.

This is Linux source/transport evidence. Windows and the final composed feature
candidate still require their own exact workflow and native UI results. No paid vendor call,
private sample upload, real cloning/vision inference, voice-quality judgement
or linguistic-quality result is claimed by these synthetic fixtures.
