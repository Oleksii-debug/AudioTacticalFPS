# Public full qualification: DAF original failure

**Overall result: FAILURE.** This directory preserves the actual public CARR run `47296910831` (run 1185), observed terminal on 2026-12-04 at 09:37:18 UTC. It does not promote the passing earlier phases to a completed full-bundle qualification.

## Exact source and execution

- Repository: `Oleksii-debug/AudioTacticalFPS`.
- Source: `daf4a17752a72be2d324ad4e79de6954993c4780`.
- Tree: `1c8b0be95723ea52d74dd4e0d880fdd4d60dac3f`.
- Workflow: `.github/workflows/carr-windows.yml`, blob `5cd3d59729d53a8add3331685c83c392478b6da8`, SHA256 `1b9539319851f9433ffedd56b27c0c9f60374837bc4423a9992fc8838e6731f6`.
- Branch: `resonance/full-qualification-20261203`.
- Actual run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47296910831

| Actual job | Job ID | Terminal result |
|---|---:|---|
| Windows integrated desktop |144918598540|FAILURE at step 44|
| Windows native commands and draft recovery |144918597867|SUCCESS|
| Linux portable shared state and process boundaries |144918598381|SUCCESS|

The normalized original run/jobs/artifact API responses are retained in `terminal-api.json`. Full original job output is retained without editing in the three `*-original.log` files. Each original was published as a Git blob and read back byte-for-byte; its UTF-8 size and SHA256 are recorded in both JSON files.

## First failure and its evidentiary limit

Step 44, **Run required integrated source workflows**, completed with `Required suites complete: 271; passed=270; failed=1`. The sole incomplete module was `tests/research/test_academic_library.py`, whose owned whole-module process reached its unchanged 600-second deadline.

The original RUN marker is 09:11:14.3263287Z and the TimeoutExpired report is 09:21:14.5618962Z. The child's buffered output records 107 collected cases, 89 printed PASS markers, then an unfinished:

`test_duplicate_preview_budget_rejects_before_constructing_the_first_entry[4-ris]`

This final printed node is **not proof that this individual case hung for 600 seconds**. The existing runner relays stdout and stderr after native-family settlement. No academic faulthandler stack is present in the original. The later 120-second stacks belong to two different streamed-source modules, both of which subsequently passed. This receipt establishes the per-module timeout and partial progress; it does not select between accumulated setup cost and an individual stall.

The exact academic test blob is `0273c8a1f4ec9fe3b37bc32e27f5f952b4a49b9f` (SHA256 `d4e1af792fb5ba8caefbd22a9b90eb7fd0b9ac99f52d58fd78d81b645fd601f4`). The checker blob is `edbfc9f09d45ad5ba93bd3cd4f4b741e8df41bb5` (SHA256 `a47b268f0cc08736a3ee98537f4b7f211b12a1bd31ade3d50083423e92dc82bd`). The invocation retains offline/source mode, CPython 3.11.9, strict JUnit outcomes, zero unexpected skips and `faulthandler_timeout=120`.

## Completed scopes

| Observed scope | Complete passing module results | Passing cases | Limits |
|---|---:|---:|---|
| Integrated strict source groups |443|12018|One additional module timed out; its 89 printed PASS markers are excluded|
| Integrated assistant source gate |129|5711|55 explicit platform-policy deselections; zero unexpected skips|
| Windows keyboard/draft gate |10|302|Complete job SUCCESS|
| Linux strict source groups |233|6341|Complete job SUCCESS|
| Linux assistant gate |5|751|No deselections|

These are execution counts in distinct gate groups, not a deduplicated union of test functions. The eight integrated strict summaries reconcile to every original strict PASS row. The final 271-module group contributes 270 complete PASS rows and 7462 passed cases. All 129 assistant JSON rows report PASS with zero failures, skips or nonzero pytest exits.

Integrated steps 1–43 succeeded. The original also contains 40 passing status/result JSON reports from the earlier host-package/native probes. Their actual scope fields are preserved in `observation.json`; synthetic-provider, manual NVDA, physical-audio and other NOT_RUN limitations are retained. Those earlier probes used the temporary installed host package and are distinct from the later sealed complete bundle.

## Later phases were not run

The API marks all four subsequent product phases SKIPPED:

- Step 45: prepare the pinned local model through the existing upstream verifier.
- Step 46: build and execute the native launcher.
- Step 47: build, install and exercise the complete bundle with runtime egress blocked.
- Step 48: build pinned standard setup and execute actual install, repair and uninstall.

Consequently the three newly added bundle seal checkpoints, the later installed-bulk path and standard installer did not execute in this attempt. No new full-bundle, private-ZIP, publisher, model-quality or Hy translation acceptance is claimed. Earlier failure records and the separately accepted owner/Hy evidence remain unchanged.

## Retained originals and artifact metadata

| Original | UTF-8 bytes | SHA256 |
|---|---:|---|
|integrated-original.log|4924630|`ccf928d33ae8d01319318efc1d0243d7b53f5404d75fd7413a313751b6a15f70`|
|keyboard-original.log|199459|`8dcfd5b4d9cf212765a69f8e44ddd9a469af24dfba07ee2541d493105cf207d2`|
|linux-original.log|1862307|`653b0529ecb045208f09971d7c540efa2e3be7f41f6ebb43f3778dc26463095e`|

The integrated artifact metadata identifies `15827591119`, 619559 bytes, digest `8e6b47670e77104246f1ded7c26ba9264af2a33473f6006301be0edea52a2a47`; the original upload log reports 331 files. Keyboard artifact `15822191960` and Linux artifact `15823071312` are also retained by metadata. These facts do not claim an independent download, CRC check or extraction of those ZIP artifacts.

This is an evidence-only preservation. It changes no source, test expectation, deadline, manifest, ref or job and performs no rerun.
