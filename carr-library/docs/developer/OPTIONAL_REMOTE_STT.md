# Optional reviewed speech transcription

This is the optional STT portion of original V3-11. It uses the current
`ProviderGateway`, `BudgetLedger`, credential vault and native file publication
primitives. The historical PR173 contributes its reviewed ElevenLabs wire
contract; its earlier runtime and provider architecture are not restored.

## Explicit scope

The installed adapter is one dedicated profile: provider `elevenlabs`, capability
`stt`, model `scribe_v2`, base `https://api.elevenlabs.io/v1`. It sends one selected
local recording, at most 24 MiB, to `POST /speech-to-text?enable_logging=true`.
Only fixed synchronous multipart fields are admitted. The source pathname,
other library documents and secrets are absent from the multipart content.

The [official endpoint contract](https://elevenlabs.io/docs/api-reference/speech-to-text/convert)
was reviewed on 2026-12-09. It documents the `xi-api-key` header, multipart file,
language code, word timestamps and normal logging. Its optional external source
URLs, webhooks, multichannel transcription, speaker library, speaker roles,
speaker names, entity processing, keyterms and transcript editing are outside
this adapter. Optional paid extras are not selected. The
[model documentation](https://elevenlabs.io/docs/overview/models) still lists
Scribe v2; this source change does not assert account access or recognition
quality for any particular language.

The client uses a narrower input limit than the public API. The provider requires
at least 100 ms of decodable audio. Local retention verifies bytes and ownership;
it does not assert that an arbitrary selected media file can be decoded or that
its speech has been correctly transcribed.

## Reviewed task and results

`show_remote_transcription` is the dedicated native task workspace. Its API
Connections action is supplied by the separate provider-preferences integration.
Preparing a job retains the selected bytes and freezes its provider, language,
network mode, explicit positive cost estimate and local budget. Sending opens a
native confirmation with **No as the default** and the complete audio identity,
provider, endpoint, model, currency and cost review.

LOCAL ONLY refuses remote dispatch. HYBRID uses the exact selected account; it
does not enable fallback or retries. The estimate is a local reservation, not
the final provider bill or a provider-enforced billing cap. The confirmation
discloses ordinary ElevenLabs logging and retention. Enterprise zero retention
is not enabled.

Keys are resolved only inside the admitted gateway operation. Shared transport
rules retain HTTPS verification, global-address pinning, response limits,
deadlines and cancellation. The adapter admits at most 8 MiB of UTF-8 JSON,
100,000 text characters and 10,000 words. Timings are finite, ordered provider
reports; they are not independently aligned to the source recording.

The result directory is published atomically and contains exact provider JSON,
normalized timed JSON, TXT and a receipt binding the selected audio, request,
profile, estimate and all output hashes. The client preserves an already
accepted result if Stop arrives after reception. Publication failure never
authorizes another provider call. Timeout, invalid response or interrupted
dispatch retains uncertain billing state. A dispatched job also refuses a
repeat when its provider ledger is missing.

Reopening is passive. A prepared job whose send-review record was already
published requires checking the operation report and preparing a new job;
the UI does not overwrite that record. Export validates the retained receipt
and publishes a new directory outside the library without any provider call.

## Portable backup

Each `remote-transcription-jobs/<id>/` directory is one typed snapshot unit:
immutable `job.json`, mutable `status.json`, one retained `source.<suffix>` and
the optional complete result. Canonical backup validates exact source, request,
derivative and receipt identities under the shared writer and job locks.

Provider keys, credential references, connection profiles, ledger reservations,
preferences and send-review authority are not copied into these jobs. Restored
data is historical. A moved/restored root requires a new job and fresh review
before any send. Completed transcript verification/export remains available
without its former provider account.

## Qualification boundary

The source workflow runs strict offline service/backup/UI-handler contracts and
an allowlisted owned TLS fixture on Linux and Windows. The TLS fixture changes
only DNS/connection location to an ephemeral numeric-loopback server, uses a
temporary certificate, retains hostname verification, and rejects every socket
destination except that owned listener. It exercises the real DirectTransport,
gateway, persistent profile store, ledger and result publication.

No live provider, paid request, actual recognition engine, application build or
installation is part of this qualification. UI-handler tests are not native
keyboard or NVDA evidence. Whole V3-11/Plan 7 acceptance remains open until the
preferences/action donor is composed, source checks pass at the exact candidate,
and the required native user journey is accepted.

The executor outage on 2026-12-09 interrupted UI test creation after a prior
local run passed 45 service/protocol/backup cases and seven owned TLS cases;
the strict loopback runner separately accepted all seven. Original source files
were recovered when the executor returned. The published commit receives fresh
source CI; those earlier counts are not substituted for exact published-byte
qualification.
