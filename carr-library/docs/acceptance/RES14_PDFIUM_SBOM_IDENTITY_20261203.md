# RES-14 — PDFium selected-wheel identity (2026-12-03)

Base `9cf10b2e68fbad0f4b62d29578b1cd3e90add984`. Scope: selected Windows x64 CP311 wheel SHA-256, not a license expression, binary reproducibility proof or distribution clearance.

- Exact wheel: `pypdfium2-5.13.0-py3-none-win_amd64.whl`, SHA-256 `47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb`.
- Historical public archive/wheel replay [run 46984721986](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984721986) at `fc8fc40de4f142e1b6d4313825cbcf55b0ac64c2` completed successfully; all steps including exact archive/wheel replay, public notice corpus and native build configuration completed successfully. Artifact [15660569106](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984721986/artifacts/15660569106). This is historical evidence, not a fresh download. Both current exact lock blocks admit the same digest.
- Add only that digest to each Windows SBOM. No license statement or approval is added. Both lock files, dependency versions, component refs and edges are unchanged.
- Static contract check on actual repository files: core 18/18 pinned components/digests, 19 graph rows; semantic 55/55 pinned components/digests, 56 graph rows. All graph references resolve, no duplicate rows, and deleting the new PDFium digest restores the original parsed SBOM exactly.
- Source-only pytest and selected-wheel read-only CI: NOT_RUN at preparation. The existing license receiver workflow now explicitly includes the new test of admitted and alternate locked digest for each profile.

Redistribution clearance: NOT_ESTABLISHED. Native third-party license expression/obligations, signing, installed Windows and real rollback are separate gates.
