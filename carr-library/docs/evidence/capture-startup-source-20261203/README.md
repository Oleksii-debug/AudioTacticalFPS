# Capture startup ownership source receiver — 2026-12-03

This receiver qualifies a bounded product lifetime fix. The old runner created
its native child before entering its cleanup scope. An error or interrupt in
the first clock read could leave that child running. The fixed source acquires
the child inside the existing cleanup scope, preserves the first failure, and
retains the existing native owner and file admission when cleanup is uncertain.

## Immutable inputs

| Input | Commit | Full tree |
| --- | --- | --- |
| Test-only baseline | ca6cc9382aaafe630a05f4c709e84d1d72983cc9 | 1b02b4e04bb62cba201c9b78445bc968e8004481 |
| Fixed product | 4fb660975d74a13e4d20b484bfb60d2715fb83b4 | b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c |

Both are children of 151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1. The same regression
file is present on both; the only production difference is
src/carr_library/audio/capture_process.py. The newer cloud-handoff c53b192f used
the exact same old capture-process blob f55ee680 before this fix. No later
application source or Qwen qualification is relabeled by this receiver.

## Required verdicts

The baseline executes only the two RuntimeError cases: ordinary-child and
owned-family. It must exit 1 with exactly those two JUnit failures at the
literal "The runner released an actual live child." assertion, including the
observed None return code. Setup failures, wrong assertions, skips, other
selections and unexpected expected-failure classifications are refused.

A read-only CPython profile observer watches only the return event of the
exact regression file's _last_cleanup helper. It records the captured child
PID/return code, the three original pipe states and, in owned mode, the
shared helper's confirmed family quiescence. It neither replaces the helper
nor stops any process. Missing observations or observer errors reject the
reproduction after pytest exits. This distinguishes the reproduced product
leak from the fixture's later actual emergency cleanup.

On the fixed source the unchanged strict ci_check.run_suite entry runs these
four complete modules with two workers:

- tests/audio/test_capture_startup_ownership.py
- tests/audio/test_capture_ownership.py
- tests/audio/test_owned_audio_processes.py
- tests/audio/test_subprocess_environment.py

Every collected case must pass with zero failures/skips. All six new cases
must execute, including interrupts, retained lock/streams and the secondary
pipe-close failure. The existing runner owns the full test-process family,
waits for quiescence and checks temporary cleanup before reporting PASS.
Four portable receiver contracts separately exercise the exact rejection and
observational-error boundaries; they make no native process claim.

## Execution boundary and evidence

The proposed branch is verification/res03-capture-startup-20261203. It has one
new push-only receiver, with Ubuntu 24.04 and Windows 2022 jobs. No PR is created.
All 62 inherited workflow blobs were compared against the earlier complete
Studio trigger audit and match exactly; none accepts this branch. The current
default main 576c60ad has no workflow directory, so no create/workflow_run
follow-up was found. Full exact-blob inventory is in receiver-audit.json.

Control, baseline and fixed sources use separate immutable checkouts. The
driver requires -I -B -X utf8, checks source/control commits and trees, rejects
tracked/untracked/ignored executable additions before and after execution,
and confirms the application distribution is absent. Third-party dependencies
use the already reviewed Studio core pins and the existing hash-locked
universal-test/trusted-client closure. There is no application build/install,
driver/model acquisition, paid API, real recording or private input.

Artifacts retain original baseline/fixed logs, dependency inventory, both
source verdicts and identities, complete baseline invocation, JUnit and the
actual test-owned cleanup observations. Baseline and fixed remain separate
verdicts. The CI workflow's final gate requires both plus the four control
contracts; an expected baseline defect is never a fixed-product PASS.

At candidate creation the executor was unavailable. Python/YAML parsing,
all four receiver contracts, paired reproduction and the full fixed gate are
NOT_RUN. Static source review does not establish native Windows acceptance.
