# Genuine schema5 bridge: paired managed transition

This entry implements the fixed bibliographic publication-edition transition
from canonical SQLite schema5 to canonical schema6. It belongs to the genuine
schema5 bridge lineage. The schema1–5 DDL and ordinary application updater's
schema-equality admission remain unchanged.

The operator entry is **packaging/windows_installer/schema_bridge.py**.
It connects the signed-plan reviewer, fresh package admission, real V5 backup,
the existing standard setup owner, installed B's fixed staged-health helper,
database-only publication and protected recovery. It does not supply publisher
authority, provision a missing protected anchor or admit another migration.

## Required release sequence

A previously released V5 program first receives the genuine V5 bridge through
the ordinary same-schema updater. Its normal policy must continue to reject a
schema6 target. The bridge's exact source commit and advancing build number are
then bound in a separate TUF-signed carr-schema-transition-plan target.

That plan binds only academic-edition-v5-v6, canonical source/destination
fingerprints, and the exact B application target. B must include
carr_library.security.schema_transition_health from the bibliography schema6
lineage. A descriptor-index migration with the same numeric schema value is
not compatible.

A command-line source commit is a comparison input. Publisher authority is the
freshly authenticated TUF plan and B target. The external host independently
binds that comparison to its real installed wheel, committed source and fixed
maintenance helpers before product code executes.

## Independent host

Use a fresh isolated Windows Python environment with the exact bridge wheel
and its pinned dependencies already installed. Keep that environment, the
reviewed Git checkout, wheel and publisher bootstrap outside the program,
library, recovery workspace and transfer cache. Keep those four mutable roots
mutually disjoint. The managed installation must be complete for review/apply.

The wrapper verifies the wheel against the full local Git commit using the
existing packaging/source_wheel.py oracle. Every installed carr_library and
bundled bootstrap payload file is compared with committed wheel source.
Working helper bytes and the oracle must match that commit. A checked source
loader executes these two package closures without consuming existing
bytecode. Seven fixed setup helpers are captured in a fresh private directory
and imported only from those checked bytes. B's package never enters the
operator process.

The wrapper rechecks host files, loaded origins, wheel and captured helpers
after the operation. Require the final host-unchanged record and a zero process
exit. A preceding operation result does not independently certify host
integrity.

A source checkout is not an installed external environment. The wrapper refuses
the adjacent source package as its installed host, preloaded product modules,
path aliases, redirected paths, linked helper files, incomplete package
inventories and mutable-root overlaps. It requires actual -I -B launch flags.

## Command

These are placeholders for the installation owner's concrete paths and
independently reviewed publisher identity. The command never creates a missing
protected vault credential.

    $BridgePython = 'C:\ResonanceBridgeHost\.venv\Scripts\python.exe'
    $BridgeEntry = 'C:\ReviewedBridgeSource\carr-library\packaging\windows_installer\schema_bridge.py'
    $BridgeCommon = @(
      '--program', 'C:\Programs\Resonance',
      '--data', 'D:\ResearchLibrary',
      '--recovery', 'C:\ResonanceRecovery\attempt-001',
      '--cache', 'C:\ResonanceTransfer\attempt-001',
      '--bridge-source-commit', '<exact-40-character-bridge-commit>',
      '--host-wheel', 'C:\ReviewedBridgeArtifacts\universal_research_library-0.2.0.dev1-py3-none-any.whl',
      '--bootstrap', 'C:\ReviewedPublisher\root.json',
      '--bootstrap-sha256', '<independently-reviewed-root-sha256>',
      '--product', '<publisher-product>',
      '--channel', '<publisher-channel>',
      '--current-build', '<installed-bridge-build>',
      '--anchor-profile', '<existing-owner-profile>',
      '--anchor-reference', '<existing-owner-reference>'
    )
    $BridgePlan = @(
      '--repository', 'C:\ReviewedPublisher\repository',
      '--plan-target', 'transitions/academic-edition-v5-v6.json'
    )
    & $BridgePython -I -B -X utf8 $BridgeEntry review @BridgeCommon @BridgePlan

Review reports the exact signed plan, B application, canonical V5 library
observation and local capacity profile. It constructs no writable library,
downloads no application target and returns no executable capability. The
existing managed program is checked against the exact bridge source. Review
also requires the existing protected anchor to be readable.

After reviewing those concrete values, use all three returned digests:

    $BridgeApproval = @(
      '--plan-sha256', '<reviewed-plan-sha256>',
      '--package-sha256', '<reviewed-application-sha256>',
      '--library-sha256', '<reviewed-live-v5-database-sha256>'
    )
    & $BridgePython -I -B -X utf8 $BridgeEntry apply @BridgeCommon @BridgePlan @BridgeApproval

Apply reviews again, requires those values and refreshes the complete
publisher/package binding once more under retained native ownership before
preparation. Changed plan, release, library or protected state is refused.

Adding --describe-host reports host-review-only. It does not read publisher
targets, open the library, run setup or certify a native transition.

### Explicit capacity and time

