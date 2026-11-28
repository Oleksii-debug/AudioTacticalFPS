# Durable selected-scope semantic indexing

The explicit **Build or resume semantic index** operation covers every active
source page in one currently selected workspace/catalog-filter scope. Its
coverage ledger is durable and separate from the opportunistic embedding LRU.
A later build for a different collection or other filter replaces that scope's
coverage, while exact unchanged model/source/window vectors can be reused.
Status always reports both the requested scope and the scope actually indexed.
When an index record exists, its scope_editions count describes that reported
indexed scope, including when status is stale; it is not a count for newly
selected filters. With no record, the count describes the requested scope.

## Existing owners and source authority

LibraryApp authorizes the current unarchived workspace. Catalog's existing
selection contract supplies collection, literal title/author and exact
language/edition filters. The existing active-page reader validates revision,
asset, locator, raw length and raw SHA256. RetainedAssets verifies complete
retained original bytes before indexing and again after model inference.
MiniLM is still the exact approved offline FastEmbed runtime, tokenizer and
normalization. No model is downloaded, chosen or substituted by this operation.

The resource broker reserves the actual two CPU slots used by the existing
model, a declared 1.5 GiB working-memory allowance, and the selected derivative
disk allowance plus a rollback-journal allowance. Existing saved resource policy
and actual free-disk checks can refuse admission. The operator can configure
that policy and supply a CorpusBudget; admission never changes it implicitly.
There is no new executor, job queue, source database or library schema migration.

Only a bounded source-read transaction surrounds page loading. Model inference
runs after that transaction closes. A fresh authorized transaction rechecks
catalog/revision generation, each raw page and retained originals before the
batch commits. The derivative commit binds coverage and its continuation
together. Cancellation before commit keeps the preceding checkpoint. Cancellation
after a commit preserves that exact checkpoint even if no result is returned.

## Coverage, budgets and repair

The current cache directory contains a separate corpus-v1 SQLite derivative per
workspace and complete model/runtime/preprocessing identity. It has:

- A checksummed generation manifest binding the root/database file identity,
  workspace, catalog filters, active revision snapshot and window contract.
- Exact source rows, a per-source contiguous raw-window inventory and a committed
  position, including the raw offset when a large page spans multiple batches.
- Checksummed normalized numeric vectors keyed by exact model, workspace,
  edition, revision, window identity and source-text digest.
- FTS5 text for this selected scope only. Native BM25 document statistics cannot
  include another workspace or an unselected edition.

Coverage does not depend on LRU residency. Vectors referenced by the current
coverage ledger cannot be evicted. Old unbound vectors may be removed to respect
the configured entry budget. A query rechecks the exact schema, generation,
source/window counts, contiguous spans, lexical text checksums, every covered
vector checksum and the completed cursor. A complete-build publication also
runs native FTS5 integrity-check. Damaged coverage refuses retrieval. An explicit
build can reconstruct recognized damaged coverage/manifest records and recompute
missing or corrupt vectors; it preserves unknown database schemas for review.
A new explicit smaller entry budget trims only old unbound vector residency;
current covered vectors and the current bounded inference batch remain protected.

Each source page retains the existing 200,000-codepoint and 500-window bounds;
each embedding batch has at most 512 windows and each native call at most 16
texts. Builds default to 128 windows per commit, 10,000 batches and a one-hour
cooperative deadline. Callers can choose up to 512 windows, 1,000,000 batches
and a 24-hour deadline. These are operation/resource bounds, not a claim that
only the first batch or source window represents the whole corpus.

The default corpus budget permits up to 1,000,000 vector entries, 1 GiB on disk,
10,000 requested results and 16,000,000 source characters during result
materialization. The first binding resource limit applies. Callers may choose
smaller budgets or increase disk/entry/text allowances within their validated
bounds and saved broker policy. If one page is over budget, a selected edition
lacks an active extracted source, or a vector batch cannot fit, status remains
blocked/incomplete. The cursor does not jump past that source.

The public LibraryApp methods are semantic_index_status, index_semantic and
search_indexed. CorpusStatus states are absent, stale, building, blocked and
complete. Its progress callback receives the immutable status only after a
durable commit. Cancellation raises the existing timeout/resource error and does
not create a fabricated completed or cancelled coverage record. Resume calls
index_semantic again with the same workspace, filters and model.

## Explicit whole-scope retrieval

search_indexed requires complete current coverage for the exact requested scope.
It scans every covered semantic vector, computes the best matching window for
each source page, and executes native FTS5 BM25 over the entire selected scope.
Both stable candidate lists are bounded by CorpusBudget.max_results; existing
reciprocal-rank fusion and work/edition diversity operate on their union. This
candidate bound is explicit: fusion is over those full-scope top candidate
lists, not an exhaustive RRF materialization of every source in the library.

The requested result count is independently chosen up to that resource budget.
It is not restricted to the old 100-result page ceiling. No source-order
continuation is returned for this operation. The six existing literal,
advanced, thematic and semantic paged modes retain their current source-order
cursors and their existing limits.

Before results or action handles are published, each selected source is freshly
resolved from the current authorized active scope; raw bytes/spans, retained
originals and existing citation/text-attestation rules apply. Relevance scores
are retrieval heuristics, never verification probabilities. Preview, copy,
saved evidence and other actions continue through LibraryApp's existing
selection and source-authority checks.

## Backup and restore

The existing backup allowlist excludes semantic-cache derivatives. Backups keep
the authoritative source database, retained originals and existing durable
research state. Restore therefore reports this semantic index as absent and
requires an explicit rebuild before indexed retrieval. Ordinary source search
remains available. A corpus file manually copied to a restored root is stale
because its root/database file binding differs; it cannot silently claim
complete coverage of the restored library.

## Validation boundaries

tests/search/test_semantic_corpus.py uses actual library databases, immutable
revisions, retained original files, native SQLite FTS5, resource leases, backup
and restore. Only the existing MiniLM engine/tokenizer boundary is replaced by
explicit deterministic test vectors; these tests make no neural-quality claim.
Existing actual pinned-model runtime tests continue to cover the approved
inference path. The separately pinned native-vector candidate experiment
measures its actual platform behavior; no candidate is enabled by this corpus
implementation. Runtime acceptance must be attached to the exact final source.
