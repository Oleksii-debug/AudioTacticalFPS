# Reviewed remote speech transcription

The existing **Settings → AI and API connections…** window can send one explicitly selected WAV file through an ElevenLabs transcription profile. Local and supplied-engine transcription remain available through their existing workflows.

## Choose and review one request

1. Add a separate **ElevenLabs speech, transcription, music and sound effects** profile. Choose **Speech transcription (explicit PCM-WAV file)** for its capability and enter the reviewed model ID, either `scribe_v2` or `scribe_v3`. The endpoint is `https://api.elevenlabs.io/v1`; the existing credential vault owns the API key.
2. Select the saved profile and choose **Run a reviewed task**. In **Review remote speech transcription**, choose a PCM16 WAV file and a new transcript JSON filename.
3. Keep the language as `auto`, or enter an explicitly chosen two- or three-letter lowercase language code. Enter your reviewed maximum cost estimate in USD, with at most six decimal places.
4. Choose **Review selected audio**. The existing desktop worker validates the file under the current library's shared resource policy. This preparation does not retrieve a key, create a charged operation or send a request.
5. Read the separate confirmation: provider, endpoint, requested model, exact source SHA-256, byte count, sample rate, channel count, frame count, requested language, destination and cost estimate. Only an affirmative answer permits the request.

The provider may retain submitted audio and transcripts according to its terms. This integration does not claim zero retention or an actual billed price. The recorded amount is the user's approved estimate. Verify the relevant provider terms and current price before approving paid work.

The source is rechecked after resource admission and again before transmission. The request carries an immutable copy of the reviewed bytes. Changing the file, selected profile, library or task owner invalidates the earlier approval. Opening settings or selecting a profile never enables automatic requests.

## Accepted input and explicit bounds

The initial adapter accepts one RIFF or RF64 WAV containing signed PCM16, with one or two channels, a sample rate from 8,000 through 192,000 Hz, at least 100 ms of frames, and at most 32 MiB of total file bytes. It reuses the application's current WAV parser. Other formats need an explicit conversion through the existing media workflow before this review.

This route uses the existing synchronous `/speech-to-text` endpoint. It requests word timestamps and disables diarization, audio-event tagging, webhooks and multichannel transcript routing. It does not submit URLs, capture a microphone, select extra paid formats, silently substitute a model or automatically retry.

Preparation uses a 60-second operation allowance. The approved operation uses a 180-second cooperative allowance, including at most 60 seconds of resource admission; the existing transport retains its own 120-second elapsed-time checks and bounded socket operations. Each admitted task declares one CPU slot and 256 MiB of cooperative RAM allowance; export also declares 16 MiB on the selected output volume. These are policy reservations, not measured RAM peaks or operating-system hard limits. No GPU capability or GPU reservation is inferred.

The response is limited to 8 MiB and 50,000 word/event entries. Transcript text and combined entry text each have a separate 1 MiB UTF-8 limit. Invalid UTF-8, duplicate JSON keys, non-finite numbers, unsupported response variants, unbounded strings, reflected credential material and times outside the submitted audio are refused. Timestamp bounds and ordering describe provider estimates; they do not prove alignment or recognition accuracy.

## Review the saved derivative

The new JSON file has schema `carr-provider-transcription/1`. It records the exact source identity and geometry, selected profile fingerprint, requested model and language, request fingerprint, raw provider-response SHA-256, normalized transcript and bounded word times.

The service does not attest the remotely executed model, infer unavailable billed cost or turn the generated transcript into authenticated quotation evidence. Compare its text, detected language and estimated word times with the source before scholarly or production use.

The existing budget ledger remains the only charged-operation store. A paid task's live shared resource reservation uses the same operation ID as its existing ledger row. Shared Tasks may display that recorded charge state without reading an API key or opening the transcript. Preview reservations are temporary and do not create a ledger operation.

**Cancel current operation** remains available while the existing worker prepares, waits or runs. Cancellation after possible transmission can leave the charge state uncertain; reconcile it before deciding on any new request. A completed provider response is never automatically resent because its local destination changed. If publication fails after the response was completed, the existing controller retains its result file and reports the recovery path with a do-not-repeat notice. Review that retained result rather than repeating paid work.

A changed library or destroyed window cannot adopt an old result or revive its confirmation. The owning desktop worker settles before its live controls are restored. A newer task's controls and progress remain under that newer task's ownership.

## Qualification and repeatable acceptance

Portable source and isolated installed contracts are selected in:

- `tests/e2e/test_provider_transcription.py`: current parser, profile/request binding, finite response parsing, real broker/ledger/export, cancellation and stale-source controls.
- `tests/ui/test_provider_transcription.py`: actual existing desktop worker methods with modeled native controls, including stale-owner settlement.
- `tests/loopback/test_provider_transcription_http.py`: actual bounded numeric-loopback HTTP framing, multipart bytes and failure/cancellation behavior. DNS, TLS and provider responses are controlled in this fixture. No public API is queried.
- The existing `tests/packaging/test_ci_check.py` checks the narrow explicit loopback selector and continues to reject other network scopes.

The separate native Windows entry is:

~~~text
python -I -B scripts/windows_provider_transcription_smoke.py --source . --report source-provider-transcription.json
python -I -B scripts/windows_provider_transcription_smoke.py --expect-installed --report installed-provider-transcription.json
~~~

Its schema is `carr-native-provider-transcription/1`; the planned successful path requires 29 unique checks and nine loaded-module identities before and after. It executes the actual Settings route, native fields/buttons, current desktop workers, shared broker, current ledger, PCM parser and create-only writer. The transport and vault are synthetic, and native picker/consent answers are deliberately controlled. The probe retains its 180-second watchdog.

Source review is not runtime qualification. At the time this implementation is prepared, its new portable, HTTP and native cases are **NOT_RUN**. Actual paid API operation, real credential-vault use for this route, recognition quality, microphone capture and manual NVDA acceptance remain separate checks; no earlier workflow result transfers to this implementation.

## Primary endpoint references

Reviewed on 2026-11-28 against the provider's own API documentation:

- [ElevenLabs — Create transcript](https://elevenlabs.io/docs/api-reference/speech-to-text/convert)
- [Machine-readable form of the same endpoint contract](https://elevenlabs.io/docs/api-reference/speech-to-text/convert.md)

The documentation describes the synchronous multipart endpoint, `model_id`, optional language selection, word timestamps, response language/text/word fields and the current `scribe_v2`/`scribe_v3` model choices. This application deliberately admits the narrower input and response bounds above. Provider availability, account eligibility, billing and terms must be checked for the account actually used.
