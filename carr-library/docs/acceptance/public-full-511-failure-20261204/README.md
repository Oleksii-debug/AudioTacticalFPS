# Public full CARR run 511: retained Unicode diagnostic failure

**Overall result: FAILURE.** All original logs and terminal metadata are retained; no whole-run success is inferred from completed earlier scopes.

- Source `51164ddbee55094bfd581e9a740bdb9c99d42f4f`, tree `de8771627c4d1c23dbe04e2abe7e8ee42d6153b5`.
- [Actual run 47274848013](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47274848013), number 1182.
- Integrated Windows job `144846003600` failed at step 47. Keyboard `144846004037` and Linux `144846004019` succeeded.
- [observation.json](observation.json) contains the original exception, completed-scope reports, exact hashes and limitations.
- [terminal-api.json](terminal-api.json) retains the normalized original run/job/artifact responses.

## Actual source results

| Scope | Module executions | PASS cases | FAIL / SKIP |
| --- | ---: | ---: | ---: |
| Windows strict source groups | 444 | 12,125 | 0 / 0 |
| Windows assistant whole-module gate | 129 | 5,711 | 0 / 0 |
| Windows keyboard | 10 | 302 | 0 / 0 |
| Linux strict source groups | 233 | 6,341 | 0 / 0 |
| Linux complete mixed assistant modules | 5 | 751 | 0 / 0 |

Every strict summary reconciles to its original rows. These are execution counts, not globally unique test counts. Windows retained the same 55 explicit platform deselections; Linux ran the five complete mixed modules without deselections. Windows step 44 alone passed 271 modules / 7,569 cases.

## Prior stdin defect: actually corrected

At `2026-12-04T06:34:31.4598963Z`, the corrected launcher probe reported **6 checks PASS**, including both actual installed Qwen CMD consent-decline routes. Its report states `local_model_helpers: DECLINE_CHECKED` and `model_inference: NOT_RUN`.

The exact corrected probe blob is `92559bf3e5496eb41ac7fb117276f6a49ba60d18`. The original stdin failure in run `47264682033` remains retained separately; it is not reclassified.

## New failure and reached bundle boundary

Steps 1 through 46 succeeded. Step 47 built and sealed the bundle, completed offline production installation, pip check, native dependency checks under bundled Python 3.11.18, the application self-test, the no-output audio plan and the installed OCR catalogue.

After the 6-check launcher result, the installed desktop reported 23 checks PASS. Subsequent retained native reports include narration (51), queue (12), preview (12), fragments (9), editing/modal operations (29), and the installed SAPI-to-PCM reading workflow (35). The SAPI receipt does not claim physical playback, word alignment or language quality.

The next installed document-conversion probe failed at `2026-12-04T06:35:43.8935810Z` while printing a Ukrainian button label:

```text
windows_document_conversion_smoke.py
chooser -> press -> check line 43: print('PASS:', label, flush=True)
runtime/Lib/encodings/cp1252.py line 19
UnicodeEncodeError: 'charmap' codec can't encode characters in position 23-30
```

Exact diagnostic source blob: `cef0ecaa644eb5f573523eed970354896001df47`. The installed command uses `-I -B` without explicit `-X utf8`; despite the job's PYTHONUTF8 setting, the actual isolated-process traceback selects cp1252.

The enabled-state check reached the native Ukrainian button, but diagnostic printing failed before dispatching that action. This does not establish a failed application conversion, and the complete Ukrainian workflow is not claimed to have passed. Its English portion had run before this boundary.

Later installed semantic exercises, final complete-bundle re-verification and later installed source contracts were not reached. Standard-installer install/repair/uninstall step 48 was skipped. Evidence upload succeeded. Final firewall rule/profile readback is not independently claimed from generic post-job cleanup.

## Original evidence

- [windows-integrated-original.log](windows-integrated-original.log): 5,301,263 UTF-8 bytes; SHA-256 `c64867ed0287e05e40c2be75cbe4246ef8c7b0550ef103513578d64b599ca2a5`.
- [windows-keyboard-original.log](windows-keyboard-original.log): 198,889 UTF-8 bytes; SHA-256 `0f4f1a84bf29a1c4289871d08627c86d02c5d288d7d8a6b5104de4503dbee6eb`.
- [linux-portable-original.log](linux-portable-original.log): 1,861,063 UTF-8 bytes; SHA-256 `ea51ccc6aeebd9109cc7f4ed0c3d6afe26ba23ff00861b191d521c22e58dfe1d`.

All originals were persisted and read back byte-for-byte. Integrated artifact `15815209027` is 905,225 bytes, server SHA-256 `ad7a51990717ad6cd918118c306c4ca4f5144baa3b71b0105d4c9ed781969a28`. Artifact identity here is metadata-only; no new ZIP member verification is claimed.

The accepted owner artifact remains bound to exact `e56b7926ee5c88a72066a96650868f100a14afbd`. No owner artifact rewrite, private recipient execution, new model qualification, runtime edit, branch/ref change or retry was performed by this observer.
