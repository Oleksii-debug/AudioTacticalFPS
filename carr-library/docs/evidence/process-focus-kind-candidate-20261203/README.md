# Exact passive-observer kinds in owned-focus admission

Status: immutable successor candidate, not executed or published. The earlier 894db entrance was published for source-only diagnostics; it must not authorize native execution.

## Defect found during the second review

The actual pinned observer `nvda_process_loopback_observer.py` (Git blob `f1d27784003b7f6a9f9b6489ae6ff4e39510b35c`) emits `observer_error` from `Recorder.problem`. The first focus candidate checked the generic spelling `error`. Its unchanged final binding validator would reject the real error, but the earlier live gate could still allow a key action. The successor corrects this exact contract before any native publication.

Product donor `4bfac063d0cc2fc9040c71f0a7f68b8fd3aea37b` (tree `af622ae60df72814afc2cc98bac634c9a7812992`, parent `6583ec3004143d215c15b65778f9629778914321`) changes exactly the caller and binding tests. The live gate now admits only the nine actual recorder event kinds and immediately refuses `observer_error`, stopped observations, unknown/mistyped event kinds, and repeated startup. These failures apply to the entire original prefix, including events before the focus baseline. A later matching focus cannot revive them. Ordinary pre-baseline focus still cannot authorize the new gesture.

## Regression coverage

The same five added complete focus methods remain, for 37 binding methods and 154 total source methods. The regression invokes the actual shipped `Recorder.problem`, reads its original serialized `observer_error` event, appends a matching focus observation, and verifies refusal with the baseline on either side of the error. Unknown kinds, repeated ready and stopped observations followed by matching focus also refuse. A real caller/key-release fixture additionally checks an observer error and an unknown kind after Insert: the owned modifier is released, and DownArrow is never sent. All original 32 binding test methods remain unchanged.

The four-second focus wait, sixteen-second action budget, ten-second synthesis wait and single keyboard gesture remain. The three original focus prefixes still use exact event identity and integer QPC ordering: focus-ready check ≤ keyboard-before ≤ before-modifier check ≤ before-command check ≤ keyboard-after. Every retained NVDA prefix must precede its caller observation at the same QPC frequency. These QPC checks bracket observed focus and keyboard actions; the actual finite waits are enforced by the existing monotonic deadline and are not inferred by mixing clock epochs. The post-yield deadline recheck is retained and tightens late-yield admission.

The source compile scope remains the same 19 complete files. Native controller12 and prerequisite190 remain unchanged in count; the controller test blob is unchanged from 894db. The native control still repeats the pinned caller's original-prefix admission before the unchanged full selected-script/synth/index/done/PCM validator. Packet/output limits, native process ownership, modifier release, and strict endpoint absence are unchanged. No service stop, trust change, default route change, timeout increase or cleanup relaxation is included.

## Separate literal entrances

Proposed branches are `verification/res02-process-focus-kind-source-20261203` and `verification/res02-process-focus-kind-native-20261203`. All 65 actual workflow trigger blocks are recorded in review.json; the other 63 blobs are identical to 894db and match neither new literal. Existing refs are untouched. The source entrance must first provide complete actual source154 originals before the native successor can be published.

The observed native blocker and exact original evidence remain b504 run 47251379183, preserved in `8a9eae1389c658065f5b906e8ed739ba642fa2e0`. The native capture succeeded but selected-script binding and strict endpoint cleanup failed. This successor does not claim those failures have been resolved by execution. The full rationale and official pinned NVDA call-chain sources remain in the parent focus-candidate documentation; this successor only corrects the actual event-kind contract and adds its regression cases.
