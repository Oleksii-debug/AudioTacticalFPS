# Reviewed snapshot merge — original Plan 7 persistence scope

Status: IN_PROGRESS. This source change implements the missing original V3-06
conflict preview and additive merge into a fresh destination. A preview alone
is not acceptance, and no whole-plan DONE is claimed by this document.

## Behavior

Open Library → Portable snapshots and transfer → Merge verified snapshots.
Select two ordinary complete backup folders and each independently saved
manifest SHA256. Incremental snapshots can first be exported as ordinary full
backups through the existing repository action.

Both inputs are authenticated read-only. Missing catalog/workspace/source/topic/
evidence/query/tag/reference records are added. This two-way operation does not
infer deletion from absence. Conflicting editable values require an explicit
first/second choice; there is no default or timestamp winner. Conflicting frozen
revision, original, edition-binding or quotation identity refuses the merge.

The adapter enumerates only fixed current V6 producer contracts. It does not
discover arbitrary SQL tables, disable identity triggers, or concatenate SQLite
databases. The canonical revision publisher regenerates database-local page
rowids; persisted workspace/edition/revision IDs, physical/ordinal locators, raw
text/digests, original bytes and frozen citation payloads remain unchanged.
The canonical full-library verifier checks the entire combined graph before
ordinary restore publishes it into a new root.

Managed job/project units keep coupled control, checkpoint and payload files
together. A differing pending-import journal is one explicit complete component
choice. Voice profiles/revocations, historical transcription archive links and
book plans/batches retain their complete producer catalogs. The unselected
version remains in its unchanged source backup. All original catalog assets and
both compatible historical revisions are retained in the merged catalog.

The workflow checks both sources again before publication. Source hashes and
the explicit decision digest appear in its result receipt. Ordinary restore
keeps relocated jobs inert and preserves its incomplete marker on interrupted
publication. The current library is never switched automatically.

## Deliberate refusals

- Both inputs must already be current V6 complete backups. Restore and back up
  older snapshots separately through the existing migration route first.
- Conflicting immutable identities cannot be renamed or retargeted.
- Incompatible chosen references, duplicate unique names, topic ancestry,
  unsupported producer namespaces and capacity profiles refuse publication.
- Merge comparison is bounded to 250,000 records/pages and 128 MiB of retained
  comparison data per input. The original snapshots remain independently
  restorable if this separate merge budget is exceeded.
- Output must be a fresh local directory outside both snapshots and the open
  library. Existing or incomplete output names are never reused.

## Evidence

Initial local diagnostic: 15 storage cases collected, 10 PASS / 5 FAIL. Those
failures found fixture expectations that omitted real pending-journal conflicts,
an incorrect appearance helper name, and a crash fixture that omitted the
explicit pending choice. The host then became unavailable before rerunning.
This failure is retained, not relabeled.

The additive source workflow qualifies the exact commit on Windows and Linux,
retaining JUnit, source-module digests and authored synthetic snapshots. Source
checks are separate from native controls, NVDA and human accessibility testing.
Native UI and whole original Plan 7 acceptance remain open until actual receipts
are linked here.
