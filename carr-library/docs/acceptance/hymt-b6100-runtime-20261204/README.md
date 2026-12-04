# Observed original b6100 Windows CPU runtime

This is a runtime-only observation, not model or product admission.

- Workflow source: `4f50e24b0a5d820cfa0a1e77e200f7400233e4be`.
- Checked helper source: `89e28d6345d4a886191938395229da568b2f8891`, tree `0f9e835ba2a34bb37522a0cb3cd85a35f005e802`.
- Actual run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244403137
- Actual job: `144743765331`, ordinary hosted Windows 2022, CPython 3.11.9 control.
- Official release: https://github.com/ggml-org/llama.cpp/releases/tag/b6100
- Original release/asset IDs: `237937696` / `279888446`.
- Original archive: 14,492,758 bytes; SHA256 `131a55fa81969165bbfef15a7f95466655b6ae4b201a088ee316b52074c60bd2`.
- All ten strict inert input contracts passed with zero failures, errors or skips.
- Complete inventory: 36 ordinary original files, 38,621,455 expanded bytes; all unchanged after execution.
- Original `llama-cli.exe --version` and `llama-server.exe --version` both exited 0 and reported `6100 (65c797c4)`; both loaded the original haswell CPU backend and completed owned-family cleanup.
- No model was acquired or executed. No inference quality, installed-product compatibility, Authenticode or standalone redistribution qualification is inferred.

The four original complete inline records are retained byte-for-byte, including their original line endings. Their length and SHA256 were independently recomputed from the decoded job log. `runtime-lock.json` is a derived exact member inventory for a later reviewed trial; its status remains `OBSERVED_RUNTIME_ONLY` and `product_admission=false`.

## Original record identity

| Original record | Bytes | SHA256 |
| --- | ---: | --- |
| source.json | 1100 | 180d5070676508158c78595ef0d92619a8d589fba01095b89b8ac225a2e39034 |
| contracts.txt | 1412 | 15b56fbc4f3a0ce772362fabe0d07fab30cc4b0bc7cdfb0f65774758df99bde6 |
| archive-inventory.json | 21592 | ab47bda88cc949364179452cb9033dad4a10ac98b5ddab5d2350f4e66ab9be17 |
| runtime-report.json | 24816 | 53ce4d343531c2feecbc02bbbc4edde2b182677663565abed26699559f695669 |

The complete successful job log has 114523 UTF-8 bytes and SHA256 `059ac5eeaa5bd89e9cb0ceb769e97475cd6db9750789604ac1800b66fbbfe147`.

## Dependency boundary

The exact passive PE import lists are in the original reports. The ZIP includes libomp140.x86_64.dll and libcurl-x64.dll. It imports Windows UCRT/OS libraries and external MSVCP140.dll, MSVCP140_CODECVT_IDS.dll and VCRUNTIME140.dll; the OpenMP library additionally imports VCRUNTIME140_1.dll. The gate retained hashes of the unchanged control-Python VC files when present and permitted only the extracted directory, System32 and that control directory in PATH. It did not measure the final loaded path of every system VC dependency. A future portable model trial must bind its existing separately reviewed VC supplement instead of treating this successful hosted execution as independent standalone closure proof.

The ZIP contains four dependency notice files whose exact hashes are inventoried; the llama.cpp source MIT license remains a separate original source license, not an invented member of this ZIP.

## Earlier failed source gate

Run `47244109903`, job `144742667535`, failed one of ten source cases before runtime acquisition. Windows ZipInfo normalized the synthetic backslash fixture to an ordinary slash name before serialization. The accepted test-only child now writes the forbidden spelling into the original local and central ZIP headers and keeps the strict refusal. The original failed job is retained unchanged. No runtime result was obtained in that earlier run.
