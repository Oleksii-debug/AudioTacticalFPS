# Import Center

Open **Library → Import Center: files, folders and queues** inside a library.
The center prepares and saves import plans for
TXT, PDF, DOCX and EPUB documents. It uses the same retained originals, extraction
worker, review requirements and search publication as ordinary book import.

## Import a collection of documents

1. Choose the destination collection and the languages used on scanned PDF pages.
   These settings apply to the next plan, not to an older saved plan.
2. Choose **Add files** or **Add folder**. For a folder, the **Include subfolders**
   checkbox controls whether nested directories are scanned.
3. Wait for the file check. The saved plan lists every accepted candidate and
   explains exact duplicates, unsupported files and rejected sources. Checking a
   plan does not add books to the catalog.
4. Select a file with the arrow keys. Its status and explanation are available in
   **Selected file details**. **Exclude or include selected file** changes an
   unstarted candidate; it does not delete a document or a catalog record.
5. Choose **Start queued files**. The list and status update as individual files
   finish. Successful imports become available in the existing Books and
   Collections and Search sections.
6. Use **Cancel operation** to stop. Files that have not started remain queued.
   Close the center once the current worker has stopped. Reopen it later, select
   the saved batch and choose **Start queued files** to continue.

Use Tab and Shift+Tab to move between the native controls. The batch and file
lists have distinct accessible names and numbered entries. Selected-file details
and status are read-only text fields that support keyboard selection and copying.
The main window's library selector is unavailable while a batch operation runs.

## Duplicate handling and changed sources

An **exact duplicate** has the same SHA-256 content digest as an earlier file in
the plan or an already registered source in the selected library. Duplicate
checks do not cross library boundaries. Titles and author names are not used to
merge works or editions. An exact duplicate is reported and skipped; existing
collection membership and bibliographic metadata are not changed by that skip.
To choose a different identical copy within one plan, exclude the first copy,
select the other copy and choose **Exclude or include selected file** to include
it. A source already registered in the library cannot be included again through
this duplicate control.

The plan records a candidate's size, media type and digest. Before retaining or
publishing it, the worker checks the exact bytes it will process against that
record. If the source was replaced or edited after planning, the import fails
with an explanation. Create a new plan to import the changed document. A resumed
request with an intact retained original continues from those retained bytes.

Links and Windows reparse points are not traversed. File size and plan size are
bounded; the interface reports a limit rather than silently scanning an unlimited
directory tree. The scan and worker remain local to this computer.

## Failures and independent page review

**Retry failed or reviewed files** retries existing requests with their saved
identities. It does not create a fresh edition for every attempt. A single
failure does not erase completed imports or prevent the remaining queued files
from running.

A PDF marked **Independent page review required** still needs the existing
review workflow. Close the center and choose **Library → Review pending imported
page**. Compare the extracted text with the retained original and explicitly
record the review. The Import Center does not approve text or printed page
numbers automatically. Refresh the batch after a review, or retry it to continue
through the next page.

**Save report** writes a text summary to a location you choose. It contains file
names, outcomes and explanations, without source passages. The same guarded
export writer used by research exports prevents writing into the private library
data directory.

## Persistence and backup boundary

Import plans and native requests are saved atomically in the current private
data directory. Each planned document receives stable request, work and edition
identities before processing. Restarting the program reconciles the same
request, including an import that finished immediately before an interruption.

A checked complete library backup includes saved import plans, current requests
and review records, the import journal and its verified checkpoints, and the
exact originals needed by those records, within the selected backup limits.
Pause imports before backing up and select a capacity profile that covers any
profiled imports; active import owners or missing or changed required originals
cause refusal. Restore preserves the request, job and checkpoint identities and
review evidence, rebinds sources to restored originals, and removes
launch-specific authority without starting a worker. Continue restored current
requests explicitly; saved folder-scan cursors remain inactive, so create a new
plan to scan further external files. Supported older historical archives use
the separate review, Prepare and Run steps described in Historical import
recovery. A text report records outcomes and cannot restore an import queue.

## Workflow research and implementation boundary

The feature design draws on these official documentation pages:

- [Mendeley: adding files and folders](https://www.elsevier.support/mendeley/answer/how-can-i-add-new-references-to-my-library-in-mendeley-reference-manager)
  documents explicit file and folder import.
- [JabRef: import inspection](https://docs.jabref.org/collect/import/importinspectiondialog)
  documents reviewing candidates, selecting entries and inspecting duplicates
  before adding them to the library.
- [Zotero: duplicate detection](https://www.zotero.org/support/duplicate_detection)
  documents library-scoped duplicate review and the importance of preserving
  existing library relationships when resolving records.

These are workflow references. No upstream application code, network metadata
lookup or additional dependency is included. Exact-byte file detection is a
separate operation from bibliographic duplicate suggestions.

Automated service and native-control checks are reported separately from manual
Windows 11/NVDA acceptance. Passing automated checks does not certify screen
reader speech or every keyboard interaction on the user's machine.

## Optional atomic groups for original TXT

**Atomic groups for original TXT sources** is unchecked by default. Select it
before adding files or a folder to create a plan with the explicit original-TXT
profile: at most 64 MiB per source, 8 MiB per form-feed segment and 256 segments
per source. Existing scan limits still apply.

A group admits at most 1000 requests and 64 MiB of original bytes in total.
The saved per-source fragment limits and the selected resource and execution
budgets can reduce its membership. These are admission limits, not a throughput
promise. Uncheck the option to use the ordinary import paths and their existing
format and size choices.

For **Start queued files**, the checked option requires an already saved
original-TXT plan whose eligible files are all TXT and fit the selected bounds.
It refuses an incompatible older or mixed-format plan before scheduling a group;
it does not convert that saved plan or change its request IDs. The checkbox
returns to unchecked when the center is reopened.

All admitted members publish in one canonical catalog transaction. Cancellation
or failure before its COMMIT publishes none of that group. Retained extraction
checkpoints can support a later explicit retry or resume of the same requests.
A committed group remains published if cancellation arrives afterward, and
recovery reconciles its actual receipts. Progress can therefore advance by
several completed files at once after the durable group acknowledgement;
extraction progress alone is not a publication acknowledgement.

## Run a saved plan from the command line

The existing library and a saved plan must already exist. Replace the path,
workspace ID and 32-character lowercase hexadecimal batch ID in this example:

```text
python -m carr_library import-batch --data-dir "/path/to/private-library" --workspace WORKSPACE_ID --batch BATCH_ID --atomic-txt-group
```

The command runs the same saved requests through the current import worker.
It does not create a library or plan. Omit `--atomic-txt-group` for the ordinary
saved-plan behavior. Add `--retry-failed` to explicitly retry failed or reviewed
requests.

`--timeout` defaults to 120 seconds per owned worker. Atomic groups accept
0.1–600 seconds; ordinary imports accept 0.1–7200 seconds. A saved source profile
may impose a lower limit. The command prints the actual batch result as JSON and
returns zero only when that batch is complete and its owned library search
resources have closed. A refused cleanup reports failure while preserving any
already committed publications.
