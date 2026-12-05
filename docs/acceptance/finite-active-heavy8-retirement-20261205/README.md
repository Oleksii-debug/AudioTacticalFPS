# Eight named obsolete heavy workflows retired

## Actual outcome

All eight approved target workflows are **completed / cancelled**. The sole activation created `evidence/retire-finite-active-heavy8-20261205` at **2026-12-05 22:46:10 UTC**, commit `3dc7bdaf8cf4ac0f3b3a9268bb99e734890ef975`, tree `b3989185e02ff0cf70d5e2a46c716a56e228899e`, sole parent `3912c7032f89fedeee7ad5334eccf24c6c1d704c`. Its only delta is the reviewed operational workflow.

Bootstrap [run47578739016](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47578739016), attempt1, contains exactly eight matrix jobs. At the captured post-readback all eight are **pending, runner_id null, runner_name null, steps []** while all targets are terminally cancelled. The job-level matrix therefore retired the old workflows before any of its new jobs received a runner. Its recording steps had not run at that observation.

| Target run | Source | Completed / cancelled at UTC |
|---|---|---|
| 47569193164 | `5fe2441ce0126c24b3a492b33212c8f3d7d7bdb3` | 2026-12-05T22:46:15Z |
| 47568975034 | `d4b0ce997be7401e8e9bbc2990034f7d02950ec4` | 2026-12-05T22:46:15Z |
| 47568921787 | `9d9b4bf0aadbd4f932ec9540bb4baafb0decd554` | 2026-12-05T22:46:18Z |
| 47568863536 | `1baef31e9106869868a2002c7f8d7ca14f9a8d0c` | 2026-12-05T22:46:20Z |
| 47568718738 | `1c9f67c91c309421b2438d90d40a198a77f7faba` | 2026-12-05T22:46:18Z |
| 47568628155 | `8d1124216ecfb96573079af31c3c73238cb4a690` | 2026-12-05T22:46:20Z |
| 47568863532 | `1baef31e9106869868a2002c7f8d7ca14f9a8d0c` | 2026-12-05T22:46:20Z |
| 47569301067 | `a78d77b32ff54dd135ecddcf4c07fbbd10ec2f81` | 2026-12-05T22:46:15Z |

**Seven previously completed SUCCESS siblings and three SKIPPED siblings retain their exact outcomes.** Eleven unfinished jobs were cancelled: five had assigned active runners and six were queued. No already completed result is relabelled.

## Preserved current work

At22:47:05 UTC current source `aaccdd5f63ea6331143737bdf7e7168035bfd9b9` was unchanged. Windows47578124931 remained queued; Audio47578124911, Sync47578124903 and Managed47578125010 remained pending. Selected-J778 Windows47577949895 also remained queued. Protected3045/run47565347018 retained its completed FAILURE and remained outside the matrix.

## Review, named amendment and actual timing

Root independently accepted original workflow SHA256 `f40ace301d0303884b2ea7a50a1e2eb629f9c2f3aaa21cd1a4c79460fd955ddb` and shrink-only scope. The explicit subsequent root amendment allowed only current keeper annotations and PRESERVED_SOURCE to move to actual aacc, and allowed a nonterminal run with its complete job set and at least one unfinished job even after other siblings completed SUCCESS. Exactly those two workflow lines changed; their inverse restores the reviewed bytes. All eight target/source/group rows, guards, permissions, timeout and step logic remain unchanged. Current workflow SHA256 is `31ecd49294bfdc52b77a7385b89209efa4843e901dd67c52efc6fcb96476b71d`, Git blob `b43f849f5b6af4b59f27be093a26633875f86ed1`.

The eight public group reads were HTTP200 with fresh response Dates at22:40:24–22:40:51 UTC, each containing exactly the corresponding old workflow member. They precede activation by **319–346 seconds**. Root accepted the retained preparation and authorized activation after fresh primary head/keeper/target/full-job-set/branch-absence checks. Those checks passed at22:46:09 UTC, followed by the single branch creation at22:46:10. The read-to-create interval is not atomic; the older group-read gap remains explicit. Exactly eight public queries were made, with no retry. Last observed public quota was28/60, resource core, reset1796512619.

Only the first creation push on the exact new branch/repository, attempt1, can select the literal old groups. Later/retried/unrelated events have a unique inert group; top-level workflow concurrency is unique. The job has contents: read, a two-minute limit and one JSON-printing step, with no checkout, action, cancellation API or product test.

## Evidence

The original raw preparation, public group bodies/headers, root independent review, named amendment, exact inverse diff, immediate preactivation results and post-readbacks are retained. `activation.json` contains exact workflow/run/job identities; `verification.json` compares every target job before/after and records the preserved keepers and timing limits. Initial J778 binding and its later supersession by the actual aacc helper-only child remain historical records. No extra collection, owner source/control change, external comment or additional retirement was performed.

This closes only the operational eight-run retirement. It adds no product, native Windows, installed, manual NVDA, model-quality or final-release acceptance claim.
