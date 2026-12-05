# Final-owner audio and extraction receiver: original evidence

Tested source: a4f54c6dac3d3f4c058befce9c77414ae92d3cc6.
Untouched owner baseline runtime: ead5586f6b3a7cb904fe3bc502df76712cf8924c.
PR: https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2493.
Merge: 1f1dc0784e04361150787cefb8edab34b096024f.

This is an evidence-only checkpoint. Its branch does not advance the final owner or a producer control.

## Original runs, preserved separately

1. The first attempt before the host outage has no recovered completed log and contributes no result.
2. owner-before.log / owner-before.xml / owner-before-run.json are the original completed run after reconnect: 156 failed, 340 passed. It used the received 7ca680c tests on untouched owner runtime. Two failures were context issues: the newer owner's completed-artifact refusal wording differed from the donor's staged-artifact regex, and the host default Tesseract installation lacked pinned Ukrainian/Slovak models.
3. owner-before-context.log / owner-before-context.xml / owner-before-context-run.json are the actual baseline using exact a4f54c6 tests: 154 failed, 342 passed. Only the received refusal regex was adapted to (?:staged|completed); exception type and all publication/source-byte assertions remain. TESSDATA_PREFIX selected an existing read-only directory whose four model sizes and SHA-256 digests match pinned_tessdata.py.
4. received-after.log / received-after.xml / received-after-run.json are the same 15 complete modules with exact a4f54c6 runtime and tests: 496 passed, zero failures, errors or skips.

All three completed runs contain the same 496 unique executed case IDs. The sorted ASCII-JSON ID list has SHA-256 b058846be644bc1c940ff0718965e221df92942e1450d562dac5bb385af07e90. Raw logs and XML are unmodified; command/environment receipts name the exact tested source.

## Composition

Eight runtime paths and fourteen accepted regression modules were received. Six runtime postimages are exact accepted donor blobs. book_export.py changes only export_part; production.py changes only _production_music_manifest. All text outside those functions is identical to the newer owner. The entire newer owner retained-asset test prefix is preserved.

receiver.diff contains the complete 22-file receiving patch; runtime-receiver.diff isolates the eight runtime patches. receiving-review.json and receiver-metadata.json contain exact blob identities and preservation results. merge-readback.json records API verification that all 22 merged postimages match the tested candidate.

## Scope of qualification

This is local Linux source execution. It does not claim current-final full-product, native Windows, installed-package, NVDA, or real neural-model inference qualification. Previously accepted source and installed receipts retain their own identities.
