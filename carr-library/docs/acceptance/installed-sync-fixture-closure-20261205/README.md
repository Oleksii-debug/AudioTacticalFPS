# Installed sync fixture closure — exact source and original results

Code: **43507deecc167e404c49fd7007dfb5110007fec8**, sole parent **0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba**, root tree **10d77c526f4781ad6ac20ac45acf3b0f83d55b0a**. The complete remote file, commit parent/tree, single-path diff and inactive branch were read back. This is the exact tree of local tested **8e2f22bdd3cf9553620f95fa8aad4887eb169cd1**. The source-runtime tree remains 844b4002d2b2d32429fd44e3085baed34bde3077; the project subtree changes honestly from c5ff864c to 8c3bd083 because the validation helper is inside carr-library.

## Correction

Only `carr-library/scripts/installed_sync_probe.py` changes. Its explicit staging tuple now also copies these four existing files from the exact checkout:

- `tests/__init__.py`
- `tests/storage/__init__.py`
- `tests/storage/test_incremental_media_cancellation.py`
- `tests/ui/test_portable_sync.py`

The first fixture imports only the already staged `tests/audio/test_res12_media_graph.py`. The UI helper has no further test-fixture imports. No application source or whole helper-test directories are staged. All three original fixture entries remain. Removing the four new tuple constants makes the entire original module AST identical; the comment is the only other text change. Exact final helper: 3,745 bytes, blob f690c50fd3f1adb8ffeb2da81816b8907f79f467, SHA256 bffcfe93b68e3239f4ea405b721fbc54243cdfed5afe5183d8eeec6c177d3bf4.

The isolated `-I -B` execution, installed 489-file identity check, environment scrub, offline policy, whole-sync selector, exact platform partition, no-skip/error/failure checks and 480-second timeout are unchanged. Helper suites are imported only for fixtures and are not collected.

## Original failure and actual qualification

The original exact ec590 CARR sync run 47526149168 / job 145693027202 and the current 0cc successor run 47528112847 / job 145699083219 both failed before installed tests ran: 398 collected, 15 reviewed POSIX deselections, 383 selected and one collection error, `ModuleNotFoundError: No module named tests`. Both original logs and the originalec590 artifact remain in this evidence.

A fresh physical-copy Python 3.11.18 environment installed the original ordinary 9ef wheel directly with `pip install --no-index --no-deps --ignore-installed`. Its SHA256 is 362c87df8dd9ab8300b49fc81d8e7f29475b07fd9e88968564ddd7a4a559806d. The wheel's original 9ef runtime source tree equals 0cc's exact runtime source tree; no wheel was rebuilt or repackaged. The direct original helper reproduced the same 398-plus-collection-error failure after all 489 installed Python bytes passed identity verification. An earlier incomplete sparse-checkout invocation was correctly refused for missing bootstrap source; its original output is retained separately.

The first corrected full Linux CLI collected 408 and passed the ten newly importable media-cancellation cases. It then produced seven pending-binding failures and reached the unchanged 480-second deadline. **That run remains FAIL.** The original failed batch records a 60-second wait for shared resources; a bounded single-case diagnostic retained its `attention` failure after 60.41 seconds. The saved policy requires 1 GiB document disk + 512 MiB parser scratch + 256 MiB reserve on the same volume: 1,879,048,192 bytes. Observed `/tmp` free capacity was 1,376,112,640 bytes. No policy, timeout, resource request or assertion was changed.

The same complete direct helper, same wheel and same installed environment were then run with only `TMPDIR` set to the new owned separate-volume `/carr-sync-6aa3a863b8cc/tmp`, starting with 5,225,701,376 free bytes:

```text
TMPDIR=/carr-sync-6aa3a863b8cc/tmp
/workspace/scratch/6aa3a863b8cc/sync-staging-evidence/installed-env/bin/python -I -B /workspace/scratch/6aa3a863b8cc/sync-staging-fix/carr-library/scripts/installed_sync_probe.py
```

**Actual result: 408 PASS, 0 FAIL, 0 ERROR, 0 SKIP, 0 DESELECTED; 19 whole sync modules; all 489 installed Python files match source.** Pytest 56.58 seconds, full CLI 57.63 seconds, exit 0 under the original 480-second limit. The final direct helper reports PASS and no unexpected skips. A read-only watcher retained the original XML/platform outputs from this same execution before normal temporary cleanup; it executed no additional test.

All 408 XML case identities are distinct and exactly equal the original Windows source sync subset 393 plus its 15 explicitly reviewed POSIX cases. The original source workflow also selected UI/storage modules, so its 648 total is not an installed-sync count. The original XML's 408 cases have no adverse child elements. The whole POSIX partition and policy SHA 611c5cb8 remain exact. Windows installed 393 on a corrected integration head is a separate execution and is not claimed here.

## Evidence and limits

`manifest.json` binds every original member in `original-evidence.tar.xz`. It includes original CI logs/artifact, the old-helper reproduction, the inadequate-capacity run, bounded diagnostic, retained failing batch/policy, successful full CLI/JUnit/platform reports, exact node-union proof, fixture-closure and immutable-tree proofs, and independent source/commit reviews. Logs are original bytes, not rewritten summaries. No result is transferred between heads or platforms.

The completed reproducible dependency environment and the successful owned temporary tree were reclaimed after all their processes finished. Original wheel, source worktree, all logs and receipts remain retained. Canonical S/O, PR and consumer refs were not moved by this publication; no native producer or consumer was started. This finite Linux installed-helper scope is DONE. Corrected Windows sibling execution and final owner/original-wheel acceptance keep their own actual states.
