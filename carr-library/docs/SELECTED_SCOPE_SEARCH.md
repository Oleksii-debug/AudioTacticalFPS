# Selected-scope indexed search

This workflow adds explicit, resumable indexing to the current library's Search
tab. The original six retrieval modes and Research Search Center keep their
existing behavior. Choose the new indexed modes when you want a persistent
index covering the complete current selection, under the limits below.

## Prepare the scope, then search

1. Open the library's **Search** tab. Choose its collection and any author,
   title, language or edition filters.
2. Choose **Indexed keywords (whole selected scope)** or **Indexed semantic
   (bounded candidate fusion)**.
3. Choose **Prepare or resume selected-scope index**, also available in the
   **Research** menu. The menu uses the stable command ID
   `research.prepare_index`; a keyboard shortcut can be assigned through the
   existing keyboard settings.
4. Read the committed source count. A partial checkpoint is resumable; it is
   not a completed index. Cancel stops the current operation and retains
   checkpoints already committed.
5. When preparation reports that the selected generation is complete, enter a
   query and choose Search. Previous and Next search page use that generation's
   exact current query, scope and ranking options.

The desktop runs this action on its existing worker, with one ten-minute action
deadline and at most sixty seconds for each checkpoint. No second executor or
automatic background indexing is started. A checkpoint interrupted before its
commit is retried from the previous durable position. An exception reported
after a durable commit does not erase that committed work.

Changing the selected collection, filters, active source revisions, approved
model, tokenizer or index contract selects a different generation. Preparation
does not continue the previous generation into a new scope. Changing the UI
selection while work is active cancels its authority to publish results.

## What the two modes rank

| Mode | Candidate coverage and order | Meaning of completion |
| --- | --- | --- |
| Indexed keywords | FTS5 BM25 over every indexed source in the exact selected scope; ties use immutable source ID | Every matching source has been visited. A small semantic candidate limit does not cap keyword pagination. |
| Indexed semantic | The whole-scope top K keyword sources and top K native vector windows, grouped by source and fused with the existing reciprocal-rank method at k=60 | The bounded union of those candidate pools is exhausted. This is not an exhaustive set of every possible semantic match or exact global fusion over all sources. |

Semantic K defaults to 2,048 and may be reduced by API or CLI. A source with many
high-ranking windows can occupy several vector candidates before source
deduplication. Native cutoff ties use the same stored float32 and query bytes
for a deterministic scalar cosine scan, ordered by distance and immutable
window ID. Continuations bind the ordered candidate-pool digest.

The index's FTS5 statistics belong only to its selected scope. Another library,
an excluded collection or a filtered edition does not contribute BM25 document
frequency to that generation. The tokenizer uses NFC source text and Unicode
letter, number, private-use and mark categories without removing accents.
These are indexed keyword semantics; exact phrase, word, terms and Advanced
source matching retain their separate existing rules.

Rank is a discovery aid, not a source-verification decision. The similarity
threshold remains a heuristic. Neither ranking nor indexing approves an
extraction, creates an independent review, or synthesizes a quotation.

## Local model and optional vector runtime

Keyword indexing uses SQLite FTS5 already present in the application.
Semantic indexing also requires the already approved local MiniLM bundle and
the existing semantic runtime described in [Offline semantic retrieval](SEMANTIC_RUNTIME.md).
There is no model download or provider request in preparation or retrieval.

The additional optional package is `sqlite-vec==0.1.9`, exposed through the
`semantic-index` extra. This is separate from the existing `semantic` extra.
The reviewed CPython 3.11 x64 test installations use
[the exact two-platform wheel lock](../packaging/semantic-index-cp311.lock),
with package hashes for Windows and Linux. Install that reviewed package
explicitly as part of deployment; the product does not install it on demand.

The adapter verifies the installed package version, Python package origin,
actual native binary and their hashes. It loads the extension only for the
owned index connection and disables extension loading afterward. The generation
binds those runtime identities, the approved model identity, complete source
window contract and float32 vector representation. A changed native runtime
requires a newly prepared generation.

