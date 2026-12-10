# Exact application ae98: native director EN/UK and owner-delivery observations

## DONE — actual native source director acceptance

Application `ae98c6eaf3777fc76cb1d5753341603661d2c3cb`, tree
`a03bc65c2f158ba6be46f39898e10730caefb748`, completed the existing
`res06-nvda-director-source.yml` workflow without another dispatch:
[run 48501240630](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501240630).
The original API records terminal **SUCCESS** at 2026-12-10 08:10:57 UTC.

| Locale | Job | Original observed result |
| --- | --- | --- |
| Ukrainian | 148995796596 | 592 actual checks, no failures; every job step including cleanup succeeded |
| English | 148995797172 | 592 actual checks, no failures; every job step including cleanup succeeded |

Both complete original job logs are retained. The final unchanged qualification
step verified the exact source, real NVDA/eSpeak speech, bound WASAPI evidence,
foreground-owned injected input, independently saved and discarded Studio copies,
and owned process/temporary-audio cleanup. This is native source acceptance;
physical keyboard input, human listening and new model quality are not claimed.

The artifact API identifies UK artifact `16380738029` (8,725,722 bytes) and
EN artifact `16379489455` (8,660,609 bytes), with their exact SHA256 digests in
`nvda-final-artifacts-api.json`. These media archives were not downloaded locally.
Their metadata and the successful original verifier logs remain separate evidence.

`native-director-acceptance.json` is an explicitly derived summary and includes
hashes of the captured files. API envelopes preserve each complete returned body
string. The `.log` files preserve the exact decoded UTF-8 log bytes returned by
the GitHub connector, including CRLF and terminal escape sequences.

## IN_PROGRESS — separate current owner application and compact handoff

The same application started
[owner prerequisite run 48501234008](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48501234008),
job `148995774342`, using the existing owner-local assembly, installation and
proof-binding route. Its initial queued observations are retained separately.
The native source PASS above does not substitute for its installation, full proof
binding or eventual transferable handoff.

Prepared bootstrap controller `375a37a290b54b2d49ebc9c8166424d39c6c66c9` is an
exact child of this application. Independent GitHub comparison confirms one
changed file and exactly two added/two removed lines: only the application SHA
and prerequisite run defaults in the existing bootstrap workflow. Its first
execution and final archive were **NOT_RUN / NOT_CREATED** at this capture.

No alternate installer, receipt conversion, archive-flattening helper, release
mutation or rerun of an older application was introduced by this evidence work.

## Original owner run FAIL — retained at 08:24:58 UTC

Run `48501234008` subsequently completed **FAIL** on the unchanged exact
application above. The first 20 full source modules passed all 798 cases. The
additional 12 full modules completed with 431 passes and four failures, zero
skips. All four failures are in the new `test_res06_book_deadline.py`; both
complete XLSX modules passed all 185 cases on Windows Python 3.11.

The actual six-second book/batch allowances stopped before the first export was
accepted: observed elapsed times were 6.046 and 6.078 seconds, zero accepted
parts and one synthetic speech call each. Consequently the fixtures did not
reach their expected next-part observer. The two acknowledged-export fixtures
also retained a five-second real renderer allowance despite their frozen outer
book clock and received `RenderCancelled` before their export callback. These
are the original observed failures; any fixture correction and later successful
run must remain separately identified.

The changed source step ran for 472 seconds within its original 720-second cap.
It was not a workflow timeout. All twelve modules completed. The retained source
log records the exact per-module counts and durations; the longest two were
`test_res03_book_error_receipts.py` at 310.89 seconds and `test_book_batch.py` at
360.24 seconds under the existing two-worker runner.

Native selected-span EN/UK, assembly, installed qualification and compact
bootstrap were **NOT_RUN**. The first-party evidence upload subsequently failed
because assembly had not created a wheel or qualification files. The separate
source-diagnostics upload succeeded: artifact `16382601167`, 18,124 bytes,
SHA256 `dbd45f9c7d7b2ea7d3a6430e6f0e56d427b52fb9496c6f0c76a022137164665a`.

`application-failed-job.log` retains the full original UTF-8 bytes and
`application-failed-*-api.json` retain the terminal run, jobs and artifact
responses. `application-failure-summary.json` is derived. The earlier native
director EN/UK success remains valid only for its separately recorded scope.
