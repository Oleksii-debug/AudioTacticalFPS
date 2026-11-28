# Reading, formats and audio — current acceptance checklist

Review checkpoint: 2026-11-28. This is the finite READ-01–17, FORMAT-01–07 and
AUDIO-01–17 inventory required by
[the finalization specification](UNIVERSAL_SCOPE_V3_FINALIZATION.md) and
[the audio and reader specification](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md).
It records the current canonical owners and their selected ports. It does not
restore the removed speech/Studio implementations or transfer their test results.

**Source present** means the named current implementation provides the described
route. **Bounded** states its admitted subset. **Pending qualification** needs
the named real runtime, asset or human evidence. These are separate from a
completed source, installed, native or final-composition gate. A source row is
not an overall release verdict.

The code reference point is canonical commit
[7e8f9d2ef6922bbd7a3fcf02996860ebc57e273f](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/7e8f9d2ef6922bbd7a3fcf02996860ebc57e273f),
the current-owner ports included in
[716d2972d162a833deafb88beb2941968abb44a4](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/716d2972d162a833deafb88beb2941968abb44a4),
and the explicitly named audio/metadata successors below. A later combined
commit needs its own exact installed-package and native acceptance.

## Reading, editing and navigation

| ID | Requested workflow | Current owner and admitted behavior | Acceptance boundary |
| --- | --- | --- | --- |
| READ-01 | Choose an installed local voice | Source present: audio/engines.py and the current engine settings, voice registry and live reader. Explicitly select the discovered voice and supported language/profile. | Actual executable/model/token identity is required. A registration or a synthetic fixture is not voice quality. |
| READ-02 | Synthesis controls and independent listening controls | Source present: reader/live_speech.py, audio/playback_processing.py and ui/playback_controls.py. Voice-native controls follow engine capabilities; separate listening speed, pitch, volume/mute and balance prepare bounded PCM for the same player. | The source and synthesis settings stay unchanged. Time-stretched position mapping is explicitly estimated; physical routing and audible quality require their own checks. |
| READ-03 | Read whole book, selection, cursor, word, line, sentence or paragraph | Source present: reader/narration_text.py, reader/live_speech.py and ui/live_reading.py. Native offsets are checked against the exact Unicode/CRLF text; whole-book reading loads current source locations in order. | Sentence navigation uses punctuation boundaries. It does not claim reliable linguistic sentence detection in every language or word-level audio alignment. |
| READ-04 | Pause, resume, stop, seek, A–B repeat and sleep | Source present: the current SpeechSession and shared WavePlayer. Explicit A–B can span successive utterances within one source location; each pass revalidates source and voice. A monotonic sleep deadline also cancels paused or active preparation. | Current live component passed the real native owner scenarios. Stop/close must settle the actual worker/output handles. Cross-location A–B and physical listening are not claimed. |
| READ-05 | Source navigation, bookmarks and resume | Source present: reader/reading_desk.py, source-book navigation and the current saved reader state. Source identity, location and native offsets remain authoritative. | Historical/recovered state is passive until reviewed; it never invents printed page labels or silently retargets a sealed revision. |
| READ-06 | Editable reading copy, original/difference, Find/Replace and Undo/Redo | Source present: reader/narration.py, narration_changes.py and ui/narration_editor.py. Existing manual edits, literal/isolated-regex review and saved/draft history remain. Accepted speech preparation adds one typed compound revision. | Unchanged interior runs retain exact original positions; changed runs remain derivatives. Original bytes and quotation authority are unchanged. v5 save/reopen and full-backup recovery passed the current preparation component. |
| READ-07 | Pronunciation substitutions and preview | Source present: the current narration rules, ui/narration_editor.py and scoped pronunciation controls. Explicit written/spoken rules use the existing bounded worker and non-cascading longest-match application. | Project/language/voice overrides remain explicit. Preview and current source/selection/voice validation precede apply; no second rule engine is introduced. |
| READ-08 | BXD, DIC and REX dictionary import | Bounded: reader/pronunciation_formats.py converts reviewed text-only grammars into current rules after a source-bound preview. Existing JSON dictionaries remain available. | Unsupported phoneme/operators are refused. Current non-cascading semantics are disclosed rather than claiming the two observed cascading author-tool behaviors. Actual current dictionary source/installed/native evidence is below. |
| READ-09 | Prepare punctuation, capitalization, word breaks, numbers and structured text for speech | Bounded: reader/speech_normalization.py and ui/speech_preparation.py provide explicit verbatim or EN/UK/SK derivative preview/accept. Opt-in numbers, dates, units, abbreviations, operators and symbols; unambiguous paragraph capitalization and soft-hyphen/wrapped-line joins; Keep/Read/Skip for recognized headings, pipe tables, footnotes and fenced code. | Verbatim stays exact. Ambiguous names, stress, contextual grammar, punctuation and unsupported structures remain literal with notices. Existing edited spans are protected by default. Deterministic text tests do not establish native speech quality. |
| READ-10 | Spell checking | Bounded: reader/spellcheck.py, spell_worker.py and ui/spellcheck_dialog.py use an explicitly selected local Hunspell pair and the pinned code-only Spylls component. | Suggestions require preview/accept. No language dictionaries, grammar quality or automatic dictionary download are inferred from the code dependency. |
| READ-11 | Clipboard reading | Source present: ui/clipboard_reading.py captures one explicit bounded text snapshot into the current narration editor. | No clipboard watcher is enabled. Current parent lifetime and the exact captured text are checked before opening; the current session component exercised this path. |
| READ-12 | Tray controls and global shortcuts | Source present: ui/reader_background.py attaches explicit Windows session controls to ui/live_reading.py and its existing session/player. Show, pause/resume and Stop are available with owner-selected User32 shortcuts. | Off by default, not a restored/autostart authorization. Native registration/message/cleanup is tested separately from a physical keyboard and NVDA. |
| READ-13 | Font, colors, zoom, high contrast and paced display | Source present: reader/appearance.py and current native appearance controls in Reading Desk/narration. Existing saved preferences and backup are reused. | Text, selection and source mapping remain unchanged. High contrast preserves system legibility; human visual and screen-reader acceptance remains separate. |
| READ-14 | SAPI5 | Source present: the current installed-voice adapter, 32/64-bit discovery and selected-token worker. Current live native acceptance used actual SAPI synthesis. | Only the installed token/architecture actually exercised is qualified; no redistribution or cloning permission is inferred. |
| READ-15 | SAPI4 and other legacy speech platforms | Pending qualification: the specification allows an isolated compatible legacy helper only for an explicitly verified installation. The current registry does not silently substitute it for SAPI5. | Owner-supplied runtime/API/rights and Windows compatibility are required. This is not a claim that arbitrary obsolete drivers work on Windows 11. |
| READ-16 | Select output devices and retain playback ownership | Source present: audio/playback_devices.py, current player controls and the live/Studio owners. Explicit selection binds the current device and bounded PCM; failed close retains ownership until settled. | Native device/control evidence is distinct from physical routing, latency, unplug/recovery and listening. No silent substitute device is promised. |
| READ-17 | Command palette and saved shortcuts | Source present: ui/command_registry.py and ui/keyboard_settings.py. Current reader/audio actions use the same stable command registry and reviewed mappings. | Conflicts and imported mappings require explicit review. Automated event delivery does not replace a human NVDA task run. |

