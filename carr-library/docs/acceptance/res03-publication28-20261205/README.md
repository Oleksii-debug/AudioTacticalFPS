# RES-03 publication verification receipt cardinality correction

## 1. Exact scope

Canonical owner remains `ec5903c2f8613d1c1b4c3f55ad05784ec645731f`. PR-only child `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba` has that sole parent and changes one line in `.github/workflows/res03-source-audio.yml`: the publication-verification boundary JUnit count is exactly 28 instead of the obsolete 20. All other 6,022 tracked entries and modes, the product subtree and all three owner controls are identical. The full workflow inverse restores the original bytes.

## 2. Original observed failure

Run 47526149176, attempt 1, job 145693026994 executed all 28 cases successfully, then failed the post-pytest exact-20 receipt assertion. The original run remains FAILURE. Artifact 15935322516 was downloaded in full; its 35,317 bytes match GitHub's SHA256 `214bda4341325f947a6c9ada5138d0726d6d7efd791a346294ff90e9de9a62e5`. Its actual 28 JUnit identities exactly match the independent source inventory. The original 20 tests are retained, and the sole added test contributes 2×2×2 publication mutation cases.

## 3. Correction verification

The original assertion rejects the original actual-28 receipt. The corrected assertion admits that same unmodified receipt. Six separate synthetic mutations are rejected: counts 20, 27 and 29; a skipped case; a failure; and an error. These are receipt-guard checks, not new product executions or a replacement for a real CI run. The complete original log, artifact, JUnit, API metadata, code correction and preparation proof are preserved in the archive.

## 4. Integration boundary

The correction child is not a canonical producer: the canonical owner graph, original owner run, original artifact admission, frozen expectations and eventual original-wheel consumer remain bound to ec5903. Actual required PR checks must run on the correction child. No older verdict is transferred to its head. No active branch was changed by this preparation. The code commit contains no evidence documents; this separate documentation child preserves the review.

The independent original source collection is durably published at `31dc6b750a092333417012049661de4f6b004030`. Its digest is recorded in the enclosed review; its immutable original bytes were read without recollection.

## 5. Subsequent PR-only activation

After the complete remote byte and graph review, the coordinator advanced only PR2227 to the correction child with an expected-head lease. Independent readback confirms canonical owner still ec5903 and PR head now 0ccfb475. All 16 expected PR sibling workflows and 30 checks were created on the new child; their actual verdicts remained pending at this snapshot. The activation receipt is included separately.

The final archive additionally preserves the coordinator’s original before/after API data, expected-head lease update response and independent full workflow inverse review in `root-pr-activation.json`. The earlier 17-member archive remains immutable in parent evidence commit 168750a3f52fb31e93df2156d4a9bac51cd9a63b; original failed-run bytes and results are unchanged.
