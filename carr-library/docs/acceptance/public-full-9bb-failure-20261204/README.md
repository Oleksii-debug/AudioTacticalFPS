# Public full CARR run 1184 — retained failure

The GitHub run and integrated Windows job finished **FAILURE**. This record preserves the completed scopes and the first failure; it is not an overall qualification or a release approval.

## Exact identities

- Repository: `Oleksii-debug/AudioTacticalFPS`.
- Source: `9bb2f02a974b165ce907636ef8ae188201046875`.
- Tree: `cf03b3c5841308ffca90e4e4883711090fe2c13a`.
- Workflow: `.github/workflows/carr-windows.yml`, Git blob `8a603e29820dd844a7c91d3345f95b4696c25ddd`.
- Workflow SHA256: `d95cce777d73f9c9e190cf35aace9cb4fc243c3b20f48c7cd5049ef24837b8a5`.
- [Original run 47285069956](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47285069956), run number1184.
- Integrated job144879659777: FAILURE at step47.
- Keyboard job144879660112: SUCCESS.
- Linux job144879660292: SUCCESS.

The terminal API snapshot was observed at 2026-12-04 07:59:01 UTC. The original normalized API fields are in [terminal-api.json](terminal-api.json); no missing timing fields were invented.

## First failure and completed boundary

At 07:57:33.6138980Z, `complete bundle/install_windows.py:344` refused:

```text
ValueError: bundle checksum failed: runtime/Lib/__pycache__/copyreg.cpython-311.pyc
```

This was the workflow's **pre-bulk sealed-runtime recheck**, line1191, invoked through the bundled physical interpreter with `-I -B`. It follows installed preliminary tests and precedes the larger installed bulk workflow suite.

A complete post-native seal had passed at07:53:26.1905764Z, including the manifest and runtime SBOM. Between that successful seal and the refusal, the workflow installed its test-only pytest/reportlab dependencies, ran the five embedded-interpreter fixtures, completed three installed loopback/setup modules, and completed the installed encrypted-sync probe. The last completed report, at07:57:31.8929007Z, recorded383 passed sync cases and15 explicitly selected-out POSIX cases.

These originals establish that the sealed bytecode member differed at the second check. They do **not** identify the process that wrote it or establish the changed bytecode's contents. The integrity guard remains in force. No deletion, resealing, runtime exception, assertion weakening or rerun was performed for this record.

## Actual completed test scopes

Counts below are executed result counts within their named scopes, not a deduplicated union.

| Scope | Complete modules/results | Passed cases | Explicit platform deselections |
|---|---:|---:|---:|
| Integrated source strict groups |444 |12,125 |0 |
| Integrated assistant source modules |129 |5,711 |55 |
| Installed local adapter, Qwen adapter and model-setup modules |3 |133 (60+38+35) |0 |
| Installed embedded-interpreter selected fixtures |5 selected cases |5 |0 |
| Installed encrypted-sync probe |One complete probe |383 |15 |
| Windows keyboard and draft-recovery strict modules |10 |302 |0 |
| Linux portable strict modules |233 |6,341 |0 |
| Linux complete mixed-platform assistant modules |5 |751 |0 |

All listed executed scopes reported zero failures and zero skips. Their exact strict summaries, original line positions, assistant platform selections and completed native-report scopes are retained in [observation.json](observation.json). Every strict summary was reconciled against its actual PASS/JUnit result rows.

## Source, fresh bundle and installed checks

The actual build recorded57 wheel records. Its pre-install sealed metadata bound the current source and tree, application-wheel SHA256 `712ca9ccfb51cde6c5b4973e26fc9127bcf82b73c2ac267dd9b3038cf828b14c`, and complete-manifest SHA256 `659917560000046c3745d42ec42002920feed92ef892ffcf96a252311e5f8593`. Production installation used the bundled physical CPython3.11.18 and completed in a fresh `.venv` during the existing runtime-egress-blocked workflow phase.

Four actual installed identity observations subsequently verified **474 declared Python files** against the exact source checkout. This is an installed application identity claim, not a final whole-bundle seal.

The previously corrected six CMD checks passed, including the two explicit local-model helper declines. The installed desktop report passed23 checks. The English/Ukrainian document-conversion workflow passed65 checks, four actual conversions and two saved/reopened reading projects. It preserved original inputs and refused a changed converted result. Other completed installed native/UI/OCR/audio reports remain individually scoped in the original log and observation.

Physical audio output was reported unavailable by Windows. Native UI fixtures do not imply actual NVDA, physical playback or linguistic acceptance. Translation UI reports explicitly used synthetic provider responses; they do not replace the separately retained Hy model and installed-flow evidence.

## Not reached

The remaining installed bulk suite, its final strict acceptance, the post-bulk complete seal and final tested-bundle handoff promotion were not reached. Step48, standard installer install/repair/uninstall, was skipped. The earlier owner artifact remains a separate unchanged result; this failed run does not qualify a new whole-core delivery.

## Original evidence

The three original decoded logs were retained byte-for-byte and independently fetched back from their Git blobs. Their exact lengths and SHA256 values are in both JSON records:

- [integrated-original.log](integrated-original.log):5,506,380 UTF-8 bytes.
- [keyboard-original.log](keyboard-original.log):199,019 UTF-8 bytes.
- [linux-original.log](linux-original.log):1,868,643 UTF-8 bytes.

The API reports integrated artifact15820531912, size937,721 bytes, digest `ccd35a247bfab72cc67af1db46afb65eaffc1ea42ce626e5ec814a3355096597`. All three original artifact metadata records are preserved. Their ZIP payloads were not downloaded or decoded for this retention.

Earlier e56 timeout, f15 writable-stdin and511 Unicode-output failures remain preserved under their original identities. This failure record changes no code, branch, workflow activation, publisher or private-recipient acceptance.
