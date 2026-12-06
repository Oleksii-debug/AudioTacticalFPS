# Actual Windows managed migration timing failure

This packet preserves the single original capture of current-source run 47587810263, attempt 1, job 145891533624:

https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47587810263/job/145891533624

Source B is 8ad6aaa133e2c3659032ac4ddb28f17471a8119f. Immutable source A is 665acf2c1fdb5a30a05ef31c482eb02dcaf1e141. This is the actual Windows execution of the selected source; no donor or historical success is substituted.

## Actual outcome

Step 10, real A-to-B update, full-wrapper rollback, Repair and Uninstall, completed SUCCESS at 01:12:39 UTC on 6 December 2026.

Step 11, the explicit V5-to-V6 academic migration through the external maintenance host, completed FAILURE at 01:23:43 UTC. All fifteen ordered functional native criteria printed ACADEMIC_NATIVE_PASS. The helper's final JSON reported status PASS and protected_fixture_cleanup PASS, but elapsed_seconds was 661.9380000000001 against owned_operation_deadline_seconds 660. The subsequent PowerShell check at generated line 41 rejected that duration with:

> The native migration exceeded its finite owned deadline.

The observed excess is approximately 1.938 seconds. The overall job and workflow remain FAILURE. The fifteen functional markers do not override the failed time-bound admission. No failed pytest module or case is identified in this failing phase.

## Unchanged originals and binding

- managed-job-145891533624-original.log: 291,354 bytes; SHA-256 e840fc9b853676b1880e28898fd717b2611923a2c0857e228c705f671561f463; Git blob b98256235d3b02d1bfe96bc3f01886ba0ffcf073. Exact connector-decoded UTF-8 text is preserved, including all 2,389 CRLF. It was fetched once.
- managed-failure-signature.json: SHA-256 e92e626eccf1a503d6bf85c1c8669485b737359f1ea8d5c53769bd633f78b8b0. The original compact analysis retains every marker timestamp, helper duration, source identity and actual PowerShell exception.
- native-summary-derived.json contains the complete final helper JSON extracted from that same unchanged log.
- primary-managed-status.json retains the exact primary run and attempt-job response strings, their URLs, observation times and hashes.
- managed-job-log-capture-receipt.json records the single supported log fetch and its byte/hash binding. It does not claim an artifact download.
- managed-timing-contract-readonly.json is the independent finite mapping of eight exact-current source blobs to the original timing result; SHA-256 a71931e75407b649e9f1ec7eefa44c734de49c4ef78c95638e117b9feb1d2a89. It preserves the 660-second contract, cleanup and all fifteen criteria, without claiming a functional defect or guaranteed speedup.

The original GitHub artifact is only mentioned by the captured log; this lane did not download it. The unsupported annotations endpoint is documented in the analysis, without being treated as failure evidence.

This inactive evidence branch is a sole child of exact 8ad6 and adds documentation/evidence only. The existing RES14/B0DB source coordinator owns any correction and its qualification; this packet neither changes the timing limit nor supplies a correction. Root owns the public coordination update. No test, retry, secondary log fetch, artifact capture, source/workflow change, new product hold or delivery gate is introduced by this publication.
