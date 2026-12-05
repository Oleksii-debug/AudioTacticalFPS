# Native Unicode spawn fixture evidence

This inactive branch retains the original artifact and compact receipts for PR #2441. Its tree contains evidence only and no workflow definitions. Do not merge this evidence branch into product source. The fixture correction is already merged as 1baef31e9106869868a2002c7f8d7ca14f9a8d0c.

## Exact qualification

- Source: 913597ebb1f7175a8883ed7ddd954b4a5a719743; fixture blob e45c328a343fc69731d13b7db96f91357ad1e87a.
- Diagnostic: b431cdb333b5867bfa4feec26b13a10b0de380be; run 47567380492; job 145822114713.
- Actual Windows CPython 3.11.9 / pytest 9.0.2: original three source cases PASS and original three Unicode-installed cases PASS, no failures or skips.
- Actual CP1252 fresh child with UTF-8 mode 0: original path cannot locate pytest; corrected path locates it exactly once at the original precedence.
- Original artifact 15954024931, 2,837,123 bytes, SHA256 5fb8e993487ae89de1d3298239644be5555ee4bcf00d73c8cf73f7c511f06c1c.

## Retention verification

The original ZIP was downloaded once through the GitHub artifact connector. Its exact byte count and SHA256 match GitHub metadata. All 17 members pass ZIP CRC validation. The embedded original wheel passes ZIP CRC validation and has SHA256 f20a54a02d8de5b445fd7c618a121b131e01cfa74eff94a0ae5e3da9ccdf493e, identical to the native source/wheel proof for source913597 (561 payload files, 489 required runtime files). Source binding was performed by the unmodified repository verifier during the native job; retention rechecks that exact original wheel against its source-bound receipt.

Selected text members preserve their exact UTF-8 bytes and line endings. The separate terminal log is the original decoded GitHub job-log response, not the artifact ZIP itself. file-manifest.json records each retained member's byte count, SHA256 and Git blob SHA.

Scope is the fixture's source and finite native diagnostic only. Full owner installation, ordinary300/focused69, NVDA and product release remain outside this evidence and retain their existing gates. No new tests, workflow runs, owner activation or production changes were introduced by retention.
