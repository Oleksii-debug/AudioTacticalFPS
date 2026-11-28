# Observed narrow resource validation: 3e7a

## Outcome

The exact frozen source `3e7a0c50d117accadd380587a49e0c5a16251a0c` completed its narrow Windows validation successfully. The one required resource module collected and executed all **68 cases**, across **35 qualified function keys / one owner**, with **68 passed, zero failed and zero skipped**. The official runtime Counter gate and the before/after source-and-installed-payload binding steps both succeeded.

This is one source module's actual result. The full 37-module `5a01` validation, installed regression population, full 12-workflow cohort and later V3-21 host additions require their own evidence.

## Exact identities

| Item | Observed identity |
|---|---|
| Source commit | `3e7a0c50d117accadd380587a49e0c5a16251a0c` |
| Source tree | `0fe86b533ad294d8541aa24cf6a544b657ab535f` |
| Tracked leaf files | 2206 |
| Run / job / attempt | 46179522913 / 141085689433 / 1 |
| Job start / completion, UTC | 2026-11-28T20:38:21Z / 2026-11-28T20:45:34Z |
| Raw decoded log | 844110 UTF-8 bytes; SHA256 `72cb21e13475871e984c11c2a7396d8c831c1305d06a31bf7fdd03eda7868e86` |
| Collection JSONL | 5293 UTF-8 bytes; SHA256 `590c3c9f544f3492be97cbe4b29532ae8b849ca8b955c442a40af88b4fb91419` |
| Collection plan | 60009 bytes; SHA256 `22e0d248b9b1e5e7f9c05efd0b4314d41f9675fbacd08fcb4272a448b04180b5` |
| Nested qualified Counter | SHA256 `25ab66d1d52c988d38a0d1df5444cadd3dfd5b459af784f852e5490787346836` |
| Artifact | 15280068732; 464474 bytes; SHA256 `8ad72fc76d99a5ef7a79e09ced33114832bfe473eb5996e23a3e8af39cdae48f` |

## Actual execution and boundaries

Source step24 ran from **20:45:15 to 20:45:22 UTC**. Its sole receipt is `PASS: tests/operations/test_resources.py: junit_passed=68, failed=0, skipped=0, pytest_exit=0`, followed by the exact one-suite aggregate. All 68 CASE_START events equal the actual collected qualified Counter, including the retained active-timeout case. The complete 662-file plan matches this source tree; the focused selection itself contains one module.

Step25 produced the strict runtime proof for this exact source/run/attempt. Step26 completed the unchanged after-binding producer. The two printed binding summaries each declare **2206 tracked files and 498 installed package files**, with before receipt SHA256 `830b680b817ec9589b1a2c8547674e54ee31d8d0940f32827581fb13525c69bc` and after receipt SHA256 `88ff8de2e47e562bd243f97b5974d90cbde1f61bcf4bc9b5c6fa1de3eea445b4`. The source producer's full map verification is distinguished from this observation of its printed summary and receipt digest.

The resource-clock fixture is `8a89170f3410f16d9cf8d355cfc3846d70c86793`, reviewed in [its source record](resource-active-timeout-fixture-repair-20261128.json). It preserves real lease admission, held ownership and release while making the deadline comparison deterministic. The earlier a0cc failure remains an observed initial-checkpoint expiry, with no retrospective claim about measured scheduler latency.

The artifact upload SHA256 equals current API metadata. **No ZIP was downloaded or inspected.** No full archive-map or final application qualification is inferred. All 32 API steps, the collection row/summary, full qualified Counter, official runtime report, before/after summaries and selected immutable source bindings are retained in [the machine-readable observation](3e7a-resource-validation-observed-success-20261128.json).

## Independent verification recipe

1. Fetch completed job `141085689433` and run `46179522913` artifact metadata; compare exact head, attempt, timestamps, raw UTF-8 bytes/SHA256 and artifact identity above.
2. Reconstruct only the actual collection JSONL payload, verify its printed digest, and compare its one required row and 68-case qualified Counter against the complete plan and exact source tree. Keep collection-only status separate from test execution.
3. Parse CASE_START and strict suite receipts only within source step24. Require the exact 68-event Counter, one PASS suite, zero failures/skips, the exact source/run/attempt official step25 report, and the two actual step10/26 binding summaries. Command echoes are not executed receipts.
