# Schema5 bridge: signed transition review only

This lineage starts at exact historical canonical5 source
`665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`. Its schema1–5 DDL and ordinary
updater equality remain unchanged. The connected bridge also adds retained
writer/admission ownership, explicit recognized backup capacity, paired
program/data recovery and an external source-bound operator command.

This page describes the non-executable review and preparation layers. See
[the managed bridge command](SCHEMA5_BRIDGE_MANAGED_UPDATE.md) for the full
transaction and invocation. This is not a built or native-qualified release;
no installed product or setup is claimed by source tests.

## What is implemented

`security/schema_transition.py::LocalSchemaTransitionReviewer.review`
uses the independently pinned root and real TUF7.0.1 to refresh metadata,
download and verify a bounded separate JSON plan, and bind that plan to the
exact B application target from the same trusted snapshot. The ordinary v1
application parser and its schema equality are unchanged.

Only fixed `academic-edition-v5-v6` is understood, with the exact released V5
and reviewed V6 fingerprints. The plan must identify the expected product,
channel, review protocol, current bridge build/source commit and an advancing
B build. Boolean stand-ins, unknown fields, duplicate JSON keys, unknown
migrations, target mismatches and wrong fingerprints are rejected.

The returned `SchemaTransitionReview` and `ApplicationTargetReview` are separate
frozen display values. Neither is `Release` or `VerifiedPackage`; neither can be
used by the ordinary update transaction as admission authority. There is no
apply, migration, B-download or rollback method on these review types. The
internal schema6 policy is
a separate immutable validation value; the ordinary schema5 client's policy
is never reassigned.

The selected original database is opened only as a plain read-only byte stream.
SQLite checks an independent private copy, so even a WAL-format database cannot
cause SQLite to create sidecars beside the original during review. The copy is
size-bounded, fingerprint-checked and SQLite-integrity-checked, then discarded.
The observation includes the source-byte digest and file identity; the original
must remain stat-stable and without pending sidecars through review.

This is an **observation, not a data lease, verified backup, semantic audit of
all research content, or permission to restore anything**. The paired coordinator must obtain
actual ownership and independently revalidate it. In particular,
stat stability does not protect against a hostile process that can replace
the user's files.

The caller's bridge source commit comes from trusted build context. Comparing
it to the plan is not installed-program verification. The paired coordinator additionally matches the actual managed installation proof, program bytes,
protected anchor, and this bridge lineage before any mutation.

A current canonical6 runtime is explicitly refused. An old released V5 client
still cannot understand this new plan: it must first receive an ordinary,
genuinely canonical5 bridge package through its existing signed v1 route.

## Envelope

The plan target has exact TUF custom metadata:

```json
{"schema":1,"kind":"carr-schema-transition-plan"}
```

The verified JSON bytes contain exactly:

- `schema`, `kind`, `migration`, `product`, `channel`;
- `bridge`: exact `review_protocol`, `build`, `source_commit`;
- `source` and `destination`: exact schema integer and fingerprint;
- `application`: exact target path, byte length, SHA256, version, advancing
  build and source commit, matched against the separate TUF application target;
- `notes`: bounded display text.

No SQL, executable command, arbitrary migration callback or destination path is
accepted in the plan. Review-protocol1 means this parser format is understood;
it is not a claim that the coordinator or migration has executed.

## Validation state

The companion tests use this exact source's real canonical5 `LibraryApp`,
real TUF metadata/signature/target checks, an actual retained source/reference,
and explicitly synthetic publisher keys/payloads. They cover valid review,
unchanged ordinary admission, non-authority result types, all fixed bindings,
signed malformed envelopes, replay, publisher/byte tampering, no upgrading
constructor, wrong database layouts/sidecars, changed database identity, and
rejection on a schema6 host.

The clean exact connected source at
`fd81073ab143dc236b3b6ea2e6bca3503ed32cbb` passed all 43 required Linux source
modules: **752 passed, zero failures and zero skips**. The complete command,
module inventory and per-module results are retained in
[qualification evidence](evidence/schema5-bridge-20261203/A-qualification.json).
The subsequent exact source follow-up at
`685d4ef7fbc8fc4f0f53e9c5eb027a0822bc6f98` passed its three full affected
modules / 68 cases, with zero failures/skips. It accepts closed-WAL committed
V6 through an independent private copy and forwards cancellation into both
precommit full archive verifiers. See
[follow-up evidence](evidence/schema5-bridge-20261203/A-peer-fixes-qualification.json).
These counts overlap with the earlier full gate. Actual built/installed Windows transition and rollback remain NOT_RUN.

