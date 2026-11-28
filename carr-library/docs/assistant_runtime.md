# Local assistant and optional provider connections

The assistant executes a reviewed list of local operations. The default planner
uses deterministic guided commands in English and Ukrainian. A separately
installed, explicitly enabled loopback chat server can propose a more flexible
plan. Neither a language model nor a document may extend the selected library,
input folders, output directory or tool permissions.

## Commands available now

Enter one command per line. Text within quotation marks is data and is not
interpreted as another command.

```text
Створи бібліотеку "Історія"
Імпортуй папку "C:/Books/History"
Знайди "залізничний транспорт"
Покажи книги
```

The equivalent English commands are `Create library`, `Import folder`, `Search`
and `List books`. `Import "path"` imports a single PDF, EPUB, DOCX or UTF-8 TXT
file through the existing isolated import queue. Nested folders are scanned
within explicit file/byte/time budgets. Existing duplicates, quarantine and
review requirements retain their normal library behavior.

`Extract "edition-id" as "reading.txt"` writes an authenticated reading copy
through the existing Reading Desk. Extracted source segments remain unchanged;
blank lines separate segments. This does not approve unreviewed source text or
create a quotation. `Backup "backup-name"` requires the separate **full backup**
permission because it includes every workspace in the selected application
data directory.

`Produce audio: script` or `Озвуч: сценарій` passes the remaining text to the
integrated production director. Actual available voice IDs must be selected or
provided in a structured plan. The callback must return real completed files;
a textual statement of success is rejected. A stable operation ID connects
assistant retries to the same production job.

The initial parser does not claim arbitrary-language understanding. Unsupported
or ambiguous instructions stop at preview without running anything. It has no
delete, shell, Python, browser, credential-reading, publishing or arbitrary
network tool. Source contents and provider responses are never reinterpreted
as executable instructions.

## Native host API

```python
from pathlib import Path
from carr_library.assistant import AssistantService, Scope

service = AssistantService(app, production=production.assistant_callback)
scope = Scope(workspace_id=selected_workspace,
              input_roots=(Path(selected_input_directory),),
              output_root=Path(selected_output_directory))
plan = service.preview(instruction, scope)
# Display plan.summary or plan.to_json() and the selected scope before Run.
job_id = service.submit(plan)
report = service.run(job_id, cancelled=cancelled, progress=progress)
```

`progress(completed_steps, total_steps, message)` receives execution status.
`pause`, `cancel`, `resume`, `get` and `jobs` persist across application restart.
Pause and cancellation preserve completed steps and underlying import/render
checkpoints. `Scope(allow_create=True)` explicitly permits creating a new
workspace; it cannot be combined with an already selected workspace.

Plans use `carr-assistant-plan/1` JSON with `steps` containing `tool` and
`arguments`. A proposed JSON plan may omit scope and use the scope selected in
the host. It cannot supply a different scope. `audio.produce` accepts `text` or
`script`, plus optional `voice_ids`, `title`, `format` and `stems`. The operation
ID is assigned by the executor rather than by model-generated arguments.

## Recovery and source integrity

Jobs use atomic, fsynced JSON under `state/assistant`. Operating-system file
locks prevent concurrent runners and release after process failure. The root
backup service can snapshot these files; lock and temporary files are not
recovery data. A restored job is bound to its original application directory;
review and resubmit its plan after moving to another location.

Create-library operations use a deterministic workspace ID inside the existing
authorized application transaction. Imports reuse the existing durable import
batch and revalidate its original selected file/folder scope on every resume.
Completed outputs are checked by path, size and SHA256 before reuse. Changed
outputs are not overwritten or silently re-rendered. If a crash leaves a
complete backup before the assistant records its receipt, the job requests
review instead of creating another backup or claiming unverified success.

Original bytes, source revisions and quotation approval remain managed by the
existing library services. User edits to a reading copy do not change them.
Symbolic links, Windows reparse points, network paths and output traversal are
rejected. A local trusted application data directory is still required; this
is not a sandbox against another process running with the same user's rights.

## Optional profiles and OS credentials

