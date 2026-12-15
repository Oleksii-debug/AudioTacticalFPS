# Reviewed merge of verified library backups

Library → **Merge verified backups** reads two complete backups with their independently saved manifest SHA256 values. It creates a new library folder. Both input backups and the currently open library remain unchanged.

The review lists conflicting research notes, source metadata, library settings and saved components using their names. It includes the source paths, hashes and exact changed fields as secondary details. A long value is visibly truncated in the preview with its length and full-value SHA256; the complete losing value remains in authenticated history. Every editable conflict starts unresolved. The default dialog action is Cancel. The merge requires an explicit first/second choice for every editable conflict.

## Identity and retained versions

Catalog records are merged by their declared canonical keys. Absent records are retained, not interpreted as deletions. Original bytes, source revision IDs, physical/ordinal locators, raw text hashes, frozen source metadata and quotation snapshots remain exact. Contradictory immutable semantic identities are refused. The integer `page.id` belongs only to the local search index: it is reallocated in the new catalog, and `indexed`/FTS are rebuilt. Saved citations, reviews, reading positions and typed components do not use that integer as their source identity.

An editable conflict selects a complete record. Coupled typed components are selected atomically: a Studio project with its recovery and artifacts; a transcription job with retained input and receipts; an assistant plan with its control; a translation document; a narration project with its draft; a recording; a media job; or dependency-bound book/voice/import state. Separate identities are retained together. Choosing between different versions of the same coupled component keeps the other complete version in inert history. A newly registered backup producer needs an explicit merge ownership adapter; unknown ownership is refused.

`state/merge-history/<SHA256>/manifest.json` binds both input manifest hashes, the reviewed decision hash, every explicit choice and every losing record/component payload. Payloads are content-addressed and rechecked during later complete backup and restore. Both original input manifests are retained. Historical records do not become active settings, credentials or job permission.

## Validation and recovery

Inputs are restored and upgraded only in a private temporary area. Pending imports use the existing typed journal schema, immutable checkpoints and explicit root rebinding. Request and batch identity, retained original bytes, reviews and catalog publication links are checked together. No import, model, remote provider or external task is resumed by a merge.

The assembled result must pass the canonical complete-backup validators before publication. The existing restore operation then publishes to an absent destination with its incomplete marker. Cancellation or assembly failure cleans private staging. A failed final publication retains an explicit incomplete marker and cannot be opened as a valid library. If publication succeeds but temporary cleanup fails, the receipt identifies the completed library and the retained temporary folder.

The final open prompt defaults to **Open later**. API profiles, credential references, keys, provider ledgers and current execution authority follow the existing backup exclusions. Historical approvals retain their old bindings and cannot authorize work in the new library. External model packs and licenses retain their separate recovery requirements.

Source acceptance covers real canonical catalogs, two independent libraries with colliding local page rowids, exact retained evidence, released V5 private upgrade, complete typed graphs, pending source/checkpoint resume after a separate action, cancellation, disk-full publication, authenticated history and bilingual real dialog handlers. Actual Windows keyboard/NVDA acceptance is reported separately; source handlers alone do not claim it.
