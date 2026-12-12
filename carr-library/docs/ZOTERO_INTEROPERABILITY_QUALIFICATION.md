# Actual Zotero interoperability qualification

The manual workflow `RES-11 actual Zotero interoperability` exercises the
declared optional RIS/CSL JSON bridge with an actual, separately built Zotero
application. It runs only on its named qualification branch or by explicit
dispatch. It installs nothing into a user's desktop profile and needs no
Zotero account, Word license, paid service, or personal library.

## Runtime and evidence

The official Zotero `10.0.10` tag resolves to
`0bb71e3d9a14b5f1ccfe71c71f246c7b310de948`; its translator submodule is
`b8ffbf0fae5f4017ecf6250b95072e25ca7f6d5d`. The job uses Ubuntu 24.04,
Node 18.20.8, the committed upstream npm lockfile, upstream Gecko downloader,
recursive pinned submodules and the upstream `test/runtests.sh` app runner.
Only one new test file is injected. No upstream translator, item store,
database, or citation implementation is replaced.

The fixture uses the ordinary `LibraryApp`, `AcademicController`, and
`BibliographyWorkbench` operations. Two editions of the same synthetic book
have different retained source bytes, asset hashes, revision IDs, exact
quotations, publication years and ISBNs. Ukrainian and Slovak names and a
multilingual title pass through both formats. The common metadata contract
checks type, title, author order/spelling, year, publisher, edition, volume,
ISBN, URL and abstract; DOI is blank in this synthetic book fixture. It does
not claim exhaustive coverage of every RIS/CSL field or third-party extension.
Zotero adds display hyphens to ISBNs. The receipt retains that native display;
its digits/checksum must match the exact canonical ISBN stored by Resonance,
using the ordinary product ISBN validator. Other compared fields are unchanged.

Inside the genuine Zotero window, the test imports both files through
`Zotero_File_Interface.importFile`, checks its saved items, generates APA
citations and two bibliography entries with Zotero's own processor, exports
both formats, edits the second edition, saves its real SQLite transaction,
unloads/reloads the item cache, refreshes the bibliography and exports the
edited CSL JSON. Resonance then previews and commits all six actual exports
through its ordinary importer and reopens every resulting library.

Generic RIS/CSL metadata does not carry Resonance's quotation authority. The
returned records therefore receive fresh reference IDs and no source link;
the test requires that they cannot become verified source text. The original
library is reopened separately and must retain the exact edition, revision,
asset, quotation offsets, checksum, citation and private note values. Private
reference and research notes must be absent from every interchange output.

The artifact contains the synthetic fixture ledger, exchanged files, citation
refresh records, the native test log, exact product/upstream revisions,
submodule revisions, executable/translator/test hashes and `result.json`.
`prepare` alone reports `PREPARED`, never a pass. `verify` cannot pass without
the native runtime receipt and a completed upstream runner. Missing native
execution, failed assertions or import loss fail the job.

## Scope limits

The genuine application test proves Zotero interoperability and citation
refresh. A SQLite cache reload is recorded as such; a complete Zotero process
restart remains `NOT_RUN`. The separate product DOCX export/reopen/regeneration
check remains an OOXML/CSL result. Microsoft Word COM and NVDA are explicitly
`NOT_RUN`; neither source tests nor Zotero are labelled as native Word results.
Direction/plan acceptance must cite the exact passing run and apply its stated
criteria before changing a shared completion status.

## Primary upstream references

- [Official desktop build instructions](https://www.zotero.org/support/dev/client_coding/building_the_desktop_app)
- [Pinned upstream CI](https://github.com/zotero/zotero/blob/0bb71e3d9a14b5f1ccfe71c71f246c7b310de948/.github/workflows/ci.yml)
- [Pinned native test runner](https://github.com/zotero/zotero/blob/0bb71e3d9a14b5f1ccfe71c71f246c7b310de948/test/runtests.sh)
- [Pinned ordinary file import tests](https://github.com/zotero/zotero/blob/0bb71e3d9a14b5f1ccfe71c71f246c7b310de948/test/tests/fileInterfaceTest.js)
- [Pinned actual citation processor tests](https://github.com/zotero/zotero/blob/0bb71e3d9a14b5f1ccfe71c71f246c7b310de948/test/tests/citeTest.js)
