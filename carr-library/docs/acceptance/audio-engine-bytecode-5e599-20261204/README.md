# Audio-engine synthetic-child bytecode observation

Actual run: [47358365042](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47358365042), job 145128878429, attempt 1. The job completed successfully on 2026-12-04 at 14:55:45 UTC.

Both immutable source checkouts execute the same two whole test modules: 34 engine-boundary cases and 59 engine cases. The original source is `5e599f41a8ce7bd9b8ca997284d551260103497c`; the treatment source is `17c3b5ccaf85fe89aee45d829d9103d0c2a39046`. Their only differences are twelve explicit `-B` tokens in synthetic Python child argument vectors. Assertions, production code, FFmpeg, SAPI requirements and process ownership remain unchanged.

| Observation | Original fixtures | Twelve-token treatment |
|---|---:|---:|
| Collected / passed | 93 / 93 | 93 / 93 |
| Failures / errors / skips | 0 / 0 / 0 | 0 / 0 / 0 |
| Original owned families settled | 30 | 30 |
| Direct observed Python launches with `-B` | 0 of 16 | 16 of 16 |
| Original runtime files before / after | 4,019 / 4,019 | 4,019 / 4,019 |
| Existing runtime files changed | 47 cache files | 0 |
| Runtime files added / removed | 0 / 0 | 0 / 0 |

Each arm has its own fresh stock CPython 3.11.18 runtime from the same original f317 archive. The venv and test dependencies remain outside that sealed runtime. The parent uses the original focused `-I -B -X utf8` flags and `PYTHONDONTWRITEBYTECODE=1`. Isolated synthetic children in the original fixtures ignore that environment variable. The treatment's explicit child `-B` suppresses their bytecode writes.

All five full inventory observations were independently reconstructed from the bounded raw records. The original archive, both pre-execution inventories and the treatment's post-execution inventory are byte-identical: 619,403 bytes, SHA256 `ebf6360e68dba486145c6a7d98bf4203dc098d382b02f18133631685e467d6c3`. The original arm changes only 47 existing standard-library cache files. In particular, `_weakrefset.cpython-311.pyc` changes from 13,199 to 13,171 bytes; its timestamp header changes to match the unchanged source timestamp. The treatment preserves the original header and all original runtime bytes.

The fixture mechanism is established by this controlled original-versus-treatment run. It does not identify the exact historical writer in the earlier full producer. That producer's failed post-installed seal remains a failure, and a new complete installed cohort and bundle seal remain separate requirements.

## Retained originals

`job.log` is the full original job log: 5,576,831 bytes, SHA256 `2f623ea9bab54d312925d2fa47509e61474ec2c309c3a4fae8cca3fcfd082817`.

`originals/` contains all 31 emitted original files, totaling 4,027,757 bytes. Each base64 chunk and complete file was checked against its original declared byte length and SHA256 before retention. Empty original streams remain empty. JUnit, actual stdout/stderr, complete before/after inventories and cache headers remain available without a summary-only substitute.

The GitHub artifact metadata is retained separately. Artifact 15854265567 is 4,036,767 bytes with API digest `b0b9701194852a86adbb10733953651423a0189769f1d2db9f4b722f5631693f`; its ZIP has not been independently downloaded or extracted here. No runtime, models or generated audio are published by this evidence checkpoint.

This closes only the bounded synthetic-fixture bytecode scope. It does not confer installer, neural model, musical quality or final product acceptance.
