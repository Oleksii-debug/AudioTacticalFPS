# Plan 2: original ordered requirements and finite workflow inventory

## Scope and pinned sources

This is an inventory of original Plan 2, not a replacement plan or a new set of
completion sections. The original order is **V3-04, its four existing bullets,
then V3-05, its three existing bullets**. The complete original text, exact Git
identities and source-file bindings are retained in
[PLAN_2_ORIGINAL_WORKFLOW_INVENTORY.json](PLAN_2_ORIGINAL_WORKFLOW_INVENTORY.json).

The original specification is `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md` at
`54e6d3ab3e253afae12063f768c1f546d968acae`, blob
`d0b2761dd22b33233b311d4800230fb47f5d3d8b`. Original release acceptance is
`RELEASE_PLAN_UK.md`, “План 2. Виробництво”, at handoff
`bbfd5c2c889d81347121333b834bb786b64bbda4`. Its required route is authored
script → roles and delivery → reactions/music/effects → another recorded take
and editing → cancel/reopen/replace one line without repeating other work →
verified complete WAV, MP3, stems, chapters and subtitles.

The inspected local product is `94fe4fc215965f1eece496e6163ab61008cfa738`
(base receiver `54e6d3ab`, subtitle successor `e8ae843f`, graphic EQ successor
`94fe4fc2`). The later live receiver snapshot is
`b6f1e38ba4230348d784867d112ebb730e77c780`; its changed-path comparison was
reviewed for this inventory. It includes the received subtitle files and later
book/player/recording fixes, but does not add the missing clipboard/tray/global
reading owners. A source/test path below identifies an implementation or a
verification target; its presence alone is not a recorded PASS.

The release-control snapshot is `c69ca93b5b9cc356fde09c54c08b4d7c3409d35c`.
Its six existing state IDs remain unchanged:

| Existing state | Recorded status | Exact accepted source and boundary |
| --- | --- | --- |
| D03-A | DONE | `9fbab2996f239c5fe9ba39405c207bbad13c915a`; authored 8-chapter/48-line controller project, source identity, save/reopen, retained takes and selective changes. |
| D03-B | DONE | Same exact source; actual public Ukrainian Piper, full WAV/MP3/stems, measured timing, cancel/resume/edit/take/restore reuse. Run `47944244182`; no physical recording or independent listening claim. |
| D03-C | DONE | State binds `bff3bd0f553e47bd6be92a22bccb7b04525f0985` and its accepted successor lineage. Separate #3734 receipt: exact `a6ec7181`, run `48406877667`, 277 cases per OS, all nine postimages included at merged `a0d170d0`. |
| D04-A | DONE | `ef9477854fe7e47c5c6946d0d03dfac5c2504101`; 110 strict Windows modules, 7,122 passing cases, actual pinned FFmpeg DSP and native control components. It does not assert every subsequently inventoried feature exists. |
| D04-B | BLOCKED | Authorized physical Windows microphone/output and monitoring operator are required. Synthetic inputs do not satisfy this state. |
| D04-C | BLOCKED | Physical record/edit/mix/monitor/playback, complete keyboard/NVDA workflow and independent listening on the common candidate remain required. |

The whole original Plan 2 remains **OPEN**. Accepted CEUs and newly completed
software components do not remove original requirements outside their exact
proof scope.

## Subsequent accepted components and current implementation

The historical inspection bindings above remain unchanged. Current clipboard work
is based on receiver `34a75d83ccba8037bb561078485613889b5c62fb`, which includes
accepted caption, graphic EQ and metadata/cover components. Their receipts have
separate exact scopes; the whole Plan 2 remains OPEN.

