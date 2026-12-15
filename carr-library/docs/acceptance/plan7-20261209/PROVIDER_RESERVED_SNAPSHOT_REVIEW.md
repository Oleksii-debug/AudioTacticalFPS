# Interrupted provider reservation: canonical snapshot review

## Decision and immutable source

**PASS for the existing interrupted-RESERVED full-backup correction.** This is a read-only independent source review plus consumption of the owner's primary source test log. No production changes, repeated tests, provider calls, native workflow or second producer were made by this review.

Published source: [810a83817e58af1b708086be683a6ac0f4c17018](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/810a83817e58af1b708086be683a6ac0f4c17018), parent `5f48571b2b8cfd3c25272095f66a87fe10febce6`, tree `d2660f66d054c00fb713fd08b5ff3c4f803f361a`. This entire tree equals the reviewed local `5dddae63893892051d6b43c7a74569f10542054a`, built on core `8c39240a965496154891e9b4c9b8d3b0fcc31329`. GitHub's published commit inventory and all six local committed blobs were independently compared. All six working core/test files also remained byte-identical to that immutable source during review; the separate dirty UI files were not included in this acceptance.

This closes the narrow gap described in [#3692 comment7556463927](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3692#issuecomment-7556463927): abrupt process exit after a durable reservation can leave the journal's historical state at `prepared`, and the ordinary complete backup must preserve the actual unresolved reservation without restoring spending authority.

## Source review

The existing canonical `state/provider-jobs` producer remains the sole provider plan/history/raw-result component. Its strict filename/type/size/aggregate limits, raw and derived result hashes, plan-to-history coupling and empty derived-output support are retained. The complete-backup producer captures and validates that component through its existing sidecar manifest, verify and restore paths. No profile, vault secret, credential binding or live budget ledger is added to the backup.

The new `capture_ledger_states` runs inside the existing jobs lock followed by history lock, before sidecar content capture. It does not construct `ProviderHistory` or `BudgetLedger`. It only considers rows whose original root path, root identity and ledger identity match the current original library. A copied, moved, restored or missing-ledger history is returned unchanged.

For eligible original rows, one SQLite connection opens the existing ledger with `mode=ro`, sets `query_only`, and begins a consistent read transaction. Each lookup is bound to the exact operation ID. The row must match the retained approval job, request hash, estimated amount and approval digest; a retained complete receipt must additionally match the ledger's complete state and raw response hash. Only the bounded historical `recorded_state` is refreshed. Original context, its digest, approval, profile description, root/ledger identities and any retained result bytes are preserved.

The function checks cancellation per candidate, closes the read-only connection in `finally`, rechecks root/ledger identities and original history bytes, validates the refreshed journal, and writes it atomically under the same held locks. It never calls the lock-taking history update method recursively. The existing backup then captures the updated bounded journal through the same typed component and excludes the SQLite ledger.

## Primary execution evidence consumed

The owner's full strict log is retained unchanged as `owner-strict-composition.log`, SHA-256 `b1ac53fee4d076c9d06b556f863ccab14921ffb468f52efc4db2cf2e88ef7a3c`. It contains explicit successful test names and strict terminal results for:

| Complete source module | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| `tests/e2e/test_provider_jobs.py` | 25 | 0 | 0 |
| `tests/storage/test_provider_jobs_backup.py` | 11 | 0 | 0 |

The broader log contains other UI modules; their results are not used to accept those separate surfaces here. An earlier short focused log reports the same 36 cases and is not added as another 36 independent cases.

The three new backup cases execute the meaningful boundaries:

1. A real owned child reaches the controlled transport only after reservation and exits with code77. Its witness proves one controlled dispatch. The original ledger is actually `reserved`, while the pre-backup journal is actually `prepared`. Ordinary `create_backup` changes only the historical state to `reserved`, preserves exact original context and retains no invented result receipt. Independent restore, ordinary rebackup and a second independent restore preserve the same history bytes. No restored ledger exists before either backup/readback boundary. A deliberately constructed fresh service remains unbound, cannot reconcile or repeat the restored job, and makes no transport call.
2. A copied root with a same-named unrelated ledger cannot refresh or rebind the copied history. The original and captured history bytes stay exact despite an intentionally different ledger state.
3. A changed request hash in the original ledger refuses backup rather than changing history or publishing a misleading accepted graph. The original journal bytes remain unchanged.

The eight retained backup cases also pass: complete/pending/uncertain restoration, active producer lock refusal, missing or changed results, orphan results, missing history, post-capture inventory change and incomplete preparation without invented completion.

## Scope that remains open

This receipt accepts the snapshot correction, not the entire provider/history integration. In exact810, ordinary `ProviderHistory(root)` still constructs a fresh `BudgetLedger`; the independently demonstrated passive-read issue is owned by the existing recovery worker in [#3682 comment7557115122](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3682#issuecomment-7557115122). The explicit absence checks above apply to backup/restore/rebackup before the test deliberately constructs a new service. They do not prove an ordinary restored History dialog is ledger-free.

Current-row reconciliation binding, retained currency and the post-confirmation captured-root check are separate existing corrections. Their claims and donor are recorded in [#3682 comment7557187486](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3682#issuecomment-7557187486); this snapshot PASS does not silently accept them.

The ordinary Connections producer/controller bridge, canonical transcription/voice-cloning/OCR media roundtrips and the coupled B merge owner need their own existing owner receipts on the final composed source. The active media regression donor is `5eb39207918db302b6271907fe20a38b2128a726`; no duplicate test module is requested. Native behavior, external vendor/model quality and whole Plan7 completion are not established by this source review.

Machine-readable source inventory and review scope: `review.json`, SHA-256 `bb7eb0a35d1800783f25c1503313433c9678f7f6192db7b0d0a2743dce5a308c`. The exact reviewed three-file snapshot patch and original primary strict log are retained alongside it.
