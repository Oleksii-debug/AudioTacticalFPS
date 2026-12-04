# Exact empty queued continuation for the selected NVDA reader

## Prepared source and concrete failure

Source `023ae371d42e5ea43ffcec931ff1a79437132387`, tree `e2dda9a10a95d67e5042f36e1e1aab3a6214bd26`, changes exactly the pure evidence helper and its binding test module relative to `3ed7236ae010bca135618e339266a57a6138cb45`. Application src and bootstrap remain `9207fb96499aad93f979c244e86d41a4e3c56dd0` and `f0122ae5349f55ccf39137ca85961e230bfc2212`.

The actual predecessor run 47261827016, job 144802869920, attempt 1, remains FAIL. Its complete originals are preserved in `a6bc9b6dd943397a77e62994fd94cfea52b11716`, tree `0944d054d60b7d364b5b38c25e08fa2174e40593`, under `carr-library/docs/evidence/process-marshal-native-20261203/run-47261827016/`.

The original first failure is `EvidenceError: Other text/phoneme/callback speech intervened in the bound interval.` The selected queue is row 13, its synthesizer row 14, final index row 18, and done row 19. Original row 16 is `kind=queued`, literal `text=[]`, `redacted_text=false`, and exactly one line CallbackCommand equal to the already validated row 13 command. It has the same reader token 1304236020400, explicit cpython-marshal-v2 identity, and nested digest `1db4195bbf7ec847549d92f59b8c7010d4a8c6246e3efc2c76352419a845bf85`. Row 17 is the already-supported same-reader stop callback.

The predecessor directly observed CPython 3.13.17 and equal ready/active/stopped code-content hashes for all five selected functions. The current blocker is the empty continuation record. This candidate does not reclassify that failed run.

## Narrow consumer change

After the complete existing selected queue validation, the binder retains the exact selected callback dictionary and passes it to `control_only`.

The new path requires all of the following together: queued kind; an actual empty list for text; redacted_text exactly False; an actual one-element command list containing an actual dictionary; and full dictionary equality with that already validated selected callback. Its type, selected-line role, concrete reader token, explicit v2 tag and exact digest remain required. Dictionary equality includes every additional field; a role-only or digest-only match is insufficient.

The existing control/stop body remains byte-identical below this new path. Calling it without the explicit selected callback retains its old behavior. There is no new admission for synthesizer records, whitespace strings, mixed command sequences, foreign owners, changed/missing identity fields, phonemes, audible text or unadmitted callbacks. No observer producer, keyboard/focus logic, synth/index/done ordering, code-content comparison, packet verification, process ownership or cleanup policy changes.

## Exact upstream mechanism

All referenced NVDA files are pinned to release commit `4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42`:

| Path | Git blob | Relevant behavior |
| --- | --- | --- |
| source/speech/sayAll.py | e2836df9fb029228e17b57b08cd06f3ac6e7620b | nextLine inserts its concrete nested line callback before the flattened speech sequence, including an empty one; lineReached continues the same reader and finish queues its stop callback. |
| source/speech/speechWithoutPauses.py | 3c3b823931b4b04c70abe17bd4255e3e0b2a40eb | Callback-only pending sequences are retained and flushed at the EndUtterance boundary. |
| source/speech/manager.py | d6da8a675b3a43d0d38e5540a8c69d7e4870ad2f | Callback commands are converted to indexes and invoked when those indexes are reached. |
| source/speech/commands.py | af27cebb828af366cbe9182a621a2cebd37c64a7 | CallbackCommand retains and invokes the concrete callback. |

These source facts and exact original row 16 motivate only the bounded new admission above. They do not imply that arbitrary callback commands are silent or acceptable.

## Complete source tests and controller

All 41 existing binding test methods and their complete original source prefix remain unchanged. Five appended methods use actual shipped frame/sequence_record producers and the full consumer with inert transcript/PCM boundaries. The positive fixture creates two distinct callback function instances with the same concrete nested code and reader owner, then preserves the existing stop admission. Negative fixtures cover every missing/changed callback field, extra field differences, literal-empty versus empty/whitespace text strings, redacted foreign text, mixed/duplicate/phoneme/beep commands, synthesized records, actual foreign-reader and changed-code/globals functions, cancellation, final-index identity, selected synth ownership and gesture/code guards.

The complete source gate is now **163** methods across **26 + 27 + 27 + 24 + 46 + 13**, with the same 19 complete compiled files. The native controller retains all 12 tests and the unchanged 190 prerequisite methods. Its count/pin/phase names are updated consistently; the deliberately wrong source-count fixture changes from 157 to 162.

Only six control leaves change: source gate, manifest, native controller, controller tests, and the two literal workflow entrances. The prepared entrances are:

- `verification/res02-process-empty-continuation-source-20261203`
- `verification/res02-process-empty-continuation-native-20261203`

All 65 actual workflow blobs/triggers are reviewed against the immutable base. The other 63 blobs are unchanged; the 47 push selectors match each proposed entrance only to its designated workflow. There is no completion listener. No branch or run is created by this donor. A fresh source163 result and independent publication review are still required before any native successor.

## Boundaries retained

The original endpoint cleanup remains separately FAIL: 60 observations in 15.110814900000037 seconds, exact service key remaining, software key absent, removal commands exiting zero. Start=4/DeleteFlag=1 are readonly observations and do not establish a unique cause or authority to stop shared services. No service mutation, extra device deletion, deadline extension or absence-policy relaxation is made.

Source execution for this new donor is NOT_RUN at preparation. Application build/install, product acceptance, acoustic text identity, semantic listening and physical hearing are not claimed.
