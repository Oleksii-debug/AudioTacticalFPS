# RES-07 synthetic acoustic qualification inputs

This optional test-support folder does not replace the supplied Whisper V4.3
worker, modify its protocol or register a new product engine. It generates
local, non-private synthetic input media and a manifest of intended utterances,
source placement intervals, SHA-256, requested voice IDs and tool versions.
No runtime downloads are performed by the script. It does not impose an OS
network sandbox.

## Generate and validate

Use an already installed eSpeak or compatible eSpeak NG CLI, FFmpeg and ffprobe,
plus Python and pytest. From the product root (`carr-library`), with `src` on
`PYTHONPATH` (PowerShell: `$env:PYTHONPATH = 'src'`; Bash: `export PYTHONPATH=src`):

    python scripts/qualification/res07/make_asr_fixture_corpus.py new-fixtures
    python -m pytest -q -o 'pythonpath=src scripts/qualification/res07' scripts/qualification/res07/test_fixture_corpus.py

To request Ukrainian, explicitly select a verified installed Ukrainian voice:

    python scripts/qualification/res07/make_asr_fixture_corpus.py new-bilingual --engine espeak-ng --en-a en-us --en-b en-gb --uk-voice uk
    python -m pytest -q -o 'pythonpath=src scripts/qualification/res07' scripts/qualification/res07/test_fixture_multilingual.py

The multilingual source CI retains the exact generated corpus tested by pytest
under an explicitly new `RES07_FIXTURE_DESTINATION`. Its artifact contains only
synthetic input media, the manifest, exact source SHA, voice inventory and test
log. Do not set this variable to a personal or existing directory. The generator
refuses replacement. Media admission is not recognition quality or a qualified
speaker reference.

The optional voice is not silently replaced by the generator. An unavailable
voice causes generation failure, not a synthetic pass. Verify the voice's actual
language and pronunciation by listening; a CLI accepting an identifier is not
proof of native-quality output. Never reuse an existing destination.

## Fixtures and reference semantics

- English clean, quiet (5% amplitude), deterministic 5 dB SNR noise, silence,
  two sequential voice variants, overlapping voice variants, and MP4 with AAC.
- Optional Ukrainian clean, quiet, noisy, and sequential English/Ukrainian.
- PCM WAV: mono, 16-bit, 16 kHz. Video reference sample counts describe its
  source PCM, not exact AAC-decoded frame counts.
- Utterance text is the text sent to synthesis; confirm spoken words by listening.
  Placement sample ranges include any internal or trailing synthesis silence.
  They are **not** gold speech-activity intervals, word timestamps or human
  speaker labels. Do not feed them directly to DER as qualified ground truth.
  Two voice variants from one synthesizer are not two verified human speakers.

## Run the existing product, separately

Read [the existing CLI contract](../../../docs/TRANSCRIPTION_CLI.md) and
[the supplied worker integration](../../../docs/SUPPLIED_TRANSCRIPTION_INTEGRATION.md).
Select only an already reviewed local profile and pinned runtime/model inventory.
Pass individual files or an explicit list of media files to the existing submit
route; do not submit the manifest as audio. For each run retain the exact SHA,
profile/model identities, settings, job ID, exit code, progress, verified receipt
and all selected exports. Example for English audio, using the existing CLI
after it has been made available in a qualified source environment:

    research-library transcription --data-dir D:\ResonanceTest submit D:\Fixtures\en-clean.wav --profile PROFILE_ID --language en --format txt --format srt --format vtt --format json --run

Repeat with manual Ukrainian for Ukrainian inputs, auto detection for both
languages, and the explicit multilingual mode for mixed-language inputs.
Keep errors and unsupported modes visible. Then verify and export the retained
job using the documented CLI. Test pause, continue, cancel, resume and explicit
runtime reprepare with a separate sufficiently long job. Record observed terminal
state rather than assuming a request was acknowledged.

