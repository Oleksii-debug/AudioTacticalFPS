# RES-14 — remaining package notice identities (2026-12-04)

Scope: complete source-text mapping for the **19 retained wheel notices**, not the native dependency graph or legal clearance.

The annotated pypdfium2 5.13.0 tag resolves to `a4659102e4c258ee18c661232c0f9763f6c85ad0`. The three package-level Apache-2.0, BSD-3-Clause and CC-BY-4.0 texts reconstruct to the exact Git blobs in that immutable tree by reversing LF-to-CRLF conversion. The fourth notice (pdfium-binaries) reconstructs to the pinned builder LICENSE blob after removing the exact additional attribution paragraph appended by steps/07-stage.sh at builder `b9132659ca171211a8b7a996e0e4df2d317961ad`. No upstream script is executed.

Local test: six synthetic unittest cases PASS. CLI on the previously retained corpus: four reconstructed Git blobs MATCH, fresh raw-source replay NOT_RUN (DNS); separate CI step added. Previous 6 + 9 source notices are independent historical evidence, not fresh tests at this SHA. This mapping does not resolve omitted link inputs, historical PDFium checkout SHA, distribution rights, production signing, installed update or rollback.

Source trees: https://github.com/pypdfium2-team/pypdfium2/tree/a4659102e4c258ee18c661232c0f9763f6c85ad0/LICENSES and https://github.com/bblanchon/pdfium-binaries/blob/b9132659ca171211a8b7a996e0e4df2d317961ad/steps/07-stage.sh .
