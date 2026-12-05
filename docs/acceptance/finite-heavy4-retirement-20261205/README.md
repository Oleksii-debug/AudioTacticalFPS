# Four obsolete heavy checks retired

The four named old Audio/Managed workflows were cancelled by one ordinary GitHub job-concurrency operation. All four original runs reached `completed/cancelled`; both already skipped Audio siblings were preserved. Two unfinished Windows jobs were still queued and two had acquired runners. The four replacement record jobs were all pending with no runner and no steps at 2026-12-05T23:06:45.542Z, after the old cancellations. No record-job VM allocation was needed to request cancellation.

## Exact control

- Activation branch: `evidence/retire-finite-heavy4-20261205`. Created once at `2026-12-05T23:06:08.134Z`.
- Commit: `0e94cf4125db6cdade427179720ba6349873c170`; tree: `0fd57bc80e21f429a2f808871bd7a869ad1bbd6b`; isolated evidence parent: `5b46352a26c7edae7988020bb93f1290fda92f52`.
- Workflow: `.github/workflows/resonance-retire-finite-heavy4.yml`; Git blob `2f36fc8d4fcca40161c2d7c20220d474e53b9bd2`.
- Workflow SHA256: `7f37878710da2573ad0678074977e2765a8e1138cb5f498d5a266ba324cfa3d4`.
- Bootstrap run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47580566466
- Accepted original draft SHA256: `3d15bb5422ce98fb90dc3e2b2d427301b6e5f87677ad0823571be3e38d9c23c1`. The activated file changes exactly two descriptive comments under the recorded root amendment. Guards, matrix, permissions and execution are identical.

## Original target outcomes

| Run | Source | Before activation | Final result | Updated UTC |
|---|---|---|---|---|
| 47571166956 | `df7591b4bd3b3b554fc59b6c91542fbac2031f88` | queued | completed/cancelled | 2026-12-05T23:06:13Z |
| 47571167026 | `df7591b4bd3b3b554fc59b6c91542fbac2031f88` | queued | completed/cancelled | 2026-12-05T23:06:13Z |
| 47571111296 | `85ade322aaa1cf940687b6370beb1bf10b05b3a5` | in_progress | completed/cancelled | 2026-12-05T23:06:18Z |
| 47571111254 | `85ade322aaa1cf940687b6370beb1bf10b05b3a5` | in_progress | completed/cancelled | 2026-12-05T23:06:19Z |

The old immutable Audio source blob is `fb41045e4ce4f6926d236a6f533bfaf8ad24c291`; Managed is `b16886d48217cf21d68801497f72fcfc9bbe2310`. Their canonical-push coalescing condition is false for these actual `pull_request` events, so each resolves to the exact source SHA group in the matrix. Both source heads are strict ancestors of current `aaccdd5f63ea6331143737bdf7e7168035bfd9b9` (37 and 40 commits ahead respectively, zero behind, exact old merge base).

## Preserved current work

Current source `aaccdd5f63ea6331143737bdf7e7168035bfd9b9` and owner `c36269a6d02db726fda0b03150ab6b9961c232fd` stayed unchanged. At `2026-12-05T23:06:34.004Z`, Audio 47578124911, Managed 47578125010, CARR 47578124931, Sync 47578124903 and owner 47579430698 remained nonterminal with their original identities. All are outside this matrix. Completed skipped siblings 145834082269 and 145833899585 retained their original results.

## Admission and evidence limits

The control admits only the first created-branch push, exact repository/ref and attempt 1. Workflow concurrency is unique and never cancels; job concurrency is the literal reviewed old group only under the full guard, otherwise a unique inert group. Token permissions are contents:read; the only execution is a two-minute Ubuntu JSON record step, without checkout or API calls. The root independent acceptance and subsequent unfinished-job amendment are included.

Exactly four public group reads were made, all HTTP 200, each one sole target workflow member without a job_id; final rate-limit remaining was 56. Headers, raw bodies and hashes are retained. The final primary run/job/ref/keeper/branch checks occurred at `2026-12-05T23:06:07.073Z` immediately before the single branch creation. These API snapshots are not atomic; group-to-activation gaps were 56.439–69.710 seconds and are recorded exactly in `verification.json`. Actual cancellation is established by subsequent primary original-run/job reads, not by the control's record step.

This is operational evidence only. It changes no product source or final owner control and supplies no product test, native, installed, manual or model-quality PASS. The separate evidence branch contains these docs and the original evidence ZIP; it does not reactivate the control. `SHA256SUMS.json` binds all archive members other than itself.
