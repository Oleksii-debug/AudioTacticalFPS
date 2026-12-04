# Hy3 actual job-store contracts

This source-only checkpoint extends the isolated product lineage after
f585cba188c1b2aace9514a23a55a98b9772fb9a. It does not change any reference,
workflow, native recipe, model, provider schema, time allowance or byte limit.

## Concrete caller correction

The first complete 24 MiB runtime reservation and bounded wire allowance are
saved and read back before entering the runtime owner. If that publication or
readback fails, the caller now attempts to retain an explicit FAILED/attention
record with no admitted native process, no attempted launch and no received
streams. The first failure stays primary if this smaller failure publication
also fails.

A separately identified case preserves the old exact pending intent when its
actual ledger state is cancelled_before_send. Clearing it in memory must not
lose its still-existing ledger row if an explicit later Resume is stopped or
fails before a new gateway entry. The caller restores only that positively
known unsent intent; sent and uncertain operations still refuse replay. The
early Stop path remains attention because the existing settled-intent validator
requires that state. No ledger row is deleted or reconciled automatically. Once the resumed unsent
operation's replacement receipt has been saved and read back, its old pending
copy is consumed. A later chunk's pre-gateway failure must not restore the already
receipted operation; two additional real-store cases cover intent-save and
checkpoint failure followed by explicit remainder-only Resume.

## Complete ordinary source contracts

The new whole module has 17 test functions and 28 declared parametrized cases.
It uses real TranslationService, TranslationStore, typed manifest/profile
registries, local language cache, SQLite BudgetLedger, typed gateway, canonical
64 MiB file/snapshot accounting, task-owned original files, bounded wire fallback
and final readback-before-removal. Model inspection during registration and the
native owner/transport result are explicitly inert fixtures; no network or model
is invoked. The existing separate runtime whole module covers finite real owned
children and actual HTTPResponse behavior.

The cases cover complete portable originals and offline editor handoff; Stop
between saved chunks and explicit remainder-only Resume; malformed bytes and
sent/uncertain refusal; failures before/after an actual wire save and during its
readback; known-unsent intent followed by prelaunch/startup failure or early
Stop; first-error preservation across a second publication or adoption failure;
original files retained after failed final readback; actual persisted originals
before each known-file removal; unchanged 64 MiB aggregate refusal before owner
entry; stale registration/manifest/displayed job; inert historical restore;
corrupted original/state rejection; and real ledger mismatch/untracked refusal.

No quality, model, process-performance, actual UI or source-execution acceptance
is asserted. All 28 cases remain NOT_RUN until the complete assembled product
and its source-only gate have been independently reviewed and executed.
