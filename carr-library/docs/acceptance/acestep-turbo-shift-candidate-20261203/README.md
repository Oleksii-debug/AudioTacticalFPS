# ACE turbo timestep profile: source-only candidate

## Status and scope

This candidate selects the documented recommended timestep profile for the exact already admitted name `acestep-v15-turbo`. It has not been executed or qualified natively. It does not establish a cure for the observed quiet output.

The worker now passes `shift=3.0` for that exact name and explicitly keeps `shift=1.0` for the existing base and SFT profiles. Admission still accepts only `acestep-v15-(turbo|base|sft)`; no model name, checkpoint, runtime, dependency or model-manifest authority is added.

Prompt, seed, eight-step turbo default, explicit step selection, duration, batch size, no-LM behavior, normalization, dtype, device, conversion, cancellation, time/memory/disk limits and audio oracles are unchanged.

## Exact primary source

All references use official ACE-Music/ACE-Step-1.5 revision `ca1e85fe9430179831e6bc6be790c332190a3866`, already pinned by the retained component. No later upstream source was imported.

- [Inference guide](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/INFERENCE.md), Git blob `76fa0cc727261cfa4061c32cc9d1b3a824272895`: the turbo section distinguishes the base/SFT defaults. Guidance is corrected automatically; shift passes through unchanged. It recommends explicit shift 3 for turbo, repeated in Example 4 and the turbo best-practice section.
- [GenerationParams configuration](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/inference.py), Git blob `dc11604c94b2751baaa1650ff28975ce706240c9`: the public dataclass defaults to shift 1 and passes it into generation.
- [Turbo implementation](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/models/turbo/modeling_acestep_v15_turbo.py), Git blob `013217ac1978b8a44c160df682997dc15f78238c`: its sampler default is shift 3, and the variable-step schedule applies the requested shift. Shifts 1, 2 and 3 are accepted.
- [Model tutorial](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/Tutorial.md), Git blob `8cdef731aed1fc0fa41b21b8374235d5c949ff92`: default turbo was jointly distilled at shifts 1, 2 and 3. Thus shift 1 is supported. This change selects the recommendation; it does not relabel shift 1 as invalid.

The original checkpoint remains revision `19671f406d603126926c1b7e2adc169acbcade22` from `ACE-Music/Ace-Step1.5/acestep-v15-turbo`. No checkpoint bytes change.

## Actual baseline evidence

[Run 47212496426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47212496426) at diagnostic `d6bfef5adefb5fcb49e809aa336a95c3276261f5` completed the read-only observer successfully. Complete original source, loading, conditioning, eight-step and audio receipts are retained at evidence commit `adf08c120ac5849b840db0cd0b32c747578061af`.

That run observed guidance 1, shift 1, eight uniformly spaced timesteps, intended nonempty text conditioning and progressive convergence toward the original silence latent. Final latent SHA256 was `50691e775f914ba06d4c17890a41c7f6f4158628440890d230d5d37b27c0427e`; PCM peak remained 9. The earlier failed observer run is retained separately.

These observations establish the existing dispatch. They do not prove that shift 3 fixes silence or produces usable music. A separately reviewed native comparison remains necessary.

## Checkpoint identity and regression scope

For turbo only, `acestep_timestep_shift: 3.0` becomes part of the existing render-settings digest. A previous turbo checkpoint lacks this field and is refused by the existing score-identity gate, preserving its state and audio. Base/SFT settings digests stay unchanged. New turbo checkpoints remain reusable.

The new module contains seven cases:

- Three real isolated subprocesses execute the production worker against explicit inert upstream protocol doubles. They capture complete GenerationParams/GenerationConfig dispatch for turbo/base/SFT, verify other arguments and seed/thread initialization, and exercise the original PCM receipt path. No model or musical-inference result is claimed.
- Four actual-file checkpoint cases retain real manifest, state and PCM bytes. They prove old-turbo refusal before generation/assembly, new-turbo reuse and unchanged base/SFT reuse. Complete manifest verification stays active; only explicitly inert native boundaries are replaced.

Local compilation and all seven new cases are **NOT_RUN** because the executor is unavailable. This candidate creates no branch or heavy workflow trigger. Listening, music quality and distribution remain unqualified.