Details: [live source reading](LIVE_SOURCE_READING.md),
[reading copies](READING_COPIES.md),
[speech preparation](SPEECH_PREPARATION.md),
[pronunciation formats](PRONUNCIATION_DICTIONARIES.md),
[current session controls](CURRENT_READER_SESSION_CONTROLS.md) and
[independent playback](PLAYBACK_CONTROLS.md).

## Input formats

Direct catalog import and explicit reading conversion remain different routes.
A converted reading derivative preserves a source/hash receipt; it does not
grant physical page labels or verified quotation authority to arbitrary text.
The current format picker is generated from the existing extraction/conversion
capabilities.

| ID | Requested formats | Current supported route | Acceptance boundary |
| --- | --- | --- | --- |
| FORMAT-01 | TXT, PDF, DOCX and EPUB | Source present: current extract/document_formats.py, import pipeline and retained source readers. Exact TXT and physical PDF stay distinct from ordered logical DOCX/EPUB text. | Original hashes, Unicode paths, malformed inputs, reviewed OCR and exact source-copy checks remain required. Scanned PDF text is not automatically verified. |
| FORMAT-02 | HTML, Markdown and EML | Bounded current isolated static-text extraction. | No scripts, network resources or automatic attachment execution/import. |
| FORMAT-03 | FB2/FB3, ODT/ODP/ODS, PPTX and XLSX | Bounded current structured-document extraction and logical ordering. | No macro execution or spreadsheet formula evaluation; no fabricated printed/physical pages. |
| FORMAT-04 | AZW/AZW3, CHM, DjVu, binary DOC/PPT/XLS, LIT, MOBI, PDB/PRC, RTF, TCR and WPD | Bounded selected-tool routes in conversion: Calibre for admitted book families, LibreOffice for supported binary/legacy documents and Pandoc for RTF. | Exact chosen executable, supported header/filter and unencrypted input are required. Each actual external-tool format gate is separate; no general layout-fidelity promise. |
| FORMAT-05 | MHT/MHTML, TXTZ, WRI and readable archives | Bounded isolated MIME root text, single-TXT TXTZ, admitted ZIP members and explicitly selected LibreOffice WRI conversion. | Ambiguous roots, nested/encrypted archives, unsupported WRI headers, external resources and arbitrary decoders are refused. |
| FORMAT-06 | Encrypted/password/DRM documents | Unsupported by these adapters; no password or DRM bypass. | A different authorized decryption contract would need its own implementation and review. |
| FORMAT-07 | Large originals and huge libraries | Source present: current TXT/PDF source profiles, continued scan pages, bounded import slices and Import Center. Full-scope ranked search uses current explicit resources and complete source/quotation proofs. | The exact 12 corpus tiers and four largest backup/verify/fresh-restore scenarios are required measurements. A chosen allowance or a smaller component test is not a 50,000-book/2 GiB PASS. |

