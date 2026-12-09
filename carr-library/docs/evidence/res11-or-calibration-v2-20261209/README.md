# V2 OR calibration: fixed source, isolated Windows execution

This is a new development calibration experiment. It does not revise the original
95% calibration, immutable legacy regression guards, labels, or the unseen corpus.
No production source or model default is changed.

The exact three files frozen locally at `b22bf56dc808f3692ff351779912960c63820f65`
were reconstructed after the executor became unavailable. Their full SHA256
values match the original locally recorded values:

| File | SHA256 |
|---|---|
| Scorer | b55ead988b95aba1421cf8be6b99f5e65cd63328b7b36c971963eb796b04fa48 |
| Selector | 4fdd358766f50607679bb6486fe909a8b0b7ceba2b22fe45a1dd1fdf2b6134f5 |
| PROTOCOL.md | 79aa625036d8224cfa8a542df507a01739cdd109f0f624d3bd0e8535da5a8cbd |

The remote candidate uses original diagnostic commit
`8acfb8beadc6b282b1bffbea987479d95619915f` as its parent. It does not claim
identity with the entire local b22bf56 tree: the Windows workflow and boundary
tests are newly added. The exact detailed tokenizer preflight and local failure
records were recovered read-only when the executor returned. Production source and original calibration bytes come unchanged
from the actual, reviewed parent tree.

## Failed local attempt retained

The one local MiniLM-only attempt exited with SIGKILL (-9) after
3.0609486030007247 seconds, without a complete score receipt. Stdout was empty
and stderr contains the exact startup line. No selector, old-regression,
fresh-fixture or production execution followed. Source remained clean.

Termination cause and the number of internally evaluated pairs are
**NOT_MEASURED**. A failed process is not a quality result. The exact structured
failure record was recovered read-only after the executor returned. Empty stdout
and stderr bytes match their originally reported hashes. No local inference retry
occurred.

## Windows preparation and inference are separate

The parent explicitly authorized one source-only Windows execution of the same
frozen candidate on a sufficient environment. The workflow reuses the existing
hash-locked dependency, exact MiniLM acquisition, source identity and native
outbound boundary. The original protocol statement about no downloads or runtime
installation applies to actual inference. Windows runner preparation installs
the pinned dependencies and acquires only the approved MiniLM snapshot before
outbound blocking and before any model initialization.

BGE weights are never acquired or loaded. The frozen selector reads the existing
80-pair BGE score receipt with exact SHA256 verification. No other original or
fresh model-evaluation fixture runs. The application distribution stays
uninstalled and the source path is proved before execution.

Native process-scoped outbound block rules cover the actual virtual-environment
and base Python interpreters through scoring, with before/after checks and owned
cleanup. Native connection attempts remain NOT_MEASURED. Raw first stdout,
stderr and exit status are retained before selection. Failed or incomplete
scoring cannot reach a successful selection audit.

The workflow then applies the unchanged deterministic OR selector once and
audits exact source, profile, runtime, models, input receipts and candidate table.
It records metrics without converting them into an acceptance verdict.

## Limits retained

All 80 calibration documents fit one complete unchanged MiniLM source window;
queries and passages were at most 34 and 75 tokens in the tokenizer-only
preflight. The frozen scorer repeats this check. It uses the actual production
rank method with cold two-text batches and the original .25 admission cutoff,
and reports any positive below that cutoff without dropping it.

The corpus contains 20 queries, each paired with two relevant and two irrelevant
documents, and **zero whole-query negative examples**. Pair-level FPR cannot
certify any-witness whole-query FPR. Batch composition and warm-cache invariance
are not established. Original regression and fresh acceptance remain separate
requirements. No automatic old/fresh evaluation or production activation follows.

The new workflow and synthetic boundary tests were prepared while the executor
was offline. A subsequent lightweight check parsed the workflow as YAML and all
three embedded Python blocks plus scorer, selector and test modules as Python.
Their native run remains pending until the reviewed branch is created. The earlier
local scorer/selector syntax and small synthetic arithmetic checks passed before
the failed model attempt. Do not equate those checks with a successful native
workflow or quality qualification.
