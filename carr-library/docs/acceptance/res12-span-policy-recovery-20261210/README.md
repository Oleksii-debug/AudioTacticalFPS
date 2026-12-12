# Current complete-backup voice and policy regression

**DONE — scoped integration qualification.** The current Studio v5 selected-span voice state and saved resource policy survive the full-library backup route and both explicit cross-backup choices. Existing D15 acceptance remains unchanged.

The exact tested source is [00356891d009fb8854cd20806bd92b27a8056c01](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/00356891d009fb8854cd20806bd92b27a8056c01), normal parent 7054c8fb84c08aecd39bd0a783721e78953a51bb, application source tree fe35f2b5db203f6faabcd67f732910ddf2b87bef. The original [run 48501423835](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501423835), attempt 1, passed on Windows 2022 and Ubuntu 24.04. Each platform ran all three named cases with zero failures, errors or skips. Windows used Python 3.11.9 (21.15 seconds); Ubuntu used Python 3.11.18 (5.85 seconds). The exact public checkout also passed locally under Python 3.12.16 (4.19 seconds).

## What the three cases establish

- A complete library snapshot and separate-root restore retain the saved Studio v5 selected-span voices and a different unsaved recovery selection.
- An explicit merge retains the first audio project with the second saved resource policy.
- The opposite explicit merge retains the second audio project with the first saved resource policy.

Every case starts a fresh Python process bound to the exact checked-out source. It opens both saved and recovery versions, compares complete production plans, narration drafts and source-bound voice records, checks the relocated managed output path, and loads the original thermal and whole-production deadline limits. Source text/assets and durable project/recovery/policy bytes remain exact. Both merge inputs remain unchanged. The merge receipt confirms that execution was not resumed and credentials were not copied.

## Evidence and retained scope

Both original artifact ZIPs and their four extracted files are retained beside this document. `manifest.json` binds each run/job/artifact identity, archive size and SHA-256, extracted file hashes, exact three test names and source identities. Both ZIPs passed CRC validation; their recorded digests match the primary Actions upload logs and artifact API. The original first local prototype and predecessor three-case run also passed; their counts are not added to the current cross-platform result.

The retained change adds integration tests and this evidence. The branch-specific diagnostic workflow is removed after qualification. Application implementation, backup schemas, runtime limits and existing gates are unchanged. Voice labels and the GPU UUID are inert persistence fixtures. This evidence does not exercise synthesis, GPU telemetry, installed/native UI, NVDA, physical keyboard or listening, and does not promote whole-product delivery acceptance.