For an automated synthetic smoke run through the same retained product service,
use the existing `run_product_smoke.py` from the product root. Both the already
reviewed runtime-manifest digest and the independently recorded fixture-manifest
digest (for example from the retained CI artifact's source record) are required:

    python scripts/qualification/res07/run_product_smoke.py --runtime-manifest D:\LocalWhisper\manifest.json --reviewed-sha256 RUNTIME_SHA256 --corpus D:\Fixtures --fixture-manifest-sha256 FIXTURE_SHA256 --destination D:\ResonanceTest\NewSmoke --mode multilingual --model tiny

Replace the two digest placeholders with the actual independently reviewed or
recorded lowercase 64-digit SHA-256 values. A hash computed from an unreviewed
runtime does not grant approval. The smoke runner binds both pins before
execution and retains them in its local report. Repeat with `--mode en`, `uk`
or `auto` and a different new destination for each run. These controlled
synthetic results are not human-language WER or speaker qualification.

Alternatively, execute the four independent modes (English, Ukrainian, auto,
explicit multilingual) with one command using the same product runner:

    python scripts/qualification/res07/run_product_smoke_matrix.py --runtime-manifest D:\LocalWhisper\manifest.json --reviewed-sha256 RUNTIME_SHA256 --corpus D:\Fixtures --fixture-manifest-sha256 FIXTURE_SHA256 --destination D:\ResonanceTest\NewMatrix --model tiny

Use independently reviewed pins and a new destination. The matrix preserves
each mode in its own new subdirectory and records exact report SHA-256 values
in matrix.json. A failed mode does not suppress later independent modes.
Ctrl+C interrupts the matrix, preserving unattempted cases as NOT_RUN.
Exit codes: 0 all cases passed, 1 at least one failed, 130 interrupted.
A PASS refers to local execution and export smoke evidence only; it is not
WER, DER, listening, OS isolation or NVDA acceptance. Keep the output local.
Run the controlled orchestration tests without private runtime/model assets:

    python -m pytest -q -rs -o 'pythonpath=src scripts/qualification/res07' scripts/qualification/res07/test_product_smoke_matrix.py

WER uses independently confirmed spoken text; timestamp scoring requires
independently annotated cue boundaries and DER requires actual speech-activity
and speaker annotations including overlaps. This small corpus is a smoke-test
input, not a representative acoustic quality benchmark. Native Windows,
keyboard/NVDA, system network isolation and redistribution rights remain
separate acceptance gates.

## Evidence at the original fixture development checkpoint

Linux, Python 3.13.5, eSpeak 1.48.15, FFmpeg 7.1.5: 15 tests passed.
Six WAV files and one MP4 generated; measured 5 dB SNR; overlap placement
2.201 seconds; repeated generation produced byte-identical WAVs.
Actual MP4 audio decoding checked. Ukrainian generation NOT_RUN because this
eSpeak installation lacks Ukrainian. Real Whisper inference, four-format
product export, diarization, listening, Windows/NVDA and OS-level network
isolation NOT_RUN. These results qualify the test inputs only, not the product.

## Python audit boundary probe

From the product root, run:

    python -m pytest -q scripts/qualification/res07/test_python_boundary.py

The suite includes ordinary and reverse DNS calls (`gethostbyname`,
`gethostbyname_ex`, `gethostbyaddr`, `getnameinfo`), using only localhost or
loopback. These Python audit checks do not prove native library network isolation.

Historical evidence:

Fifteen isolated Python processes probe the existing bridge's local boundary:
six loopback/localhost socket and URL operations, two child-command routes,
four forbidden writes, and three permitted reads/writes. All 15 passed on the
exact extracted attach_local_boundary fragment (1,505 characters, FNV-1a32
b8ef0279), matching both the handoff base and assembled candidate
4c14b958e4b90e5700d061822ba108d0c77c23d0. The fragment was replayed because
direct Git checkout could not resolve github.com; full module/worker execution
was not performed. The tests default to the full repository bridge when run
from this folder. This is Python audit-hook coverage, not a native sandbox;
an OS network namespace probe was denied by the executor.
