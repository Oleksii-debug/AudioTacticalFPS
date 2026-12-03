# Exact workflow trigger audit

Audited commit: `57ed6519a4ff8af99d97ad86b44b0524e86f8218`; tree: `a02f9e31db3d2af7498b7e0824c1e0a4d8818274`.
All **62 workflow blobs** were enumerated from GitHub, independently read from the exact local checkout, and matched by Git blob SHA. YAML was parsed with BaseLoader so that the `on` key remains a string. The complete inventory and event definitions are in `workflows.json`; observations and branch decisions are in `audit.json`.

## Concrete blocked publication

Updating the existing `verification/res02-nvda-source-20261203` ref would synchronize its open draft PR **#1498** against `resonance/cloud-handoff`. That admits both `res01-voiceworkshop-pcm-source.yml` and `res07-source-qualification.yml` for the complete 76-path PR diff at this source. The latter has an ungated **native-installed** Windows job that builds the actual application wheel with `pip wheel ... .` and installs that wheel into a private Python. Its name “source qualification” does not limit those commands. Do not update that PR head while the no-application-build/install constraint is active.

## Qualified source-only branch choices

| Ref | Observed PR state | Direct push workflows |
| --- | --- | --- |
| `resonance/res11-convergence-finish-literal-20261203` | No open PR | res11-accessibility-provider-runtime; res11-acquisition-source; res11-convergence-source; res11-selected-edition-runtime |
| `verification/res02-nvda-source-composed-20261203` | Ref absent (404), no open PR | res02-nvda-source-runtime |

These five direct push workflows install third-party test/runtime requirements and execute source/native probes. Their actual dependency lists exclude `universal-research-library`, and their source checks require the application to remain uninstalled. They invoke no reusable workflow or workflow-dispatch command. The existing owned NVDA/audio and MiniLM prerequisites remain explicit runtime work.

The source-only boundary requires **no cloud-handoff PR** for either ref. Opening one with these production changes would admit the same RES-07 application build/install job. No workflow gate was edited or bypassed for this audit.

## Completeness and limits

The exact inventory has 44 push, 32 pull_request, 45 workflow_dispatch and two workflow_call declarations. It has no create, workflow_run, pull_request_target, repository_dispatch or merge_group receiver. No matching job calls either reusable workflow. Branch filters were evaluated separately from path filters and PR filters were applied to the base branch.

The full PR comparison is 76 files, below GitHub's API file limit. The two old-head push comparisons each reached the 300-file API limit; this does not exclude workflows: all 62 branch filters were evaluated, and each matched receiver has `carr-library/**` with known changed files. The old heads and observed live base are recorded exactly in the JSON. Follow-up command-only edits to the same workflow do not alter triggers; any added workflow, changed trigger, new PR, or changed branch policy requires re-evaluation.

This is a static trigger and command audit. It ran no workflow, built or installed no application, moved no ref and changed no trigger.
