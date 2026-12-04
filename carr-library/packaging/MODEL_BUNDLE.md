# Pinned MiniLM model bundle

Reuse huggingface_hub 1.16.1 (Apache-2.0), source tag v1.16.1 resolves to https://github.com/huggingface/huggingface_hub/tree/ff0cc602c3fa77edaee06a58b9922dd79e49c94c. LICENSE and native HfApi.verify_repo_checksums inspected. Do not introduce a custom downloader or remote metadata verifier. This is a build-tool dependency, not a new mandatory runtime dependency. The current semantic lock/SBOM inventory is recorded below; selected-wheel, native dependency and final artifact review remain separate.

Exact model: https://huggingface.co/Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q/tree/faf4aa4225822f3bc6376869cb1164e8e3feedd0. The pinned Qdrant card and the upstream Sentence Transformers model card both declare Apache-2.0. Published SHA256 values for the three large artifacts match the current approved manifest. All nine file hashes are recorded in `carr_library.semantic.APPROVED_MANIFEST` and the retained acquisition receipt. ONNX ~235 MB; full snapshot ~267 MB. Build acquisition must still pass native remote Git blob / LFS checksum validation before sealing. No weights in public Git.

## Current model-specific technical review

**DONE for this exact unchanged nine-file snapshot:** independent review of the publisher's declared license, model provenance and retained notices. The complete [review receipt](../docs/acceptance/res11-minilm-rights-review-20261203.json) binds the reviewed source blobs at `e175cfb89f7d703f60f330aa80ad92b1f2a8a632` and confirms the same six model/packaging blobs at `b779967e9bdba552b66cff0a0e4f11821fba2162`. Receipt Git blob: `8146841fbdb939ba0899ee68c7b25ef3281e0287`.

The review supports including the unchanged approved snapshot as an optional bundled model under the publisher's Apache-2.0 declaration, while retaining the original `models/minilm/README.md`, the full `models/MODEL_LICENSE.txt` and the factual attribution notice now prefixed to that license. The previous complete Apache text is unchanged. The builder already copies this license outside the strict nine-file model folder, so the model manifest and runtime file admission remain unchanged. Preserve existing license/attribution notices and identify any future modifications; this receipt does not approve another snapshot.

Primary model sources:

