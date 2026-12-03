# Bounded public native Windows diarization qualification

This is a qualification runner for one public English recording. It is not a
product diarization adapter or a replacement for the Community-1 pack contract.
Source preparation is complete in this donor. The synthetic admission tests
passed locally against helper blobs verified identical to composed source
fb8377018e3a96c1dc055807ab5f99d0c97de12a. Native Windows/model execution remains
**NOT_RUN** until the exact composed revision runs in CI.

## Reviewed complete pipeline

The selected route is NVIDIA's official native C++ runtime and official
Nemotron-3-Diarization Q8 GGUF. The model supplies timestamped speaker activity;
the native runtime performs feature extraction, inference and segmentation,
and emits standard RTTM. No separate embedding-only model is passed off as a
diarizer. No private source, user recording, model payload or runtime binary is
committed to this repository.

| Component | Fixed identity |
| --- | --- |
| Runtime repository | NVIDIA/NeMo-Speech.cpp |
| Release / commit | v0.3.1 / abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8 |
| CPU archive | nemo-speech-0.3.1-windows-x86_64-cpu.zip |
| Archive bytes / SHA-256 | 8,704,456 / 18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8 |
| Model repository | nvidia/Nemotron-3-Diarization |
| Reviewed model revision | f667ed73aee57d40cc39428eb768b4fd87a0a29e |
| Model file | Nemotron-3-Diarization.q8_0.gguf |
| Model bytes / SHA-256 | 107,012,128 / 08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1 |
| Model license | OpenMDW License Agreement, version 1.1 |
| Runtime license | Apache-2.0 plus bundled third-party notices |
| Native prerequisite | Windows x64, upstream x86-64-v3 / AVX2 prebuilt |

The official model API was read and reported gated=false. Preparation uses an
ordinary unauthenticated HTTPS request to the exact official revision. A gated
or unavailable response fails; there is no token, terms-acceptance call, mirror,
or alternate model fallback.

The complete license text is retained locally from OpenMDW/OpenMDW commit
b26b32b34ad2edcc29a7707abb68dcfb25a538c1, file
1.1/LICENSE.OpenMDW-1.1 (Git blob ec297ac5456384786644013ec196da33b916be97).
The same pinned repository supplies the CC BY 4.0 text. The upstream model card
at the exact model revision is retained and its license declaration is checked.
The complete runtime ZIP, including all installed notices, stays in the private
CI work directory. Applicable terms and origin notices accompany the retained
public evidence; a successful probe is not a distribution certification.

Official sources:

