# Fixed staged catalog health for schema 5 → 6

This candidate is a private maintenance step in the V6 program. It can migrate
only the independent catalog restored by the genuine V5 bridge. It does not
publish the catalog, change live research files, activate a program, edit update
anchors, alter ordinary launch admission, or make schema 5 accept ordinary
schema-6 application targets.

## Authority and invocation

Publisher approval remains the bridge's fresh TUF plan/package verification,
authenticated unpack, managed setup capture and fixed owned child command.
A native lease proves coordination ownership. Pairing/proof JSON and their
digests bind that transaction; none independently authenticates a publisher.

The bridge holds its actual exclusive program lease and live-root writer lease
through the transaction. It launches the exact newly installed B interpreter
using its existing owned child-family mechanism:

    <program>/app/.venv/Scripts/python.exe -I -B -m carr_library.security.schema_transition_health \
      --program-root <program> \
      --pairing <live-parent>/.resonance-schema-<transaction>/pairing.json \
      --pairing-sha256 <independently-retained-sha256> \
      --lease-pid <actual-parent-pid> --lease-handle <actual-native-handle> \
      --timeout 300

The existing installation-lease implementation duplicates the real Windows
handle, requires its exact installation.lease path and verifies actual exclusive
sharing denial. PID/handle numbers, a same-process review object, source-mode
execution and POSIX owner tuples cannot replace those checks.

The process also requires its actual prefix, executable and imported product
modules inside that installed B environment. It validates the authenticated
unpacked setup receipt, every fixed maintenance helper's hash before importing
maintenance code, pending updating marker, captured proof, complete installed
ownership inventory, sealed bundle source/version, and normal environment
readiness. The original ordinary application entrypoints remain unchanged.

The timeout is checked throughout bounded snapshots. The parent must separately
enforce a process-family deadline and reap all children: a Python deadline does
not interrupt every existing native constructor or maintenance verifier call.

## Fixed pairing paths

The read-only schema_transition_records.py module is shared byte-for-byte
with the genuine V5 bridge. It accepts the agreed exact pairing schema and
derives every path:

- Data work: <live-parent>/.resonance-schema-<transaction>.
- Intent/preparation: intent.json and prepared.json in that work directory.
- Independent data: work/staged-data.
- Checked V5 recovery backup: work/backup-v5.
- Program proof: <program-parent>/.resonance-previous-<transaction>/upgrade-proof.json.
- Setup receipt: <update-work>/stage-<transaction>/setup-build.json.

The program proof, pairing, intent and prepared record must all use the same
transaction. Their exact plan/application binding and independently expected
digests must agree. Declared program/update/live roots and derived data work
must be plain, separate local directories. There is no arbitrary data-root,
proof-file, receipt-file, alternate source mode or schema-policy CLI option.

## Staged data operation

The helper independently verifies the retained old backup using the existing
historical backup validator, including its canonical V5 fingerprint and exact
database identity. Its only migration call is the ordinary
LibraryApp(work/staged-data) constructor, with that separate root's own
normal native writer guard. No live-root owner crosses into the child.

schema_transition_snapshot.py is also shared unchanged with the genuine V5
bridge. It offers read-only observations without constructing LibraryApp or
Storage:

- catalog_snapshot(root, version, check, *, require_empty_edition=True)
  returns canonical schema/fingerprint, full database byte hash/size, and the
  complete original V5 table projection hash and per-table row counts.
- payload_snapshot(root, check) returns an ordered hash and counts for every
  non-catalog file and directory. Only the exact established empty writer and
  keyboard mutex files are excluded.
- file_snapshot(path, maximum, check) is the bounded ordinary-file hash
  primitive used by those observations and installed program validation.

The V5 projection is derived from the unchanged canonical V5 DDL. It includes
sources, historical revisions, evidence, academic private notes, catalog links
and FTS storage. V6 migration health requires all new publication-edition values
to be empty. The old projection must remain exact, and all original staged
assets/sidecars must remain byte-identical.

Committed recovery may explicitly set require_empty_edition=False when
observing a canonical V6 database with later legitimate user edits. This is
read-only observation, not migration approval. Once the protected update commit
has happened, A must never use an old V5 baseline to overwrite subsequent V6
research or edition edits.

Staged pending-import paths remain staged paths. This helper neither resumes
jobs nor retargets queues. The paired transaction publishes **only
library.sqlite**; it never moves the live root, its inside-root writer lock,
or staged sidecars into the live library.

## Receipt and independent acceptance

The fixed no-replace output is work/health-v6.json, at most 16 KiB. Its exact
top-level fields are:

    schema, kind, status, transaction, program_root, staged_directory,
    pairing_sha256, prepared_sha256, intent_sha256, program_proof_sha256,
    setup_receipt_sha256, backup_manifest_sha256, plan_sha256,
    application_sha256, program, staged, preserved_payload

The identity values are schema 1, kind
carr-staged-schema-transition-health, status STAGED_V6_VALIDATED and
staged_directory equal to staged-data.

The program object binds source/version, bundle/setup/owner/inventory hashes,
helper hash and actual interpreter hash. The staged object is the strict
catalog snapshot. The preserved_payload object is the unchanged non-database
snapshot. Every input is re-read, B ownership is revalidated, and the staged
native writer guard is held through final readback and receipt publication.

Any write, close, cleanup or directory-durability failure fails the operation.
A visible receipt after a failed child exit is retained recovery input, never a
successful acceptance result. Existing receipts are not overwritten. Failed or
interrupted staged output is kept for reviewed recovery; the helper does not
delete or restore any live files.

A must reap the child family, verify its exit, re-read the exact receipt and
inputs, independently repeat the shared snapshots and compare them with A's
own pre-activation V5/payload observations. A must separately validate actual
managed program/registration health and protected state before any live
catalog publication.

## Validation boundary

The focused source module is:

    python scripts/ci_check.py --jobs 1 tests/security/test_schema_transition_health.py

It exercises actual canonical V5 → V6 migration using populated historical
sources/evidence/private references, payload preservation, old/new edition
recovery distinctions, fixed-path/parser rejection, changed-data rejection,
ordinary native-lease retention on a refused source invocation, and no-replace
receipt failure behavior.

At candidate creation these tests are **NOT_RUN**. No native installed-B child,
actual Windows duplicated-handle success, product build/install, or end-to-end
paired live update has been performed or claimed by this candidate.