The metadata/cover integrator accepted exact `aa64809742e53b17602e77bbc1793167ef5d5f70`
in run `48424673128`: 100 collected cases on each OS, 11 actual native criteria
in each of English/Ukrainian on Windows. The child independently matched all 22
accepted postimages at merged `34a75d83`. Physical keyboard/NVDA and listening
were not claimed. The caption integrator accepted exact
`8dde3faa87bfd7de813969342eab7851b98de0d4`, run `48419179608`, with 1,335 collected
cases on each OS, zero failures/errors/skips; subtests are separate. All 31
postimages were matched at merged `2241bcf4a0394c650b2e9370a5337efe2a2c3484`.
The original artifact identities and who inspected them are retained in the JSON.

Publication composition: the clipboard component now preserves receiver
`5da1b11e9ba3a4df44fb364b3de38dea73b914ce`, including its exact pending-text
handoff. Its original539-pass local receipt remains historical. Current
composition has538 initial passes plus a resolved real disk-admission timeout;
all71 cases of the affected module passed with actual capacity on a separate
owned temporary volume and unchanged limits. Exact full remote qualification
remains pending; overlapping cases are not added.

First remote run `48432094783` then passed **539 distinct source cases on each
OS**. Its actual English native scenario failed because the probe hid a modal
reader and thereby ended its lifetime; Ukrainian was not reached. Original
ZIPs and failure logs are retained. The bounded correction exposes the ordinary
native minimize control and checks registered Show restoration of the same
modal owner. Exact native EN/UK requalification remains pending; neither the
reader component nor the whole original bullet is marked DONE.

## V3-04 — Audiobook, podcast and dialogue production

### Original bullet 1: projects, input, batches and recovery

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Create/open/save a source-linked or independent narration project | `ui/audio_studio.py` (`StudioController`), `studio_document.py`, `reader/narration_text.py`; D03-A/B and `tests/ui/test_audio_studio.py`. | IMPLEMENTED / accepted component. Source and edited draft remain distinct; restoring data never starts synthesis. |
| Single/many books, files, folders/subfolders; chapters/pages/sections/selected spans | Existing Import Center `ui/import_center.py` and `ingest/batches.py`, retained-source `reader/book_source.py`, `audio/book_plan.py`, current book workspace. | IMPLEMENTED through the shared import → retained source → reviewed book route. Logical sections are not relabelled physical pages. |
| Per-item voice/preset/format and naming | `BookPlan.role`, split options, format/rate and per-book records in `audio/book_plan.py`/`book_batch.py`; native capture exposes voice/rate/pitch/volume/pan/format. | IMPLEMENTED typed per-item data and explicit numeric settings. A named effect-preset picker in batch capture is not claimed; current UI integration of that convenience remains pending review. |
| Ordered queue, pause/resume/retry/cancel, progress/ETA where measured | `audio/book_batch.py`, `book_audio.py`, `ui/book_batch_dialog.py`; `tests/audio/test_book_batch.py`, `test_res03_book_store_cancel.py`, `tests/ui/test_book_batch_dialog.py`. | IMPLEMENTED bounded queue with explicit Pause and Cancel, resumable verified completed prefixes and progress. No unmeasured ETA promise. |
| Engine/model/settings/source-bound checkpoints/cache; no duplicate output or silent overwrite | `audio/production.py`, the cache/checkpoint owner in `audio/jobs.py`, Book export/receipt owners; accepted D03 episode and current subtitle compatibility receipt. | TESTED COMPONENT: selective work and retained outputs. Historical full episode is tied to its source; changed receiver contracts require their own carry review. |
| Controlled CLI/headless work | Existing application audio entry, `audio/book_cli.py`, the same typed production/book services; `tests/audio/test_book_cli.py`. | IMPLEMENTED; no second renderer or restored approval to use new resources/destinations. |