This implementation selects the upstream stable
[0.1.9 release](https://github.com/asg017/sqlite-vec/releases/tag/v0.1.9).
It uses the documented [Python binding](https://alexgarcia.xyz/sqlite-vec/python.html)
and explicit `k` in [vec0 nearest-neighbor queries](https://alexgarcia.xyz/sqlite-vec/features/knn.html).
It does not depend on the SQLite-version-specific LIMIT optimization or an
unreviewed alpha release.

Native vector retrieval runs in one current owned subprocess, inside the
caller's original query budget. It returns only bounded numeric IDs and
distances. The parent verifies the completed generation again and performs
current source authorization before publishing results. A native error,
timeout or incomplete native coverage is an error; it is not silently
converted into keyword success.

## Durable checkpoints and source authority

Each generation is derived data under
`search-index/<generation>/index.sqlite3`, with its separate
`checkpoint.json`. Source rows, FTS entries, vector windows, coverage counts,
ordered chain and last fully indexed source position commit atomically.
A page is never advanced past before all its bounded windows are indexed.

The separate checkpoint seal records coverage and chain. A completed seal also
records the SHA256 and exact byte count of its database. First admission and
changed-file admission verify that full digest. Reuse still checks an actual
held regular, single-link descriptor and fresh file identity, including native
Windows ChangeTime or POSIX change time; at most sixteen derived-file admissions
are remembered. This memo does not cache workspace, original-source or Copy
authorization.

A commit can finish before its separate seal is published. Preparation can
recover exactly one such successor only after checking the prior sealed prefix,
full ordered source/vector chain, FTS consistency and the newly indexed actual
raw originals. An unknown transition, damaged partial checkpoint, missing
nonempty seal or invalid completed file is refused. A query never treats an
unsealed or incomplete generation as complete.

Each returned row describes a validated read snapshot of its authorized
catalog identity and original content. Result materialization, extraction-review
status and exact raw slices use the current LibraryApp services. Status/progress
callbacks do not bypass those checks. Stale cursors, archived scope, removed
collection membership, replaced originals or changed query/ranking options
detected during the indexed read are refused. A change after the final read can
leave passive rows from that snapshot visible. Copy, context and saved-evidence
actions always recheck the current catalog and original source; they refuse a
revoked or replaced source instead of treating an earlier result as authority.

Embedding-cache hits only avoid repeated model computation for the exact
current model/revision/span keys. Cache presence is never evidence that a source
was indexed or that a generation is complete.

## Bounded work

| Boundary | Current maximum |
| --- | --- |
| Source pages in one generation | 2,000,000 |
| Semantic windows in one generation | 4,000,000 |
| Retained derived generations | 16 |
| Derived namespace, including journals | 8 GiB |
| One preparation checkpoint | 500 whole source pages; default 32 |
| Raw characters in a checkpoint | 5,000,000 |
| Semantic windows in a checkpoint | 500 |
| One source page | 200,000 raw characters and at most 500 complete semantic windows |
| One query page | 100 results |
| Semantic candidate pool per retrieval channel | 1–2,048 |
| One API/CLI checkpoint or query | At most 60 seconds |
| One desktop preparation action | At most 600 seconds, retaining its committed checkpoints |

Disk admission reserves space for an atomic SQLite rollback journal. Extremely
large individual pages are explicitly refused, rather than skipped or marked
complete. The existing source traversal modes remain available for such
sources. Exhausted generation or disk budgets produce a clear error; the
application does not silently evict a generation or enlarge its limits.

These are enforced limits, not measured completion-time guarantees. Model
inference uses the existing bounded cooperative batches; native vector query
work has an owned process deadline. Actual capacity, latency and memory
measurements belong to the exact tested commit and its retained reports.

## Command line

The installed entrypoint accepts the additive `search-index` command. Global
options precede `prepare` or `query`. It requires an existing data directory
and one explicit library ID for prepare/query. Reset targets the entire data
folder and therefore refuses workspace or metadata filters.

```sh
python -m carr_library search-index --data-dir "./research-data" --workspace LIBRARY_ID prepare
python -m carr_library search-index --data-dir "./research-data" --workspace LIBRARY_ID prepare --generation GENERATION_FROM_PREVIOUS_JSON
python -m carr_library search-index --data-dir "./research-data" --workspace LIBRARY_ID query "railway history" --mode thematic --limit 20
python -m carr_library search-index --data-dir "./research-data" --workspace LIBRARY_ID query "railway history" --mode thematic --limit 20 --cursor EXACT_PREVIOUS_CURSOR
```

Use `--collection`, `--title`, `--author`, `--language` and `--edition`
before the operation to keep the same exact scope. Each prepare invocation
commits one checkpoint and emits JSON containing `status`, `complete`,
`generation`, `indexed_pages`, `total_pages`, `indexed_windows` and
`position`. A successful partial checkpoint exits normally but explicitly says
it is partial. Repeat with the returned generation to refuse an accidental
scope change.

For semantic preparation, provide the existing `--model-dir` and
`--model-manifest` global options and use `prepare --semantic`.
Use those same model inputs with `query TEXT --mode semantic`.
`--candidate-limit` changes only the semantic pools. `--timeout` is a global
per-request limit of at most sixty seconds. No absent model or native runtime is
silently acquired or treated as a complete semantic index.

Query JSON carries `results`, `next_cursor`, `complete`, `exhaustion`,
`candidate_limit` and the ordering explanation. Completion is interpreted using
that exhaustion field. Result handles belong to this process's current
selection session; another process must search and authorize again before Copy
or saving evidence.

## Retire old derived generations explicitly

Use **Clear derived search indexes...** in the Search tab or Research menu when
old generations reach the finite disk or generation quota, or when a damaged
known generation must be rebuilt. Its stable command ID is
`research.reset_index`. The confirmation starts at **No** and states that the
action affects derived search indexes for **all libraries in the displayed data
folder**, not just the currently selected library.

The current worker acquires the existing derived-namespace writer guard and
preflights every generation before deleting anything. It accepts only the known
hexadecimal generation directories and their database, journal and checkpoint
files. Unknown names, symbolic links, reparse points or hardlinks cause refusal;
there is no recursive wildcard removal. Originals, the catalog, research
evidence, unrelated data and the independent embedding cache are never targets.

Cancellation or an error can leave a partial reset. The operation then reports
failure, never that all indexes were cleared; after resolving the reported
condition, explicitly run the same reset again. A completed reset leaves the
namespace's ordinary writer lock and requires preparation of the desired scope
again. There is no automatic eviction or expanded quota.

The equivalent headless command requires an explicit confirmation flag:

```sh
python -m carr_library search-index --data-dir "./research-data" reset --confirm
```

Without `--confirm`, nothing is removed. Workspace, filter and model options
are refused for reset because they would misleadingly imply a smaller target.
The result reports actual deleted generation, file and byte counts. JSON uses
ASCII escapes for Unicode text, preserving the exact decoded strings even when
Windows redirects output through a legacy console encoding.

## Backup and validation

Complete library backup and incremental backup intentionally omit this derived
`search-index` namespace, as they omit the semantic cache. Originals, catalog
revisions, research evidence and the existing typed sidecars remain backed up.
A restored library has no inherited completed generation or admission memo.
Prepare the desired scope again after restore; a backup of derived ranking data
is not a substitute for source authority.

The focused gate must run portable source and isolated installed-package tests
on both operating systems, actual sqlite-vec numeric/tie/cancellation controls,
and a bounded synthetic vector benchmark with independent float32 cosine
expectations and measured process memory/latency. Such synthetic native results
do not establish real-model relevance, full million-vector performance,
physical accessibility or NVDA acceptance. Those qualifications require their
own actual evidence.
