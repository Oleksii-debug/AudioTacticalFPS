# Final core/assistant receiving — actual Linux source proof

Tested source: `5a0bed295d974e22881183c7a3d09a2ee057e2df` (PR #2497).
Original runtime parent: `df7591b4bd3b3b554fc59b6c91542fbac2031f88`.
The baseline retains all seven received test postimages while restoring exactly the eight original runtime paths. Every other selected input is identical.

## Actual results

| Complete module | Original failed | Original passed | Corrected passed |
| --- | ---: | ---: | ---: |
| Strict plan JSON / clarification | 21 | 9 | 30 |
| Review display controls | 44 | 2 | 46 |
| Voice availability | 11 | 1 | 12 |
| Voice review metadata | 10 | 8 | 18 |
| Portable OmniVoice receipt | 10 | 43 | 53 |
| Streamed import CLI | 3 | 7 | 10 |
| HTTPS update receipts | 20 | 33 | 53 |
| **Total** | **119** | **103** | **222** |

The same 222 unique IDs occur in the same order. All 119 originally failed cases pass after receiving. No cases were skipped, deselected, xfailed or xpassed. The baseline HTTPS failures are the accepted new helper cases importing the absent receipt validator; the original 33 HTTPS cases pass separately. Their failure is retained, not relabelled as successful execution.

The unchanged strict `scripts/ci_check.py` runs six offline modules and the separately allowlisted HTTPS module with explicit numeric loopback. Baseline phase exits are 1/1; corrected exits are 0/0. Linux CPython 3.12.16 and pytest 9.0.2 were used. All 799 selected source, test, script and bootstrap inputs were sealed before/after, including all 544 application package files.

`acceptance.json` contains exact ordered IDs, module outcomes, phase commands/exits and original-log hashes. It is a derived receipt. The unchanged runner validates its original JUnit reports and then cleans its temporary directories, so retained evidence comprises the complete original verbose logs and execution receipts; original JUnit XML retention is not claimed.

## Original evidence

`original-execution.zip` is a new lossless archive of all 23 local evidence files, including all four full, unchanged original logs, phase start/result receipts, input manifests, before/after seals, environment record and the external execution wrapper. `archive-manifest.json` records every member's size and SHA-256. Every archive member was independently read back and checked against its original file after creation; CRC also passes.

Archive: 182,278 bytes, SHA-256 `dfcebafb57751706be0a0ba197bcb623451a1bb5eedefd7ff9b6a77a32282ee3`.

This qualification is source-only at the exact tested source. It does not claim Windows, installed-wheel, final-owner, NVDA or release acceptance. Subsequent receiving merge `f2caf365e6586d9272a439c2433dee4f0cf0ca5f` preserves all 15 PR postimages exactly by remote readback; that is source receiving evidence, not a new execution result.
