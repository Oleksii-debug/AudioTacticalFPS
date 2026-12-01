# RES-14 — exact notice provenance, 2026-12-01

This evidence qualifies text identity and selected-version binding only. It is not a legal determination, production signature, installed artifact qualification or redistribution clearance.

## Supplemental notices

The selected semantic lock at `e3df8b36cf812db84b73bd4ef98d6f447edd0d05` contains these exact versions. On 2026-12-01 the upstream Git tag refs were resolved and their commit SHAs compared with the existing pinned notice inventory. The three commits match. The earlier exact notice-byte comparisons are preserved in PR #738.

| Selected version | Upstream tag | Exact commit |
|---|---|---|
| flatbuffers 25.12.19 | [v25.12.19](https://github.com/google/flatbuffers/tree/v25.12.19) | `7e163021e59cca4f8e1e35a7c828b5c6b7915953` |
| loguru 0.7.3 | [0.7.3](https://github.com/Delgan/loguru/tree/0.7.3) | `ae3bfd1b85b6b4a3db535f69b975687c79498be4` |
| tokenizers 0.23.3 | [v0.23.3](https://github.com/huggingface/tokenizers/tree/v0.23.3) | `301277072263fb3830eb66eec7e47adadf76f1dc` |

SOURCES.json now records the canonical exact version. The build and audit consume the selected wheel version, not a component-name-only membership set. A selected component with a known supplemental record but no matching version fails before any notice is staged. Multiple version-specific records may coexist; only records for the selected exact version are copied. Source tag resolution does not prove the reproducibility of the binary wheel or all transitive rights.

## PDFium / FreeType notice

The real selected-wheel audit on [source run 46703647996](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46703647996) at `e3df8b36cf812db84b73bd4ef98d6f447edd0d05` marked exactly one component in each Windows profile for review: pypdfium2 5.13.0. Its FreeType notice was nonempty but did not decode as supported UTF-8/UTF-16/UTF-32 text. The same wheel is present in both profiles.

- Wheel: `pypdfium2-5.13.0-py3-none-win_amd64.whl`, SHA-256 `47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb`.
- Member: `pypdfium2-5.13.0.dist-info/licenses/data/windows_x64/BUILD_LICENSES/freetype.txt`, 6741 bytes, SHA-256 `f4b133e25df1f86ad3ffea453aa0e613f0474f34778dbbb3e437e7b2724937d8`.
- Upstream annotated tag `5.13.0` resolves to commit `a4659102e4c258ee18c661232c0f9763f6c85ad0`. The [pinned FreeType notice](https://github.com/pypdfium2-team/pypdfium2/blob/a4659102e4c258ee18c661232c0f9763f6c85ad0/BUILD_LICENSES/freetype.txt) is 6742 UTF-8 bytes, Git blob `bbaba33f47d92ee4ed527582d96aeebf54cdcbb0`, SHA-256 `4a9a548027a2c1d37788519dea833294c9c81f1ebc280e817f41f50d0c642d78`.
- Strictly decoding the upstream file as UTF-8 and encoding it as ISO-8859-1 produces 6741 bytes and exactly the wheel member SHA-256 above. The only non-ASCII character in the upstream bytes is the copyright sign U+00A9. The original wheel bytes remain unchanged.

The audit admits this encoding only when the exact wheel filename/hash, member path/hash, pinned upstream reference and normalized UTF-8 hash all match. The decoded text must still pass ordinary text screening. No generic Latin-1 fallback is permitted. Other documents and changed wheel bytes remain subject to the existing review gate. Re-run the actual pinned Windows wheel audit at the new exact head; do not infer acceptance from the earlier run or this document. The report retains `redistribution_clearance=NOT_ESTABLISHED`.