- [Model card at the reviewed revision](https://huggingface.co/nvidia/Nemotron-3-Diarization/blob/f667ed73aee57d40cc39428eb768b4fd87a0a29e/README.md)
- [Official model metadata](https://huggingface.co/api/models/nvidia/Nemotron-3-Diarization)
- [Official GGUF creation commit and LFS identity](https://huggingface.co/nvidia/Nemotron-3-Diarization/commit/f667ed73aee57d40cc39428eb768b4fd87a0a29e)
- [Native release](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.1)
- [Pinned native model index](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/models/index.json)
- [Native Windows installation](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/docs/install.md)
- [CLI diarization contract](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/docs/cli.md)
- [OpenMDW 1.1 exact license text](https://github.com/OpenMDW/OpenMDW/blob/b26b32b34ad2edcc29a7707abb68dcfb25a538c1/1.1/LICENSE.OpenMDW-1.1)

Upstream Build and Test run 46844106982, Windows CPU job 143331878390, reported
success for its real model smoke at the runtime commit above. Its default
diarizer is Nemotron-3-Diarization. That is supporting upstream feasibility
evidence, not a result of this repository's new runner, corpus crop or product.

## Public input and reference

NVIDIA publishes a 60-second excerpt of AMI meeting EN2002d, Mix-Headset, from
meeting time 2132.5 seconds, as 16 kHz mono PCM16. The [AMI publisher](https://groups.inf.ed.ac.uk/ami/corpus/)
licenses its signals and transcriptions under CC BY 4.0. NVIDIA's fixture README
identifies the matching reference as the word-aligned only_words RTTM from
[BUTSpeechFIT/AMI-diarization-setup](https://github.com/BUTSpeechFIT/AMI-diarization-setup),
derived from the manual annotations. Its Apache-2.0 license is retained from
commit 2509d8933721023fab4def2618aabd5c28eb82e9.

All input files come from the same exact native runtime commit:

| Source file | Git blob / bytes |
| --- | --- |
| test_files/diar/ami_en2002d_2132.wav | 40397e464c4f51d8c71f8859d056ad99fb1ba6ff / 1,920,044 |
| test_files/diar/ami_en2002d_2132.rttm | 2c6230367a667712aa90e911b392d197d02872f0 / 1,472 |
| test_files/diar/README.md | 55ce5ffd20000ae283f7bc708696bca6333dfc02 / 741 |

The full reference has four speakers: three main speakers and a brief fourth.
The probe derives the fixed 30.0--60.0 second excerpt, equivalent to original
meeting time 2162.5--2192.5 seconds. This fixed crop has exactly three reference
speakers. It copies PCM frames 480000--959999 without resampling or synthesis.
Every intersecting reference interval is retained, clipped to those same
boundaries and shifted by exactly 30000 ms. Overlaps remain in the reference.
The published reference is not independently reannotated in this run.

Input sizes and original Git blob identities are checked before derivation.
Actual original and derived SHA-256 values are then recorded, and the complete
prepared inventory is bound by the preparation manifest SHA-256. The observed
input is independently checked as exact RIFF PCM, including sample duration,
before importing the native RTTM.

## Execution and evidence

The workflow first runs synthetic contract tests, then prepares the public
assets, then invokes the native executable through the existing owned Windows
process-family boundary. It uses an absolute local model path, CPU backend,
v3-offline chunk preset and disabled batching. No ASR model is loaded.

Bounds are 300 seconds for native inference, 64 KiB for each diagnostic stream,
1 MiB for native staging output, and a 30-second input. All runtime/model/input
files and directories are inventoried before and after the process, with
ordinary unlinked paths required. The source commit, archive/model hashes,
manifest hash, observed exit code and diagnostic byte counts/digest are retained.

Before native launch, the runner requires Windows x64 and calls
Kernel32.IsProcessorFeaturePresent for the documented AVX (39) and AVX2 (40)
features. An unsupported or unobservable feature fails before execution.
The API check does not claim to enumerate every x86-64-v3 feature.
[Microsoft's documented feature constants](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-isprocessorfeaturepresent)
are supported by Windows 10 version 2004 and later. This probe does not establish
all-Windows or all-CPU portability.

The workflow attempts one temporary outbound Windows Firewall block for the
admitted executable. It removes that exact rule in a finally block and never
changes global profiles or policy. The runner reads the active rule, executable
filter, firewall service and all three profile-enabled states before and after
inference. It reports os_network_isolation=false when enforcement is unavailable
or unproven. A true value is explicitly limited to the admitted primary
executable; it is not a general child-process or host sandbox claim.
Python audit hooks are not used as evidence about native C++ network calls.
The native child's PATH contains only the admitted runtime bin directory,
and inference receives only the explicit already-present local GGUF.

RTTM passes through existing rttm_observation. Wrong recording IDs, control
characters, nonstandard rows, sub-millisecond tokens, empty/out-of-duration
intervals and oversized data fail admission. There is no rounding, endpoint
extension, clipping or speaker reassignment of the native hypothesis.

Accepted reference and hypothesis files use res07-observation-v1. Existing
score_pcm verifies their media SHA/duration and computes overlap-inclusive,
zero-collar DER with a global optimal anonymous-speaker mapping. WER and subtitle
cue timing remain NOT_RUN because this probe supplies no recognition text/cues.

Artifacts retain the attributed public PCM crop, both RTTMs, observations,
score, manifests/provenance summaries, exact license files and bounded native
stderr (at most 64 KiB). This diagnostic file is limited to the fixed public-only
probe and its sanitized child environment; product worker logging is unchanged.
The native binary, GGUF and caches are excluded. If optional diagnostic
publication fails, that failure is recorded without replacing an observed
nonzero native exit. Failure records remain
FAIL; no accepted observation is emitted for malformed native output.

A PASS means the native process returned zero, the exact pack remained intact,
the RTTM was admitted and the single public crop was scored. It does not mean
the DER met a product threshold: quality_gate is NOT_DEFINED. Ukrainian quality,
listening, broad diarization quality and product acceptance remain unqualified.

## Running and integration boundary

The workflow has manual/reusable entry points and a push trigger restricted to
resonance/res07-product-final-20261203 plus the three new workflow/probe/test paths.
A differently named donor branch does not trigger native inference.

The preparation CLI emits the independently retained manifest SHA-256. Supply
that exact value to qualify; the runner does not silently trust a manifest it
has just found on disk. Use new separate work and evidence directories per run.
See the workflow for the complete fixed command sequence.

Synthetic tests exercise malformed RTTM, exact PCM crop/reference binding,
inventory mutation, extra empty directories, unsafe ZIP members, no-replace
publication, unavailable AVX2, disabled firewall profiles and primary-error
preservation. They do not execute or assess a recognition or diarization model.

The Community-1 runner and res07-community1-pack-v1 repository/asset allowlist
remain unchanged. A product adapter or new installed runtime capability must
follow actual accepted native evidence and its own lifecycle review.

## Alternatives reviewed

| Alternative | Identity and license | Assessment |
| --- | --- | --- |
| SpeechBrain ECAPA VoxCeleb | speechbrain/spkrec-ecapa-voxceleb at 0f99f2d0ebe89ac095bcc5903c4dd8f72b367286; Apache-2.0; official API gated=false | Speaker embeddings/verification only. Its official AMI diarization recipe adds spectral clustering, but the reviewed config uses oracle VAD and oracle speaker count. Official installation docs list Linux/macOS, so native Windows needs separate qualification. |
| NVIDIA TitaNet-Large | nvidia/speakerverification_en_titanet_large at 0dc382f40121a5fbd34db10a2bb04d826c2be6a8; CC-BY-4.0 | Speaker embeddings only; actual cascade also needs VAD, segmentation and clustering. Published diarization examples use oracle VAD. More pieces to qualify than the complete native route. |
| NVIDIA Streaming Sortformer v2 | nvidia/diar_streaming_sortformer_4spk-v2 at 5240a64075176943f677d30fa2171c780229f341; CC-BY-4.0; official API gated=false | Complete supported native alternative, limited to four speakers. Official Q8 GGUF: 147,075,776 bytes, SHA-256 0679cfeb1ce356d0dea9470b31274f4bfc7eb927497d82005483770666da998a. Not substituted or run by this probe. |

Primary alternative sources:
[SpeechBrain card](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb),
[official AMI recipe](https://github.com/speechbrain/speechbrain/blob/develop/recipes/AMI/Diarization/README.md),
[oracle recipe configuration](https://github.com/speechbrain/speechbrain/blob/develop/recipes/AMI/Diarization/hparams/ecapa_tdnn.yaml),
[installation support](https://speechbrain.readthedocs.io/en/latest/installation.html),
[TitaNet card](https://huggingface.co/nvidia/speakerverification_en_titanet_large),
[Sortformer v2 pinned GGUF](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2/blob/5240a64075176943f677d30fa2171c780229f341/diar_streaming_sortformer_4spk-v2.q8_0.gguf).