Omitting --capacity-profile keeps ordinary backup limits, including the
512 MiB database bound. The only expanded policy is
**--capacity-profile large-source-v1**. Select it explicitly for review, apply
and recovery. A backup or journal cannot select a larger policy for the caller.

This recognized profile bounds the database to 64 GiB, import journal to
32 GiB, retained originals to 128 GiB and pending payloads to 64 GiB. It
preserves the bridge's existing per-source and parser restrictions. It does not
make an older reader understand newer streamed-document or scan-page formats.

An ordinary backup has no capacity-profile field and retains its existing
archive layout. The explicit large backup uses archive layout6 with that
profile, while its catalog remains genuine SQLite schema5. These are separate
version meanings. Raw manifest bytes, retained digest, selected layout and
nested pending profile are checked before broad backup validation or restore.

Installed B staged health defaults to 300 seconds. **--health-timeout** accepts
an explicit integer from 1 through 1800. Capacity never implies an unlimited
timeout or automatically increases it. The retained installation owner waits
for the complete child family to stop before cleanup can proceed.

## Transaction and recovery

The external bridge holds the real cooperative resource-admission gate, the
existing native exclusive installation lease and the actual live-root writer
owner. Same-thread backup can borrow those exact admission and writer owners.
Other threads/processes still need their own native acquisition, and active
operations prevent admission. A PID or manifest never replaces a native lock.

Before B starts, A creates and verifies the complete genuine V5 backup and
restores a new isolated staged-data directory. Full precommit verification and
pairing observe the caller's cancellation signal; rollback itself remains
noncancellable while it restores the retained consistent state. Immutable intent, preparation
and pairing records bind one transaction token to the live root, program
capture, wrapper identity, authenticated setup receipt, selected capacity and
signed application/plan.

A invokes only installed B's fixed health module with the exact pairing digest
and checked native installation owner handle. B independently admits its
installed source, interpreter, full program inventory, helper closure and
pairing. It constructs ordinary LibraryApp only on the separate V5 stage and
does not execute queued work.

Both processes independently verify the complete original V5 table projection,
all retained non-database staged bytes, canonical V6 identity and empty new
publication-edition values. The health receipt binds the actual installed B
program and all immutable pairing hashes.

A retains the original live database, copies the independently checked V6 main
file and replaces only library.sqlite under retained ownership. The live
directory, writer-lock identity, sources, queues and sidecars keep their paths.
Pending jobs in the temporary stage are not resumed or published.

The protected anchor is the commit boundary. Before commit, failure recovery
restores the exact original V5 database before restoring A's program,
registration and complete marker. Closed-WAL originals are observed only
through private copies and can be restored byte-for-byte. B's private stage
must be a standalone rollback-journal database. Newly present live WAL, SHM or
journal sidecars refuse automatic replacement.

After protected commit, recovery validates current canonical V6 through an
exact private byte copy and completes B. A closed-WAL current catalog is
accepted without normalizing or opening the live file with SQLite. Active
sidecars still refuse observation. Later V6 edits are retained; they are never
compared with old migration bytes or overwritten by the V5 backup. Recovery
cannot infer an expanded profile from its records.

    & $BridgePython -I -B -X utf8 $BridgeEntry recover @BridgeCommon

Recovery accepts no repository, new plan target or review digests. It reads the
retained journal and protected anchor and never constructs V5 LibraryApp on a
live V6 catalog. Repeat the explicitly selected capacity profile if the attempt
used the large profile.

Already rolled-back recovery revalidates the actual restored program/wrapper
and healthy canonical V5 while allowing later legitimate V5 edits. Unknown
precommit data, changed ownership, corrupt records or foreign sidecars stop
automatic recovery and retain the affected bytes.

Each attempt owns a fresh recovery workspace. Interrupted preparation and
publication artifacts remain recovery input, not proof of completion. A new
attempt uses a new workspace. A later explicit downgrade after committed V6
use is outside this fixed transition and must not discard new edits.

## Verification scope

Source suites use real canonical SQLite databases, the actual TUF client with
synthetic publisher keys, native file locks, filesystem program/wrapper
fixtures and the connected command. They cover precommit failure, interrupted
publication, fresh recovery, terminal revalidation, later V6 edits, capacity
archives and loaded-source identity.

Synthetic setup/interpreter/registration/child boundaries are declared in their
fixtures. They do not qualify a built standard installer, installed
cross-process B helper, physical Windows crash or protected Windows vault.
Actual managed Windows update, failed-health rollback, commit and recovery
remain a separate required gate before use on a real installation.

The exact initial connected source passed 43 complete Linux modules / 752
cases. A subsequent closed-WAL/cancellation review fix passed its three complete
affected modules / 68 cases. These counts overlap; they are not additive.
See [the retained complete gate](evidence/schema5-bridge-20261203/A-qualification.json)
and [the reviewed follow-up gate](evidence/schema5-bridge-20261203/A-peer-fixes-qualification.json)
for exact commits, source hashes and verification boundaries.