- [Pinned Qdrant snapshot and original model card](https://huggingface.co/Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q/blob/faf4aa4225822f3bc6376869cb1164e8e3feedd0/README.md).
- [Upstream Apache declaration and attribution](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/blob/e8f8c211226b894fcb81acc59f3b34ba3efd5f42/README.md). This is the inspected upstream documentation revision, **not** a proven conversion input: Qdrant's card does not provide its exact upstream conversion revision or a reproducible conversion recipe.
- [Official Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0.txt). The retained license text matches after whitespace-only normalization.

Actual nine-file acquisition and model execution are already recorded in [the retained acquisition receipt](../docs/acceptance/res11-20261202/windows-model/model-acquisition.json), [Windows model review](../docs/acceptance/res11-20261202/windows-model-independent-review.json) and [semantic runtime documentation](../docs/SEMANTIC_RUNTIME.md). Those results supersede the old model-download/inference NOT_RUN statements only for their recorded source and execution scope. This review itself performs no new inference, installation or quality qualification.

The current semantic lock and SBOM contain the same 55 names and versions, with 37 additional names relative to the 18-pin base profile and NumPy 2.3.5 in place of base 2.4.6. All 54 present SBOM component SHA256 entries belong to the corresponding lock blocks; every pin has allowed hashes and the SBOM graph has no dangling references. The source SBOM still omits license/hash fields for pypdfium2 5.13.0; this is not evidence that the actual wheel lacks notices. Existing [selected-wheel source notice evidence](../docs/acceptance/RES14_SOURCE_LICENSE_EVIDENCE_20261202.md), [NumPy 2.3.5 notice evidence](../docs/acceptance/RES14_NUMPY235_NOTICE_PROVENANCE_20261202.md) and [supplemental/PDFium notice evidence](../docs/acceptance/RES14_NOTICE_PROVENANCE.md) retain their separate scopes.

The completed model-specific review is not a warranty of ownership or non-infringement, a training-data audit, complete native dependency clearance, a vulnerability scan or whole-product redistribution approval. Keep the existing authentic-manifest, private staging, dependency-notice, install and delivery gates. No gate or production setting is relaxed.

The remaining sections preserve the original acquisition procedure and historical test evidence.

## Acquisition and handoff

On an authorized, network-enabled build host with reviewed and locked huggingface_hub, use native hf download with the exact repo and --revision faf4aa4225822f3bc6376869cb1164e8e3feedd0. Use HF_HUB_DISABLE_IMPLICIT_TOKEN=1 and HF_HUB_DISABLE_TELEMETRY=1. Copy only the nine expected regular files from the pinned snapshot into a fresh dedicated flat staging directory (dereference cache symlinks into regular files; no .cache directories). No other local documents. Keep staging private and quiescent during sealing; this is not a sandbox against concurrent writers. Run:

    python packaging/model_bundle.py <staged-model-dir> <new-manifest.json>

The helper calls upstream verification at the exact revision with token=False, requires complete match, checks published large-file SHA256 and rejects staging changes. Manifest is outside the model folder and created without overwrite. Distribute only after independent review, with verified installer or manifest authenticity; a self-generated manifest is not a signature. The hashes field is the flat map accepted by PR37 verified_bundle(root, approved_hashes); hand over only to CARR-07 after independent approval. No live verification/download on runtime startup. PR37/25 handle retrieval and offline runtime, PR39 handles Windows dependency resolution. Missing/unapproved bundle must not block lexical search.

Alternative evaluated: https://huggingface.co/intfloat/multilingual-e5-small (MIT, 384 dimensions, requires query/passage prefixes). Xenova ONNX conversion exact revision https://huggingface.co/Xenova/multilingual-e5-small/tree/761b726dd34fb83930e26aab4e9ac3899aa1fa78/onnx lists INT8 ~118 MB; conversion license and binary SHA256 not confirmed, no adoption. Do not confuse its quantized artifact size with Qdrant MiniLM.

## Historical reproducible evidence — 2026-11-26

Linux Python 3.13.5, installed huggingface_hub 1.16.1, pytest 9.0.2. From carr-library: PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider tests/packaging/test_model_bundle.py. Exit 0, 9 passed in 0.22s. Actual installed upstream HfApi.verify_repo_checksums executed, with synthetic list_repo_tree metadata; no claim of live remote verification or model inference. Tested blob IDs d7a97dbeb7e394f83ef1127ced0d9da1d06ddaac (helper) and c12e588bc1888758979cd8c0731d80e92e83948c (tests). Real pinned hf_hub_download config.json attempt failed DNS, exit 1. Full model download, live verification, RAM/CPU inference, NVDA and Windows packaging NOT_RUN. No redistribution approval, no release. CARR-13 review artifact security/license and authenticity; CARR-07 benchmark actual inference. Keep PR37 and PR25 ownership intact.

## SEC-MODEL-001 build-time boundary regression, 2026-11-26

Addresses the independent PR46 hardlink and linked-ancestor findings: inspect the original absolute path component by component using pathlib.lstat, reject symbolic links and Windows reparse flags, and accept only regular model files with exactly one hardlink. Reapply checks in the existing post-verification hash pass; retain the upstream Hub checksum implementation unchanged. This is a preflight, not a race-safe filesystem sandbox. Fresh app-owned private staging, trusted manifest output location, ACLs, Windows runtime validation, immutable authenticated handoff and no concurrent writer remain mandatory. Runtime PR37 is not modified; SEC-MODEL-001 is not globally closed.

Actual Linux Python 3.13.5, huggingface_hub 1.16.1 and pytest 9.0.2: `python -m pytest -q -p no:cacheprovider tests/packaging/test_model_bundle.py`. Original exact blobs: 9 PASS (0.35s). Expanded before fix: 9 PASS / 3 FAIL (0.48s, exit 1). Expanded after fix: 12 PASS / 0 FAIL (0.36s, exit 0). Hardlink and ancestor symlink are real filesystem operations; Windows reparse flag is simulated. Tested new source blob 5533046bd42cd10af74cd3ea028553c59ead832d and test blob 3def3e7e0b4b6a8ff451c6c1b11e25a9a2bea40e. Actual upstream verification with synthetic remote metadata; no downloaded weights, Windows ACL/reparse execution, inference or release claim. CARR-13 independent re-review required.
