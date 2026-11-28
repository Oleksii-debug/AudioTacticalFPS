# Typed local assistant tools

The approved-plan service retains its current execution journal and permissions. Six additional local tools compose existing reader, evidence, voice, production and PCM services. A model proposal remains an unexecuted plan until separate review and Run.

| Tool | Reviewed inputs | Result and authority |
| --- | --- | --- |
| `reader.page` | Exact edition, revision, positive page ordinal; optional topic | Current ReadingDesk text, location, metadata and verification label. It creates no search selection or quotation approval. |
| `evidence.search` | Query and optional field/tag/limit/archive selection | Bounded authenticated evidence identities and source bindings. Existing Copy/Open operations retain quotation authority. |
| `voice.list` | Optional limit from 1 to 256 | Current configured local voice IDs and declared languages; no synthesis or quality attestation. |
| `audio.plan` | The same typed text/script arguments as the existing `audio.produce` tool | Production proposal without rendering or changing the current draft. |
| `audio.script_effects` | Exact script, role or master target and typed effects | Source-preserving in-memory script proposal through the current effect editor. |
| `player.inspect` | One PCM/RF64 path inside the approved input roots | Checked audio metadata and SHA-256. It starts no output device. |
| Existing `document.convert` | Selected path, exact source SHA-256 and a new text filename | Current conversion-service result, independently checked derivative/provenance receipts and new-only artifacts. |
| Existing `audio.effects` | Selected audio path, exact source SHA-256, new output name and typed effects | Current file-based audio derivative and its provenance. Its old argument and artifact contract is unchanged. |
| Existing `audio.transcribe` | Selected path, exact source SHA-256, new output-directory name and supported settings | Current supplied-transcription intent, accepted result and exclusive export receipt; the runtime profile is selected separately. |

The two effect tools have different explicit names. Argument shape is never used to reinterpret a saved file operation as a script proposal.

## Scope and limits

Reader and evidence steps require the approved current workspace. Reader revision changes are refused instead of silently selecting a newer edition. File tools remain within the reviewed input/output roots; private library internals are not an implicit input scope.

Descriptive results are bounded by the smaller of 8 MiB and the approved scope byte allowance. Existing source, parser, native-worker and resource limits also remain active. The current conversion and audio-derivative owners validate their own output space, artifact counts, source checksums and provenance budgets.

Typed fields cannot introduce executable arguments, arbitrary FFmpeg filters, credentials, remote destinations or playback devices. A proposal cannot report a completed render. Failed or uncertain publication requires the existing review/recovery flow and never permits overwriting an unrelated output.

## History and recovery

Complete backup authenticates reader/evidence results against exact historical database identities, page bytes and source metadata. Restored history grants no new source, runtime or quotation permission.

The same assistant supports explicit review-only `--queue`, foreground scheduling and inert saved templates. Run and Resume retain current topic, artifact, transcript, deadline and cancellation checks. A progress observer cannot authorize a new operation after Stop or reverse an accepted result.

See [assistant transcription](ASSISTANT_TRANSCRIPTION.md), [foreground scheduling](LOCAL_ASSISTANT_SCHEDULING.md) and [workflow templates](LOCAL_ASSISTANT_WORKFLOW_TEMPLATES.md). The typed local-tool suite supplements all retained current derived-tool and assistant tests. Exact-source execution evidence is separate from the presence of these adapters; private engine and manual accessibility qualification remain separate.
