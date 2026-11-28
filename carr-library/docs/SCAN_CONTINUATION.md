# Bounded folder scans and saved import pages

The Import Center exposes **Plan first folder page** and **Continue folder scan**. Choose the folder, destination collection, recursion and OCR configuration, then review the resulting files before **Start queued files**. Scanning alone never imports a book.

Each native page defaults to 500 supported files and allows an explicit choice up to 5,000. Service requests allow at most 20,000 examined directory entries per page and a positive cooperative time budget no greater than 600 seconds; the ordinary service timeout remains 60 seconds. A page can contain no supported files while still having a continuation through later entries. An unknown whole-folder total is not displayed as a fabricated percentage.

```python
first = app.plan_import_batch_page(
    workspace, [selected_folder], collections=(collection,),
    recursive=True, config=approved_ocr_config,
    file_budget=500, entry_budget=20_000, timeout=60,
    cancelled=stop_requested,
)
following = app.continue_import_scan(
    workspace, first["batch_id"], timeout=120,
    cancelled=stop_requested,
)
```

Ordinary `plan_import_batch` and existing Add files/Add folder behavior keep their current owner and limits. Explicit continuation budgets affect the new request. They are not inserted into or inferred from an older saved batch-v2 record.

## Current journal and bounded traversal

The current `ingest.batch_scan` and `ingest.batches` owners retain immutable intake, native writer guards, traversal identities and bounded source metadata. Each page rechecks the selected directory and its saved cursor. A changed or replaced traversal directory requires a fresh review; it cannot silently skip a listing.

The current batch-v2 scan contract remains the persisted format. Its compatible optional `published_successor` object records one exact successor ID and request SHA-256. An absent legacy field stays absent on read. The relation validator checks the exact saved parent, child, scope, source and continuation rather than accepting a path or name alone.

A retry first reopens an already acknowledged and verified successor. This occurs before a restored traversal barrier, so an accepted child can still be inspected without scanning the old external root. If an acknowledged child is missing or conflicts with the expected request, the operation refuses; it does not recreate, rescan or silently replace it.

An interruption between child publication and parent acknowledgment can be recovered only through the same authenticated relation. Already accepted review/exclusion choices remain attached to that child. Cancellation before publication keeps the earlier state; cancellation after a committed child does not make that child disappear.

## Backup and source recovery

Complete backup keeps each selected page's retained inputs and validates all present predecessor/successor relations. It does not recursively copy the unscanned remainder of an external folder. Restored traversal metadata is historical and does not authorize automatic access to an old root.

A user can inspect and finish already retained page inputs through the normal import service. Continuing an external scan requires the current explicit source choice and its ordinary identity checks. Current catalog duplicate checks run again during actual import, so equal bytes on separately reviewed pages do not authorize duplicate publication.

The existing batch-scan, continuation, pending-source and backup tests remain required. Incoming scan tests are adapted to this exact current cursor/request contract, preserving their mutation, cancellation, bounded traversal and missing-successor assertions. Runtime acceptance is recorded against the composed source; this guide alone is not a performance measurement.
