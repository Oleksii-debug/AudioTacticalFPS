# Merge published research content from two backups

This command combines selected research workspaces into a new library folder. It uses the current complete-library backup verifier and restore service. Both input backups remain unchanged.

## What the selected profile contains

The named profile is `published-research-content/1`. For every workspace you select, it preserves the complete published research graph: workspace metadata, catalog works/authors/editions/collections, immutable original bytes referenced by those editions, sealed revision history, page labels and review records, exact saved evidence and notes, topics, tags, saved queries, academic references, and published-import receipts.

Choose an entire left or right workspace, or omit it. The command does not merge individual fields inside a conflicting workspace. It does not rename logical IDs, repoint evidence, infer new page numbers or replace quotations. Internal SQLite page row IDs are reassigned during the new database build; logical revision and evidence identities remain unchanged. The current storage owner rebuilds and validates the derived search indexes.

Operational import queues and journals, audio projects and generated audio, reading drafts/resume state, settings and other sidecars are excluded from this research profile. The exact preview lists the omitted sidecar paths for both inputs. You must acknowledge that list before publication. The original full backups retain those bytes. Published-import receipts remain research provenance; copying them does not create an active import request or resume a worker.

Use the ordinary full restore command when you need the complete recoverable state of one backup.

## Desktop workflow

1. Open the library that will own resource coordination, then choose **Library → Merge research content from two backups**.
2. Choose the complete-backup capacity profile and review the finite work allowances.
3. Select the left and right full-backup folders. Paste each manifest SHA256 saved separately when that backup was created. A checksum obtained only from the folder being checked does not establish that it is the copy you intended.
4. Select a parent folder for the new library. The application proposes a unique child name and refuses an existing destination.
5. Wait for both complete input verifications and the conflict preview. The preview includes both input identities, destination, capacity and work allowances, all workspace comparisons, incompatible stable identities and omitted sidecars.
6. Choose left, right or omit for every workspace. **Select all nonconflicting workspaces** is an explicit action; it leaves real conflicts for individual review.
7. Acknowledge the omitted operational, audio and settings state, then choose **Create new research library**.
8. Keep the returned receipt. Open the result explicitly through **Library → Open existing library folder**.

The command uses the existing Desktop executor, cancellation and progress owner. Changing or closing the owning library withdraws unfinished work. A late cancellation or a closed result window does not erase a library already published successfully. A cleanup notice identifies a completed result that needs attention; it is not a reason to repeat publication into the same destination.

The receipt's `preview_sha256` binds the reviewed choices' source description. Its `snapshot_sha256` identifies the complete transfer backup used by the final verified restore. It is not a checksum of a library directory after later edits.

## Capacity and resource admission

The merge accepts current canonical complete-backup versions 2–5 and the named version 6 envelopes, with the exact current schema version 5. Alternate historical backup envelopes must first use their existing recovery workflow; this command does not reinterpret them as current snapshots.

The output capacity choice must cover both inputs. A named large-source input requires a named output profile. A `research-library-v1` input requires that same research profile. Original TXT/PDF profile identities are retained with their catalog records and checked through the current immutable asset store.

| Work allowance | Initial choice |
|---|---:|
| Cooperative execution time per preview or merge | 3,600 seconds |
| Peak private staging allowance | 16 GiB |
| Declared shared memory reservation | 512 MiB |
| Input manifest and combined preview allowance | 8 MiB |

The policy dialog accepts explicit finite changes. The shared resource policy must also admit the request. The operation charges six times the complete measured input payload bytes plus 64 MiB for simultaneously retained input restores, the merged graph, its verification backup and final restore. Omitted state still counts when verifying and restoring the private inputs. Current free disk space is checked in addition to the shared reservation.

CPU and memory reservations are cooperative estimates. They do not claim to measure physical RAM usage or impose operating-system process quotas. Selecting a larger profile does not itself demonstrate throughput or capacity; those results belong to the measured corpus acceptance runs.

## Using incremental repository snapshots

The existing **Library → Incremental backup repository** workflow now carries the same explicit capacity profile through create, list, verify, export and restore. Ordinary defaults retain their previous bounds.

For two repository snapshots:

1. Use each independently retained snapshot SHA256 to verify and **Export a snapshot as an ordinary full backup**, choosing a capacity profile that covers it.
2. Keep the returned full-backup manifest SHA256 for each export.
3. Select those two complete backup folders and their manifest checksums in the research merge command.

The Vault remains an immutable chunk transport. It verifies the selected snapshot and materializes its full directory; the canonical complete-backup service then validates the database and typed retained state. The adapter checks the declared capacity envelope before entering full database/journal validation. A snapshot listing reports committed descriptor identities and does not certify payload integrity.

No live library database or repository history is merged in place. Restoring a complete snapshot remains a separate, explicitly selected action.

## Failure and recovery behavior

Invalid input checksums, corrupt originals, unsupported schema/layouts, incompatible stable identities, insufficient allowances, changed input roots or an occupied destination prevent publication. Inputs are independently reverified when applying the exact issued preview.

The final publication uses the existing fresh-directory restore and incomplete marker. If a process stops during publication and a destination retains `.restore-incomplete`, do not open it as a completed library. Keep the inputs and restore or merge again into another new destination.

The source application coordinates admission; it is not a third merge input. The operation does not replace its library, alter its evidence, launch providers or resume archived jobs.

## Qualification

The current merge component requires the complete source and separately installed contract suites, including actual full-backup graph comparisons, native import provenance, both named capacity profiles, shared resource leases, input immutability, cancellation during an uncommitted graph copy, completed-result retention, repository export-to-merge integration and the shared capacity picker.

The native Windows probe separately exercises the actual current dialogs and Desktop executor. Controlled picker/host boundaries, physical keyboard use, NVDA and large-corpus throughput are reported separately. Source review or a queued workflow is not runtime qualification. Consult the final acceptance ledger for the exact commit, workflow and completed results.
