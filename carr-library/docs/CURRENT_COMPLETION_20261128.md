# Current completion of the updated technical project

This change continues the canonical `carr-library` architecture from
`7e8f9d2ef6922bbd7a3fcf02996860ebc57e273f`. The older parallel development
line is preserved on `carr/archived-reviewed-source-20261128`; it is not
substituted for current owners.

The governing technical documents are
[the finalization project](UNIVERSAL_SCOPE_V3_FINALIZATION.md) and
[the audio/agent project](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md). Their exact input
blobs are recorded in the accompanying assembly review. This document explains
the implementation and its required acceptance gates; it does not convert a
source review or an earlier successful run into current runtime acceptance.

## Completed source changes

| Requirement | Current implementation | Compatibility and evidence |
| --- | --- | --- |
| V3-01: automatic OCR language identification and regional alternatives | The existing language chooser has an explicit automatic-review option. The pinned offline py3langid classifier evaluates bounded text before mapping a language into the explicitly selected Tesseract model pool. The current OCR owner performs bounded regional passes. | Manual mode remains the default and retains its previous serialized shape. Baseline text, layout, source identity and regional coordinates remain available. Confidence never approves a quotation. |
| V3-03: sentence, paragraph and section reading pauses | The existing live reader has three named millisecond controls. It adds measured PCM silence at explicit boundaries while using its existing voice provider, session, source cursor and resource owner. | Zero defaults retain prior provider arguments, utterance selection and saved bytes. Passive recovery restores the settings. Exact pause frames do not imply word alignment. |
| V3-05: graphic equalization | The current typed role/master effect chain and native numeric editor expose ten fixed octave bands. The current FFmpeg compiler produces the filters. | Zero bands are no-ops. Unsupported active frequencies are rejected for the declared plan rate before rendering and for the actual processing rate before DSP. Old effect branches and order remain unchanged. |
| V3-20: long-silence quality review | The current Studio inspects completed PCM with an explicit per-channel sample threshold and minimum duration, displays exact half-open frame intervals, and can save a new JSON report. | It uses the existing publication lock and resource broker, revalidates the completed source through export, counts omitted intervals, and treats scripted-pause overlap as context. Findings do not certify listening quality. |

The full details and user controls are in [automatic OCR](AUTOMATIC_OCR.md),
[live source reading](LIVE_SOURCE_READING.md), and
[Audio Studio](AUDIO_STUDIO_V3.md).

OCR configuration travels through the existing prepared import request, saved
scan pages, publication identity and conversion worker. Complete and pending
backup restore retain the choice without starting an import or external folder
traversal. Review remains explicit after restoration.

Both offline Windows profiles contain the exact reviewed detector wheel, model
and BSD notice. The desktop profile has 18 runtime dependencies and retains
NumPy 2.4.6; the semantic profile has 54 and retains NumPy 2.3.5. The optional
code-only spelling component extends those inventories separately. The
original dependency pins and SBOM components remain intact.

## Required acceptance

The current-completion workflow executes the same 35 explicitly selected suites
against source and isolated installed packages on Linux and both Windows
profiles. Each required suite must contain passing cases and no failures,
skips, XFAIL or XPASS. It verifies the committed application wheel, every
declared Python module, package data, licenses and the installed RECORD before
and after execution. A failing source suite does not hide the separate installed
result once initial identity was admitted.

The same explicit suite union is partitioned for scheduling: actual OCR callers
run one at a time after the ordinary concurrent group. Both groups execute even
when the other fails. Per-test, OCR, and aggregate step limits remain unchanged.
This follows an observed regional OCR timeout under concurrent load and a
separate successful source/installed run of the same six raster cases with
unchanged application bytes; it does not assert a cause for every earlier TIFF
failure. Linux acceptance installs the selected Ukrainian model. Windows
acceptance prepares the exact font already required by the OCR image fixtures.

Windows acceptance also requires actual SAPI PCM, the native effect controls,
the automatic-OCR chooser in source and installed modes, and real Tesseract
recognition of an image-only PDF and raster conversion. Required native
receipts contain 41 live-reader checks, 182 effect-control checks, and 28/26
source/installed OCR checks with six exact module origins. Silence review adds
26 native checks in each origin, with eight module identities verified before
and after actual PCM inspection and report export. These numbers are gates to
be executed, not language-quality scores.

All previous integrated Windows suites, installer lifecycle checks, private
runtime validation, source-selection predicates and deadlines remain required.
The main workflow additionally names the seven new OCR/persistence/inventory
suites and both silence-review suites in source, full-bundle and portable
acceptance, and checks essential new installed case names. The standalone
audio job also requires both silence-review suites and the actual native Studio
inspection. Managed A-to-B qualification checks the historical 17-dependency A
against the current 18-dependency B before running the unchanged lifecycle. The retained-corpus workflow preserves the Linux
1,000/10,000/50,000-book matrix and adds the same real Windows workloads with
the existing 125-minute limit.

## Evidence and release scope

Received logs under `review/canonical-7e8f9d2-*` qualify the earlier canonical
base only. Historical capacity evidence is labeled with its own source commit.
The completed implementation requires fresh exact-candidate run receipts.
No old test result is transferred to the new source.

First-candidate `d9ad7f60` results are retained separately, including failures.
The follow-up repairs the reader cancellation exception expectation, OCR
fixture seams and font prerequisite, explicit UTF-8 capture for nested test
processes, and the managed-update dependency count. Their actual assertions,
Unicode paths, engine observations, and existing deadlines remain required.

Human NVDA navigation and listening, physical microphone/output-device behavior,
language/model quality beyond the actual fixtures, owner credentials/endpoints,
redistribution approval and release signing keep their separate acceptance
status. Automated source, native-control and unsigned private-installer checks
do not imply those external checks have been performed.
