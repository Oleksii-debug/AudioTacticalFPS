# Reading-state import and export

The two source receipts identify **local validation commits**, not public GitHub revisions.
Their SHA256 maps bind the tested runtime, tests, and source workflow. The remote
publication uses the same Git tree; its push workflow supplies the exact remote
revision for Windows qualification.

Original base: `54e6d3ab3e253afae12063f768c1f546d968acae`.

The original runtime failed 11 of 16 new cases; five controls already passed.
The first source change passed all 94 cases in four complete modules. The
localization follow-up passed all 68 cases in the two materially affected
modules, including ten new EN/UK queued-worker diagnostics. These counts overlap
and are not additive. All files here retain their original bytes.

Root source review accepted the existing bounded file loader, scope checks
before publication, suppression of stale completion, and truthful post-commit
cancellation. The UI translator is captured before dispatch; no native parent
lookup is performed by the worker. Source/reading state, approved existing
export destinations and unrelated notes remain unchanged on rejected work.

Physical keyboard, NVDA speech, actual voice/listening, final installation and
whole Plan 4 acceptance are not established by these local source tests.
