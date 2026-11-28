# Current completion of the updated technical project

This work extends the current `carr-library` architecture from
`7e8f9d2ef6922bbd7a3fcf02996860ebc57e273f`. The older parallel development
line remains on `carr/archived-reviewed-source-20261128`; current services,
storage and resource owners remain the integration base.

The governing inputs are [the finalization project](UNIVERSAL_SCOPE_V3_FINALIZATION.md),
[the audio/agent project](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md), and the repository's
current instructions. Their exact input blobs are recorded in the assembly
review. This document describes implemented behavior and required acceptance.
An implementation, a source review, an executed check, qualified user behavior
and permission to distribute are separate results.

## Changes completed in the current architecture

| Requirement | Current implementation | Boundary retained |
| --- | --- | --- |
| V3-01: automatic and regional OCR | The existing OCR chooser offers explicit automatic language review. The pinned offline classifier examines bounded text, maps only into the selected Tesseract model pool, and the current OCR owner performs bounded regional passes. | Manual mode and its old saved shape remain the default. Original bytes, layout and region coordinates are retained. Detector confidence does not approve quotations. |
| V3-03: live reading controls and preferences | Sentence, paragraph and section pauses add exact PCM silence through the existing speech session. Explicit favorite voices and language defaults use the existing source-bound reading-state owner. Manual and clipboard text open the same live reader; optional clipboard staging, tray controls and global keys have explicit session controls. | Zero pauses preserve old provider arguments and saved bytes. Restoring preferences does not activate a voice or play audio. Watching and global keys start disabled; clipboard watching stages text for an explicit read. |
| V3-05: graphic equalization | Ten fixed octave bands are available in the existing typed role/master effect editor and FFmpeg compiler. | Zero bands are no-ops. Unsupported active frequencies are refused for the declared and actual sample rates. Existing chain order and bypass behavior remain. |
| V3-08: bibliographic acquisition | OpenAlex extends the existing fixed-provider DOI route. Exact ISBN lookup uses the current Crossref transport, checks the ISBN checksum and matching returned identifiers, and requires the user to choose a deposited DOI record. | Every external request still needs current consent. ISBN coverage is limited to matching Crossref deposits; neither a missing DOI nor universal book coverage is invented. Source access and copy-specific rights remain explicit. |
| V3-08: active Word citation review | An optional Windows action attaches to the exact selected DOCX already active in Word. The existing CSL and academic-library owners prepare previews for CARR citation fields, native endnotes and bibliography. A separate approval applies the reviewed change. | The bridge does not launch, open, save or quit Word. It does not rewrite unrelated prose or foreign fields. Native references are released on the same existing desktop worker; an uncertain mutation is never automatically repeated. Real Office acceptance remains separate from modeled native-control checks. |
| V3-11: remote transcription | An explicit ElevenLabs transcription profile accepts one reviewed bounded PCM16 WAV through the existing gateway, vault, ledger, resource broker and create-only result export. | Source/model/language/cost approval is revalidated before transmission. Cancellation can leave billing uncertain. A completed response retained after a local export error is recovered without resending the paid request. Controlled HTTP tests make no paid external call. |
| V3-12–14: music, scenes and independent stems | Optional typed composition choices include genre, instrument family, key, major/minor mode, meter, intensity and fades. Existing adapters consume these choices. The existing effect editor adds scene processing, scene wet/dry mix, explicit left/right routing and mono/stereo role stems. | Old plan versions, raw speech identities and unchanged caches retain their prior semantics. New choices opt into plan version four. Procedural tones and MIDI assignments do not establish neural timbre or listening quality. |
| V3-20: long-silence review | The current Studio inspects completed PCM under the existing publication/resource owners and can save an independent report with exact half-open frame intervals. | The sample threshold and minimum duration are explicit. Source hashes are rechecked through export, omitted intervals are counted, and scripted-pause overlap is context rather than an automatic quality decision. |
| Shared operation contract | Tasks and resources can inspect saved input, adapter/model, settings, allowance, checkpoint and artifact identities through the existing operation owners. Supported provider rows are projected read-only from the current ledger. | Inspection does not activate engines, read credentials, rewrite journals or create another job store. Displayed identity rows are bounded; total/omitted counts and a full ordered source digest remain available. |

The existing implementations for V3-02, V3-04, V3-06–07, V3-09–10 and V3-19
continue to own editable derivatives, book batches, measured completed-audio
splitting, save/draft recovery, full and incremental backup, large-source
profiles and pagination, scoped assistant plans, keyboard commands and measured
progress. They are covered by the retained source, installed, native, large-file
and corpus gates. No alternate reader, engine, planner, backup format or job
registry is introduced to replace them.

V3-15 keeps the source-bound 135-entry language catalog and capability matrix;
a catalog entry is not a qualified language/voice result. V3-16–18 and V3-22
keep the current trust, entitlement, local signed update, rollback and explicit
renewal interfaces. A production issuer, website endpoint, account/payment
contract and signing authority still require the owner's actual configuration.
V3-21 keeps the verified dordiai reference-profile synthesis interface. A
create/train/update/revoke cloning interface cannot be inferred from that
synthesis interface.

