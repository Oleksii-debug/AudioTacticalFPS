# Independent source review: joint MiniLM/BGE development calibration

**SCOPED ACCEPT** for exact `f02e23c8958d6eddcda833c671252ad091bc14e2`: the diagnostic collector and frozen selector implement the declared rule. No blocking source defect was found in the requested math, ordering, complete-pair scoring or input-isolation paths. This does not accept a selected numeric pair, production BGE, D12-B, or whole Plan 6.

| Check | Concrete result |
|---|---|
| `math.fsum` observer | Returns the exact original result. It changes only the semantic module reference; `hypot`, `isfinite` and other arithmetic delegate unchanged. The pinned ranker has one `fsum` call site per supplied candidate, and collection rejects a count mismatch. |
| Original MiniLM `.25` | Calls the saved original ranker, reconstructs exact descending-score/key order and requires list equality before BGE. No `.40` floor or `.30` concept prefilter. |
| Source binding | Exact ordinary imported source/window slices reach both models. Query/source hashes and locator keys are recorded. The unchanged production evaluator verifies source identity and baseline outputs. |
| BGE maxima | Every eligible pair is scored once in original MiniLM order, batch size 1, complete-token checks, no early stop. Exactly one finite score is required for every pair; maxima use the full list. |
| Joint decision | `eligible_nonempty AND ((B >= t) OR (M >= u))`; equality passes and JSON null disables a channel. Admitted queries retain the complete original `.25` list. |
| Frozen candidate grid | Distinct observed BGE query maxima plus disabled; MiniLM only `.45/.50/.55/.60/.65/disabled`. |
| Positive retention | All 12 positives, including all four in each UK/EN/SK group, must remain admitted. Missing or rebalanced rows are rejected. |
| Objective/tie-break | Fewest admitted negatives, then highest MiniLM floor, then highest BGE floor; disabled sorts highest. Full candidates/counts remain in the receipt. |
| Development isolation | Only the exact existing 24-query fixture SHA is accepted. No gold/untouched quality cohort, previous output or separate 80-pair calibration is fed to selection. Language/labels are excluded from model query/source arguments. |
| Product interpretation | Baseline positive recall/MRR must be 1; negative ordinary thematic results must be empty. Otherwise selector refuses to equate query-gate admission with product false positives. |
| Workflow | Exact source and bundle/runtime identities; existing offline/owned-cleanup boundary; one score collection; deterministic no-inference selector replay. No production runtime file changed. |

## Next bounded decision

Accept the first complete primary calibration artifact only after exact source/protocol/model/runtime/firewall/cleanup identity checks and independent replay of the selector over all 24 rows. Freeze its selected pair before final quality qualification. Preserve old failures and all final acceptance limits. No native run or result was read or triggered in this source-only review.

The original MiniLM SHA is `10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a`; the exact protocol SHA is `12d032dd9446db9b277425b778d716ce2035ae3db4ed8f52f5c894ffb58b0b40`; the new collector SHA is `0f7de285575900657601b0fb8b45833d7d8cdcb428ad621c5f144040a99ee7eb`.

Source-hash fields in a detached feature JSON are not standalone proof of source authenticity. The current binding is supplied by the exact executed collector plus ordinary production source verification and the preserved primary artifact. `features()` checks hash/key structure and execution identity; it does not reconstruct every original window slice independently. That is a receipt-scope limitation, not a defect in the observed full-pair scoring route.
