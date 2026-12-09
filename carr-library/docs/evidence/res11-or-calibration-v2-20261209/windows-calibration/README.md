# Actual Windows v2 OR calibration, 2026-12-09

[Run 48326908810](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48326908810)
completed SUCCESS at exact source `364a57ff3c99a4821ac87832e14866ea8298a6fb`,
tree `7210410667c3d6ce6804e8273ce627b2ac40572e`. Independent source review
preceded the single branch-triggered execution. All 61 source contracts passed.

This was the unchanged frozen v2 development calibration, with one actual
MiniLM pass and the unchanged cached BGE receipt. No BGE weights were acquired
or loaded, and no old-regression or fresh-acceptance fixture was executed.

## Result from the one declared selector

Admit a complete pair when BGE raw logit >= **-3.7381036281585693**
OR MiniLM cosine >= **0.6326559498999541**, including equality.

| Calibration profile | Positive pairs admitted | Negative pairs admitted | Precision among admitted pairs |
|---|---:|---:|---:|
| Original BGE 95% recall policy | 38/40 (.95) | 12/40 (.30 FPR) | .76 |
| BGE-only 100% recall endpoint | 40/40 (1.00) | 24/40 (.60 FPR) | .625 |
| MiniLM-only 100% recall endpoint | 40/40 (1.00) | 27/40 (.675 FPR) | .597015 |
| Frozen v2 OR selection | 40/40 (1.00) | 10/40 (.25 FPR) | .80 |

The selected rule admits all 20 positive pairs and five of 20 negative pairs
separately for Ukrainian and English queries. Direction FPRs are UK→UK .40,
UK→EN .10, EN→UK .20, EN→EN .30; all direction positive recalls are 1.
No positive calibration pair falls below the unchanged .25 MiniLM window cutoff.
The selected cosine bypass threshold is above that cutoff, so BGE is not made
redundant by a bypass that admits every originally eligible window.

The exhaustive grid includes 6,561 candidates and both disabled-branch endpoints;
3,046 candidates meet the fixed positive-coverage constraint. A separate
JavaScript calculation reproduces the selected thresholds and tie-breaks.
It also reproduces the full 122,281-byte candidate CSV with the exact artifact
SHA256. No alternative threshold or rule was selected after this result.

## Execution evidence

The actual MiniLM process loaded the approved model in 2.409 seconds and
completed the calibration in 6.358 seconds. Native Windows peak working set was
914,399,232 bytes for the entire inference process, including model load.
This is an observed host/workload measurement, not a universal bound.

The pinned source modules, scorer/selector/protocol, original calibration bytes,
model manifest, dependency versions and native CPU profile match their frozen
identities. The application distribution was not installed. Native interpreter
outbound blocks were active before and after scoring; owned cleanup passed.
Native connection attempts remain **NOT_MEASURED**.

The original local SIGKILL(-9) attempt remains preserved in the candidate's
`local-attempt/` evidence. It produced no complete score receipt, and its
termination cause and internal pair count remain NOT_MEASURED. The later
Windows success does not rewrite that failed attempt.

## Interpretation and boundaries

The corpus has 20 queries, each paired with two relevant and two irrelevant
documents. It contains **zero whole-query negative examples**. Pair-level FPR
does not qualify any-witness query admission over a library. The observed
complementarity supports review of one frozen application-regression candidate;
it is not Plan 6 D12-B completion or a production approval.

Original acceptance guards, per-language recall/MRR loss limits and topic
negative-query gates remain unchanged. The fresh corpus is unopened. Actual
two-model query behavior, source/edition preservation, resource admission and
native application integration remain separate requirements.

## Files

`raw/` preserves every textual artifact member, including all 80 actual MiniLM
scores, all candidate cells, selected endpoint metrics, stdout/stderr/exit
metadata, source tests, acquisition, runtime and native policy receipts.
No weights or ZIP are included. `independent-audit.json` records the separate
grid/source/receipt audit; `provenance.json` binds source and artifact identity.

Keep this evidence on the control/receiver branch. Do not push receipt-only
changes onto the calibration branch, where they would trigger another execution.