`ProfileStore(app.root / 'state' / 'providers')` stores non-secret
`ProviderProfile` objects. Each account has a separate stable profile ID, name,
adapter, endpoint, model, capability set, optional voice ID and opaque
`credential_ref`. Profiles are disabled by default. Multiple accounts for the
same service remain separate.

`WindowsCredentialVault.put(profile_id, secret)` writes a generic credential
to the current Windows user's Credential Manager and returns an opaque
reference. `get` resolves it just before a selected provider request; it is not
available as an assistant tool. `delete` removes it. There is no plaintext file
fallback, and non-Windows hosts cannot store these credentials through this
adapter. Profile exports clear credential references and disable restored
connections. The new device must reconnect each account. No provider test is
performed on save, open, import or application startup.

## Request and review a local model proposal

The existing **Local assistant** dialog defaults to guided commands and typed
JSON. Its **Planning source** selector additionally lists enabled, explicitly
local `openai-compatible` profiles with `llm.chat`. Create these in **AI and API
connections**, using a numeric loopback endpoint and the model ID your already
running server exposes. Opening either dialog does not contact or start a server.

Choose a local profile and **Preview plan** to request a proposal. Only the goal
text is sent; selected folder contents and library documents are not added.
The shared provider gateway uses a 120-second request budget and an 8 MiB response
limit for planning. Cancellation or a reached deadline may wait for the pending
network read, whose timeout is at most 30 seconds. The result must pass the same typed tool, argument, workspace
and path checks as a guided plan. The request is cancellable in the background.
Editing the goal, selected scope or profile discards a pending response and
invalidates a reviewed plan. **Run / resume** is a separate action that records
and executes the reviewed plan through `AssistantService`.

The CLI uses the same boundary. In PowerShell, for a configured profile named
`chosen_local`, the two separate invocations are:

```powershell
python -m carr_library assistant --data-dir "C:\ResearchLibrary" --list-local-profiles
python -m carr_library assistant --data-dir "C:\ResearchLibrary" --instructions "goal.txt" --allow-create --local-profile chosen_local | Set-Content -Encoding utf8 "reviewed-plan.json"
# Open and review reviewed-plan.json, including every operation and its scope.
python -m carr_library assistant --data-dir "C:\ResearchLibrary" --instructions "reviewed-plan.json" --allow-create --run
```

Repeat the exact workspace, input/output folders and permissions when executing
the reviewed JSON. Scope changes are rejected. `--local-profile` cannot be
combined with `--run` or `--resume`, so execution never regenerates a different
model proposal. Listing profiles makes no model request. Provider errors produce
no executable proposal. The protocol and native control fixtures validate this
flow; an actual local model and its planning quality require separate acceptance.

## Implemented provider protocol adapters

| Adapter | Operations | Protocol |
| --- | --- | --- |
| OpenAI-compatible | Text chat and proposed plans | Explicit endpoint plus `/chat/completions`; text messages, selected model, bounded tokens, optional JSON-object response |
| Local llama-server-compatible | Optional local plan proposal | Same chat protocol, explicit `127.0.0.1` or `::1` endpoint; no automatic server launch or model download |
| ElevenLabs | Speech | Official `/v1/text-to-speech/{voice_id}`, selected model and text; MP3 response |
| ElevenLabs | Explicitly approved transcription of one retained recording | Official `/v1/speech-to-text`, `scribe_v2`, reviewed file upload and bounded JSON response |
| ElevenLabs | Instrumental music | Official `/v1/music`, explicit prompt/duration and instrumental flag; MP3 response |
| ElevenLabs | Sound effect | Official `/v1/sound-generation`, selected prompt and duration; MP3 response |
| Google Basic v2 | Plain-text translation and supported-language declarations | Official fixed endpoint, `nmt`, explicitly selected text, API key in the OS vault |
| Google Advanced v3 | Plain-text translation, existing glossaries and directional language declarations | Explicit numeric project and region, `general/nmt`, exact model/glossary receipts and an expiring OAuth token in the OS vault |

The [translation workspace guide](translation_workstation.md) describes account
setup, source-bound book/range selection, transfer approval, restart, offline
export and the shared CLI. Translation uses the same provider and durable-job
boundaries; its local-model and linguistic-quality limits remain explicit there.

