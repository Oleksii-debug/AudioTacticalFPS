# Owned NVDA sampler interpreter correction — source evidence

Code: `1a1929182925b8860bc5d2f24980b53b108ca864`, sole parent `c2e4157569132d63ea52e7dfea85cb90912a421c`; root tree `497ce47bf5d8647688f745e5dfba9172c9bc011e`. Exact local tested equivalent: `d0595d1610845535d416818131fd0eed7f86da97`.

The standard-library-only Windows sampler now starts the current runtime's validated absolute regular base interpreter directly. The original exact owned PID, NVDA PID, endpoint, source hashes and read-only flags remain required. Bounded rejected reports are retained separately with their hash and failed binding field names, without accepted report fields or audio acceptance. No native route, gain, endpoint, PCM predicate or cleanup deadline is changed.

The actual c2 runner used CPython 3.11.9 and its normal Windows venv Scripts/python.exe. The independent review binds the original runner log/results and exact upstream 3.11.9 CPython launcher/getpath sources: the wrapper creates and waits for a separate interpreter process. This explains the likely identity failure. The original rejected payload was not retained, so the exact mismatching native field remains an inference, not a directly recorded observation.

## Executed qualification

- Complete source-owned workflow block: **427 PASS, 0 failures/errors/skips/expected failures/unexpected successes**, bare CPython 3.11.18, 3.109 seconds. The 14 whole product modules and external 33 cases are included in this total.
- All 31 original sampler test methods remain AST-identical. Six targeted regressions cover the Windows redirector seam, invalid/missing base interpreter, unchanged non-Windows route, rejected original bytes and exclusive retention.
- The new simulated-redirector regression was also executed against the original c2 helper and reproduced its compound identity refusal. This one expected old failure is retained separately and is explicitly portable source-mechanism evidence.
- The workflow's only change is the exact required total 421 to 427. Full published file bytes, tree, parent and inactive branch match the tested source.

The first extraction driver accidentally selected the earlier runtime-identity heredoc and failed at Python parsing before any test executed. Its original driver, log and record remain as `initial-block-extraction-error.*`; this is not a product test failure. The corrected driver is the exact contract-step heredoc from the published workflow.

## Scope

Native Windows execution and actual audible output of this donor: **NOT_RUN**. Original c2 run 47520486158 remains FAIL with zero PCM. Its ZIP artifact15933415814 is 2,110,938 bytes, SHA256 `1e843b3dd6284a8eebba0f4272b382ee5d87b1e26606fccf51dc6482a78ce818`; its original full log is 893,659 bytes, SHA256 `17951ebdef8f9c616b13741c08b7f6a67d305bfed86454b0ecbb4a6b33ea0758`. These originals are retained independently and are not republished here.

Receive this donor through the existing native author's single composed successor, together with the separate exact button-provider-name correction. Recollect the final count. No active native, owner or installed consumer ref was moved by this work.
