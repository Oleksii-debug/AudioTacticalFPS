# Completed exact-run Studio retirement evidence

This packet preserves the already completed retirement of obsolete Studio run **47598046632**, attempt 1, at source `f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6`. The protected replacement is run **47604465533**, attempt 1, at source `07db5b74809d49f5472746faa9b90a6363e77019`. It adds no product qualification or receiving gate.

## Recorded operation

The operation ran from commit `4fff843e4dd30c8b45b21acfcb1092b40acb2a2b` as run **47604988300**, attempt 1, workflow 442627790, job 145941456901. That job completed **successfully at 2026-12-06 03:47:21 UTC**.

The retained log contains one actual receipt with `post_attempted: true`, HTTP 202 and `CANCEL_REQUEST_ACCEPTED_NOT_TERMINAL` at **2026-12-06T03:47:18.9193918Z**. The exact control permits one POST to the one target run and no retry. HTTP 202 is request acceptance; the separate subsequent target API original records **completed / cancelled**, updated at **2026-12-06 03:47:24 UTC**.

The protected replacement's retained attempt-specific original records Windows job 145941514071 on runner 1000510628 starting at **2026-12-06 03:47:26 UTC**, with status `in_progress`. This is a historical observation of real runner assignment, not a claim of final Studio or product success. The other replacement job is retained verbatim as returned, including its original metadata.

## Exact retained bytes

`retirement-originals.zip` contains all ten actual files, the concrete workflow and binding review, original event-scope receipt, original 4adf and expired 29a controls, historical future-binding map and preparation README, original tool-text payloads, and the evidence-branch publication checks. No original file was reserialized or line-ending-normalized. All nine payloads match both the root exact-byte manifest and the retained original tool strings. The five API-string EOF additions were restored before this publication; their corrected exact originals are preserved.

The original decoded operation log is 26,196 bytes, SHA-256 `2b8872389063638fa8e5eebd0ad29b8006559855aad1957fdd2375dbe7b1f718`. The archive is 82,632 bytes with 20 members, SHA-256 `2abb3cc49033901008d60c665587ca9c07496cce057872ee44b44ce30844b751`. ZIP CRC and every member's original bytes were checked. `manifest.json` records sizes, SHA-256 and Git blob identities for all members.

## Publication scope

This evidence-only commit has source 07db as its sole parent and adds only this README, manifest and ZIP under `carr-library/docs/acceptance/studio-f8bb-retirement-07db-20261206/`. All 6,138 inherited file/mode entries must remain unchanged.

The 93 inherited workflow blobs were compared to the exact primary 07db tree and inspected from existing local Git objects. All 70 push workflows exclude the `evidence/` branch through their positive branch filters; 23 have no push event. There are no inherited `create` or `workflow_run` triggers. This publication does not modify the operational, product-source or owner refs, run tests, recapture originals or request another cancellation.