See [document formats](DOCUMENT_FORMATS_V3.md),
[reading conversion](DOCUMENT_CONVERSION.md) and
[large-library acceptance](LIBRARY_CAPACITY_MEASUREMENT.md). Common raster/TIFF OCR is
covered by the current OCR/import matrix; this table does not turn images into
text without the selected OCR language/model and source-review contract.

## Synthesis, production and interchange

| ID | Requested workflow | Current owner and admitted behavior | Acceptance boundary |
| --- | --- | --- | --- |
| AUDIO-01 | Save speech as WAV | Source present: the current VoiceRegistry, supervised engine and create-only PCM/output publication. | Selected voice/runtime, actual frames, cancellation and exact original/source checks are required. |
| AUDIO-02 | Headless synthesis and production | Source present: existing application audio CLI, audio/book_cli.py and the same production/book services used by the UI. | CLI selection uses the same typed plans, identities, resource broker and publication rules; it is not a parallel renderer. |
| AUDIO-03 | Reviewed multi-file/book batches | Source present: audio/book_batch.py/book_plan.py and audio/media_conversion.py, with current native workspaces. Per-book range, split, voice, format and output choices are captured; prepared jobs can resume verified completed prefixes. | Current book limits are 32 books, 256 total parts and 8 million selected characters; one book is bounded to 2 million. New input/runtime/destination choices require a new review. |
| AUDIO-04 | Split by chapter/page/heading/bookmark/text unit or duration | Source present: ten current book split modes cover whole source, EPUB chapters, physical pages, paragraphs, sentences, characters, blank lines, bounded regex, retained headings and selected bookmarks. Current clip/media range controls handle measured audio-time boundaries. | Source structure and timing must exist. Predicted speech duration is not asserted as an exact text boundary; source segments are not relabelled physical pages. |
| AUDIO-05 | Preview safe output names | Source present: current book plans accept index, book and part fields with bounded numeric formatting and deterministic managed IDs. Names are previewed and collisions refused before publication. | No arbitrary expression/path interpolation or invented title/heading grammar. The updated requirement is output templates, not equivalence to a removed implementation. |
| AUDIO-06 | Roles and per-line voice/delivery | Source present: audio/models.py, planner, production and Audio Studio. Explicit roles, language, selected voice and supported rate/pitch/delivery belong to typed script lines. | Imported literal narration stays literal until the user selects structured script mode. Unsupported emotional/style/phoneme controls are not guessed. |
| AUDIO-07 | Pauses, gain, pan, stems, effects and mix | Source present: current production/FFmpeg and ordered effect editing. Role/master chains, bypass, revision history and named presets reuse the existing Studio and renderer. | At most 16 effects per role/master chain; actual filter capability/numeric bounds apply. Offline measured DSP is separate from real-time monitoring or audible quality. |
| AUDIO-08 | Chaptered M4B | Source present: current measured production timeline, FFmetadata and format export. | Actual chapter/title/time and source/master receipt checks are required; a generic M4B conversion alone does not qualify chaptered narration. |
| AUDIO-09 | SRT/VTT and synchronized text | Source present at actual measured line/segment boundaries in current production and publication owners. | No word-level speech alignment is inferred from elapsed time or a synthetic fixture. |
| AUDIO-10 | LRC | Source present in the selected current audio/interchange.py port: subtitles.lrc uses measured narration-line onsets. | Centisecond timing is declared; timestamp-shaped source tokens are refused instead of becoming extra LRC instructions. Exact timeline text stays unchanged. Current audio component execution remains separately tracked below. |
| AUDIO-11 | EPUB3 media overlays and DAISY2.02 | Source present: current publishing/media-overlay/DAISY owners and synchronized readers. | External EPUBCheck/DTD, actual reader interoperability, source/receipt checks and native/human acceptance are separate gates. |
| AUDIO-12 | Audio codecs, conversion and soundtracks | Source present: current media conversion and typed FFmpeg profiles support the available WAV/AIFF/FLAC/MP3/Vorbis/Opus/AAC/M4A/M4B/WMA routes and explicit local video audio selection. | Runtime codec availability, sample/depth/channel/bitrate rules, measured frames and lossy delay/padding are explicit. Opus/WMA require the selected 48 kHz profile. |
| AUDIO-13 | Tags, cover and chapters | Source present in the selected audio/media_metadata.py and ui/media_metadata.py port, reached through Tools. Explicit portable tags and keep/replace/remove still cover art export MP3/FLAC/M4A/M4B into a new folder with a receipt. | Actual encoded-packet hash and measured chapters must be preserved. Unsupported stream layouts, changed unselected tags and oversized cover art are refused. Embedded synchronized-lyric parity is not claimed. |
| AUDIO-14 | Recording, retakes and clip editing | Source present: current recording, recording backup, clip editing/consolidation and Studio owners. Explicit device/permission, Start/Pause/Resume/Stop/Cancel, retained retakes, range edits, fades, markers and reviewed preview retain original PCM. | Physical microphone quality, monitor latency, actual device recovery and listening remain external evidence; synthetic PCM does not establish them. |
| AUDIO-15 | Reusable presets and workflows | Source present: current named effects, typed book/Studio plans and allowlisted assistant workflow templates. | Saved/restored parameters never carry approval to run arbitrary code, contact a provider, spend money or select another output. New uses require current scope/input/output review. |
| AUDIO-16 | Online speech | The reader remains local by default. Optional current provider task adapters require explicit account/model/scope and per-task approval. | No automatic remote fallback or undocumented consumer endpoint; real provider execution, billing and credentials require separate authorization/evidence. |
| AUDIO-17 | Persistent playback queues | Source present: audio/playlist.py, ui/playback_queue.py and the current player; ordered retained recordings, save/reopen and ordinary EOF continuation. Legacy v2 endpoint records are passive data until explicit current migration/review. | Pause/Stop/replacement/owner death withdraw queued continuation. Existing A–B/sleep priority and exact source/device ownership remain; restoring a queue never autoplays. |

