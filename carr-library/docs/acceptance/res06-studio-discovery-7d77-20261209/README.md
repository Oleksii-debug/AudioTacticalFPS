# Studio remains editable during voice discovery

The optional local voice inventory previously disabled every Studio control and refused Save, Save All and autosave until every installed engine replied. The final regression reproduces nine failures on the exact base `54e6d3ab3e253afae12063f768c1f546d968acae`.

The current read-only discovery retains the same single worker, cancellation, progress and close-after-cleanup lifecycle. Script/title/language/interpretation editing, preview and durable saves remain available. Rendering, project replacement, voice selection and engine changes stay serialized. Only the exact current discovery token permits a draft save; no previous token admits a save during a later mutating operation.

A successful reload publishes its replacement registry after enumeration and cancellation checks. Canceled or stale results cannot replace the current window's voice list. Discovery preserves the current explicit selection and never rewrites script text or commits a default voice. Automatic completion does not steal focus from editing; explicit reload keeps focus only if the user made no intervening edit.

Eight complete source modules passed: **257 cases**, **0 failures**, **0 skips**, plus six separate unittest subtest reports. Real controller writes and reopen checks preserve both the immutable original and the current edited draft while a controlled background worker is still pending. Baseline12 cases: **9 FAIL /3 PASS**, retained in `baseline.log`. Exact bytes, command and receipt are in `source-acceptance.json`; complete accepted output is in `source.log`.

The original Ukrainian Windows run `48408716608` remains a failure. Its30-second discovery deadline is unchanged. The native probe now separately requires an immediately enabled script and actual worker settlement through the disabled Cancel-operation control; an editable field alone cannot satisfy that gate. Actual Windows/NVDA execution of this change is **NOT_RUN**. This scoped source acceptance does not close the whole plan or qualify a final installer.
