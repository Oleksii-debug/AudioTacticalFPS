# One ec05 obsolete-run retirement

## Observed result

Target run [47568151074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47568151074), source `ec05db0718057a9f8702cbbccef4d3b895ee9d93`, became **completed / cancelled at 2026-12-05 22:17:09 UTC**. The sole activation created branch `evidence/bootstrap-retire-obsolete-audio-ec05-job-20261205` at source `6faae16de56fc91124ff7a96fc8386730251a41a` (parent `0c791d50dd29718a95dfa18038d18a91175c7609`, tree `5bb987447e2cedce460ffb2106af2837f38b3124`). Exactly one workflow file was added.

The bootstrap run is [47575988395](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47575988395), job `145849302465`. A fresh public exact-group response at 22:18:09 UTC contains that job as the sole in-progress member of `carr-audio-ec05db0718057a9f8702cbbccef4d3b895ee9d93`. The corresponding raw job response is **pending, runner_id null, runner_name null, steps []**. Thus job-level concurrency had acquired the group and the obsolete workflow was terminally cancelled before the new job received a runner. Group membership status is distinct from job execution status.

Later API readback at 22:19:27 UTC has the bootstrap job queued, runner_id 0, runner_name empty, steps []. The recording step had not run at the retained observations. The API's non-null started_at was already the scheduling timestamp; it is not evidence of runner allocation.

## Preserved runs and bounded scope

- Protected source `3045a5d3964583ed96994a163cced76e5dca2d38`, run `47565347018`: still in_progress.
- Current source `41287d861d2d4c62085d4d04096d5d8a7d818eef`, audio run `47574731057`: still pending. PR 2227 head unchanged.
- Revised API maintenance `47574894291`: pending. Queued cleanup `47573431174`: queued.
- No additional retirement, fallback activation, batch, product build, or owner control change was performed.

## Guard and preflight

The sole static job requests the exact old group only for the exact repository and evidence branch, push event, branch creation, attempt 1; otherwise its group is unique/inert. Its own workflow concurrency group is unique. Global permissions are contents: read. Timeout is 2 minutes and the only step prints a record; it invokes no cancellation API and checks out no source.

The immediate primary preflight established the old run was live on PR 2227, attempt 1, same repository, matching workflow, with assigned Windows job `145824562537` / runner `1000509299`; its source is a strict ancestor of current 41287 (65 ahead, 0 behind, merge base ec05). The public group had exactly the old workflow member and no job_id. Protected/current runs were live. Branch absence, exact prepared parent and one-file scope had been checked before the single branch creation.

## Files and cache observation

`preflight-primary.json` preserves the primary run, jobs, ancestry, current PR and prepared commit responses. `preflight-public-group.json` preserves the immediate exact-group membership and public quota headers. `after1-api.json`, `after2-api.json`, and `final-readback.json` preserve raw subsequent API results. `activation.json` records exact source identities. `verification.json` reports finite assertions over the retained observations.

`after1-public-group.json` is deliberately retained as a **stale** response: despite Cache-Control, its HTTP Date stayed at 22:16:59 when read at 22:17:28. It is not current membership proof. `after2-public-group-fresh-query.json` used a distinct read-only review_observation query and has current HTTP Date 22:18:09. The latter reports X-RateLimit-Remaining 56 / 60, resource core, reset 1796511888; these are observed headers, not a future quota guarantee.

This evidence concerns CI operation only. It adds no product qualification, native, installed, or manual/model-quality claim.
