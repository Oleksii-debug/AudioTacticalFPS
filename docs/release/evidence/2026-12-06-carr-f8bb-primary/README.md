# Original CARR evidence at f8bb

This checkpoint preserves the completed native Windows commands/recovery and Linux jobs of existing automatic CARR run **47598046688**, attempt **1**, at exact source `f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6`. It is an evidence-only child of that source. Product files and source/owner refs are unchanged.

Observed 2026-12-06 03:06:10 UTC:

| Job | Actual result | Executed scope |
|---|---|---|
| Windows native commands and draft recovery, 145919583194 | SUCCESS | 10 whole required source modules, 333 passed cases, zero failed or skipped; existing native/installed smoke steps also completed |
| Linux portable shared state and process boundaries, 145919583172 | SUCCESS | 240 distinct whole modules, 7356 passed cases, zero failed or skipped, including separately reviewed local HTTP and CLI stages |
| Windows integrated desktop, 145919583027 | IN PROGRESS | Its terminal original log and artifact are not captured yet |

The counts above were parsed from these actual f8bb original logs. In particular, the fresh Linux result is 7356 cases; no prior source result was relabeled. Each completed job's own `tested-commit.txt` names exactly the source above.

The two original ZIPs are unchanged. Their SHA-256 values, sizes, job identities, whole-module counts and extracted-file inventories are in `capture-receipt.json`. Full original decoded job logs and contemporaneous GitHub metadata are retained. The capture did not execute a test, build or dispatch.

Collection, control proof, final owner installation, installed-wheel NVDA and final user delivery retain their own execution owners and outcomes. This checkpoint does not claim complete OCR source/installed/native acceptance or product completion. The integrated job remains pending in this checkpoint and will be appended to the same evidence branch after its actual terminal result.
