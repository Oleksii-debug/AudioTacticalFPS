# Review and recover archived imports

The Import Center can inspect retained historical import evidence and prepare a
separate current request for a retained TXT or PDF original. Preparation and
execution are two explicit actions. The current worker runs only after you
choose **Run prepared request**, or later use **Library → Resume interrupted
import** for that newly prepared request.

## What is preserved

A restored historical complete backup retains the original manifest, old request
and batch records, available imports journal and checkpoints, identifiers,
progress and source bindings in its historical archive. The archive is passive:
restoring, listing and reviewing it does not execute the old queue, continue an
external folder scan or grant an old OCR review permission. No historical
checkpoint is silently discarded or reinterpreted as current progress.

Older archives that retained only the manifest and historical sidecar files may
not contain their pending import bytes. Those archives remain readable. Recover
from the original complete backup when the retained pending evidence is absent;
the application cannot reconstruct missing original request or journal bytes.

## Review and prepare

Open the library and workspace that received the restored backup, then open
**Import Center** and choose **Review archived imports…**. Select a retained
record. The list is limited to the current workspace and supported retained TXT
and PDF originals.

Choose the current original-size allowance. For TXT, explicitly choose either
complete form-feed fields (including empty fields) or the current bounded
fragment interpretation. Complete fields admit at most 8 MiB per field and
65,536 fields; the fragment profile uses at most 65,536 characters per fragment.
For PDF, the current physical-page and independent OCR-review rules apply. The
current OCR settings are captured separately from the historical record.

Read the exact review. It identifies the archived request and source, retained
checkpoint count and old policy, together with the separately selected current
profile and settings. Check the acknowledgement that a new request will be
prepared while all old progress remains preserved. Choose **Prepare current
request**.

The result shows the linked current request ID. Preparation validates the old
archive again and retains the original under the current owner. It does not
start an importer. The old request ID, journal job, checkpoints and scan cursor
remain historical evidence. If current fragment boundaries differ, the review
makes the selected new interpretation explicit; the application does not
pretend that the old partial job continued.

## Run and recover the current request

Choose a current worker deadline between 30 and 7,200 seconds, then **Run
prepared request**. The current ordinary resumable worker owns admission,
cancellation, publication and receipt creation. A changed library root or
workspace invalidates the window's prepared handle. Reopen the proper library
and inspect the durable current request before continuing.

Cancel during review prevents the next review action from opening. If
preparation already completed, a late Cancel may still display the genuine
prepared result; it does not start execution. Closing or destroying the window
withdraws its callbacks while the existing Desktop worker remains responsible
for settling admitted work.

Current complete backups preserve the passive historical archive and any linked
current request separately. Fresh restoration does not automatically execute
either. Re-reviewing the same decision retains its linked current request
identity rather than silently duplicating it.

## Supported evidence and finite limits

The passive decoder recognizes the released historical request versions 1 and
2, batch versions 1 through 3 and their exact saved scan envelope. An old
request-v2 import budget is evidence, not a current source profile. Its original
dictionary remains unchanged; unsupported or contradictory records are refused.

This recovery path admits at most 25,000 pending files, 8 GiB of pending bytes,
a 512 MiB journal, 10,000 jobs, 100,000 checkpoints, and 16 MiB for one checkpoint
payload, with additional finite schema and metadata bounds. Retained originals
remain limited to 4 GiB and the applicable historical type/field rules.
Archives exceeding those limits are refused; the presence of a larger old
budget does not increase current execution or restore permissions.

Review and adoption require the captured current library, fresh original
hashes, the exact issued review and current workspace authority. A linked
current request records the historical source checksum, archive and record
identity, job/checkpoint provenance and review digest. Changing or contradicting
that provenance causes current publication to refuse the request.

## Verification scope

The source and installed contract gate includes real partial-journal production,
historical restore after deleting the old originals and library, explicit
current preparation, actual isolated-worker publication, exact public copying
and passive rebackup/fresh restore. UI contract cases use real threads and the
existing Import Center handlers; controlled chooser/peer boundaries are labeled
as such. These common tests do not establish native wx, screen-reader or manual
desktop qualification. Runtime results are recorded against the exact component
or final commit; source approval alone is not a passing execution result.
