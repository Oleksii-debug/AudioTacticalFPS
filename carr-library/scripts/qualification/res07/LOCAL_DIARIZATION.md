# Local speaker diarization qualification (experimental)

This standalone source-only tool exercises the existing RTTM observation and PCM
verification contracts using an optional pyannote.audio 4.0.4 CPU pipeline. It is
not a product adapter, not an installed UI feature, and does not replace the
owner-supplied Whisper. It accepts mono 16-bit 16 kHz PCM WAV up to ten minutes;
long recordings, streaming pause/resume, GPU and other model formats are out of scope.

## Offline prerequisites

Obtain the official model separately through the authorized access process:
https://huggingface.co/pyannote/speaker-diarization-community-1 . The model card
states CC BY 4.0; separately review exact revision, attribution, all dependencies,
checkpoint provenance and redistribution obligations. No downloader or credential
is accepted by this tool. Do not copy model weights, credentials or private audio
into Git. Use a disposable restricted OS account/process, deny system egress,
and mount the trusted pack read-only. Pyannote 4.0.4 deserializes model checkpoints
with weights_only=False; hashing does not make an untrusted checkpoint safe.
The explicit trust flag is required. The CLI denies Python socket/URL and child
process audit events and uses an isolated cache and offline settings. This is
not a native-code or filesystem sandbox. Direct Python calls do not install the
CLI audit hook. The gated official configuration/weights have not been obtained
or executed for this candidate; unsupported configurations fail closed.

Each invocation streams only the five manifest-bound assets into a private
per-run model directory, verifies their digests while copying, and passes
that directory to the pipeline only after checking the actual staged bytes
and exact directory inventory. The snapshot is checked again after inference;
the supplied pack is still rechecked before RTTM publication. Allow temporary
local disk space for another copy of the pack plus the runtime cache. Staging
failure or cancellation prevents inference/publication and normally removes
its private temporary directory. An abrupt process/OS termination may leave
private staging on disk; use a restricted temporary location and review stale
staging before deletion. These checks do not protect against privileged or
same-account code modifying the private staging area during model loading.

Review the pack and record a manifest with the following exact schema (replace
all placeholders with independently verified lowercase hexadecimal values):

```json
{
  "schema": "res07-community1-pack-v1",
  "repository": "pyannote/speaker-diarization-community-1",
  "revision": "<40 hex characters of official revision>",
  "files": {
    "config.yaml": "<64 hex characters>",
    "segmentation/pytorch_model.bin": "<64 hex characters>",
    "embedding/pytorch_model.bin": "<64 hex characters>",
    "plda/plda.npz": "<64 hex characters>",
    "plda/xvec_transform.npz": "<64 hex characters>"
  }
}
```

Record the SHA-256 of that exact manifest externally, and the media SHA-256 and
independently measured duration in milliseconds. Use a fresh output filename.
From the product directory, e.g. in Windows PowerShell (replace placeholders):

```powershell
$env:PYTHONPATH = "src;scripts/qualification/res07"
python -B scripts/qualification/res07/run_local_diarization.py audio.wav model-pack manifest.json result.rttm --manifest-sha MANIFEST_SHA --media-sha AUDIO_SHA --duration-ms 1000 --trust-reviewed-checkpoints > run-report.json
```

On Linux set `PYTHONPATH=src:scripts/qualification/res07` before the command.
A zero exit code and `PIPELINE_RETURNED` mean that the invocation returned an
annotation and that the RTTM passed the existing observation contract. They do
not certify speaker accuracy. No report is a successful completion if execution
fails or is interrupted before publication. A private same-filesystem staging
file is checked and flushed, then its bytes are rechecked at the publication
boundary before an exclusive rename publishes it. Existing
outputs are never overwritten. The rename is the commit point; cancellation
requested afterward does not undo the committed RTTM. A postcommit failure
(such as externally modified output or report-writing failure) may leave a
complete output without a successful report. This is not a guarantee of
power-loss durability. Keep the output parent private and stable. Keep the report, model manifest and media
identity together. Retain `observation` from the report as a hypothesis and score
against an independently annotated reference using `score_pcm_observation.py`;
use `score_speaker_repeatability.py` for separate repeated runs. Do not treat
synthetic voice placement as gold speaker boundaries. Listening, speaker overlap
DER, actual offline isolation, rights, real Windows/NVDA, and product integration
remain separate gates. The synthetic tests do not execute neural inference.

```sh
PYTHONPATH=src:scripts/qualification/res07 python -m pytest -q scripts/qualification/res07/test_run_local_diarization.py
```