### Original bullet 2: splitting, metadata, synchronization and audio formats

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Chapters/headings/bookmarks/pages/sentence/paragraph/size/duration/blank/regex; preview boundaries/names; one book or chapter files | Ten text modes in `audio/book_plan.py`, retained `book_landmarks.py`, exact PCM-duration publication in `audio/measured_audio.py`; `test_book_plans.py`, `test_measured_book_audio.py`, `test_res03_book_split_linear.py`. | IMPLEMENTED. Text structure must exist; measured PCM duration is separate from guessed text duration. |
| Metadata, lawful cover, chapter markers, track ordering and tags | Existing production chapters/order plus current `audio/media_metadata.py`, `ui/media_metadata.py` and stable native menu route. | Tag/cover component **DONE**: #3785 exact `aa648097`, run `48424673128`, integrated `34a75d83`; all 22 postimages matched. MP3/FLAC/M4A/M4B have explicit tag edits and keep/replace/remove cover with encoded-audio and chapter preservation. Unsupported containers and extra tracks are refused explicitly. |
| Synchronized LRC/SRT/VTT and reliable text/audio positions | `audio/production.py` measured timeline and versioned inventory; `audio/publishing.py`, book export and full backup. Published #3766 exact `8dde3faa`, merged `2241bcf4`; acceptance `res03-measured-subtitle-formats-20261209`. | Caption component **DONE**: run `48419179608`, 1,335 collected cases per OS, zero failures/errors/skips; subtests separate. Local historical receipt: 1,256 collected cases plus 19 unittest subtests. Genuine old-source render → current readback preserves all shared bytes and all 28 cache files with zero new synthesis calls. Line onsets/intervals are not word alignment. |
| Verified codecs/containers, sample rate/depth/bitrate/channels/quality/limits | `audio/ffmpeg.py`, `runtime.py`, `media_types.py`, `media_conversion.py`, native conversion controls. | IMPLEMENTED bounded WAV/MP3/FLAC/Vorbis/Opus/AAC/M4A/M4B/AIFF/WMA profiles. Current conversion exposes seven rates, mono/stereo, 16/24-bit PCM where valid and selected bitrate; actual codec/rate restrictions are enforced. No universal transcoding claim. |
| Batch conversion, concatenate/split, metadata edits and video soundtrack extraction | Media conversion service/worker and current Studio clip join/split/placement use existing controlled FFmpeg; metadata extension is now received. | IMPLEMENTED bounded conversion and clip assembly; accepted tag/cover extension has the exact scope above. No separate converter or arbitrary filters. |

### Original bullet 3: roles, source fidelity, tracks and recording

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Narrator/characters/roles, persistent mapping; book/chapter/paragraph/sentence/word/span assignment and overrides | Typed `Role`/`Line` in `audio/models.py`, production parser and `replace_role_voice`, `ui/dialogue_take.py`. Role voice persists; a line has language/delivery/take overrides. | PARTIAL. Whole-role voice and authored-line placement are implemented. An independently persisted word/selected-span voice override in a faithful source copy is not established by the current `Line` schema or role-voice dialog and remains PENDING. |
| Supported rate/pitch/timbre/style/emotion, pauses/emphasis/pronunciation/language | Role capabilities, typed delivery profiles, local voice adapters and reviewed pronunciation/speech preparation; D03 real six-delivery episode. | IMPLEMENTED within declared engine controls. Unsupported phoneme, emotion or timbre capabilities are not inferred from a generic voice ID. |
| Local dialogue/speaker suggestions, explicit approval/correction; faithful versus adapted | Reviewed `assistant/llm.py`, typed `assistant/production.py`, `studio_handoff.py` and explicit literal/script modes. | Review/adapted-script boundaries IMPLEMENTED; automatic speaker-turn detection quality and its exact original-source workflow remain PENDING QUALIFICATION. A manually authored role script is not detector evidence. |
| Role/range/scene audition, selective regeneration and listen-before-commit | Live reader can synthesize explicit selections; Studio auditions retained line/take and rendered chapter/master ranges using `ui/dialogue_take.py`, `PublicationService`, current player. | IMPLEMENTED bounded audition and selective render reuse. D03 proves cache behavior; physical listening and acoustic quality are separate. |
| Authored/AI-drafted scenes separate from source quotations | Literal narration, edited draft source lineage, typed assistant proposals and explicit Run/Studio handoff. | IMPLEMENTED; no invented source attribution. Shared assistant acceptance belongs also to Plan 3. |
| Voice/microphone/music/effects tracks, gain/timing/fades/crossfade/ducking/placement/silence, stems/mix | `audio/clips.py`, `clip_audio.py`, production/mix/mastering and `ui/audio_clips.py`; accepted D04-A real PCM matrix. | IMPLEMENTED / TESTED COMPONENT. Existing originals remain retained and derivatives publish into new destinations. |
| Explicit microphone/device/permission, pause/resume/retakes/monitoring | `audio/recording.py`, `windows_recording.py`, `recording_monitor.py`, recording dialog and retained-take selection. | Software route IMPLEMENTED; original physical acceptance remains BLOCKED in D04-B/C. Synthetic recording peers are not a physical test. |
| Optional cloning only with documented rights/consent and model licence | Current managed voice references/profiles and reviewed local adapters. | OPTIONAL / EXTERNAL QUALIFICATION. No automatic impersonation, inferred consent or new model call in this work. |

