# RES-15 D17-B — installed-suite composition checkpoint

Observed: 2026-12-14T15:43Z. Receiver: PR #2204, current HEAD `45d5af1d9804bacbc4a3dead9b5384a6faf4c8aa`. This is an integration checkpoint, not D17-B acceptance and not D17-C authorization.

## Candidate lanes

### #4355 — installed publication-origin regression

- Base receiver: `45d5af1d9804bacbc4a3dead9b5384a6faf4c8aa`.
- Candidate HEAD: `e7715df95573bee7525f01229034e732d83c7314`.
- Changed paths:
  - `carr-library/tests/packaging/test_res14_exclusive_publication_process.py`: base `fc9519ecd8c69aff2b0d27796a9ed6c9382b06f1` → candidate `d2d732002dbc47ec289ea033e00e1bf811d23d15`.
  - `.github/workflows/resonance-product-completion.yml`: base `64e5a601d6f33ee0f50df813a5b40ce83bd4e90f` → candidate `7146f873efae4c9709b0e67701886e32f85cb148`.
- The test now resolves `file_publication.py` from the verified installed `carr_library` package when present, and passes that exact path to both competing subprocesses and the retry. Source mode retains the checkout path.
- Product run [49321549959](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321549959) is QUEUED; Ubuntu job `151765940802`, Windows job `151765941246`. No installed PASS.

### #4356 — typed local transport fixture regressions

- Base receiver: `45d5af1d9804bacbc4a3dead9b5384a6faf4c8aa`.
- Candidate HEAD: `51b6a0f1067819058903be645dc1407577f690b9`.
- Production `carr_library/providers.py` is unchanged: base/candidate blob `c78efe7668d80581ea5c4491f9e0d740464e38a1`.
- Changed test paths:
  - `carr-library/tests/assistant/test_res09_local_header_budget.py`: `6cf52c02cff4ea6e6dbb25afdbbe4e4b49cdad77` → `d70324489aa51a3246140f248e76cdd27557dea6`.
  - `carr-library/tests/e2e/test_res06_local_llm_wait.py`: `43be96c8e71d16bde7becfad1f57418742352f16` → `600d0b14b74e064fdb478bbe3fe93f9b1aee663d`.
- Fixture profiles now provide the mandatory typed capability tuples: `('translation',)` for translation adapters and `('llm',)` for the OpenAI-compatible local LLM. No production provider policy was weakened.
- A bounded exact-fragment replay reports 52/52 PASS, but is not repository pytest or Windows CI.
- Exact source runs [49321784903](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321784903), [49321784489](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321784489), and [49321784622](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/49321784622) are QUEUED.

## Installed-suite gap

The current receiver `PRODUCT_REQUIRED_SUITES` does not include either #4356 test path. #4355 adds only `tests/packaging/test_res14_exclusive_publication_process.py`. Therefore:
- #4355's product run cannot establish installed-package execution of the #4356 regressions.
- #4356's three source-only runs cannot establish installed-package execution.
- A source PASS and the 52/52 fragment replay do not satisfy D17-B.

## Required safe composition

1. Keep #4355 and #4356 frozen while their exact-head natural runs are pending/queued. Do not rerun or merge early.
2. After all exact #4356 source runs terminate PASS and #4355's product run is inspected on both OSes, create one fresh receiver composition based on then-current #2204 HEAD.
3. Preserve every existing `PRODUCT_REQUIRED_SUITES` entry and add all three paths:
   - `tests/packaging/test_res14_exclusive_publication_process.py`
   - `tests/assistant/test_res09_local_header_budget.py`
   - `tests/e2e/test_res06_local_llm_wait.py`
4. Run the exact full Windows/Linux Source+Installed product gate on that composite SHA. Inspect installed import origin, selected test IDs, JUnit and artifacts for both OSes.
5. Promote D17-B only after the installed suite and the separately required private/local transport receipts are accepted. D17-C remains blocked until D17-B and explicit final-package authorization.

**Current result:** the required tests and source changes exist as candidates, but the installed-suite selector is incomplete. No D17-B/D17-C CEU promotion.
