# 871 automatic UK crash journey — preserved preparation failure

**Actual result: FAIL in environment preparation; product crash/recovery and owned NVDA journey NOT_RUN.**

Exact source `8710291d583b01e19e932bf595026760e2c329ca`, [run 48366879995, UK job 148528128530](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48366879995/job/148528128530).

The complete original 249,912-byte job log has SHA256 `a7f19ea6072ff700daa023df36d1451b1cb9941cca6ccf51e74a2e91d0699335`. The first failure at **17:54:09 UTC** is `subprocess.TimeoutExpired`: Windows PowerShell's `Get-CimInstance Win32_Process` query for the three NVDA executable names exceeded its existing **15-second** bound. The wrapper consequently reported `Owned portable NVDA preparation failed.`

The exact immutable source shows that this was the **first** `require_no_nvda()` call, before `prepare_from_distribution()`. The query result was never established. This report does not infer a pre-existing NVDA instance or a specific underlying host cause.

| Actual stage | Outcome |
|---|---|
| Exact-source and dependency admission | SUCCESS |
| Receipt/origin contracts | 467 PASS; zero failures/skips |
| Signed WDK tool, signed audio installation and endpoint topology | SUCCESS |
| Official portable NVDA preparation | FAIL: process-enumeration timeout |
| Plan 7 protocol/recovery admission suites | SKIPPED |
| Actual ordinary application, owned death and restored provider route | SKIPPED / NOT_RUN |
| Removal of owned temporary audio endpoint | SUCCESS |
| Final exact-source/native receipt requirement | FAIL consequentially |
| Retention of original diagnostics | SUCCESS |

The final receipt assertion correctly rejects the failed preparation and skipped execution outcomes before it reads any native report. It is not evidence of a second failure inside the product. Owned `ROOT\MEDIA\0000` removal completed successfully.

The uploaded original artifact is `16314853526`, **53,184 bytes**, SHA256 `6c71ebffbb0314d5d8e605f4085fa14027c8d26ff203cfd8bcbea424d608dab7`; its metadata agrees with the primary upload log. This narrow review did not redownload or replay its archive.

Earlier accepted UK C execution and the independently established source-scoped carry remain their original evidence. **This attempt must remain FAIL / native NOT_RUN; it must never be reported as a successful 871 UK journey.** No product regression is demonstrated by this pre-execution observation. No retry, patch, workflow or new gate was performed.

Detailed source/step identities and original traceback: `871-uk-crash-preparation-failure.json`.
