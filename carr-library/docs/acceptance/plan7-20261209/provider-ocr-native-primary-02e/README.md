# Current common candidate: independent OCR primary review

Status: **DONE for the bounded current OCR native acceptance scope.** Whole Plan 7 election remains with its existing release/control record; this evidence commit does not change it.

The original Windows EN and UK jobs in [run 48356398720](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48356398720) executed commit `02e3e830cd7efaa2677f0e7910cf9d400432ccb0`, product source tree `a094c948d9354675c4d192a889132d9d907fc84d`. Both jobs, both native application exits, and both owned NVDA exits passed. This review only read the original artifacts and immutable source. It launched no application, provider, model or workflow.

| Original evidence | EN | UK |
|---|---|---|
| Job | 148490684059 | 148490683490 |
| Artifact | 16311406702 | 16311152411 |
| ZIP bytes | 17,201,612 | 17,209,238 |
| ZIP SHA256 | e233be9b33243e15faf98668662955a6c0a7303104324e5ad9b71a16d5ff69d6 | a65abc73dfcce3f69acc880c6bbc6d869bb7983ff4569e55f6f009f55c4e4f46 |
| Actual OCR duration / existing limit | 49.813 / 165 seconds | 56.297 / 165 seconds |
| Rehashed OCR PCM packets | 4,966 | 5,613 |

Each complete route retains 1,405 checks, 232 original checks, 1,229 native keyboard records and 56 actual speech assertions. The OCR phase retains 329 semantic checks plus two existing host capture checks, and 263 actual native key actions. The five branches are rights refusal, final data refusal, ordinary output FileDialog Escape, separately approved nonempty output, and separately approved empty output.

The reviewer independently checked ZIP digests and every CRC; all 304 loaded product-module hashes against the exact public source, bootstrap and scripts trees; the unchanged accepted OCR helper; all eight fresh generated-to-synth disclosure pairs in each original NVDA feed; the complete 13-line final consent; the actual owned output Escape; two exact numeric-loopback requests with the authored 76-byte PNG; canonical profile/request fingerprints; exact raw JSON and separate 64-byte/zero-byte UTF-8 derivatives; each OCR WAV/PCM hash, every packet digest and sample statistics; and normal owned cleanup. No network or process launch was attempted after immutable source intake.

## Scope and reproducibility

`02e-ocr-primary-review.json` is the complete machine-readable result. `02e-public-source-binding.json` retains the public Git commit/tree records. `primary-source-02e/` contains the exact already-public executed OCR, host and causal-observer postimages; these copies are evidence, not replacements in the runnable tests tree.

Run the retained standard-library verifier with the two original ZIPs named `en.zip` and `uk.zip`, an existing repository checkout containing immutable commit `49e9056c8cc982f03068cb3b9b17fed579e90edc`, and a separate output JSON path:

```sh
python -I -B verify_02e_ocr_primary.py /path/to/original-zips /path/to/repository /path/to/review.json
```

The verifier first proves that the older checkout's immutable product, bootstrap and capture-script trees equal the public executed 02e trees. It reads Git objects, not mutable working source, then blocks network and subprocess use for the artifact audit.

The temporary library's full history, review and ledger files are **not archived in these native ZIPs**. Exact root/output/published destination, full approval, ledger completion, and retained raw/artifact binding were checked by the executed immutable OCR oracle (`580a709e4ed88838aefd904a76534290330e9077`, blob `890869235a2caf6c5a337766f1717af4017a1caa`). The primary retains its passed assertions, identities, request and result digests. This review does not claim an independent reconstruction of absent history files.

The acceptance concerns controlled numeric-loopback behavior and actual native interface use. Real vendor execution, recognition quality, application installation, physical human keyboard use, manual listening and process-specific acoustic identity are not claimed. The actual owned endpoint capture and NVDA causal event evidence remain separately described in the receipt.

## Historical failures remain failures

The earlier `ba9f0e7d8aa2115efd4f289bf8fe98a0f663a5be` [run 48352684984](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48352684984) failed before OCR at the original core's missing fresh automatic completion speech. EN artifact `16308023540` has SHA256 `ce63853a1074a6373f0de650ed26d4ee989bbe4deddb001f03a9e82de8dccb02`; UK artifact `16307673868` has SHA256 `c4011205a5036ace6208cef2525b20eecdef1aebd009517ee3ac2664a041f677`. That run remains FAIL and its OCR phase remains NOT_RUN, including its separately failed NVDA retirement.

The current host uses the accepted owned NativeReadAll completion observer within the original 12-second bound. This proves explicit keyboard-readable completion, not automatic announcement. The superseded 20-second proposal was not received. Earlier source-preflight harness failure, the historical 49-case checkpoint and the final 52-case OCR source gate remain separately preserved under `../provider-ocr-native-source/`; this primary review does not relabel or replace them.
