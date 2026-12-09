# D15-B exact successor carry through c0b67b54

## Decision and source boundary

**PASS — scoped compatibility carry**, independently reviewed on 2026-12-09.
The previously accepted actual D15-B Windows/Linux graphs remain applicable to
their selected paths at commit **c0b67b543ca7bb201b747458dbd9834965245bea**,
repository tree **0de4de5801b4ad75a0feb90fe7340755b33d6c3e** and production source
tree **d341a8c630352edb1c73d5e50bae22e46c575e9e**. This addendum extends the retained
`D15B_CURRENT_CARRY_REVIEW.md` and `D15B_CARRY_570.md`; it does not replace their original evidence or limits.

The exact [570…c0 comparison](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/5708860beae570ec6f11808716472faabee4cac1...c0b67b543ca7bb201b747458dbd9834965245bea)
has merge base **5708860beae570ec6f11808716472faabee4cac1**. There are exactly two
changed production paths: `extract/page_ocr.py` and `transcription_cli.py`.
The other changes are qualification, documentation and two delivery-packaging
scripts. Neither packaging script is executed by the source-level neural graph;
no application build, installation or delivery acceptance is inferred here.

`verify_c0_carry.py` was actually run against retained primary artifacts and
the exact retrieved source snapshots. It verified the complete reviewed patches,
current/donor byte identity and Git blob hashes, four archive SHA256 hashes,
actual tested-commit receipts, every complete suite count and zero failure/skip.
Its machine-readable result is `d15b-source-compatibility-c0.json`.

## OCR raster ownership: material path, independently qualified

Current `extract/page_ocr.py` has Git blob
**cbae8a3935a8f1144e46bddc42558189ccba44a6**, byte-identical to
[#3679](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3679) source
**328af948ba78acdd053ade406826657d2cc765a1**. The earlier 570 blob was
**2b17e88261849f6efe44bc07293b48e1cd31dc07**. The entire current file equals the
earlier file plus the reviewed 14-line ownership patch; no additional OCR
semantic delta is hidden in this carry.

The change registers the owned RGB raster in an `ExitStack`, and separately
owns an explicitly rotated raster. A rotated original is released before
recognition after ownership of the replacement has been established. Ordinary
success, blank and unavailable-engine returns, timeout and owner cancellation
all leave the scopes and release the owned storage, including when a traceback
retains a Python reference. The existing rotation helper already closes a newly
created rotated image when its own digest/cancellation work raises.

Every raster consumer, including recognition, optional language/orientation
analysis and the final runtime check, remains inside those scopes. After exit,
the function uses only the completed text, TSV and recorded dimensions. The
new closing boundary does not create a read of released pixel storage. It does
not alter rendering resolution, accepted rotation, model/engine selection,
confidence/review rules, original PDF bytes, cancellation propagation or output
publication. This path is material even for the graph's default rotation zero;
it was therefore checked against the new actual OCR gate rather than described
as unchanged.

Existing primary [run 48323078387](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323078387)
completed successfully on both systems at the exact donor source:

| System | Primary job | Complete suites / passed cases | Artifact and verified SHA256 |
| --- | --- | --- | --- |
| Windows 2022 | [148370652249](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323078387/job/148370652249) | 28 / 1,247; zero failed or skipped | 16296366398 — `b1cbbfc5a892eb89504cd84154e66c917d1e389ad9d56340b9791994b5365897` |
| Ubuntu 24.04 | [148370651612](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323078387/job/148370651612) | 28 / 1,247; zero failed or skipped | 16295471089 — `7eb316b9dc07e067a86bae6e4f7ea44c5c3b17a2f7e85ef1088155e546b06486` |

Both archives report tested source `328af948` and source tree
**79820885edb7f735d90cbfcf1ac2b74300623d4a**. The full actual native OCR module
has 22 passing cases, including all six new retained-raster cases: blank,
real recognition, unavailable runtime, owner cancellation, rotated real
recognition and rotated cancellation. These use actual PDFium/PIL storage;
success cases use actual Tesseract. Every retained owned raster refuses pixel
access after exit, and every original PDF remains byte-identical. The unchanged
required suites also retain 38 rotation contracts, two complete/pending restore
replay cases, 32 persistence cases, 14 configuration-compatibility cases and 11
pinned staged-readback cases. Counts are per OS and are not added to the earlier
1,241-case donor as if they were distinct coverage.

The queued TXT path, completed-worker early return and original backup/replay
authority rules are unchanged from 570. A changed extractor source identity
does not authorize an old unfinished job to bypass runtime re-admission.
There is no new full neural-graph run at c0 and no such claim.

## Retained ASR CLI settings and identity

Current `transcription_cli.py` has Git blob
**719f870d932cf3d08d4dbfc15e133da7bfec6d7c**, byte-identical to
[#3675](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3675) source
**0204f603462a274c99cb3461e9e068a8fac4ba65**. The exact 27-line patch adds mutually
exclusive positive/negative flags while retaining `None` for omission. Explicit
false now overrides retained true correctly; omitted settings remain retained.
Reprepare without new inputs passes `retained_job_id` to the existing service
instead of reconstructing a flat list of previously staged paths. This preserves
the existing frozen folder grouping and original provenance without mutating
the older job. No ASR service, worker protocol, completion or backup code changes.

Existing primary [run 48322401224](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48322401224)
completed the five whole modules on both systems:18 flag cases, 24 CLI cases,
19 repeat-stability cases, 40 timing cases and 92 service cases, for **193 PASS
per OS**, zero failures or skips.

| System | Primary job | Artifact and verified SHA256 |
| --- | --- | --- |
| Windows 2022 | [148368214379](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48322401224/job/148368214379) | 16296530264 — `46a37d5966131073b2ed4a3a9c81f5ba8cdf06bc929e1ca235bfd01ba04d9272` |
| Ubuntu 24.04 | [148368213464](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48322401224/job/148368213464) | 16294925307 — `e621e2839bf8e39cbcac55f2118c89f9f1fec6ed26ac667777e8e4a2f5a5e300` |

Both archives identify source `0204f603` and source tree
**348b2247b9d1827188cc9f48c3ae1f0d01283121**. The actual neural qualification
calls `TranscriptionService.prepare/run` directly in
`scripts/qualification/res12/qualify_public_neural_graph.py`; it does not use this
CLI. The selected ASR execution path is unchanged. The source gate independently
supports the CLI improvement; it is not additional real-ASR-model evidence.

## Retained graph scope

Original actual sources **15eec64754f3b0a5f9b1295986a5662608f8ea29** and
**5ba87855fde0beb4f57022a94187fbc4b9e053d6**, their four graphs per OS, original
failures, exact outputs, detached restore, direct/protected formats, no-replay
and no-transferred-authority assertions remain attributed to those actual
runs. The e437 shared-render bridge and 570 optional-adapter exclusions remain
necessary parts of the reasoning. In particular, selected Piper uses the
qualified common renderer; this is not an 80-file audio identity claim at 570/c0.

There is no 570→c0 change in selected Piper rendering, ASR service, translation,
providers, backup, protected sync, persistent operation ledger or restored
permission handling. No unexplained changed dependency remains for those exact
old graph routes after the OCR bridge above. New full snapshot merge, future
retained provider results, optional OmniVoice, private supplied ASR, native UI,
human listening and model quality retain their independent scopes and gates.
This addendum neither closes native merge nor marks the original whole Plan 7
DONE.
