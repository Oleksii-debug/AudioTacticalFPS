# Hy-MT3 public96 standalone Windows diagnostic

This candidate evaluates one explicitly different local translation model after the retained Qwen and HPLT outputs failed semantic review. It does not change an application adapter, preset, setup lock or default translator.

## Immutable inputs

- Model: official `tencent/Hy-MT3-1.8B-GGUF`, revision `02969629feae5b30a9c084179517a5de188f8862`, `Hy-MT3-1.8B-Q8_0.gguf`; 1,908,528,448 bytes; SHA-256 `03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8`.
- Native runtime: official llama.cpp b12774, source `171527522610996f5f0acf12334e185156ca8f44`; Windows CPU x64 ZIP 25,288,075 bytes; SHA-256 `44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836`.
- Original96 corpus: Git blob `37b49bbec798f46afac4f82ccbf482b88bb3c2c3`; 55,741 UTF-8 bytes; SHA-256 `fd9a38663fd671b240f606bba54e192ff633ede17a1d8052da71e4ae3bd0ea39`. The original64 and previous16 holdout cases remain unchanged; the additional16 were frozen before this model produced any output. Each direction has48 cases.
- `primary-pins.json` and `input-independent-review.json` retain the actual independent primary-source and input reviews. They are not inference/quality evidence.

The same job first retrieves the official model API response and original README.md/LICENSE.txt at the exact revision. It verifies revision, weight metadata, each notice's actual byte length and Git blob ID; it then retains the original bytes and their measured SHA-256 values. No unobserved notice hash is invented.

## Execution

The job obtains the repository's exact physical Windows x64 CPython3.11.18 prefix, without application installation, ML packages or pip dependencies. Three scripts are compiled and all23 complete source-contract methods must pass before any model download. A real child process must report exactly its native owner's PID and physical interpreter prefix.

The ordinary source-owned Windows Job implementation owns the one llama-server process. The controller selects two CPUs, verifies a six-GiB Job committed-memory limit immediately after launch and before requests, admits actual available memory/disk, retains bounded original stdout/stderr, and enforces whole-server and per-request deadlines. It requires the exact PID to own the fixed numeric loopback listener. Native/model files remain held through execution and are rehashed afterward.

The native client is numeric-loopback-only. This diagnostic does not claim an OS network sandbox. Only fixed public assets and the frozen public corpus are used.

The official single-user instruction uses the full target language and two line breaks before the untouched source. There is no system message or reference/checklist text in any model request. The actual model chat template renders that message, its actual tokenizer admits the complete prompt plus the fixed4,096-token output budget inside8,192 context tokens, and those exact token IDs go to native completion.

Fixed seed20261203 and published numeric settings are used for every case: temperature0.7, top-p0.6, top-k20 and repetition penalty1.05. The explicit sampler chain applies repetition penalties, temperature, top-k, then top-p, avoiding hidden min-p or other default filters; repeat history covers the admitted context. There are no retries, edited answers, per-case tuning, model substitutions or reference-based generation constraints.

## Evidence and boundaries

All96 original requests, native responses, raw translations, sources/references, hashes and timings are retained. Completion requires the known b12774 response shape, actual requested generation settings, exact prompt token count, EOS and no truncation. Invalid native completions remain in the original evidence and prevent runtime PASS.

Runtime completion never promotes linguistic quality: its receipt remains `linguistic_quality=NOT_REVIEWED`, `application_integration=NOT_RUN` and `installed_product=NOT_RUN`. Every actual pair must be reviewed for meaning before a separate application integration is accepted. Correct paraphrases do not need to equal the reference literally.

Only bounded textual evidence is uploaded by this public workflow. Model weights and native runtime payloads remain outside the artifact directory. Earlier Qwen/HPLT outputs and their failed semantic reviews are preserved unchanged.

At source freeze, the new23 contracts and native96 execution are **NOT_RUN**. Read-only source review is recorded separately from execution.
