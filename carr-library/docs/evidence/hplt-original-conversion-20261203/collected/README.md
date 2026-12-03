# Exact collected HPLT conversion diagnostics

Read-only collector `a2177dd54d9dcb19bdfa0391cb7b0828bbffae39` completed successfully in [run 47114380007](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47114380007), job 144281315907. It downloaded and hashed the exact original 22,361-byte ZIP, verified all members' CRC and the six selected members' independent primary-log sizes and SHA-256 digests, and re-observed the original run attempt before and after collection.

The original conversion failed in `res09_hplt_models.array_header` at the fixed numeric/config dtype allowlist. Its exit code was 1 after 1.64 seconds, with the actual child family settled. The original exception was `ValueError: Only fixed numeric tensors and raw config bytes are allowed.` The failing member and descriptor were not printed, so their exact values remain unobserved here.

All six original UTF-8 payloads are retained byte-for-byte, including Windows CRLF and empty stdout. The primary collector log and its exact JSON-framed strings are also retained. No converter, model or application was rerun; no source or model pins changed. The original source 28 and control 6 passes remain scoped to the original dd4 run, and model inference/quality remain unqualified.
