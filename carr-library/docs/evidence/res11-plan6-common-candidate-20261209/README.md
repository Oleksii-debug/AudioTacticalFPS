# Plan 6 completion evidence and portable composition

This checkpoint receives previously qualified portable-library corrections into
receiver `496d9d2c66a396cf1661ea25552d9a36a916d591`. It does not elect a release
candidate, build or install the application, or declare the whole plan complete.

## Portable changes

- Restore the guarded worker-completion boundary from #3073. A worker's
  `SystemExit` or `KeyboardInterrupt` settles the existing UI callback without
  exposing private exception text, restarting work, or inventing a receipt.
- Close both SQLite fixture connections explicitly, retaining all original
  component-graph checks and adding success/write-error/read-error lifecycle
  regressions for the Windows handle problem.
- Receive the already qualified #2994 native modal-settlement correction. The
  probe is byte-identical to blob `84f37850981538e3fed4db7c0566e4ea1ee28df0`;
  existing actions, checks, ownership and deadlines remain unchanged.
- Receive #2618's English/Ukrainian portable-dialog localization, preserving the
  receiver's three `content_cancelled` callbacks. The resulting production blob
  is `6a52170e108663ce1a247bbe8bc64bb1c88014ee`.

The focused branch workflow executes the existing platform policy and actual
Windows plain/encrypted transfer plus native locale-property probes. It uses an
owned dependency environment and imports the uninstalled checked-out source.
It records source hashes before and after execution. Actual NVDA, physical-key
input, model inference, application installation and final packaging are outside
this workflow's scope.

## Evidence before publication

- Complete portable UI and sync tests before the locale overlay: **533 PASS**,
  zero failures or skips.
- Three complete UI/locale suites after the overlay: **161 PASS**, zero failures
  or skips. This overlaps the preceding suite and is not an additional total.
- Combined workflow inventory: **572 collected**, with exactly the existing
  15 POSIX-only Windows exclusions. Collection is not an execution result.
- Independent final source/workflow review: ACCEPT. YAML, shell bodies and all
  Python heredocs were checked; the review repaired missing `bootstrap/` and
  `pyproject.toml` entries in both source-integrity checks.

The actual composed Windows/Linux qualification is required after publication.
Historical qualification remains separately identifiable: portable source
`078b841d3007b9a6dcc2049ebe3dd689e3c2d716`, run
[47877876857](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47877876857),
and localization run
[47617330746](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47617330746).

## Other preserved evidence

`d03-compatibility-through-af69.json` is a scoped compatibility review through
`af69f49bf8d1f130397c2d1b5e88adae75d579e4`, not an assertion about later changes.
The adjacent ranking-choice directory preserves ten real model reports from
run 48309111103 as normalized JSON values captured from the primary job log.
The adjacent research-answer review preserves the independent semantic FAIL of
actual source `7ac6ecfae8117b86adb05da9df8b6c996070bf21`, including the incorrectly
summarized sensor-comparison procedure. Its automatic 20/20 result does not
override that failure.

The frozen retrieval-quality gate and the canonical research-answer route still
need their own accepted corrections and common-candidate integration. Preserve
all original failures, untouched-cohort rules and acceptance thresholds.