## Large-source navigation and existing-library opening

The current storage owner adds schema six with one covering index for the exact
page descriptor columns. The Reader's query, page coordinates, text/hash checks
and retained-original validation remain unchanged. Existing schemas one through
five retain their exact definitions. Upgrade occurs only through the existing
exclusive writer; passive backup verification and restoration preserve the
snapshot's recorded schema and bytes.

Opening another data folder from the live desktop, including a restored folder,
now prepares the candidate through the existing desktop worker. The same current
host adopts it only after validation succeeds. Cancellation prevents adoption
before or after the worker settles; it does not undo an already committed schema
upgrade. Initial application startup remains a separate pre-window path.

The observed earlier Windows 2 GiB descriptor-query timeout and the Linux
success remain tied to their original commit. New migration, rollback, passive
snapshot, query-plan, Unicode and asynchronous-opening cases require execution
on the composed candidate. Their source review is not a measured performance
result. The original large-file sizes and time/resource limits remain required.

## User instructions and offline package

Start with [the Ukrainian guide](START_V3_UK.txt). Detailed current controls are
documented in [automatic OCR](AUTOMATIC_OCR.md),
[live reading](LIVE_SOURCE_READING.md), [Audio Studio](AUDIO_STUDIO_V3.md),
[acquisition](ACADEMIC_ACQUISITION.md), [Word fields](WORD_CITATION_REGENERATION.md),
[remote transcription](REMOTE_SPEECH_TRANSCRIPTION.md), and
[Tasks and resources](TASKS_AND_RESOURCES.md). Selected user guides accompany
the sealed offline package under `docs/`.

Both Windows runtime profiles include the reviewed classifier model/license
and the optional Windows COM binding/license. The desktop profile has 22
runtime dependencies and retains NumPy 2.4.6; the semantic profile has 57 and
retains NumPy 2.3.5. The optional spelling component is added separately. Both profiles also carry
the existing reviewed trusted-client dependencies and their license inventory;
trusted-root admission and managed activation keep their current explicit gates.
The existing pins, hashes and dependency/SBOM checks remain required.
Adding an inventory entry is not a claim that a fresh resolver was executed.

## Required acceptance for the exact candidate

The focused workflow runs one explicit suite inventory against both source and
isolated installed packages on Linux and both Windows profiles. Required suites
must contain passing cases and no failures, skips, XFAIL or XPASS. The committed
application wheel, all declared Python modules, package data, licenses and
installed RECORD are verified before and after execution. The exact selected
suite list is committed in `scripts/current_completion_suites.json`; executable
count and uniqueness guards must agree with that list.

Actual OCR callers run serially after the concurrent group. Both groups are
attempted, and an admitted installed run is retained even if the source group
fails. Existing per-test and aggregate deadlines remain unchanged. Linux
installs the selected OCR languages; Windows prepares the exact fixture font.

Native gates use the actual wx controls, existing workers, selected SAPI PCM,
FFmpeg and Tesseract where specified. Word's APA and Chicago-note paths run
in both source and installed modes with the actual COM binding and a synthetic
Word object model; the receipt explicitly records that real Office is
unqualified. Remote-transcription native fixtures use a synthetic vault and
transport. Native receipts identify their origin and required checks; automated
controls are not a human NVDA or physical listening verdict.

The main Windows workflow retains its integrated source tests, installed full
bundle, protected DLL origins, actual installer/launcher lifecycle and offline
firewall checks. Independent audio, bibliography, encrypted snapshot, trust,
publication, contracts, managed A-to-B, large-source and retained-corpus gates
remain required. The managed update compares the historical 17-dependency A
with the current 22-dependency B. Large-source gates use actual retained files;
the 1,000/10,000/50,000-book matrix retains both operating systems and the
existing resource/time bounds.

## Receiving and remaining external qualification

Exact-head workflow results and complete received logs are preserved in the
receiving branch. Earlier canonical, `d9ad7f60`, `0a01f0e5`,
`47b76fb3` and `d735bdbe` receipts keep their own commit identity,
including every failure. No earlier PASS is transferred to a later head.

Observed integration repairs retain their original failures: old inventory
guards, an old live-reader button-count predicate, explicit UTF-8 capture,
OCR fixture preparation and targeted dialog-lifetime corrections. Required
assertions and execution bounds remain; adding or fixing a check does not
retroactively pass its prior run.

Human Windows 11/NVDA navigation, physical microphone/output devices, real
Microsoft Word, paid provider/account behavior, private supplied ASR and
cloning runtimes, engine/language/model quality and throughput, redistribution
rights and release signing keep separate acceptance status. They need the
actual environment, authorized runtime or owner contract. Public source and
unsigned private-installer checks do not manufacture those missing results.
