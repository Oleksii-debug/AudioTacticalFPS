# Reviewed remote speech transcription

This optional workflow uses the current provider gateway and the existing
transcription job store. Local transcription remains a separate explicit
action. Listing profiles, preparing a job, opening saved text and verifying a
backup do not upload a recording.

## Prepare and approve one recording

1. Open **Settings > AI and API connections**. Create an ElevenLabs profile
   with **Speech transcription (scribe_v2; separate exact audio upload review)**.
   Connect its credential through the existing vault. A transcription profile
   has only this capability and explicitly selects `scribe_v2`.
2. Open **Tools > Local speech transcription**, then **Reviewed remote
   transcription**. The transcription-profile action in AI and API connections
   opens the same workspace.
3. Choose **New job**, one audio/video file, the saved profile, a title, and an
   input language: `auto` or a two- or three-letter code such as `uk`, `en` or
   `slk`. Choose **Prepare retained recording**. This copies and verifies the
   selected recording inside the current library and freezes the profile and
   request. Preparation retrieves no credential and sends no request.
4. Enter an explicit estimated reservation in USD. The field starts blank.
   Values are from 0 to 10000 with at most six decimal places. This is a local
   budget reservation, not a price quotation or guaranteed maximum charge.
5. Choose **Review exact upload**. Read the retained filename, byte count,
   SHA-256, account/profile, model, language, request fingerprint, estimate and
   expiry. The review lasts at most five minutes. Consent starts unchecked and
   is cleared when the review changes.
6. Check **I approve uploading this exact retained recording to the displayed
   account**, then choose **Send reviewed recording**. The confirmation defaults
   to **No**. Only **Yes** for the still-current library, job and exact review
   submits one request.

Multipart metadata uses a generic filename and omits the original local path.
The saved job keeps path provenance locally. Names or other private content
inside the recording are still part of the uploaded bytes.

The route explicitly enables normal provider logging/retention
(`enable_logging=true`), disclosed before approval. It does not claim enterprise
zero retention. Paid transcript editing, key terms, speaker-library/role
processing, multichannel recognition, webhooks, remote file URLs and additional
provider exports are not requested.

## Saved response and text

The original response and exact current usage record are retained before text
outputs are accepted. Completion binds the retained input, prepared definition,
reviewed attempt, response, usage row and four generated files:

| File | Meaning |
| --- | --- |
| transcript.txt | Full provider transcript string, with the output's final newline. |
| transcript.json | Passive normalized transcript and word timing observations, with a hash of the exact provider transcript string. |
| transcript.srt | One cue per returned word, using provider-reported timing. |
| transcript.vtt | The same word timing in WebVTT. |

Subtitle cue payloads escape markup and neutralize line breaks and cue arrows.
The retained response and TXT/JSON preserve the provider wording. Timing is not
independently aligned or measured by this application. A response is not a
transcript- or language-quality qualification. Actual provider charge remains
unknown; the usage record contains the estimate and local operation outcome.

**Verify saved outputs** rechecks saved bytes and completion. **Edit reading
copy** opens the existing narration editor with a separate copy. Editing it
does not change the retained recording, response, receipt or transcript files.

## Stop, Close and interrupted publication

Stop and Close use the existing shared desktop operation and owned process
family. The modal waits for settlement. The temporary live approval stays owned
through process cleanup and is then removed.

An attempt is recorded permanently before launching its child. Timeout,
cancellation, provider error, changed scope or uncertain charge never causes
automatic retry, service substitution or another upload. Reopening a saved job
does not restore active consent. A recorded attempt cannot be submitted again
through that saved job.

**Recover retained response** finishes local publication without a provider,
credential or child process. It accepts an already published response/usage
pair. It can also adopt one settled private response after a failed publication
when the existing current ledger contains the exact completed operation bound
to that response and attempt. If only the response survived, its missing usage
file is rebuilt from that actual ledger row.

Recovery refuses multiple stages, unknown files, retained live approval,
changed inputs, aliases, conflicting receipts and a missing or uncertain ledger.
It does not invent successful billing or replace a competing destination. An
error after an actual atomic move leaves the committed data available for
another explicit local recovery. If the result remains uncertain, preserve it
for review and check provider billing before creating a separate newly approved
job.

## Complete-library backup and restore

Remote jobs use the existing `transcription-jobs` namespace and complete-library
backup owner. A snapshot validates retained inputs, definitions, response/usage
pairs, output files and completion records. Unknown or incomplete private
request material is not silently adopted into a backup.

Restored completed jobs are passive historical data. Verification, export and
reading copies need no current provider, credential, model or network.
Snapshots carry no active upload consent. A new paid request needs the current
connected profile and a fresh exact review in the destination library.
Interrupted private-response adoption requires its matching actual local usage
ledger; restore does not manufacture one.

## Current owners and limits

The route extends `providers.py`, `TranscriptionService`,
`transcription_state.py`, `transcription_backup.py`, `transcription_exports.py`
and the current desktop session. `transcription_remote.py` defines typed
requests, passive receipts and bounds; `transcription_remote_worker.py` performs
one gateway call under the existing process owner. `ui/transcription_remote.py`
is the explicit review workspace.

No second provider registry, credential store, execution owner or backup owner
is introduced. A local supplied-model receipt is not reused as a remote
transcript receipt.

| Boundary | Limit |
| --- | --- |
| One selected retained recording | 24 MiB |
| Admitted suffixes | WAV, FLAC, MP3, M4A, OGG, OPUS, AAC, WMA, WEBM, MP4, MKV |
| Live review | At most 300 seconds |
| One owned remote operation | 120 seconds |
| Provider response | 8 MiB |
| Transcript text | 100000 characters |
| Word timing observations | 10000 words |
| Output set | Exactly TXT, JSON, SRT and VTT |

Suffix admission is not a claim that every container or codec was recognized by
a live service. The operation allowance can expire after submission and cannot
establish that a cancelled request was free.

## Qualification boundary

Portable contracts exercise typed requests, approval, real files, SQLite usage,
backup/restore, the actual owned child and current desktop worker. Credentials
and provider transport are synthetic. Execution results must be attributed to
the exact tested revision; this document establishes no runtime success.

A real paid request, language accuracy, actual billing, production TLS
connectivity, native keyboard/screen-reader behavior and NVDA remain separate
checks. Tests do not download or configure a private credential, service,
runtime or model.
