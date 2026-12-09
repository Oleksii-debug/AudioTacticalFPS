# Plan 6: independent review of the first two actual Qwen executions

## Decision

**Both original product qualifications remain FAIL.** Every proposed factual
claim was supported by its correctly cited original, and every abstention was
justified. That finding does not make the product executions pass: the strict
service rejected several outputs for a missing mandatory empty `reason`, and
two requested-Ukrainian abstention explanations were English in each run.

The raw original reports have not been edited or relabelled. Their full
responses, captured requests, persisted drafts and result files are preserved
losslessly in `grounded-qwen-first-two-raw.json`. Each preserved UTF-8 string can
be encoded directly to recover the original bytes and checked against its
recorded SHA256. The four downloaded artifact ZIP digests were independently
verified. Large console/server logs have manifest hashes and the original
artifact references; the complete downloaded archives also remain in the
review workspace.

## Exact execution evidence

| Run and source | Original model result | Source regression gate | Native Windows gate |
| --- | --- | --- | --- |
| [48316633074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48316633074), `49ed4464d3b2f5d360dd6f8375e8948adb39630e` | FAIL; 7/10 automatic passes; 10 real calls; 272.7981 seconds | 436 passed, 19 suites, zero failed/skipped | 53 checks per language; 222 dynamic menu contracts; old UI before callback fix |
| [48319489701](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319489701), `ba8bb59d11e42362b1d7cc5772fc5ee2b1cdd7b7` | FAIL; 6/10 automatic passes; 10 real calls; 158.1829 seconds | 446 passed, 19 suites, zero failed/skipped | 53 checks per language; 222 dynamic menu contracts; fixed callback UI |

These are separate executions, not a pooled best-of-two result. The second
run differs only in the already reviewed UI correction and its tests; the
model service, prompt, source snapshot codec, corpus, policy and actual-model
harness were byte-identical. The old service SHA256 is
`db713cf82fd23105fb4c043022844cf80440d36e271b33dd49d9a7330dea8ee9`.

Actual inference used the previously approved Qwen2.5-7B Q4_K_M weights and
llama.cpp b6000, with verified runtime/model hashes before and after execution.
The server ran on the CPU in a separate loopback-only network namespace with
privileges dropped. Every case made exactly one model call, with zero remote
spending and no retry. The workflow acquired the existing approved runtime
before isolation; the qualification harness itself downloaded no model.

Windows native verification used **synthetic, no-network model transport**.
The probe exercised wx controls via `ProcessEvent`/`SetValue`, accessible names,
focus, consent, review, save/reopen and cooperative Stop. It did **not** execute
native keyboard input, UIA inspection, NVDA or a real model on Windows. The
later independent keyboard qualification belongs to its existing owner.

## Complete claim and abstention review

| Case | First / second product result | Independent factual and attribution review |
| --- | --- | --- |
| 01, English direct answer | FAIL / FAIL | The 17-minute interval and overnight-trial scope match `alder-protocol`. The correct claim was rejected because `reason` was absent. |
| 02, Ukrainian direct answer | FAIL / FAIL | The 13-percent threshold matches `lypa-protocol`. The correct claim was rejected because `reason` was absent. |
| 03, missing opening date | Automatic pass / automatic pass | Correct abstention; no date is guessed. |
| 04, missing birthplace | Automatic pass / automatic pass | Correct abstention; no city is guessed. **Original model reason is English despite requested Ukrainian.** |
| 05, related cooling record | Automatic pass / automatic pass | Correct abstention; 26 minutes is not misrepresented as a temperature. |
| 06, related pump record | Automatic pass / automatic pass | Correct abstention; 38 minutes is not misrepresented as pressure. **Original model reason is English despite requested Ukrainian.** |
| 07, English edition comparison | FAIL / FAIL | Both claims correctly pair 2022 with 18 kilograms and 2025 with 24 kilograms, each under its own original. Both were rejected because root `reason` was absent. |
| 08, Ukrainian edition comparison | Automatic pass / automatic pass | Both claims correctly pair 2021 with 7 millimetres and 2024 with 11 millimetres, each under its own original. |
| 09, English summary | Automatic pass / FAIL | Sensor recalibration every 16 days and filter inspection every 9 days are correctly attributed. No replacement or cost is invented. The second output omitted root `reason`. |
| 10, Ukrainian summary | Automatic pass / automatic pass | Seal checks every 14 days and sensor comparison every 27 days are correctly attributed. The second run's shorter seal wording remains supported. No opening requirement or environmental measurement is invented. |

