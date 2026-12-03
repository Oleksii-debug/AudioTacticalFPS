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

## Next production layer

Implement a same-process/thread borrowed **data writer ownership** token, as
strictly bounded as the existing installation lease token. Factor a V5 backup
primitive that can run under that owned lease, retaining V5 bytes before any
B constructor. Do not release/reacquire ownership between snapshot and mutation.

Then add a separate managed program/data journal using the existing wrapper
capture and maintenance marker. Stage V6 on a copy; keep ordinary startup
blocked through B health, live database publication and protected-anchor
commit. Before commit, owned failure recovery must restore both prior program
and genuine V5 data. After commit, automatic downgrade must never discard later
V6 edits. Neither ownership nor this coordinator is implemented here.