The [remote transcription workflow](REMOTE_TRANSCRIPTION.md) uses the existing
Gateway, credential vault and usage ledger for one explicitly reviewed recording.
It requires fresh transfer approval; restored consent stays inactive. Its local
budget reservation is not a provider-enforced billing cap. It does not upload
other library content or automatically retry an uncertain request.

Vendor polling, native voice-catalog discovery and dynamic vendor pricing are
not implemented by this adapter set. These entries describe implemented request
protocols, not successful live-account tests or a promise that an account,
subscription, model or region supports each option.

Official protocol references inspected on 2026-11-26:

- [Windows CredWriteW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew)
- [Chat completions](https://developers.openai.com/api/reference/resources/chat)
- [llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [ElevenLabs speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)
- [ElevenLabs music](https://elevenlabs.io/docs/api-reference/music/compose)
- [ElevenLabs sound effects](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert)

These are protocol adapters written for this product. No vendor implementation,
weights or SDK was copied. Model selection, exact weight provenance, licensing,
hardware performance and native-language tool-selection quality remain separate
acceptance steps. A local server is a user-managed trusted component; its own
network behavior must be configured and checked independently.

## Remote call authorization and limits

`Gateway(..., mode='LOCAL_ONLY')` denies remote operations **before opening a
connection or resolving a credential**. A local profile must also be explicitly
enabled; only a loopback numeric IP is accepted. The application does not use
proxy environment variables, follow redirects, or automatically fall back to
a remote service.

`APPROVED_REMOTE` or `HYBRID` additionally requires an unexpired `Authorization`
matching the exact task, account profile, endpoint, operation, selected data
class and optional request checksum. Whole-library uploads are not a permitted
data class. The user supplies a call-count limit, currency and budget, and each
call has an explicit maximum-cost reservation. Unknown costs stop for review.
These are accounting controls over the user-approved bounds; they are not a
guarantee about a vendor's eventual invoice. Actual cost stays **unknown** unless
separately reconciled; token usage is not presented as a billed currency amount.

The usage ledger records request/output hashes, account/model/operation, status,
declared cost bound and numeric usage. It omits credentials, source passages and
provider error bodies. Responses are bounded by bytes/time, checked against the
expected content type, and atomically published to new paths. Unsolicited tool
calls and echoed credential values are rejected. Audio responses still need
the studio's codec/duration/quality checks before final production acceptance.

Every attempted operation ID is recorded before transmission. A network error,
timeout or uncertain result retains its reservation and blocks automatic retry.
The user must reconcile the existing output/charge before authorizing another
operation. No real paid or external provider call is part of the automated tests.

## Verification scope

The focused local-planning suites cover profile selection, typed permissions,
separate review and execution, cancellation, changed-input/profile rejection,
and background voice discovery. Their loopback cases use actual HTTP and CLI
subprocesses with a synthetic server bound to `127.0.0.1`; the handler cases use
widget and scheduler stand-ins. They do not execute a language model or load weights.

The installed Windows probe `scripts/windows_local_planning_smoke.py` checks real
wx controls, focus, the shared gateway and durable execution with synthetic
loopback responses. Automated button events do not establish manual keyboard or
NVDA acceptance. This probe and the focused suites must run again for a composed
build; native results from a donor branch do not qualify the new build.

The automated suite exercises real SQLite workspaces, nested UTF-8 imports,
scoped retrieval, exact Unicode reading-copy export, restart, interrupted create
reconciliation, output tampering, queue substitution, parallel-run locking,
cancel/pause, invalid tools and path boundaries. Provider tests use actual local
HTTP servers for response handling and account routing; remote routing uses a
mock TLS transport with synthetic credentials. They cover local-only no-egress,
wrong account/destination/task/data/operation, redirects, untrusted responses,
secret redaction, request/response limits, declared-budget enforcement and
uncertain-charge retry rejection.

On Windows the credential test creates, reads and deletes only a new synthetic
credential. On other hosts it verifies the vault refuses storage. Local tests
do not establish native Windows/NVDA interaction, actual vendor acceptance,
real local-LLM inference quality or voice/music listening quality.
