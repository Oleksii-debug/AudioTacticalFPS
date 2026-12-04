# ACE original-initializer checkpoint value evidence

The actual Windows run [47235301654](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47235301654), job [144712708133](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47235301654/job/144712708133), completed successfully at 2026-12-04 00:46:48 UTC on diagnostic `d976064204450fbc839d16dcb9caa2f958e5fcdf`.

## Exact result and scope

All **677 DiT and 310 text-encoder persistent tensors** matched the independently read, fixed original checkpoint values after exact finite BF16-to-FP32 bit widening. Every logical tensor name and shape matched, every value block matched, and both complete checkpoint hashes and loaded tensor storage/state were checked again. This run used the original 7,874-byte production initializer prefix; it did not call GenerationParams or generate audio. The original owned child returned zero and cleanup completed.

The complete raw reports are preserved under `raw/loaded-values/`. The initializer child report is 4,679 bytes, SHA-256 `60c882ba9285b6ac54b640332f7e9af20b19d65b527cebe24f9f447d80b79d48`. DiT is 342,275 bytes, SHA-256 `6e9845e705ee79862b792d61855061bcd3f1823e40133b13c5ef8ad43338a00a`. Text is 153,872 bytes, SHA-256 `e6867628663790a21fd774b60f689a01312dce7719c4ac5ca8c908ea58e46c06`.

The original initializer loaded CPU float32, SDPA, no compilation, no quantization, and no offload. The actual loaded DiT class was the fixed upstream turbo source `013217ac1978b8a44c160df682997dc15f78238c`; the text class was the fixed Transformers Qwen3Model source `81b16c4ee6b6eb30acc531bf8cddd31d07065ac1`. Actual six-program Windows egress rules, three enabled ActiveStore profiles, running MpsSvc, two WinError 10013 socket observations, and owned-rule cleanup were retained before and after this load-only experiment.

## What this resolves

The persistent DiT and text weights loaded by this exact original initializer are correct. The prior shift-1 and shift-3 generations remain quiet; this experiment provides no musical-quality acceptance and is not a new generation. Subsequent conditioning, diffusion behavior, and derived nonpersistent buffers remain outside this value proof. No production allowlist, model bytes, worker settings, or quality threshold changed.

## Retention fidelity

All 23 bounded inline records were recovered from the original job log. Complete raw JSON and text files whose original length and SHA-256 matched are stored without serialization changes. Two text displays were not a complete byte-identical source file; their original retention envelopes remain under `retention/` with their original full-file size/hash and bounded displayed text. `acceptance.json` distinguishes these scopes and lists every stored byte count and digest. No model weights or generated audio are included.
