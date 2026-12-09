# Source title and edition labels: independent source review

Accepted scope: the bounded input and consent correction in `f69c1dbc3f64c2e298bcc323fc62a1d3fbe71fe7`, based on `0aabd47d669eb08b510648dc3fe7056c9815f007` in parent PR #3668. This evidence-only successor preserves every donor source and test hash. It does not accept broader Plan 6 quality.

## Product correction

An authenticated saved excerpt could lose its title and edition identity before reaching the local model. Equal excerpt bytes therefore produced the same request even when selected edition labels differed. The corrected request includes only stored `title` and `edition`, and the ordinary English/Ukrainian consent dialog shows both labels with the exact selected excerpts and question. Added data is bound into the immutable request fingerprint. Existing revalidation rejects changed evidence before dispatch and after response.

Labels remain data under the unchanged system protocol. The response schema can reference only application-owned exact quote spans; authenticated quotation rendering continues to use `anchor.quote`. Catalog labels do not become quotation text or semantic proof. The allowlist excludes author, volume, notes, local identity and locator fields. Missing values and exact Unicode are preserved; malformed or oversized labels are rejected.

## Primary evidence

| Scope | Recorded result |
| --- | --- |
| Label regressions against the original implementation | 14 failures |
| Complete changed local-answer module | 105 passed; 0 failed/error/skipped |
| Full relevant module set | 206 passed; 0 failed/error/skipped |
| Independent strict runner | 105 local-answer and 5 qualifier tests passed |
| Independent actual-library same-quote probe | Both editions produced different approved requests; wrong approval rejected before dispatch |

Copied logs and JUnit files are primary results, not regenerated summaries. `summary.json` retains the donor receipt. `independent-review.json` records exact source blobs, SHA256 hashes, primary artifact hashes, independent review and merge compatibility.

The additional independent probe created two ordinary LibraryApp selections containing the same quote and distinct `First`/`Revised` edition labels. Proper approvals completed through a synthetic transport. An approval for the first request could not send the revised request. The transport received precisely the approved JSON data, the private note was absent, and the authenticated quote was unchanged. No real model was contacted.

## Bounds and integration

The shared source-plus-label budget is 24,000 UTF-8 bytes for at most 32 sources. Existing provider guards also reject request text over 262,144 bytes and a complete serialized wire over 524,288 bytes before ledger reservation. Prompt, response schema, output-token bound, parser, save format and quality thresholds are unchanged in this donor.

Receive this dependent change into `res11/plan6-research-answer-20261209` at the deliberate source/campaign freeze. The source change merges cleanly with span identity donor `a379cc4444265e1b8085e59ff2c6428312e3fd12`; reviewed boolean-schema source hunks are disjoint. Receiver `54e6d3ab3e253afae12063f768c1f546d968acae` does not yet contain this module, so this is not a standalone receiver fix.

The existing local-research workflow runs the combined source/native/model campaign on parent-branch pushes and has no source-only dispatch input. This review did not dispatch it. Native Windows/NVDA behavior and model quality require the existing owner's deliberate qualification of the composed candidate. No frozen fixture, model, expected answer, threshold or broader plan status changed. Plan 6 D12-B and whole-plan quality remain open/FAIL.

## Publication and later parent movement

The supported repository connector published source-equivalent commit `43e95e681c7ec37dafd1ad5f5a5494c2346dee73` with exactly the original donor tree `a9d79eb35186e4e50a6360e6d7869f78053cdd17`. HTTPS shell authentication was unavailable; connector commit metadata differs. Original source, test and primary evidence hashes are preserved.

During the final publication check, parent #3668 had advanced to `d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2`, freezing the separate schema-4 runtime `a26b7887611bc7c56df898ca7ec881c2ed048d55` and V8 campaign. Runtime source hunks for this label correction are disjoint, but this donor has not been merged into or qualified with that parent. Keep it as a dependent proposal for the owner's deliberate composition; do not silently change a running campaign.

The moved-parent commit API response included initial V8 fixture and expected-label patch snippets. That exposure occurred after the original donor review and after its source tree was fixed. No source, test, fixture, policy or model changed afterward, and no V8 quality review is claimed. Original receipts describe their earlier review phase; `publication.json` records this later exposure and parent movement. This publication reviewer must not be described as unexposed to V8.

## Composed source follow-up

The dependent source is now composed with exact parent `d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2`. The merge was conflict-free. Structural comparison preserves the parent's schema-4 schema, parser, prompts/constants, generation, save and rendering code, plus the donor's exact label helpers, preparation and request construction. No new production logic was authored.

The initial source-only cohort recorded 217 passes and two failures. The new parent maximum-source test filled the entire 24,000-byte budget with quote bytes; its synthetic input now includes the donor's label bytes while preserving all 32 sources and adding one-byte-over rejection. The other failure was existing document admission waiting on insufficient temporary filesystem capacity. The resource policy stayed unchanged; moving only temporary test data to a private directory on a filesystem with sufficient free capacity resolved it. Both failures and the corrected evidence are retained in `composition/`.

Targeted checks passed 2/2; the complete required four-module cohort then passed 219/219 with zero failures, errors or skips. Frozen model fixtures were not materialized or opened during this integration. The parent campaign, model fixtures, workflow and associated receipts remain byte-identical to d064ec6d. This resolves source composition readiness only. A merge after the ongoing campaign leaves that historical run/results intact, but its model-quality evidence cannot be reassigned to the changed request; the owner must deliberately freeze any later qualification. No parent ref or model campaign was changed here.
