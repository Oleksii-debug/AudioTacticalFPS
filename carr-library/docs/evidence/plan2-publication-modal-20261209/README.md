# Plan 2: current audiobook publication ownership

**DONE — source fix and focused portable regression scope. Whole Plan 2 remains open.**

The original `AudioStudioDialog.export_book` could publish a replacement project after the metadata or filename modal returned, with the original project’s approved destination and creator. Its worker closure dereferenced the current controller without binding the reviewed source. The raw baseline retains six failing boundary cases on receiver `a0d170d0dcdf2136c7d98b94f7b38f9a5ed39a92`: metadata return, filename dialog construction, ShowModal, GetPath, destruction and destination approval.

The existing handler now owns one request and binds its originating controller, frame/library/root/scope, project, draft, source reference, current plan inputs and render result. Normal capture can first apply the current explicit edits. Each subsequent native handoff rechecks that state, duplicate commands do not start a second request, and the worker uses the captured controller. The existing `_run` mechanism receives an optional ownership predicate; its default Save All and other callers retain their behavior. A revoked request cannot dispatch export or deliver its late success/failure into a new source. Progress retains the original worker token. Current errors remain visible, cancellation releases the request, and another explicit attempt remains available.

Independent root review identified a close-pending regression in the initial patch. Both real `close()` paths reproduced FAIL: Close requested before worker execution and after worker completion but before UI settlement. The final guard keeps pending Close out of worker source authority while suppressing obsolete modal/progress/success presentation. The accepted worker then reaches the existing close path. A separate lost-library case still performs no native close or UI access. The exact initial-patch source can be reconstructed from `close-pending-before-fix.patch`; its SHA256 is in the manifest.

## Primary source evidence

- Original receiver baseline: **6 FAIL**, 49 deselected; full original log and JUnit are `baseline.log` and `baseline.xml`.
- Initial patch close regression: **2 FAIL**, 64 deselected; full log and JUnit are `close-pending-before-fix.log` and `close-pending-before-fix.xml`. Neither failure is rewritten as PASS.
- Final exact code: **109 PASS, 0 FAIL, 0 SKIP**, in three complete modules: publication controller/modal 66; existing bilingual action/metadata/receipt contracts 23; existing managed playback queue and Save All/lost-window settlement 20. Full output and JUnit are `source.log` and `source.xml`; invocation is `source-command.txt`.
- `manifest.json` binds the base, exact final source/test SHA256 values and raw evidence hashes.

An intermediate 106-PASS run completed before root review; its `/tmp` log/JUnit disappeared when the execution environment reconnected. Its console receipt remains in the session, and it is not used as final primary evidence. The final 109-case raw files above were written directly into this worktree before commit.

The native boundary and exporter are controlled test seams; real controller state, existing worker admission, deferred Future settlement and UI callback ownership execute. This receipt does not establish native Windows/NVDA behavior or actual EPUB/DAISY encoding. Physical input, listening, model/rights acceptance and the original whole-plan gates remain separate. No final build, install or release is claimed.
