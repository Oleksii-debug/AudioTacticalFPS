# Ordered DOCX body preview candidate

Reuses python-docx 1.2.0 (MIT, copyright Steve Canny), upstream https://github.com/python-openxml/python-docx/tree/e45454602b53e8e572b179ccf1c91093ec9f4ed7 . LICENSE blob 67ebe716ec4b2d64d6146b5e7cecd77ac7af9b79; upstream document.py and blkcntnr.py blobs 73757b46d093a7fe59902c702d2910aade0eba08 and 82c7ef727dc347e4067e50f36281a2b2b7cdf204 match the locally installed source byte-for-byte. No vendor source copied into this PR. Use approved locked package in distribution, retain MIT notice. Reuses PR20 office_archive.py (8ef0e769990ac168001cbe028dc63978b6d9e161, blob 1cb8d1cd07c97102d41a91043093ea7b33626dff), not a second ZIP parser. Dependency must be assembled before running.

PR17's MIT cairnsearch DOCX adapter uses python-docx, but concatenates all paragraphs then all tables and strips cell whitespace. This specialized preview uses the existing upstream document-order iterator instead, preserving independent logical paragraph/cell records and exact API-returned whitespace, with SHA256 of both source snapshot and returned text. No physical or printed page claim. No edits to PR17 vendor or existing intake. Body-only; no header/footer/notes/layout guarantee. Explicit review required even for simple files; complex structures detected in tests rejected, not silently accepted. Not a complete Word renderer or XML security sandbox. Do not publish preview automatically or claim verbatim visual fidelity. Parser isolation and safe handling of unsupported OOXML still required.

## Execution evidence

Linux Python 3.13.5; installed python-docx 1.2.0; PR20 office_archive.py verified against exact blob before execution. Tests use real generated DOCX files and real upstream Document/iter_inner_content APIs (no mocks). In temporary assembled tree with catalog and extract modules on Python path, run python -m unittest -v test_docx_ordered (test file placed at root). 6 PASS / 0 FAIL, exit 0, 0.157 seconds. Test module blob c16410f125ca6c407970a74c02c80f11d6f7a1e8; adapter blob e5c773d2101146bb6244a9fa0d8453538089cb43. Cases: interleaved multilingual body/table order, exact whitespace and hashes, null physical/printed labels, merged and nested table, tracked revision, corrupt and empty source. Windows/NVDA, integrated ingestion, untrusted parser sandbox, actual books and neural inference NOT_RUN. RapidOCR/ONNX Runtime unavailable; direct GitHub network resolution failed; no model download claimed.

CARR-01/02/10: integrate after review of PR20 and logical locator contract. CARR-11: use existing python-docx dependency and license/SBOM. CARR-12/13: independently test the assembled branch and OOXML limitations. G2/U4 remain open.


## Text omission corrections, 2026-11-26

The actual python-docx 1.2.0 text APIs silently omit smart tags, equations, ruby annotations, symbol glyphs, alternate-content branches, soft hyphens and bidirectional run wrappers. Generated DOCX regression packages reproduced shortened paragraphs and missing text in table cells or hyperlinks. The existing unsupported-body guard now rejects these structures before returning shortened records, matching expanded XML names independently of the source namespace prefixes. No alternate Word parser or new dependency was added.

Original nine DOCX tests plus twenty new regressions: **29 passed**, zero failed, on Linux Python 3.12.14 / python-docx 1.2.0 / pytest 9.0.2. Command from the assembled product root: `PYTHONPATH=src:. python -m pytest -q tests/extract/test_docx_ordered.py tests/extract/test_docx_omitted_content.py`. The new cases include actual OOXML packages, Unicode/hyperlink/whitespace compatibility, and python-docx's supported nonbreaking-hyphen behavior. Thirteen original omission cases and five additional hyphen/bidirectional cases failed before their corresponding fixes.

Public API, logical locators and review-required status are unchanged. Unsupported documents produce the existing explicit `ValueError`; this prevents silent loss, but does not make those structures readable or verify visual Word layout. Source originals remain untouched. Windows/NVDA and release acceptance are separate pending checks.

## Authored page and column text boundaries, 2026-12-09

An explicit `w:br` with `w:type="page"` or `w:type="column"` interrupted the
authored text but python-docx returned no character for it. Import consequently
joined neighbouring words and made each separate word unavailable to literal
search. The adapter now changes only those two attributes in its parsed DOM to
the existing text-wrapping newline mapping. Invalid break types require review.
Original DOCX bytes, their digest, paragraph/cell locators, the nonbreaking-hyphen
mapping and automatic `w:lastRenderedPageBreak` layout hints are unchanged. The
existing `layout_not_verified` and `logical_locator_not_page` warnings remain:
this boundary does not identify a physical page or column.

The upstream [break analysis](https://python-docx.readthedocs.io/en/latest/dev/analysis/features/text/breaks.html)
describes ordinary Word-authored intra-run and split-run page breaks, including
the separate rendered-page hint. Microsoft's [OOXML break definition](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.break?view=openxml-3.0.1)
specifies that the break interrupts normal text flow.

Code `4d24ca06cf26f79cddb62ec0e72f33863105ca0f` has 198 PASS across all 14 DOCX
source modules, including real isolated import, separate-word search, preview
and reopen. The same 17 new cases on the unchanged base extractor produced
12 FAIL / 5 PASS. [Primary XML, source hashes and limits](../../../docs/acceptance/res10-docx-explicit-breaks-20261209/acceptance.json)
retain that negative result. Windows, physical NVDA and whole Plan 5 acceptance
remain separate; existing saved revisions are not rewritten.
