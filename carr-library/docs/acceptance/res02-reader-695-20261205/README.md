# DONE — exact RES-02 reader source qualification

Independent source review and execution for [PR #2434](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2434).

## Exact input and observed outcome

- Source: `5caa529ec3ad2c544bc255289ef8409f49b8913e`.
- Root tree: `98ba1f36e25438fedc4e963d80e75204c02eb1ec`; product tree: `b29c5568a22e3badf014909d1f771818fd645f44`.
- Linux CPython **3.12.16**, pytest **9.0.2**, repository-pinned defusedxml **0.7.1**.
- Actual execution: **2026-12-05 20:40:57–20:41:00 UTC**, **695 unique PASS / 0 FAIL / 0 ERROR / 0 SKIP**, exit 0, pytest duration 2.83 seconds.
- All eight complete changed test modules ran. Git checkout was clean before and after execution. No product file was edited.

| Whole module | PASS |
| --- | ---: |
| test_pronunciation_worker_contract | 65 |
| test_res02_spelling_protocol | 55 |
| test_speech_normalization | 302 |
| test_ukrainian_stress_integrity | 50 |
| test_utterance_boundaries | 128 |
| test_res02_fragment_admission | 41 |
| test_res08_overlay_intent | 28 |
| test_res02_braille_logical_lines | 26 |

## Independent review

Reviewed all 19 candidate paths: ten runtime files, eight regression modules and the Windows source workflow. No blocking defect found in this finite composition. Fragment and metadata inputs freeze before reentrant budget callbacks; literal overlap retains regex semantics and output limits; Ukrainian stress maps admitted insertions onto the original spelling; logical Braille lines retain cancellation, output limits and cleanup; an observed playback-settings change invalidates pending playback. Existing test assertions and the broader/native workflow selections remain.

## Complete original evidence

[original-evidence.zip](original-evidence.zip) contains the original log, complete JUnit, input/result records, machine-readable receipt, and the separately retained initial collection failure. Its nine members have no omitted testcases. Archive SHA256: `7f13bfbcb45dceb2952d35ab3986ce5d6f3032dbf93784da22947ec595d63edb`; bytes: **15436**. Per-file hashes and the exact command are in [receipt.json](receipt.json).

The first attempt ended in collection ERROR because this restored host lacked defusedxml. Its log/XML/input/result remain unchanged with the `reader695-missing-dependency` prefix. After installing the repository-pinned 0.7.1 into an isolated dependency directory, the complete eight-module invocation passed. The earlier failed collection is not relabelled as PASS.

## Scope

This closes the missing Linux **source** qualification for these 695 cases. It is not an installed-wheel, real-model linguistic quality, actual Liblouis, physical Braille, NVDA, Windows or final-product delivery result. The separate exact-candidate [Windows source/native run 47566031615](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47566031615) retains its own outcome.