The earlier genuine-A reproduction and complete recoverable fixture bytes are
preserved separately in unreferenced commit
`da634a80029b6044a7846892126db6653a4c06fa`.
That reproduction established the actual existing managed transition gap;
the connected command now implements the missing paired source-level path.

## Data ownership layer

The follow-up source adds `writer_lease(root)`, which yields an opaque live
token backed by the existing pinned native FileLock. An issued registry binds
the token to the exact root/lock identities, process, thread and still-held
lock. Tokens have no mutable fields and cannot be copied or serialized.
Expired, forged, foreign-root and foreign-thread borrows are refused.

The existing `exclusive_writer(root)` still yields a Path and acquires an
independent, non-reentrant lock. Its optional `owner` can borrow only that
actual live token without reacquiring or releasing the outer OS lock.
`create_backup(..., writer_owner=owner)` uses that explicit borrow; default
backup calls keep their prior behavior. On this genuine V5 source it therefore
takes a schema5 snapshot while the coordinator retains one native writer owner.

The accompanying tests exercise actual independent-process contention through
nested borrows, exceptions and backup/return; cross-thread/serialization/root
refusal; real V5 source/reference/private-note preservation; checked backup and
separate restore; cancellation; and the original unowned backup route.
These ownership/backup cases passed in the actual Linux source gate above.
This does not establish Windows installed-process behavior.

This token is cooperative local coordination, not a hostile-filesystem lock,
durable authority or protected update state. The paired coordinator keeps
its context alive and rechecks ownership before each mutation.

## Independent data-root preparation

`prepare_transition_data` now takes the actual V5 app, an explicit prior
review, a fresh owned same-parent work directory and the retained live-root
writer owner. It re-observes exact live V5 bytes under that owner, refuses stale
review/data identity, creates and verifies the complete V5 backup through A,
then uses the existing no-overwrite restore API to create a separate V5 data
root. It does not invoke B or migrate anything.

The work directory contains an immutable preparation intent and a completed
`PREPARED_V5_ONLY` record binding the original byte identity, plan/B identity,
backup-manifest digest and restored V5 database. These bounded records use
complete no-replace publication; failure keeps only newly owned staging files
and never marks preparation complete. A later journal must independently bind
their expected digests. The returned data preparation value grants no publisher,
program activation or live database replacement authority.

A child health process can use its ordinary writer guard on the separate
staged root while the live-root owner stays held in A. No in-process token is
serialized or handed to the child. Later B must receive only the authenticated
staged data root; it may perform its normal V5 → V6 upgrade there.

The new source tests exercise a real V5 backup/restore and a normal independent
child application reading the staged root while admission to the live root
remains blocked. They also cover stale review, owner/root mismatch, existing
work preservation, cancellation and incomplete-source backup refusal.
These preparation cases passed in the actual Linux source gate above.
Their separate V5 child does not stand in for installed B's Windows admission.

## Connected coordinator

`ManagedSchemaTransition` now authenticates B from a fresh TUF snapshot,
pairs the captured program/wrapper with genuine pre-B data, starts the fixed
installed B helper and independently validates its staged output. It retains
both native owners, replaces only the database, advances the protected anchor
last and preserves later V6 edits during committed recovery.

Precommit rollback restores exact V5 bytes before A's program and complete
marker. Terminal recovery revalidates the actual program/wrapper and canonical
data instead of treating a journal status as proof. Recovery never constructs
V5 LibraryApp on live V6. The ordinary v1 updater continues refusing unequal
schemas, including the inner real schema6 package used only for bounded unpack.

The exact external command, two-package wheel/source binding, selected capacity,
bounded health timeout, and remaining Windows release gate are documented in
[SCHEMA5_BRIDGE_MANAGED_UPDATE.md](SCHEMA5_BRIDGE_MANAGED_UPDATE.md).
