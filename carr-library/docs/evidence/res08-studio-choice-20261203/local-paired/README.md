# RES-08 explicit Studio choice: paired source proof

The exact current-product baseline `36e79f4dcb85f42d1cb47403865206146844b31b` reproduces two concrete failures: a pending Play A dispatches highlighted B, and a pending chapter A seeks frame 5600 instead of 1600. The baseline driver requires exactly these two assertion failures, with no setup errors or skips. Its `REPRODUCED` verdict is not product acceptance.

The composed fix `151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1` passes all nine complete required modules: **252 passed, zero failed, zero skipped**, including all 26 new handler/request/worker cases. The unchanged repository strict runner executes every module under its offline policy and native child-family owner. Source identities were clean before and after both phases; the application distribution was absent.

The production fix captures the original recording/segment and requested device. Highlight changes retain that request; queue, source, device mapping, player, project, segment mapping, or playback-session replacement refuses stale dispatch. One-shot ownership prevents replay after Stop/close, supersession, timeout or synchronous/reentrant completion. Existing source-byte validation and the quiet-output gate remain active. The underlying player and saved-queue implementation are unchanged.

## Exact execution

The actual local control was `7731664fd7adc24e12c7a1bbc4a0acc01ba38923`, running Python 3.12.16 on Linux with the separately recorded third-party runtime. Each phase retains the exact invocation, process result, raw log and source identity. Baseline JUnit is retained. Fixed per-module counts come from the unchanged strict runner's actual JUnit verdicts and are also in the raw log.

Final control `231eea844da56e7be38753b9ac85619b6ecad019` adds only explicit `-X utf8` flags for isolated Windows diagnostic output. Its Python/YAML were actually parsed; the 252/2 runtime evidence remains attributed to the previously executed control. The paired source commits and all test bytes are unchanged. Windows source CI and native audio acceptance remain **NOT_RUN** at creation of this evidence.

This gate uses actual Studio handlers, `_MediaRequest`, source verification and PCM workers with a controlled in-process output device. It is not a native speaker, hearing or accessibility qualification. No application was built or installed, and no model or audio runtime was acquired.