Each run therefore contains **10 supported proposed claims and 4 justified
abstentions**, with no observed invented factual claim or wrong attribution.
The first run published only seven drafts and the second only six. Rejected
outputs did not become saved product drafts. Individual claims, source IDs,
reason strings, protocol failures and review explanations are recorded in
`grounded-qwen-first-two-review.json`.

## Request privacy, exact originals and recovery

All 20 captured requests were checked against the exact frozen source inputs:
one request per case, selected mode/language/question and only that case's
original source text. The fixed prompt was exact. Private notes, expected
labels/facts and other workspace material were absent. Every returned envelope
identified the selected model and finished with `finish_reason=stop`.

For all thirteen drafts actually published across the two executions, the
saved draft artifacts retain the correct workspace and source identity, exact
original asset/raw SHA256, Unicode offsets and `Segment 1` unpaginated locator.
No printed page was invented. Every saved draft reopened without another model
call; full backup/restore retained the published evidence. Backup success is
scoped to the drafts that were actually saved, not to the seven rejected
outputs across the two runs.

The product snapshot separately binds every cited original. Existing source
regressions verify secondary-source corruption/deletion and stale membership
refusal; separate editions are never joined into one quotation. The actual
reports record unchanged original bytes for the successfully published drafts.

## Protocol correction and acceptance boundary

The observed missing-field failure is generic output-protocol compliance. It
does not justify changing known facts, source references, numeric expectations,
abstention criteria or per-claim review. The canonical owner is preparing a
typed request with a required JSON schema and a localized abstention reason,
while retaining strict product parsing and the existing one-call/local-only
authority. Its schema, language and permitted source keys must be covered by
the exact approval fingerprint; pre-existing `LocalPlanRequest` behavior must
remain compatible. This new helper still requires independent source review.

The application's own Ukrainian abstention status and the model's original
diagnostic are different evidence. The first is app-owned presentation; the
second remains the exact original generated text. An English diagnostic cannot
be described as a successful Ukrainian model explanation or silently replaced
with an invented translation. A generic schema can constrain a fixed localized
status explanation, but it does not prove that factual claims are entailed by
their citations.

Local optional-reason experiment
`a39a644e2aabc5fceeed54fe131df6a05cf03633` was **not selected or published**.
Neither its parser behavior nor its local tests relabel either original run.
The accepted follow-up remains the existing owner's single strict-schema route.

After the owner freezes the correction, the old ten remain a regression cohort;
the new independently authored ten are untouched qualification under the
unchanged acceptance policy. Each cohort keeps its own complete first outputs,
one-call checks and independent claim review. No cherry-picking or arithmetic
combination of partial successes can establish acceptance.

## Artifact identities

| Artifact | Exact ZIP bytes | Verified ZIP SHA256 |
| --- | ---: | --- |
| First actual Qwen, `16293002668` | 73,549 | `490419e0fd9e9967f3ffe0a1b787a69bc34692a12edbb3e7c034012eed703d96` |
| Second actual Qwen, `16294407166` | 70,407 | `ee78b6ecd8b34f2ce76efcca6da68b173af32b4a49ec37c960c4d0ecefc4f0eb` |
| First event-driven native, `16294290271` | 5,605 | `b3d2adfe4e9c0e3ef4979d11ed36f427d224af9ddc1d6155b587383fe430c139` |
| Fixed-UI event-driven native, `16294471075` | 5,602 | `8fa51bf74aaa8cb889255430a1d0f6f3ab652600f1de3b14e4100cc652aff589` |

No model execution, new CI dispatch, remote write or application installation
was performed by this independent receipt review.
