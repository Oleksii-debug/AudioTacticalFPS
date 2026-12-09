# Public full CARR run f15: completed source scopes and retained bundle failure

**Overall result: FAILURE.** The original run is retained without a retry or status replacement.

- Source: `f15cba6f9eb2eb2d3b9f4a58c7b73cc559fd9495`, tree `7dc781d67aaf5526b6dc794e3ae0714a8d273114`.
- [Actual run 47264682033](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47264682033), number 1179.
- Integrated Windows job: `144812303190`; first failed step: **47**.
- Keyboard job `144812302803` and Linux job `144812303096` both completed successfully.
- The original run/job/artifact responses are in [terminal-api.json](terminal-api.json). Exact scope, hashes and counts are in [observation.json](observation.json).

## Completed test scopes

These are test execution counts, not a count of globally unique tests. Explicit groups can revisit a module.

| Actual scope | Module executions | Passed cases | Failed / skipped |
| --- | ---: | ---: | ---: |
| Windows strict source groups | 444 | 12,125 | 0 / 0 |
| Windows assistant whole-module gate | 129 | 5,711 | 0 / 0 |
| Windows keyboard gate | 10 | 302 | 0 / 0 |
| Linux strict source groups | 233 | 6,341 | 0 / 0 |
| Linux complete mixed-platform assistant modules | 5 | 751 | 0 / 0 |

The Windows assistant gate retains its 55 explicit platform deselections. Linux ran the five corresponding complete modules without deselections. The final Windows integrated source group alone passed 271 modules and 7,569 cases.

The earlier three-minute loopback aggregate timeout is a separate retained failure from run `47261873483`. In this f15 run the unchanged four modules completed successfully: 150 cases. This closes that specific timeout boundary; it does not make the present whole run successful.

## Exact bundle boundary

Steps 1 through 46 succeeded. Step 47 built and sealed the bundle, installed the production dependencies, completed pip check, ran native dependency checks under actual bundled Python 3.11.18, completed the application self-test, checked the no-output local-audio plan, and passed the installed OCR catalogue with real bundled-model preparation.

At `2026-12-04T05:24:50.6683121Z`, the next command reported:

```json
{"status":"FAIL","error":"An owned child input stream must be read-only.","nvda":"NOT_RUN"}
```

The command was the installed interpreter running `scripts/windows_installer_launchers_smoke.py --bundle <complete bundle> --local-model-helpers`.

The exact diagnostic source blob is `4ee09fa8562a77ebb6b3e38e2d6af55d65417660`. Its `_run_model_decline` supplies the default writable `TemporaryFile()` stream as the owned child's stdin. Exact `windows_job.py` blob `64953a31f6949c9f85ff5a2c6426f6126715e473` rejects writable stdin with the observed message. The error therefore identifies a diagnostic stream-admission mismatch before that consent-decline child starts; no runtime guard was weakened.

The remaining installed desktop and semantic exercises, final bundle re-verification and later installed source contracts were not reached. The standard-installer install/repair/uninstall step 48 was skipped. The workflow contains firewall cleanup, but this observation does not infer an independent final rule/profile readback from ordinary job post-steps.

## Original evidence

- [windows-integrated-original.log](windows-integrated-original.log): 5,073,968 UTF-8 bytes; SHA-256 `658c0afc3041368decd0bcfbc6b0ee6a56470e5a8704bc575dd53110b102d054`.
- [windows-keyboard-original.log](windows-keyboard-original.log): 197,581 UTF-8 bytes; SHA-256 `e4e47c0fd10146008ce7391e5af3e7f3e964dbdb03d75b803dc01ea4e96b62b1`.
- [linux-portable-original.log](linux-portable-original.log): 1,861,819 UTF-8 bytes; SHA-256 `56609e92904e517263322fc9d905917f0b0cf417a597e00d98f133ed1dc1740d`.

All three originals were persisted and read back byte-for-byte. Original integrated artifact `15812930271` is 852,700 bytes with server SHA-256 `81c10e6ec92766765a6923bc7cd16bd1697434edde9fde4a0f693c8532c00597`. Artifact identity here is metadata-only; no new ZIP extraction or member verification is claimed.

The separately accepted owner artifact remains bound to exact `e56b7926ee5c88a72066a96650868f100a14afbd`. This report neither rewrites that artifact nor claims private recipient execution, a new model qualification, or overall full CARR success.
