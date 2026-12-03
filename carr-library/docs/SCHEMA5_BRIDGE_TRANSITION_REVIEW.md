# Schema5 bridge: signed transition review only

This source candidate is based on exact historical
`665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`, with the actual canonical schema5
reader/writer, backup implementation and ordinary updater unchanged. It adds a
small first production layer for a later managed5 → 6 coordinator.

It is not a built or qualified bridge release. No version was relabelled,
no distribution was published, and no setup or installed product was run.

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
apply, migration, B-download or rollback method. The internal schema6 policy is
a separate immutable validation value; the ordinary schema5 client's policy
is never reassigned.

The selected original database is opened only as a plain read-only byte stream.
SQLite checks an independent private copy, so even a WAL-format database cannot
cause SQLite to create sidecars beside the original during review. The copy is
size-bounded, fingerprint-checked and SQLite-integrity-checked, then discarded.
The observation includes the source-byte digest and file identity; the original
must remain stat-stable and without pending sidecars through review.

This is an **observation, not a data lease, verified backup, semantic audit of
all research content, or permission to restore anything**. A future coordinator
must obtain actual ownership and independently revalidate it. In particular,
stat stability does not protect against a hostile process that can replace
the user's files.

The caller's bridge source commit comes from trusted build context. Comparing
it to the plan is not installed-program verification. The future coordinator
must additionally match the actual managed installation proof, program bytes,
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

**Execution is NOT_RUN:** the executor disconnected before this candidate was
created. Independent code review is requested. No PASS or native migration
claim follows from the source code or test names.

The earlier genuine-A reproduction and complete recoverable fixture bytes are
preserved separately in unreferenced commit
`da634a80029b6044a7846892126db6653a4c06fa`.
That reproduction established the actual existing managed transition gap;
this candidate only starts closing its admission layer.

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
**These new ownership/backup tests also remain NOT_RUN during the outage.**
No native-lock or backup PASS is inferred from the implementation.

This token is cooperative local coordination, not a hostile-filesystem lock,
durable authority or protected update state. The later coordinator must keep
its context alive and recheck ownership before each mutation.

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
**Execution remains NOT_RUN** during the outage; neither a B health process nor
V6 migration is claimed by these tests.

## Next production layer

The minimal remaining sequence is to authenticate B's staged-root maintenance
helper and add a separate managed program/data journal around the existing
wrapper transaction. B may be activated with its managed marker still pending,
but health must open only the prepared staging root and use its normal data
guard. A waits for that process to exit before verifying the complete V6 result.

Publication must replace only `library.sqlite` under the retained live-root
writer owner. Never swap the live directory or its inside-root lock file.
Retain the exact old V5 database on the same filesystem before publishing V6.
The durable journal must bind both program/wrapper and database phases, reject
foreign changes, and restore V5 data before restoring A on precommit failure.

Protected-anchor commit occurs only after B and live V6 are both healthy.
After commit, recovery finishes B and never discards later V6 edits. A must
not construct its old LibraryApp on live V6 during recovery. This coordinator,
the authenticated B helper, actual V6 staging/commit and a built bridge release
are still not implemented by this source candidate.