The selected current Audio Studio port additionally exports bounded CUE sheets
from measured chapter offsets and inspects silence in a completed master.
CUE uses 75 ticks/second, at most 99 tracks per sheet and explicit refusal of
indistinguishable boundaries. The independent libcue probe is a separate
reader check, not GUI-editor acceptance. Silence inspection is read-only and
binds the actual PCM master, plan, timeline and completion receipt through the
current service and worker; it does not claim semantic silence, truncation
detection, voice quality or an automatic repair.

Details: [book batches](BOOK_AUDIO_BATCHES.md),
[current Studio](AUDIO_STUDIO_V3.md),
[effects](LOCAL_STUDIO_EFFECTS.md),
[media conversion](MEDIA_CONVERSION.md),
[metadata and cover](AUDIO_METADATA_REVIEW.md),
[CUE/LRC](AUDIO_EDITOR_INTERCHANGE.md),
[silence inspection](AUDIO_SILENCE_INSPECTION.md),
[playback queue](MANAGED_PLAYBACK_QUEUE.md) and
[workflow templates](LOCAL_ASSISTANT_WORKFLOW_TEMPLATES.md).

## Completed current-owner component evidence

These are completed component results, not a PASS for all source paths in this
checklist or for a later composed commit. Counts are per source/installed
context unless stated otherwise. No test result from the removed historical
speech/Studio architecture is used here.

| Component and exact tested commit | Completed run and observed result | Durable evidence |
| --- | --- | --- |
| Preparation, 3bf06b9b824d2416fec3edd9375188ada10ed2dd | [46146026157](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46146026157): Linux 575 source + 575 isolated installed; Windows 575 + 575; all 11 native criteria and 256 key/focus checks. | b470ce499c9981e87000aa1c5e12527721c7ccb7 |
| Live A–B/sleep, ae4c85755e791683f15bf35da2c786a4f606d2f3 | [46150076158](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46150076158): 265 source + 265 installed on each OS; all 11 native criteria and 252 key/focus checks. Actual SAPI/FFmpeg preparation; playback progression is a disclosed controlled PCM seam. | 6160db912b3b10d2794f5536eaefa382033816f0 |
| Dictionary import, 6077aa3d2251d35e4bbda8c63e222baba0c951d1 | [46152110225](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46152110225): Windows 217 + 217; Linux 223 + 223; all 9 native criteria and 83 native assertions. | 616c5a997de7d4a5108e86db6b41bab0e4d509eb |
| Clipboard/tray session, 4225f9e87f5bfe5f14bb2c6ce18625173ddd8e2a | [46154098108](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46154098108): 528 + 528 on each OS; all 10 native criteria and 82 native assertions. | e5e81e8f1d065446052e2764ddcdbd19f6619edf |

