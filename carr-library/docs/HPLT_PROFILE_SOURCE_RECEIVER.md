# Explicit HPLT profile source qualification

This source-only receiver selects product **59200bc114bb4eb277cb5f3cdf5e733731a9f483**, full tree **6abed74fdf766827bd58a378016dc49c014be5da**, application source **2b81fd77c8a3dcf9bcecc0a7596302270e4fa1ec**. It qualifies the explicitly selected HPLT profile, exact request identity, approval/ledger, persistence/cache/backup and UI wiring. It does not acquire or run a translation model, admit an installed runtime or qualify language quality.

## Complete finite inventory

The committed tests/res09_hplt_profile_cases.json is the complete immutable inventory: 29 common full modules on both OS, one complete POSIX publication module on Linux, and three separately admitted numeric-loopback full modules. Linux runs 33 and Windows 32 full modules. The Windows omission is explicitly NOT_SCHEDULED; its POSIX change-time tests are not presented as passed or skipped acceptance.

The inventory includes both new HPLT modules (six offline and five real-loopback cases), the complete existing Libre/Qwen adapters, full Google/provider/approval/transport/reservation modules, translation CLI, advanced/structured persistence and backup, and all affected API-connection/translation UI modules. The two modules extended by the per-validation-call performance correction are complete, including the original slow Qwen checkpoint/reopen/export scenario and its unchanged 120-second diagnostic. No nodes are filtered.

The source runner is the product's strict scripts/ci_check.py, exact blob 2bfafc31c0179b54e65cd6682b1ddc93aec9cf3b. Its one preceding product change adds the explicit new HPLT loopback filename to the existing allowlist; process ownership, finite 600-second per-file deadline, JUnit accounting and zero-failure/skip rules stay unchanged. The receiver uses jobs 2. Offline and numeric-loopback phases remain separate, and every required verdict must have a positive pass count and zero failures/skips. The final phase rehashes each original log, reparses its complete actual verdicts and requires exact unchanged source identities before aggregating results.

## Dependencies and ownership

Both OS use an isolated CPython 3.11.18 x64 venv. Linux uses the exact pinned setup-python request; Windows uses 3.11.9 only to extract the already reviewed hash-pinned 3.11.18 standalone archive. Actual execution uses -I -B -X utf8 and preserves the lexical selected venv executable path. No source wheel, editable app, application build or installation is allowed.

Only the existing 14 exact third-party source pins, universal test lock and trusted-client hash lock are installed with binary-only/no-deps policy, followed by pip check. NumPy, CTranslate2, SentencePiece, wx and public model data are not needed or installed by this receiver. Actual dependencies, interpreter/prefix and selected carr_library/bootstrap source origins are recorded. The application distribution and ambient application imports must be absent before selected-source admission.

The product/control checkouts are separate. Evidence lives outside both. Both committed source trees and all executable/ignored-file inventories are checked before and after each phase. The unchanged strict runner owns and settles test subprocess families; the receiver does not impose a shorter subprocess timeout on that owner. The CI job retains original complete-module logs, invocations and phase/final JSON receipts, including failure evidence.

## Admission and result boundary

The proposed branch is verification/res09-hplt-profile-20261203, push only, no PR/manual/create/workflow-run trigger. All 62 inherited workflow blobs were checked against the exact 592 tree and literal branch. Six canonical workflow blobs differed from the earlier full audit and were re-read; their receiver patterns do not match. No inherited receiver is eligible. The mutable branch API returned 404 and the exact-head open-PR query was empty; root must repeat those observations before publication.

The two-OS matrix is bounded to 90 minutes per job; common phase 20, POSIX phase 12 and the three complete loopback modules 25 minutes. The loopback allowance exceeds two possible waves of the unchanged 600-second inner bound so its actual result can be retained. No test success criterion, provider fallback/default, model pin or quality threshold is changed.

This candidate and its Python/YAML parsing remain NOT_RUN while the executor is unavailable. Earlier source or model results are not transferred. A later installed SetupLocalTranslation/StartLocalTranslation implementation and an independent review of all actual 80 HPLT outputs remain separate product obligations.
