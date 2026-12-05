# Complete literal search above 500 editions — local evidence

Issue: [#2374](https://github.com/Oleksii-debug/AudioTacticalFPS/issues/2374).

Source: [`a5816c56cf012d0e4b5a6192670cfca141e52a55`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/a5816c56cf012d0e4b5a6192670cfca141e52a55), tree `27f938429abc4524c2b607714d0c4de08aa1f258`, based on `61377d10d1000ad52cf40a8efae44d6bf5b4be57`.

## Results

| Check | Result |
| --- | --- |
| Original complete literal search at 501 and 601 editions, four literal modes | 8 expected failures on exact baseline |
| New large-catalog suite, including actual mixed imports and WAL snapshot change | 28 passed, 0 failed/skipped; 37.09 s |
| Retained search, catalog, pagination, federation, assistant, import, budget, cancellation, and source-integrity suites | 585 passed, 0 failed/skipped; 43.47 s |
| Final local index tree versus published source tree | Exact match |
| Remote Windows/Linux source workflow | NOT_RUN in this evidence snapshot; coordinated separately |

Runtime: CPython 3.12.16, pytest 9.0.2, SQLite 3.53.1, Linux. The two successful suites contain 613 distinct tests. The 28-case suite used d51eadd1; final a5816c56 changes only a separate existing test fixture plus its corruption-rejection test. Production blobs and all new-suite bytes are identical.

## Behavior

Large word, phrase, terms, and advanced searches reuse the authoritative catalog selection in one read snapshot and the existing literal engine. One global ordered source stream retains all source, page, character, timeout, cancellation, and quotation checks. The <=500 path, explicit-ID cap, and semantic/thematic cap remain intact.

The large fixtures use sealed synthetic catalog records with retained tiny originals. One separate case actually imports TXT, PDF, DOCX, and EPUB into a 601-original catalog, checks duplicate/rejected controls and original hashes, verifies preview/exact copy, rejects unverified extraction copy, and reopens the library. This does not claim a 601-file full-import performance benchmark.

## Original results are retained

[original-local-logs.zip](original-local-logs.zip) contains every available original log/XML, including failed attempts. [manifest.json](manifest.json) records exact source blobs, local tree, runtime, commands where retained, every archived file SHA256, and limitations.

The initial sparse checkout lacked source objects; those exact objects were restored before the qualifying baseline. One initial candidate process returned 120 with empty logs and has no test verdict. The snapshot test initially used rollback journal and was corrected to WAL. The first broad suite exposed 15 failures caused by an existing fixture's invented printed page on an unpaginated source. All 15 were reproduced on unchanged baseline production code; the fixture now uses a valid source, and a separate test explicitly rejects that corrupt state. No production validation was relaxed.

This evidence qualifies the source search change only. It does not close whole-product, private-owner, installed-package, assistive-technology, or live-voice acceptance.