### Original bullet 4: finite familiar-workflow inventory

The original mandatory families are speech controls, local voices, pronunciation,
spelling, listed inputs, batch extraction/conversion, splitting/naming/chapters,
synchronized text, CLI, **clipboard/tray/global keys**, bookmarks and editor
customization. The finite tables below preserve the old inventories without
turning every donor capability into a new original requirement.

The directly named clipboard/tray/global-reading route is now implemented on
current receiver `34a75d83`, with exact current-source qualification still in
progress. The source-only portable gate passed **539 distinct cases across 12
complete modules**, zero failures/errors/skips. It includes current Unicode
selection, delayed playback, native-deletion retention, real worker/PCM cleanup,
clipboard refusal and existing command/legacy keymap behavior. The separate
Windows EN/UK probe must still execute the actual clipboard → narration → live
reader route, registered User32 keys, tray menu and nested-modal teardown.
It uses explicitly authored PCM and controlled device progress, not a model or
physical audio. See [the scoped receipt](acceptance/res03-reader-session-20261209/README.md).
No alternate session/worker/player or clipboard polling is introduced; existing
keymaps and original source text remain owned by their current services.

The old inventories were drawn from public official product documentation,
[FAQ](https://www.cross-plus-a.com/bfaq.htm),
[console documentation](https://www.cross-plus-a.com/bconsole.htm) and
[text extraction documentation](https://www.cross-plus-a.com/btext.htm), with
the [product page](https://www.cross-plus-a.com/balabolka.htm) as their declared
reference. This is reuse of their dated finite inventory, not a claim that the
external pages were re-audited here. No vendor executable, code, assets or
trademarks are imported.

## V3-05 — Integrated audio player and non-destructive sound studio

### Original bullet 1: player and accessible editing

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Streaming local/live TTS; queue/playlists, chapters, time/seek, optional audible status, device, volume/mute/pan, independent pitch/tempo, resume | `reader/live_speech.py`, `audio/player.py`, `playlist.py`, `playback.py`, `playback_processing.py`, playback and Studio controls. | IMPLEMENTED source routes with source/device ownership and persisted positions. Full actual-device accessibility remains D04-C/shared Plan 4. |
| Textual timeline/timecodes/track-event lists and exact ranges | Typed clips/markers and named `ui/audio_clips.py`/`audio_markers.py` controls. | IMPLEMENTED; no waveform-only control requirement. |
| Cut/copy/paste/trim/split/join/silence/fades/crossfade/markers/undo/redo/loop/dry-wet/A–B/bypass | Clip editor/consolidation, draft history, player A–B, master dry/wet and per-step effect bypass. | IMPLEMENTED / accepted D04-A components. The **live-reading** dialog's separate A–B/sleep parity from the donor is not claimed. |
| Preserve original audio, render new derivatives | Existing verified-reader leases, create-only publication, hashes, managed assets, source-bound recovery and backup. | IMPLEMENTED / TESTED COMPONENT; new EQ does not change those owners. |

### Original bullet 2: typed effects and numeric controls

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Ordered enable/bypass chains, role/master settings, built-in/user presets, permitted real-time preview or offline render | `audio/effect_editing.py`, existing preset schema, native effect dialog and supervised FFmpeg. | IMPLEMENTED offline route; at most 16 steps per chain. No unqualified real-time plugin preview claim. |
| Parametric and graphic multi-band EQ, shelves, high/low-pass, bass/mid/treble shaping | Existing equalizer/shelf/pass steps plus new `audio/graphic_equalizer.py` and numeric preset editor. | Graphic EQ component **DONE**: #3783 exact `80518d6b`, run `48423582287`, 161 collected cases on each OS and 16 actual wx checks in each of EN/UK on Windows; integrated `026fa1b2`. All seven code/test/script/workflow postimages independently matched the local accepted source. No physical keyboard/NVDA claim. |
| Gate/expander parameters; denoise/hum/notch/declick/declip/de-esser | Current typed `EFFECT_CONTROLS` and actual FFmpeg effects in `models.py`/`ffmpeg.py`. | **PARTIAL / original-scope reconciliation required.** Gate threshold/attack/release/ratio/reduction exist, but the original hold parameter is absent from the exposed route. A distinct expander mode is not separately qualified. Existing admitted denoise/hum/notch/declick/declip/de-esser components do not complete the missing original parameter clause; honest capability disclosure is not a waiver. |
| Compressor/limiter/normalization, measured peak/LUFS/true peak, clipping protection | Typed compressor controls, `mastering.py`, `master_loudness.py`, FFmpeg analysis and textual receipts; D04-A actual measurements. | IMPLEMENTED bounded controls and measured outputs. No perceptual-quality inference from passing meters. |
| Delay/echo, reverb parameters or licensed IR, chorus, optional pitch/formant, width/pan/ducking | Existing bounded effects and mixer; role pitch/tempo are separate; master timing restrictions remain. | **PARTIAL / original-scope reconciliation required.** Current reverb has room/decay/mix but lacks exposed damping and pre-delay; no licensed convolution alternative is established. The original alternative remains reverb parameters OR licensed convolution, not both. Existing delay/chorus/pitch/width/pan/ducking do not fill that gap. Optional formant and IR examples are not promoted into extra mandatory clauses. |
| Typed capabilities, numeric units/ranges/steps/reset/status without graphs; presets/custom chains; selected loudness target and measured output; safe defaults | `effect_controls()`, effect editor/reference, new fixed-band numeric dialog, existing master target/meter reporting. | IMPLEMENTED bounded numeric routes. New EQ starts neutral, uses 0.5 dB arrow adjustment/reset/bypass and warns about positive gain; programmatic native events are distinct from human keyboard/NVDA acceptance. |

### Original bullet 3: reuse, resource bounds and independent measurements

| Original clause, in order | Current implementation and evidence | Status / exact boundary |
| --- | --- | --- |
| Reuse typed FFmpeg/ffprobe arguments for transcode/DSP/mix/analysis; no arbitrary shell/filter/path/network | Existing local runtime, validated effect records, subprocess owner and resource broker. | IMPLEMENTED; EQ adds ordinary `equalizer` steps only. |
| Streaming memory/long files/Stop/Unicode/atomic output | Current process/PCM/clip/publication/cache contracts and accepted D04-A successor receipts; `test_res04_budget_guard.py`, `test_res04_mix_cancellation.py` and related complete modules are existing targets. | Accepted COMPONENT scope; exact long-duration/profile claims retain separate measured evidence. This inventory does not rerun or broaden those claims. |
| Evaluate optional Pedalboard/VST3/mpv/RNNoise with licence/build/weight/isolation boundaries | Existing local playback and FFmpeg remain selected owners. | OPTIONAL / NOT ADMITTED by this change. No automatic plugin/model execution and no new DSP engine. |
| Independent tone/noise/impulse DSP measurements plus native recording/playback/device/keyboard; no audio-quality proof from mocks | D04-A actual FFmpeg/Piper evidence, new EQ actual PCM tests, separately selected Windows numeric-control probe. | Machine components have their exact receipts. Physical devices, keyboard/NVDA and independent listening remain D04-B/C, not satisfied by source widget peers. |

## Historical donor capability inventory — separate from original mandatory clauses

The two frozen donors are #112 `918d7a72dbc5f2cf7e1ce0107ffe96610a2959af`
(`BALABOLKA_WORKFLOW_ACCEPTANCE.md`, blob `638a6736b422f9002dc9f53ddf02407546e2bbd0`)
and #143 `8ce99f8ea8110e591468afdde6dcb9aed92ecd48`
(`READING_WORKFLOW_CHECKLIST.md`, blob `816b63b3b2f5c6faa78e12dcc2afef1c5201f65f`).
#112 uses a removed speech/Studio architecture: its owners and PASS claims are
not transferable. #143 names current-owner ports, but a donor assertion does
not prove those files were received. IDs below are retained, never renumbered.

“Present” means inspected source exists within the stated bound. “Pending donor
capability” preserves an old inventory entry without promoting it into a new
mandatory Plan 2 requirement. The original specification remains the authority.

| #143 ID | Current receiver reconciliation | Status / remaining boundary |
| --- | --- | --- |
| READ-01 | Current `audio/engines.py`, runtime settings and native voice chooser. | Present; exact installed voice/language quality is separate. |
| READ-02 | Live synthesis settings and independent playback-processing controls. | Present; supported native pitch/rate differ from playback effects. |
| READ-03 | `reader/live_speech.py` selection/cursor/word/line/sentence/paragraph/page units. | Present; utterance highlighting does not promise word alignment. |
| READ-04 | Current live reader transport; Studio player supplies A–B/sleep. | Partial donor parity: live-session A–B/sleep controls are absent. |
| READ-05 | Reading Desk, `reading_state.py`, current live cursor/resume. | Present; exact saved source/location remains required. |
| READ-06 | `narration_text.py`, `narration.py`, narration editor and draft history. | Present; Find/Replace and reviewed separate copies. Donor tab/encoding extensions are not inferred. |
| READ-07 | Scoped literal/regex pronunciation, cancellable worker, versioned JSON dictionaries. | Present; text substitution is not pronunciation-quality evidence. |
| READ-08 | #143 `reader/pronunciation_formats.py` was not received. | Pending donor capability: BXD/DIC/REX intake; current JSON route remains valid. |
| READ-09 | `speech_normalization.py` explicitly supports UK/EN finite rules and Ukrainian stress. | Present within two locales. Donor Slovak rule parity is pending donor capability. |
| READ-10 | Current spell worker/dialog and reviewed dictionary backend. | Present; dictionary quality and human access remain separate. |
| READ-11 | Current one-shot clipboard snapshot enters the existing NarrationActions/editor with an explicit stable command and no source quotation authority. | IMPLEMENTED; 539-case portable component qualification passed. Actual Windows clipboard→editor→live Unicode-boundary probe PENDING. No watcher. |
| READ-12 | Explicit Windows session tray and Show/Pause/Stop registration reuse the current live reader, worker and player; inactive by default. | IMPLEMENTED; portable lifetime, collision, partial setup/release and legal ID-ceiling tests passed. Actual Windows EN/UK native qualification PENDING; no physical key/NVDA claim. |
| READ-13 | Current reader appearance and paced reading controls. | Present; persisted styles do not change source or quote authority. |
| READ-14 | Native SAPI5 adapter and token/architecture selection. | Present; only actually qualified installed voices are accepted. |
| READ-15 | Current reviewed SAPI4 helper/profile/setup source is present. | External runtime/rights and actual selected installation qualification remain required. |
| READ-16 | Explicit output-device selector and player ownership. | Present; physical routing/latency/unplug/recovery remain external evidence. |
| READ-17 | Stable command registry, saved keyboard mappings and conflict review. | Present app-local route; not a substitute for READ-12 system-wide controls. |
| FORMAT-01 | TXT/PDF/DOCX/EPUB retained source and isolated extraction owners. | Present with exact/source-fidelity limits; physical PDF differs from logical DOCX/EPUB. |
| FORMAT-02 | HTML/Markdown/EML in `document_formats_text.py`. | Present static text only; no scripts, remote assets or attachments executed. |
| FORMAT-03 | FB2/FB3/ODT/ODP/ODS/PPTX/XLSX in `document_formats_xml.py`. | Present bounded structures; no macro/formula execution or invented physical pages. |
| FORMAT-04 | Selected Calibre/LibreOffice/Pandoc legacy adapters. | Present supported header/filter families; exact runtime and unencrypted input required. |
| FORMAT-05 | MHT/MHTML/TXTZ/WRI do not appear in the current admitted conversion registry. | Pending donor-only format capability. It does not create an extra mandatory section here. |
| FORMAT-06 | Password/DRM bypass is not provided. | Explicitly unsupported by admitted adapters; authorization and a different contract would be necessary. |
| FORMAT-07 | Current bounded large-source/import/continuation paths. | Present; exact large corpus/backup tiers remain shared-plan measured acceptance. |
| AUDIO-01 | Current voice registry and create-only WAV production. | Present; actual voice/runtime/frames must be bound. |
| AUDIO-02 | Existing audio/book CLI uses current services. | Present; no independent renderer. |
| AUDIO-03 | Managed per-book plans and reviewed queue, current book UI. | Present: 32 books, 256 total parts, 8 million selected characters; single book 2 million. |
| AUDIO-04 | Ten exact text split modes plus measured PCM duration split. | Present; source structure and timing must exist. |
| AUDIO-05 | `{index}`, `{book}`, `{part}` naming with bounded index formatting. | Present; arbitrary title-expression grammar from the old architecture is not inferred. |
| AUDIO-06 | Typed role voices, per-line language/delivery and take selection. | Present stated controls; original word/span voice override remains the explicit partial clause above. |
| AUDIO-07 | Role/master effects, stems, gain/pan/mix and retained source. | Present; graphic EQ is the separately qualified new component. |
| AUDIO-08 | Current measured FFmetadata chaptered M4B route. | Present; conversion alone is not chapter qualification. |
| AUDIO-09 | SRT and new measured WebVTT from current production. | Separate subtitle component receipts; no word-alignment claim. |
| AUDIO-10 | New current-production LRC replaces the absent donor `audio/interchange.py` route. | Measured centisecond line onsets; exact source remains in timeline. No mandatory CUE/EDL requirement is invented. |
| AUDIO-11 | EPUB3 overlays, DAISY2.02 publication and current synchronized reader owners. | Present; external readers/validators/native assistive technology remain separately qualified. |
| AUDIO-12 | Current typed codec/conversion/video-audio service. | Present with verified runtime, rates/depth/bitrate/channel rules and lossy-delay limits. |
| AUDIO-13 | Current verified MP3/FLAC/M4A/M4B tag edits and explicit cover keep/replace/remove. | DONE scoped component #3785, exact `aa648097`, run `48424673128`, merged `34a75d83`; unsupported containers remain explicit refusals. |
| AUDIO-14 | Current recording/retakes/clip editing/consolidation/backup. | Present software; D04-B/C physical evidence remains blocked. |
| AUDIO-15 | Named effect presets, typed plans and allowlisted assistant templates. | Present; restoring data grants no execution/provider authority. |
| AUDIO-16 | Optional approved provider speech adapters; local remains default. | Optional current account/model/scope/authorization, actual provider and billing evidence separate. |
| AUDIO-17 | Current retained playlist/queue and ordinary EOF continuation. | Present; restored queues do not autoplay; Stop/close/replacement revoke continuation. |

### #112 continuity crosswalk

Every old W-row is retained here; none is silently deleted because its old
implementation no longer exists.

| #112 ID | Preserved family | Current rows / boundary |
| --- | --- | --- |
| W01 | Text/selection/cursor/book/chapter units | READ-03, READ-05, AUDIO-03/04. |
| W02 | Play/pause/resume/Stop/seek | READ-02/04, AUDIO-17. |
| W03 | Voice list/defaults/favorites/roles | READ-01/14/15; old voice preference extensions are not assumed received. |
| W04 | Rate/volume/pitch/punctuation/pauses | READ-02/09, AUDIO-06; engine-specific controls only. |
| W05 | Reading copy save/save-as/undo/redo/original/diff | READ-06 and source-bound recovery. |
| W06 | Find/Replace/tabs/encoding/appearance | READ-06/13/17; tabbed editing and explicit arbitrary source encoding are unqualified donor extensions. |
| W07 | Pronunciation scope/dictionaries/preview | READ-07/08; current JSON versus unreceived donor formats distinguished. |
| W08 | Spelling review | READ-10; current selected backend replaces old native-Hunspell assumptions. |
| W09 | Listed input families | FORMAT-01–07 and the original format groups below. |
| W10 | Files/folders/batch extraction/combined or split text | Import Center/conversion/AUDIO-03; old combined-document-output convenience is not automatically transferred. |
| W11 | Split and convert | AUDIO-04 with exact source landmarks and measured PCM. |
| W12 | Names/templates/preview | AUDIO-05; current bounded grammar is explicit. |
| W13 | Persistent production jobs/cache/retry | AUDIO-03 and accepted D03 recovery. |
| W14 | Codec/numeric conversion/extraction/concatenation | AUDIO-12 and current Studio clips. |
| W15 | Metadata/chapters/cover | AUDIO-08/13; cover intake remains separately tracked. |
| W16 | Synchronized text/EPUB/DAISY/Braille | AUDIO-09–11; shared Plan 4 Braille evidence is not implied. |
| W17 | Bookmarks/resume | READ-05, AUDIO-04/08. |
| W18 | Controlled headless workflows | AUDIO-02 and existing service-backed CLI; command syntax equivalence is not required. |
| W19 | Clipboard reading / optional watching | READ-11; direct action implemented, current Windows qualification pending. Optional watcher is not automatically required. |
| W20 | Tray/global and configurable app shortcuts | READ-12/17; current owner integration implemented, exact Windows session qualification pending. |
| W21 | Device/skips/percentage seek/A–B/sleep | READ-04/16, existing Studio player; live-reader parity is separate. |
| W22 | Originals/recovery/backup/create-only output | Current Plan 7/shared recovery owners; no automatic restored execution. |

Original #112 format groups remain F01 TXT; F02 PDF; F03 DOCX; F04 EPUB;
F05 HTML/HTM/XHTML; F06 Markdown; F07 EML; F08 FB2; F09 FB3; F10 ODT;
F11 ODS/XLSX; F12 ODP/PPTX; F13 RTF via selected Pandoc;
F14 PNG/JPEG/BMP/TIFF/WebP via selected OCR;
F15 AZW/AZW3/MOBI/PDB/PRC/LIT; F16 CHM/DjVu/DOC/PPT/XLS/TCR/WPD.
The last two old unsupported groups now have bounded selected-tool routes as
listed in FORMAT-04. This records implementation progress without certifying
arbitrary layouts, encrypted content or every installed decoder.

## Shared original requirements retained

V3-06 persistence/backup remains shared with Plan 7. V3-10 accessibility and
finalization V3-19 progress/feedback remain shared with Plan 4 and the physical
acceptance states. V3-14 long-form models/resources remains shared with Plan 3.
Finalization V3-20 synchronized delivery/portable manifests/stems remains bound
to current publication and exact output receipts. CUE/EDL examples are not
promoted into new mandatory completion sections. The software gaps above and
the physical gates remain visible until their own exact evidence is accepted.
