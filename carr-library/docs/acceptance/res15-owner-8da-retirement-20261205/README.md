# Held owner 8da retirement: original connector evidence

This packet records operational retirement of the held owner run. It is not a product qualification result and makes no product PASS claim.

## Scope and authority

- Product hold: [PR 2227 comment 7446507715](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7446507715).
- Exact operational claim: [comment 7446641857](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7446641857).
- Terminal report: [comment 7446731365](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7446731365).
- Held product source: `41287d861d2d4c62085d4d04096d5d8a7d818eef`.
- Held owner source: `8da96214219e1639fd8917bb4fbf5cd3923322aa`.
- Retirement commit: `6bb2c9eaf13e542873a7ea9a61fcb988de5e1655`, whose sole parent is the held owner source.

## Mechanism and observed result

The isolated operational workflow targets the literal workflow concurrency group `resonance-owner-install-8da96214219e1639fd8917bb4fbf5cd3923322aa`, with `cancel-in-progress: true`, no token permissions, and a sole job whose condition is false. Its push trigger names only `ops/retire-held-owner-8da-20261205-9e5c`.

The original owner run `47576241223`, job `145850095175`, was queued with runner ID `0` and no steps in the fresh guard records. It became completed/cancelled with the same unassigned runner and empty steps. The run response reports `updated_at` as `2026-12-05T22:26:46Z`; the job response separately reports `completed_at` as `2026-12-05T22:26:36Z`. These original fields are preserved without reconciling their different meanings or timestamps.

Retirement run `47576918346`, job `145852246246`, completed/skipped with no assigned runner and no steps. Its skipped-job timestamps are retained as returned, including their ordering inconsistency. They do not establish an execution duration.

The before/after owner branch responses are byte-identical and both identify `8da96214219e1639fd8917bb4fbf5cd3923322aa`. No owner reference reset is represented by this operation. Corrected successor sources use different source SHA groups and are outside this packet's cancellation scope.

## Original files

`response-manifest.json` records the byte lengths and SHA-256 values of the twelve original UTF-8 response bodies (91,032 bytes in total). The bodies are the exact text returned by the GitHub connector, with no invented HTTP headers, JSON reformatting, or changed newline bytes. They retain the fresh guard, source/head inventory, retirement commit, terminal run/job/check, and owner reference records.

`res15-retire-held-owner-8da-9e5c.yml` is the exact 459-byte local workflow: Git blob `38ad0f63a9fe6435a4f7ac2850e4c63fc414741a`, SHA-256 `e7ab6610b42cd10a811b356eb8fd266f873d86d81e7e9173a0a5e82990e3ecaa`.

This archive is committed only on an evidence branch, with retirement commit `6bb2c9eaf13e542873a7ea9a61fcb988de5e1655` as its parent. The operational branch is not moved. No test, installed/native qualification, release acceptance, new PR, or control change is performed by archiving this packet.
