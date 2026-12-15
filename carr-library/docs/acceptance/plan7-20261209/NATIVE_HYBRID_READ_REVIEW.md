# Provider-plan completed-result native read correction — 9 December 2026

## Decision

The two-file helper/test correction is source-qualified and independently reviewed. The corrected native journey remains **NOT_RUN**. The original EN/UK native failures remain **FAIL**, and the later history, cancellation, no-charge and restored-process phases are not accepted from that failed run.

Ready donor: [db6f179b175867e546815104f757ef3a4535d32b](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/db6f179b175867e546815104f757ef3a4535d32b), tree `53f7dcece6a674b587900fd3211917169775433f`, sole parent `5a47d3e39098a8b96e0a7fc753b1dfc31b6f5cb7`. Both published files were read back byte-for-byte. This is an unreferenced donor commit; no branch, PR, workflow or native execution was created.

The common owner received the exact donor in [#3682 comment7557155576](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3682#issuecomment-7557155576) and [#3635 comment7557156104](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3635#issuecomment-7557156104). Those same comments include root400f's independent full-diff PASS and direct the owner to receive only these two deltas on the elected policy/jobs source before its single next native qualification.

## Original primary evidence

Original source is `5a47d3e39098a8b96e0a7fc753b1dfc31b6f5cb7`, tree `afa0c8824239d1f00dbad381b60c84d8106a426a`, run [48338242523](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48338242523).

| Locale | Native job | Original artifact | ZIP bytes | ZIP SHA-256 |
|---|---:|---:|---:|---|
| EN | 148425149516 | 16301084023 | 2,423,346 | `6f4d88f5812d0022d42352d30994ff3d9f38adbe52ff2d2fe7f14e726a52eecb` |
| UK | 148425148986 | 16300919630 | 2,409,228 | `88e8931de30ae05dbfe0dbfd95ac3fe2378579cbdcf8a774c4b2d6972564f679` |

Both complete original ZIPs were independently downloaded and matched the primary artifact size/digest. Both original job logs and retained result/transcript bytes were read. Both execute the actual native journey after source preflight, reach 151 checks and 35 native input events, observe two controlled local-wire responses, and then time out at `Actual NVDA speech: whole HYBRID result`. Only two consent speech assertions were completed; the terminal initial journey requires eight, followed by three in the restored process.

EN transcript: 161 rows, SHA-256 `5265f722c7a309776c1c6f7609fd54583876eacead0497f965aba68cc9c621e9`. The last product-focused synthesized record is sequence156, NVDA PID3716 / product PID6140, with the earlier running-plan text.

UK transcript: 153 rows, SHA-256 `0eae81356d7edf0d0445ef575b9304d85b426800f12c46524ea1d962509f7919`. The last product-focused synthesized record is sequence148, NVDA PID6936 / product PID2896, with the corresponding earlier running-plan text.

Both records use actual `synth_speech` from eSpeak. The subsequent foreign terminal focus appears only during failure cleanup and is not acceptance evidence. The artifact scenario hash `97affe27381b1d5fea29332dfd5f8b73080ddc9bcc1f5c592de406590f34ec17` matches the exact original jobs helper; its existing underlying native harness hash is `fd1b7f3d45e1ccfab1c794c7bb821427141f8eeb3e7a5f04aaf450194f77bea9`.

## Established observation defects and bounded correction

The original helper waits until both output paths exist and the frame is idle, then calls SetFocus on the status edit that already received focus while the plan began. The retained transcript contains its earlier value and no input requesting another complete read. The correction first requires the **exact completed product value**, then keeps that same control focused, takes a fresh transcript sequence mark, sends ordinary owned Ctrl+A and verifies the entire selected value before requiring actual speech. A missing or incorrect completed product value still fails; the old failure record did not capture that final value and is not retrospectively relabelled as successful product presentation.

The old predicate additionally expected literal `2/2` inside synthesized speech. The pinned NVDA revision `4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42` defines `/` as [English slash](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/locale/en/symbols.dic) and [Ukrainian слеш](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/locale/uk/symbols.dic) at the existing some-symbol level. Both original consent transcripts already show these replacements. The correction requires the exact two-count spoken phrase, the completed outcome and the history sentence. It does not remove either count or accept a generic success word.

The real existing harness still requires a fresh sequence, `synth_speech`, the owned NVDA PID, eSpeak and the owned product's focus. No production file, workflow, request budget, deadline, consent decision, later scenario phase or final 8+3 speech count was changed.

## Source qualification and independent review

The existing strict runner executed the full updated `tests/ui/test_provider_jobs_native.py`: **36 PASS, zero FAIL/SKIP**. This comprises the unchanged 18 receipt relationship contracts and 18 focused EN/UK cases. The new cases require rereading the already-focused complete value; reject a running or partial status, partial native selection, stale speech, either wrong number, generated-only speech and a foreign product focus. They are source contracts with synthetic events, not native evidence.

Command: `python -B scripts/ci_check.py tests/ui/test_provider_jobs_native.py`. Primary log SHA-256: `4d09cedb23ed4d64693395898b65225c2d09bae385a483d386e1ac1a67a487ee`. All seven prepared source/helper files were rehashed unchanged after execution. An earlier isolated verification setup attempt lacked the unchanged `windows_job.py` dependency and stopped before running tests; its original failure log is retained. Receiving that exact5a helper dependency allowed the completed source verification.

Root400f independently inspected the full two-file delta without rerunning the 36 cases and accepted its scope: exact completed value, focus, fresh mark, real owned input, exact full selection, both language-correct spoken counts, completed/history content and all unchanged later phases. No native PASS was inferred.

| Changed path | Git blob | SHA-256 |
|---|---|---|
| `carr-library/tests/ui/native_provider_jobs_smoke.py` | `e6dc5326cac2b36323aa7461be412b45e6c7a490` | `4d87d5083c05e274ee2306ba034db7a1fd86cfb1bc280ef82c10b7ec69adcd17` |
| `carr-library/tests/ui/test_provider_jobs_native.py` | `53a681657964e773287ebb619d74f5b25ca2f371` | `efc30cce6f944c0f44a1de1707ecc4b150ae84d91c0eec71984994fa19ece28d` |

The patch has SHA-256 `ce08402b77a9be5aea9195ec7b201731756be827f83de67223e9a26c55c4a8b7`. Machine-readable primary diagnosis is retained in `native-hybrid-diagnosis.json`, SHA-256 `70738643d47c8550be9bcbbeeb4296147cd4c96fe961e4f6cb099bd63a583873`. The complete ZIPs, original failure, successful source log and seven-file source map remain beside this report.

The next required action is the existing common owner's normal receive and native qualification on its elected source. This helper correction establishes neither live-vendor/model quality nor overall Plan7 completion.
