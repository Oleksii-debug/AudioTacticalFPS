# Reviewed assistant transcription on the current supplied-worker owner

The `audio.transcribe` tool uses the existing supplied transcription service, worker supervisor, resource broker and exclusive transcript exporter. The selected machine profile is constructor authority. A plan cannot introduce a runtime manifest, executable, model download, credential or arbitrary endpoint.

## Select the runtime separately

In the existing transcription workspace, review the local manifest and save the explicit registration. In the assistant, select that current enabled supplied-transcription profile before Preview or Run. The CLI exposes the same boundary through `assistant --list-transcription-profiles` and `assistant --transcription-profile PROFILE_ID`. Foreground scheduled execution uses its own explicit `--transcription-profile` selection.

The profile must still pass current runtime, model, language, task, device and rights checks. A historical saved path is never current activation permission. No private worker, model, recording or transcript is added to the public repository.

## Typed step

A step supplies an explicit source path, its SHA-256, one new output directory name and supported transcription settings:

```json
{
  "tool": "audio.transcribe",
  "arguments": {
    "path": "C:/Selected/recording.wav",
    "source_sha256": "REPLACE_WITH_THE_ACTUAL_64_HEX_SOURCE_DIGEST",
    "name": "Transcript",
    "settings": {
      "output_mode": "separate",
      "task": "transcribe",
      "translation_target": "en",
      "language": "uk",
      "model": "small",
      "device": "cpu",
      "compute_type": "int8",
      "beam_size": 1,
      "parallel_files": 1,
      "vad_filter": true,
      "include_headers": false,
      "output_txt": true,
      "output_srt": true,
      "output_vtt": false,
      "output_json": true,
      "multilingual": false,
      "condition_on_previous_text": true
    }
  }
}
```

The digest placeholder is intentionally invalid. The settings are an example, not a claim that the chosen local profile supplies that model or language. The existing settings validator resolves and validates the complete settings record. Source and export locations must remain inside the separately approved assistant input/output roots and outside private library internals. The output file budget includes each selected format and its provenance receipt.

Preview validates the reviewed source, current profile and output constraints. An inert template or local-model proposal still requires the current scope, Preview and a separate Run action. Multiple inputs can be separate reviewed steps; the existing transcription dialog and `transcription` CLI continue to own folder jobs.

## Saved intent and recovery

The current journal recognizes two exact formats. Legacy `carr-assistant-transcription/1` remains readable with its original ambiguity refusals. New `carr-assistant-transcription/2` reserves one deterministic job identity before preparation. It does not reinterpret a legacy record by guessing its fields.

A newly reserved identity can be prepared only as a new job. Recovery may acknowledge the same never-started prepared job only when its owned directory, title, source provenance, single retained input, runtime and settings match the saved intent. The exact prepared definition digest is checked again before worker dispatch. Unaccepted or ambiguous inference is not automatically repeated.

Exports use a new complete directory. Completion and resume require the accepted transcript receipt and exact published content; a similarly named output is not adopted. Source or definition changes require review. Cancellation and process cleanup use the existing supplied-worker owner rather than a second process stack.

An inert prepared transcription step can be scheduled before execution. The eligibility check is a pure exact-record validation; listing, arming and backup do not open profiles, runtimes or input files. A scheduled run still needs an explicitly selected current profile.

## Backup and qualification

Complete backup retains validated historical intent and accepted derivatives. Restoring data does not recreate runtime registrations or execution permission. Completed accepted text can be inspected without repeating inference; a moved or restored job cannot borrow its former library authority.

The retained suites are `tests/assistant/test_transcription_tools.py`, `test_transcription_recovery.py`, `test_transcription_cli.py` and the added intent/scheduling regressions, together with the actual supplied-service and native profile-owner tests. Synthetic protocol tests do not qualify real acoustic accuracy, private models or language coverage. Current exact-source execution evidence is recorded separately from this behavioral guide.
