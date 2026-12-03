# Prepare the reviewed Windows native diarization companion

This is a local build step for the existing Nemotron product adapter. It creates
a complete LocalModelManifest with engine nemo-diarization. It does not run a
Windows executable, start inference, register a profile, or download anything.
The public runtime/model qualification and product-adapter acceptance retain
their own exact receipts.

## Required reviewed inputs

Use the Windows stage already prepared from the pinned metadata in
scripts/qualification/res07/native_diarization_probe.py:

- The complete extracted runtime under runtime/, with every original notice.
- model/Nemotron-3-Diarization.q8_0.gguf.
- licenses/OpenMDW-1.1.txt and the original licenses/model-card.md.
- Optionally, the original provenance/acquisition.json.

Provide the original pinned Windows runtime ZIP separately. The preparer admits
its exact size and SHA256, reconstructs its inventory, and compares every staged
runtime file with those bytes. It retains all runtime files and notices. The
model is admitted by its exact published size and SHA256; the OpenMDW license
uses the existing immutable Git-blob pin. Supply the independently recorded
SHA256 of the original model card from the pinned model revision. A checksum
argument is not a substitute for reviewing that source.

Runtime/model revisions and hashes come from the existing public qualification
metadata. The product protocol, model identity, engine, and final admission come
from carr_library.transcription_diarization. The qualification fixture and its
audio/reference files are not accepted as production-package payload.

After reviewing the exact assets and license, from carr-library/:

    python -B packaging/prepare_nemo_diarization.py --stage <reviewed-Windows-stage> --runtime-archive <pinned-Windows-ZIP> --reviewed-model-card-sha256 <recorded-SHA256> --license-reviewed --assets-reviewed --output <new-private-runtime-directory>

Keep the output outside every public repository and outside the source stage.
Its parent must already exist. Existing destinations are never overwritten.
The review switches record an explicit prior review; the preparer does not
accept an external installer or license dialog on anyone's behalf.

## What preparation verifies

The source stage must contain exactly the admitted runtime, model, notices, and
optional acquisition receipt. Regular independent files, complete traversal,
byte limits, archive aliases, unchanged source snapshots, and no-replace
publication reuse the current common helpers. The existing product
inspect_runtime verifier admits both the staged result and its final location.
The prepared root contains the complete manifest, UTF-8 Ukrainian READ-ME.txt,
original licenses/model card, and preparation/source provenance.

PREPARED means file preparation and product-manifest admission. The returned
native_execution_by_preparer and product_adapter_execution fields remain
NOT_RUN. No inference quality or installer result is manufactured.

## Focused source verification

    python -B scripts/ci_check.py tests/packaging/test_nemo_diarization_package.py

The tests use synthetic inert files and the real product manifest verifier.
They cover source identity, notices, immutable inputs, explicit review,
relocation/determinism, hard links, unlisted content, overlap, late source
changes, and interrupted publication. They do not qualify native execution.

The final app uses its existing Setup.cmd and official prerequisite flow.
This companion preparer does not change generic application transfer guards,
native-runtime clearance, FFmpeg packaging, or system DLL installation.

