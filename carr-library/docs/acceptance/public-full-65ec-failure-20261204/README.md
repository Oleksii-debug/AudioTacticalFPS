# Public full 65ec: retained installed failure and outer timeout

**Overall result: FAILURE.** This packet preserves the original run and its completed scopes. An installed diarization test emitted an `F` before the 60-minute step limit interrupted the still-running bulk session. The failed assertion is not available in the retained output, and the standard installer did not run.

## Exact execution

- Repository: `Oleksii-debug/AudioTacticalFPS`
- Source: `65ec843fea6818857064a5a8d48ab76b8fa6b8c9`
- Tree: `8df4647d593d0371a2eda129a722b483ada5fc15`
- Workflow: `.github/workflows/carr-windows.yml`, blob `5cd3d59729d53a8add3331685c83c392478b6da8`
- Workflow SHA-256: `1b9539319851f9433ffedd56b27c0c9f60374837bc4423a9992fc8838e6731f6`
- [Run 47312156486](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47312156486), number 1186, workflow 431790676.
- Terminal metadata observed at 2026-12-04 12:04:23 UTC. The source's separate targeted 107-case run had already succeeded; that result does not make this full run successful.

| Job | Actual terminal result | Original |
|---|---|---|
| Windows integrated desktop, 144969953186 | FAILURE, step 47; standard-installer step 48 skipped | integrated-original.log |
| Windows native commands and draft recovery, 144969952585 | SUCCESS, all 22 actual steps | keyboard-original.log |
| Linux portable boundaries, 144969952973 | SUCCESS, all 13 actual steps | linux-original.log |

## Completed test scopes

The counts below describe executed scopes; they are not a deduplicated count of unique tests across repeated modes.

| Scope | Actual result |
|---|---|
| Windows source strict groups | 444 complete module results, 12,125 passed, zero failed/skipped |
| Windows assistant source group | 129 complete modules, 5,711 passed, zero failed/skipped; 55 explicit platform deselections |
| Whole academic-library source module | 107 passed, zero failed/skipped, owned duration 33.72 seconds |
| Installed local translation/Qwen/setup contracts | 3 complete modules, 133 passed, zero failed/skipped |
| Installed default-locale embedded fixtures | 5 passed, zero failed/skipped; reported cp1252 and UTF-8 mode 0 |
| Installed encrypted-transfer scope | 383 passed, zero failed/skipped; 15 explicit platform deselections |
| Windows keyboard job | 10 complete modules, 302 passed, zero failed/skipped |
| Linux strict groups | 233 complete modules, 6,341 passed, zero failed/skipped |
| Linux assistant scope | 5 complete modules, 751 passed, zero failed/skipped/deselected |
| Installed bulk session | 6,610 collected; **no complete result accepted** |

All strict source rows and summaries, the assistant selection policy, installed reports, and their line references are retained in `observation.json` and the exact originals. The installed isolated guard verified 474 declared first-party Python files against this source before the recorded installed suites. Native/UI report scopes remain as originally printed, including their NVDA, physical-device, real-model and external-service limitations; the packet does not turn simulated transports into real model or external-service acceptance.

## Two distinct observed failures

At **11:27:51.2908173 UTC**, original line 35074 contains:

```text
tests\test_transcription_diarization.py ........F....................... [ 23%]
```

The exact installed node, assertion, and traceback are **NOT_ESTABLISHED**. Source ordering can suggest a candidate, but it is not used as the installed failure identity. The complete bulk-output scan found one `F`, no `E`, and no skip/xfail/xpass marker. Its 6,531 printed dots are partial observations and are excluded from accepted PASS counts.

At **12:03:32.1492624 UTC**, original line 35307 records GitHub's explicit 60-minute timeout for step 47. This is an outer step timeout. The bulk was a single installed `pytest.main` invocation, not a `ci_check` 600-second per-module timeout. Its session began at 11:13:43.1289182 UTC and collected 6,610 cases. The final emitted row was `tests/ingest/test_worker_publication_boundary.py` at 98% at 12:03:24.0775693 UTC. It did not emit a final pytest summary, JUnit verdict, exit status or required-node acceptance.

The earlier source workflow completed at 11:01:54.9014118 UTC. Step 45 verified the approved local model by 11:02:05.8011810 UTC; the launcher step began at 11:02:05.8694540 UTC. Step 47 began at 11:03:31.0092915 UTC. `timing.json` retains exact stage references, the fixed bulk command/body and all 230 module-output timestamps. Its inter-output intervals are not presented as per-case measurements.

## Bundle integrity and unexecuted boundaries

The first five full bundle seals actually passed:

1. After the installed native/runtime work: 11:07:53.7689621 UTC.
2. After test dependencies: 11:07:58.4289857 UTC.
3. After the five embedded fixtures: 11:08:04.2244163 UTC.
4. After installed loopback/setup contracts: 11:10:24.2444212 UTC.
5. Immediately before installed bulk: 11:13:33.4744806 UTC.

The sixth post-bulk seal, post-bulk DLL provenance, final tested-wheel reconstruction proof and standard-installer build/install/repair/uninstall are **NOT_RUN**. The earlier seals establish their actual checkpoints, not the state after the interrupted bulk.

## Original artifact readback

[Integrated artifact 15838218315](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47312156486/artifacts/15838218315) was downloaded after terminal completion and independently checked:

- ZIP: 943,433 bytes; SHA-256 `8baf7216e76f58a97cc3a27304980cf4ed297ebcfd2911bca90568c424c44913`.
- 412 members; total uncompressed bytes 6,266,108.
- Every member CRC and SHA-256 was checked. The complete inventory is `artifact-readback.json`.
- `full-bundle-workflows.txt` is retained byte-for-byte as `installed-bulk-original.txt`: 25,619 bytes, SHA-256 `275d19985172325573a06745162179d16ed4937abb2e216b54be0f214c521180`.
- The artifact contains no `full-bundle-workflows.xml`, no bulk failure traceback/end summary, and no pytest cache. All 130 XML files that do exist describe earlier completed scopes and have no failure/error test cases.
- `failure-diagnostic-preservation.json` records these exact presence/absence observations. No diagnostic was invented to fill the missing traceback.

The full integrated original is 5,554,588 UTF-8 bytes, SHA-256 `f401220b313b151878981b7b721e216cafbaefb497442dfcd9a1ca1c0f91cb9c`. Every original in this packet was published as an immutable Git blob and independently read back byte-for-byte. This evidence work performed no tests, model inference, workflow rerun, ref change, threshold change, or source mutation.
