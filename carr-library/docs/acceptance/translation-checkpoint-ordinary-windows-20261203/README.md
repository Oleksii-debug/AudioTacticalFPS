# Translation checkpoint ordinary Windows regression — DONE

The exact two-file product `a1bbc9613aa5587544a5038feded8b6cacaab4e9` completed the ordinary Windows source gate [47123156283](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47123156283), job `144312251451`, under physical CPython 3.11.18. It is a child of the observed `8d4c3306f4c7ad88ae25a8a1287d65b260753cf5` source.

Both complete modules passed: **14 offline validation regressions and all 38 unchanged numeric-loopback Qwen cases, 52 passed, zero failed or skipped**. The unchanged ordinary `ci_check.py` kept its 120-second faulthandler diagnostic and 600-second owned-process deadline. No profiler, model, retry, fixture shortening or changed assertion was used. The full product source identity was equal before and after the run.

The original checkpoint/reopen/structured-export case took **62.96 seconds**; the whole Qwen pytest module took **72.49 seconds** (73.38 seconds including ordinary controller settlement). The earlier recorded ordinary run took 108.06 seconds for that case and 118.81 seconds for its module. These are separate CI observations, not a controlled same-host benchmark. The previous instrumented profile remains separate evidence.

The production change reuses a request fingerprint only for an identical builtin string inside one fresh validation call. It retains the complete ordered duplicate hash tuple and validates every stored receipt at its exact part index. New tests establish per-call freshness, changed profile/language/protocol/prompt/chunk refusal, corrupt retained receipt refusal, duplicate ordering and typed admission before caller-defined hash/equality hooks.

The original full job log and exact JSON payload printed by the completed run are retained beside the independent readback receipt. This closes the bounded Windows source regression. Installed application, full current composition, real translation quality, model inference and native NVDA are not qualified by this gate.
