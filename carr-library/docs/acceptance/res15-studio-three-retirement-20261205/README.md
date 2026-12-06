# Closed retirement of three obsolete Studio runs

This evidence package preserves one completed operational action. It makes no product acceptance, current-source PASS, NVDA, or manual listening claim.

The single activation was at **2026-12-05 23:51:46 UTC**, after the final recorded preflight at **23:51:12 UTC**. The operation commit is [f0307c746857c98929052cf77ff07264a1e3899c](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/f0307c746857c98929052cf77ff07264a1e3899c), on `ops/retire-obsolete-studio-three-20261205-9e5c`. Its source parent is `f9217cfcffeeb334183ad1d571b83bb01010f947`; its tree is `ddd7dde75084cfe6cfd305fe71ac233c234afc49`.

The exact authorization and closure are recorded in [claim 7447811319](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7447811319) and [completion 7447914253](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7447914253).

## Exact scope and terminal outcomes

Only these three already running native Studio jobs were retired:

- Run **47573138714**, source `f2caf365e6586d9272a439c2433dee4f0cf0ca5f`, native job **145840329943**, group `carr-audio-f2caf365e6586d9272a439c2433dee4f0cf0ca5f`: **CANCELLED**, job completion **23:51:54 UTC**. Its original reader sibling **145840330862** remains **SKIPPED**.
- Run **47573076079**, source `1f1dc0784e04361150787cefb8edab34b096024f`, native job **145840126418**, group `carr-audio-1f1dc0784e04361150787cefb8edab34b096024f`: **CANCELLED**, job completion **23:51:53 UTC**. Its original reader sibling **145840127414** remains **SKIPPED**.
- Run **47572057437**, source `3002967c03faea44fd5e4cc11159196b5dde8fba`, native job **145836897090**, group `carr-audio-3002967c03faea44fd5e4cc11159196b5dde8fba`: **CANCELLED**, job completion **23:51:55 UTC**. Its original reader sibling **145836899239** remains **SKIPPED**.

The three operation helper runs were **47584670447** (f2, job **145876833809**), **47584670422** (1f, job **145876829884**) and **47584670388** (300, job **145876837597**). Each completed **SKIPPED**, attempt 1, with no assigned runner and zero steps.

The protected current Studio replacement was **47583231009**, source `f9217cfcffeeb334183ad1d571b83bb01010f947`, group `carr-audio-pr-2227`; the original operation observations record it as pending. The recorded final-source ref remained f9217cfc and the owner ref remained `c36269a6d02db726fda0b03150ab6b9961c232fd`. These are historical observations, not assertions about later coordinator elections.

## Mechanism and preserved boundary

The three actual activated controls are copied under `materialized-originals/controls/`, with their Git paths, blob identities and SHA-256 digests in `materialized-originals/index.json`. Each has 19 lines, `permissions: {}`, a literal operation-branch push trigger, and a skipped sole job. Workflow-level concurrency selects the reviewed old group only for the exact repository/ref, the new-branch event, and first run/attempt; later events use a unique inactive group. The scheduler cancelled the old group members without executing a helper job.

The original `proposal.json` is preserved unchanged, including its **INACTIVE_PREPARATION_ONLY_REQUIRES_FRESH_REVIEW** status and earlier control text. It is a historical preparation record. The separate copied controls contain the exact activated postimages at f0307c.

The recorded global membership review covers **384 observed identities, 276 potentially live definitions, 283 scopes and 73 verified workflow blobs**, with **three singleton target groups** and **zero unknown expressions**. Its cutoff is **23:47:52 UTC**; the final tail is bounded at **23:51:12 UTC**. The exact report SHA-256 is `6fe6908322d4eb1554da12367ade68d7da312c81e197139e678ff70fa218b469`. All 95 original global evidence files and their original manifest are retained.

The copied shared trigger receipt has SHA-256 `052917700c1b9986809d34e87669842ee802e3fb390aa73ebd5d407837afd4b0`. Its own branch scope is `ops/resonance-started15-20261205-14ff`; it is not relabeled as the Studio3 review. The separate Studio3 independent review and its reuse of inherited workflow definitions are recorded in `operation-summary.json`.

Reads and scheduler activation were non-atomic. All exact preactivation and terminal response bodies, prior successful steps, cancelled steps, skipped steps, upload outcomes and timestamps are retained. The f2 and 1f recording-contract step was cancelled; the 300 run completed that step and later had its broad source-regression step cancelled. Artifact upload succeeded for all three. No earlier successful phase is relabeled failed. Some skipped-job API timestamps are internally inconsistent; the originals are preserved and no duration is inferred from them.

## Original artifacts and one finite log review

These are the original downloaded artifact ZIP bytes, retained inside the outer archive. They were not downloaded again or reconstructed:

