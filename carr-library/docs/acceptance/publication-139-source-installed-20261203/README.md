# Publication: complete source and installed tests on Windows and Linux

Status: **DONE for the four selected publication suites only.** Actual run [47102519062](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47102519062) succeeded on both operating systems at exact source `32c45a22df69a12a4e9367b2415d36252ad03e42`, tree `4f9db72fc606c6b12b26f2c6884a7dde0f7b3fa0`. The separate diagnostic workflow is `ff235197e57f096d5e43251f6e02f3ead8306dbc`.

| Complete module | Source Linux | Installed Linux | Source Windows | Installed Windows |
| --- | ---: | ---: | ---: | ---: |
| dialogue_range_cancel | 18 | 18 | 18 | 18 |
| dialogue_pcm_binding | 34 | 34 | 34 | 34 |
| publication_timeline | 67 | 67 | 67 | 67 |
| publication_verify_boundary | 20 | 20 | 20 | 20 |
| Total | 139 | 139 | 139 | 139 |

Every route has zero failures, zero skips and pytest exit zero. These are 139 selected cases executed in four OS/mode routes, not 556 independent cases. Both hosts actually used CPython 3.11.18; Windows used the hash-pinned standalone physical prefix. Each installed route admitted the fresh first-party wheel and verified 469 installed Python files against that wheel, with imports in site-packages. All 3462 tracked source files remained unchanged before and after the work.

The complete original job-log text and its UTF-8 hashes are retained beside `acceptance.json`. The strict runner consumed and removed temporary JUnit XML; this checkpoint does not reconstruct those files. GitHub artifact IDs, sizes and reported archive digests are recorded. Those ZIPs have not been independently downloaded and rehashed in this checkpoint.

This acceptance uses declared core dependencies and validates cancellation, PCM binding, timeline and publication boundaries. It does not claim a full 55-dependency Windows package, GUI/NVDA interaction, full installer, model inference, external FFmpeg or audio listening acceptance. No production or test bytes are changed by this evidence checkpoint.