All four records retain exact source, installed package and selected-file
identities. The live/session native probes do not establish physical listening,
a human keypress or NVDA performance. Preparation/dictionary acceptance proves
the deterministic transformations and owner boundaries, not native-speaker
intelligibility or grammatical quality.

## Current audio and metadata execution checkpoint

At this checkpoint the following exact successors have been admitted, with no
completed result claimed:

- CUE/LRC/silence: ad69fca7dd7393d3a5f7723078ca520149523720,
  [run 46163355156](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46163355156).
  It keeps the actual current production paths and 13 source/installed suites,
  the native 11-criterion Studio probe, and the pinned independent libcue reader.
- Metadata: e09f2d6fecd43c45accc657d029458c808cb890b,
  [common 46163352074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46163352074)
  and [native 46163353021](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46163353021).
  The common gate has 11 suites in both contexts/OS; the separate native gate
  requires all 11 metadata criteria and complete source/processor binding.

The previous f3f audio run is retained as a failure: Linux stopped before tests
at an archive-header aggregate bound; Windows native stopped at a fixture
message mismatch; Windows common had 256 source passes and one installed
resource-floor fixture failure. Its fixes do not turn that run into a PASS.
The exact measured pinned archive contains 73 members and 559,089,710 declared
bytes; the corrected helper admits that observed total without changing archive
identity, selected extraction or native executable checks. Inventory-only
evidence is 637fdd1abb89528eefe8668bcca52fd6c739ff66; the original failure record
is aaabc1c73493a4e26efc0af2349fdb205d425266.

### 2026-11-28 metadata fixture correction

The Linux job of the e09f metadata common run completed with 286 passing cases
and two collection errors in each of its source and installed contexts. Both
metadata suites stopped at the same fixture import of resolve_ffmpeg from
`audio.ffmpeg`; the actual current function belongs to `audio.runtime`.
The 286 passing cases include 23 pure stream-hash cases. All four identity proofs
passed (407 Python files, 479 package entries and 23 selected paths), but the
uncollected metadata export/UI cases have no runtime verdict from this job.
The complete failure is retained as evidence
89cb32e9748ea8725f18363d2ec5330cf15a6253.

The two one-line fixture corrections are published at
506117cdd8ad7d8b307ce7f30efc52db0066431e, with unchanged product and workflow
bytes. [Common run 46169542500](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46169542500)
and [native run 46169545573](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46169545573)
are admitted and pending at this checkpoint. The predecessor's Windows common
job remains queued. Its native job subsequently failed at the same resolver
namespace error on line 270, after the real nested-modal negative controls but
before any metadata business scenario. Both native identity proofs passed.
Evidence ac39715012dfc4e2dc8e7f3507831a80bdec5465 preserves that actual failure;
it is the exact call already corrected in the successor. No corrected native or
metadata export PASS is claimed.

The same completed Linux job did execute the exact corrected pinned FFmpeg
prerequisite successfully: 73 archive members, 559,089,710 declared bytes,
400 actual PCM frames and the independent FFprobe check. That result qualifies
the selected prerequisite only; it does not qualify the interrupted metadata
suites or the separately queued audio component.

## Remaining evidence and implementation boundaries

The maintained final workflows must test the exact composed commit, installed
packages, required native scopes, selected external tools and declared scale
tiers. A source review, successful prerequisite acquisition or smaller corpus
cannot substitute for those results.

Owner-only/private assets remain separate: authorized dordiai/local cloning
runtime and samples, model/voice redistribution rights, any verified SAPI4
helper, private engine/language coverage, real microphone/device routing,
native-speaker EN/UK/SK listening and human NVDA. Actual Word/Office availability
and its live host acceptance are tracked by the current Word guide; a controlled
external-Word protocol is not real Office.

The current public routes above cover the finite implemented reading/audio
workflows within their stated bounds. Unsupported linguistic inference,
arbitrary decoder/plugin execution, universal format fidelity, unqualified
legacy voices and unmeasured acoustic quality remain explicit. This checklist
does not declare the whole project complete.
