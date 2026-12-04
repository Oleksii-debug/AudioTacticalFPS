# Owned NVDA focus admission before the selected gesture

Status: immutable source/control candidate prepared for review. Source154 and the native successor have not executed. This is the separate diagnostic helper graph; the product src and bootstrap trees remain pinned and unchanged.

## Actual failure and original evidence

Run [47251379183](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47251379183), job 144767679894, executed b504 against 6fa. Source149, controller12 and prerequisite190 passed. Activation and bounded process capture succeeded, with 1,996 packets of 441 frames and 3,520,944 original PCM bytes. The first action failure was the selected say-all completion predicate; strict endpoint cleanup independently failed. All originals, including the complete primary and standalone WAV, are retained by docs-only commit `8a9eae1389c658065f5b906e8ed739ba642fa2e0`.

The actual key interval was QPC 2172864407–2172894652 at 10 MHz. Say-all queue/synth observations immediately afterward still had focus.owned=false. The first observation containing our owned edit was an ordinary queued focus announcement at sequence 17, QPC 2178010504; the explicit focus event was sequence 19, QPC 2178444812. Thus the keyboard action preceded NVDA's exact focus event by about 0.558 seconds, despite the caller's native/wx foreground predicate already being true. Later marker speech was ordinary focus speech, correctly refused by the selected-script predicate.

## Narrow correction

Product donor `6583ec3004143d215c15b65778f9629778914321` (tree `46788a2b2fd43f3c9cc1bd2a75fef2087a5e36e7`, parent 6fa) changes exactly the native caller and its binding test module. It requires an explicit post-baseline focus event from the exact owned NVDA process, bound to the caller PID, exact edit HWND, editable role, complete original text, and focused/read-only native states. A queued marker or native foreground alone cannot authorize the gesture. Later contrary focus observations invalidate an earlier match; observer errors, closure, or repeated startup cannot restore authority.

The same four-second focus wait requires both native foreground and NVDA's observed focus. The same sixteen-second action budget and ten-second synth completion wait remain. The polling loop checks its finite deadline after yielding, so a late GUI yield cannot turn a passed deadline into acceptance. The existing single keyboard protocol checks both focus observations before Insert and again before DownArrow. It retains its original unconditional release of the owned Insert key on any error. No second gesture, arbitrary delay, extra retry, or wider native budget is introduced.

Three bounded checks retain their original focus event, complete-prefix sequence number and caller QPC: focus_ready, before_modifier and before_command. After the observer and owned process family close, the caller re-admits each check against that exact original transcript prefix and checks the caller/NVDA QPC ordering around the single gesture. The separate native controller repeats that readmission before its unchanged full selected-script/synth/index/done/PCM validator. All selected execution-frame identity checks and acoustic interval requirements remain unchanged. The positive owned-family closure and exact endpoint absence requirements remain unchanged.

## Why the strict selected-script witness remains

The pinned official release tag `release-2026.3.2` resolves through annotated tag object `41a081d3b33c53ac4b3933d9a1ea36bd0ef799bb` to commit `4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42`. Its actual `script_sayAll` calls `readText(CARET, startedFromScript=True)` synchronously. The reader then invokes next/nextLine; its complete sentence is passed synchronously through speechWithoutPauses at the punctuation boundary. This supports retaining the existing complete execution-stack witness for this single complete sentence. No asynchronous stack inference or substituted callback identity is added.

- [Selected global command](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/globalCommands.py), Git blob `e3bb3088a95fd6501dc26f569fd996b1a0ae6a04`.
- [Script dispatch](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/scriptHandler.py), Git blob `8312112e9ea990eed21ace26e70f94a9db0a2b22`.
- [Say-all reader](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/sayAll.py), Git blob `e2836df9fb029228e17b57b08cd06f3ac6e7620b`.
- [Complete-phrase dispatch](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/speechWithoutPauses.py), Git blob `3c3b823931b4b04c70abe17bd4255e3e0b2a40eb`.

## Complete source scope and verification boundaries

All original 32 binding test methods and the full original module text are retained unchanged before the appended helper/five tests. The new tests exercise the shipped caller and actual existing key-release helper against explicit wx/native boundaries: delayed NVDA focus despite early native foreground, ordinary nonce queue without a focus event, exact identities/states and stale-focus invalidation, four-second refusal with zero keys, focus loss after modifier with release and no command, and closed-original prefix/QPC tampering refusal.

The six complete modules now contribute 26 + 27 + 27 + 24 + 37 + 13 = 154 unique methods. The compile scope remains the same 19 complete files. The native control suite remains 12 complete methods; the prerequisite suite remains 190. All source methods, module blobs, product identities and source/control receipt paths are pinned to the new source154 scope. No test execution is claimed in this candidate.

The proposed source/native branches are `verification/res02-process-focus-source-20261203` and `verification/res02-process-focus-native-20261203`. All 65 actual workflow trigger blocks are retained in review.json. The other 63 workflow blobs are identical to b504 and match neither literal; each proposal matches only its intended source or native workflow. No ref was created by this preparation. Native publication must follow independently verified source154 originals.

The separate cleanup residue remains unresolved. Incomplete session enumeration cannot establish exclusive service ownership, so this candidate neither stops AudioSrv/AudioEndpointBuilder nor changes cleanup timing or absence rules. Source tests, actual machine script binding, semantic listening, current product integration and finished-product acceptance remain distinct claims.
