# UI receiving: observed results and source readback

This evidence-only record concerns [PR #2492](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2492), source commit [`b2692597d4199b8a516e93af5971d01058939034`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/b2692597d4199b8a516e93af5971d01058939034), merged as [`ac0a74fb18b3fb194be54821a7c8a7fc51a3fafa`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/ac0a74fb18b3fb194be54821a7c8a7fc51a3fafa). The finite receiving scope was claimed in [#2227 comment 7445658233](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7445658233).

Before the executor outage, the unchanged strict ci_check.py runner on Linux CPython 3.12.16 reported **152 unique PASS, 0 FAIL, 0 SKIP** across seven complete affected modules. The original owner source with the accepted regressions reported **66 PASS and 22 FAIL** across the three regression modules. The source change receives accepted assistant modal-ownership and subtitle-navigation behavior while preserving newer owner audio selection and queued subtitle-edit guards.

After the outage, GitHub API readback of all six source/test postimages matched the complete tested file contents retained in functions state. Their exact blob identities, originally observed module counts, case impact, and log hashes are in `observed-results.json`.

**The original raw logs are unavailable after the executor outage and are not archived here.** Their SHA-256 values were observed before the outage; they are identifiers, not replacement log contents. The original local review JSON, patch file, and added-node-ID file also are not presented as archived originals. No test was rerun and no log was reconstructed for this record. Any recovered originals will be preserved separately.

The 69-module focused selection is unchanged. The existing subtitle-model module gains three cases (37 to 40); all 37 original cases remain. This source receipt does not assert a new native Windows or installed-wheel run, and it changes no workflow, control, or producer.