- Artifact **15959734094**, `original-artifacts/studio-f2-original.zip`: **70,646 bytes**, **15 members**, SHA-256 `276d0e8798d3af42c02a1d2fb58ecd3ff6e74e820cfee7ae1daa4d67506f533a`.
- Artifact **15960086096**, `original-artifacts/studio-1f-original.zip`: **78,218 bytes**, **15 members**, SHA-256 `ec0e880a20aba27d5dce7d612d44a0cddfb67909ab4d20a3ef858624530b2561`.
- Artifact **15959149703**, `original-artifacts/studio-300-original.zip`: **96,269 bytes**, **34 members**, SHA-256 `5955551d29a6d41b6f9e76a6ed56dfbcc6139559c448e533a48a60a0061cb76b`.

The original artifact manifest preserves the prior CRC and member-byte/hash receipts. One independent, read-only review of the existing 64 artifact members found no recorded test FAIL, ERROR, XPASS or traceback and no actionable pre-cancel runtime failure. No tests were executed for this review.

The `strict-recording-controls.txt` results remain bound to their original source/run/artifact identities:

- **f2:** 62 completed module receipts, sum **1,899 passed, 0 failed, 0 skipped**; member SHA-256 `649d33d75515016f37412a93ef02cfca8d5a104ffa74dbc0e88c62be00071df9`. The last completed module is `tests/audio/test_workflow_templates.py` (43 passed). The file ends after `RUN tests/audio/test_book_cli.py`, without a final suite-completion footer.
- **1f:** 79 completed module receipts, sum **2,177 passed, 0 failed, 0 skipped**; member SHA-256 `8d42db063bbfdea8f173bc5237bc2e09be60da72a86cfd66ed137f51234cffc9`. It ends after `tests/audio/test_book_duration_cli.py` (1 passed), without a final suite-completion footer.
- **300:** 81 completed modules, sum **2,207 passed, 0 failed, 0 skipped**, with the explicit 81-module completion footer; member SHA-256 `9b835202bbdd73cf2eb869ee3d6fb8c80a39d790ada0d15a5a7ef24f4c626090`.

These are sums of recorded module receipts, not an asserted unique-case total for the whole workflow. Each native MP3 log has its completed three-module footer. The 300 artifact also records the completed numeric-loopback selection (93 passed) and installed backup-receipt selection (30 passed).

For the 300 broad source run, collection reports 29,228 cases, but collection is not execution. `audio-source-last-end.txt` records CASE_END 1658 (SHA-256 `0bb68944351a3153696015b98752b79b1211c59ac4cc6423bfd5f4286ec75e1f`). `audio-source-last-start.txt` records CASE_START 1659 for `tests/assistant/test_res06_managed_studio_handoff.py::test_approved_plan_survives_managed_save_and_reopen` (SHA-256 `fea0ea4b6d8f0f4ff662bdda94166f6b79443067604784d9c12856cebf2ed928`). There is no archived result for case 1659: **INTERRUPTED/UNKNOWN**, not FAIL or PASS.

All three `native-playback.txt` files report **UNAVAILABLE** because the Windows runner has no audio output device; their identical SHA-256 is `3270d446e1ca4d0c3faff5799a764a5980b105d01cb1c99120a9007a7485999d`. Manual listening and human NVDA acceptance remain **NOT_RUN** in this package. None of these old-source partial results establishes current product acceptance.

## Archive contents and integrity

`original-operation.zip.base64` is standard Base64 with one trailing LF. It decodes to a deterministic ZIP of **164 members, 24,113,752 uncompressed bytes**: **106 original input files** plus **58 materialized files**. The latter preserve 18 preflight raw strings, 31 final/terminal raw strings, four initial global raw strings, three exact activated controls, the one shared receipt, and their provenance index.

The raw response strings were encoded directly to UTF-8 without formatting or added newline; the aggregate transports are also retained. Original ZIPs remain byte-for-byte unchanged. No signed artifact-download transport is included.

- Decoded archive: **2,240,455 bytes**, SHA-256 `0355df7b8e982e19fb84dd07e6b9f567f54c27f89fb905aabf362fadb0439102`.
- Encoded file: **2,987,277 bytes**, SHA-256 `bd099345b77bafcbcaa81f32bfd8fb5129b4f2fc3f347c0717ff0e14783ebd47`.
- `archive-manifest.json` lists each member's exact byte length and SHA-256 plus source identities.

To decode and verify locally with Python:

```python
from pathlib import Path
import base64, hashlib

encoded = Path("original-operation.zip.base64").read_bytes()
assert hashlib.sha256(encoded).hexdigest() == "bd099345b77bafcbcaa81f32bfd8fb5129b4f2fc3f347c0717ff0e14783ebd47"
archive = base64.b64decode(encoded)
assert hashlib.sha256(archive).hexdigest() == "0355df7b8e982e19fb84dd07e6b9f567f54c27f89fb905aabf362fadb0439102"
Path("original-operation.zip").write_bytes(archive)
```

This evidence commit has sole parent f0307c and adds only this acceptance directory on `evidence/res15-studio-three-retirement-9e5c-20261205`. Archival publication does not move the operation, source, owner or consumer refs; it does not add a target, rerun a workflow, or alter a control. The closed operation is not repeated.

