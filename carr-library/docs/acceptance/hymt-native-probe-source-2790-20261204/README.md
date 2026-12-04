# HyMT native qualifier source evidence

The exact candidate source at `2790f6d9020aaf615b058fa58939cbfab778b0ac` passed all 40 cases on the original Ubuntu 24.04 / CPython 3.11.18 and Windows 2022 / CPython 3.11.9 hosts. Workflow run [47257698435](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47257698435) completed with zero failed or skipped cases and pytest exit 0 on both hosts. Windows also parsed the exact PowerShell phase wrapper without executing it.

The tests exercise actual bounded files, complete input identities, real harmless owned CPython children and cleanup. Tokenizer, provenance and socket records in source tests are explicitly synthetic. They do not establish a running llama server, loaded model, installed package, translation quality or model admission.

The eight per-host files are the complete original UTF-8 diagnostic bytes printed by the job, including their original line endings. Their sizes and SHA-256 values were recomputed independently before retention and are recorded in `record.json`. The workflow kept the qualification allowlist empty; no package or model acquisition occurred.
