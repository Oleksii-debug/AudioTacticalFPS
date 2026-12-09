# Actual Qwen corpus: application PASS, translation quality NOT_PASS

[Run 47060104286](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47060104286), job 144093176737, finished successfully. Its diagnostic source was `ef1539b9847b812a84c30269c926474c632182c7`; the actual application source remained separately pinned to `aed97772a227c4b3132bde36b2f9b37557f462da`. The source gates passed 38 adapter/preservation cases and 5 controller-import cases. The real controller reported `APPLICATION_PROBES_PASS`.

The same pinned Qwen2.5-7B-Instruct Q4_K_M model and llama.cpp b6000 processed the unchanged 32 English-to-Ukrainian and 32 Ukrainian-to-English cases. Two preliminary Q023/Q032 cases are retained separately. Every source string was matched to the immutable corpus; every reported source and output SHA256 in the 64 main rows was recomputed and matched. The raw outputs have not been repaired or replaced.

## Observed quality result

The complete AI row review records 11 definite meaning errors in English-to-Ukrainian and 5 in Ukrainian-to-English, with separate uncertainty and language-editing fields. These are observations on this small public corpus, not a general accuracy estimate or a professional human qualification.

Concrete failures include:

- EN→UK Q004 replaces a broken spring and the spring season with a different sentence about summer.
- EN→UK Q018 turns physical damping into delay.
- EN→UK Q027 turns the narrator into «Наркотик».
- EN→UK Q032 produces mixed-script «Potім».
- UK→EN Q004 changes spring to fall.
- UK→EN Q028 changes construction cranes to faucets.
- UK→EN Q029 changes cranes into crane flies.

This model/prompt profile is **NOT_PASS** for the intended translation-quality requirement. Successful HTTP, source preservation, durable reopening and owned-process settlement do not establish linguistic adequacy.

## Retained evidence

`original-job.log` preserves the complete decoded original log. `public-pairs.jsonl` contains the original JSON payloads for all 64 frozen pairs; `preflight-pairs.jsonl` distinguishes the two initial probes. `ai-row-review.json` examines every main row against its actual source and the corpus's semantic checklist. The reference translations are examples, not exact-match oracles. `acceptance.json` binds the sources, model/runtime identities, hashes and limitations.

The 230,171-byte artifact 15708800036 has GitHub-reported SHA256 `b900ec772844477d4d7d50b4c28c1749590372df218e75e496867ef9a1adea1a`; an independent ZIP-byte readback remains unavailable. This does not prevent inspection of the 64 actual answers printed in the original log. No model, source, prompt or output has been changed by this documentation checkpoint. A corrective experiment must retain this original result and the complete frozen corpus.
