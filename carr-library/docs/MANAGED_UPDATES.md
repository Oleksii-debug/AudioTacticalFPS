# Standard managed updates

The existing portable updater continues to reject an `app` directory beside
`managed-install.ini`. A standard installation also owns a cached setup, an
uninstaller, a fixed per-user registration and three Start-menu shortcuts.
Replacing only `app` cannot update or recover that complete installation.

`security.managed_installation.ManagedUpdateTransaction` uses the existing
canonical TUF client, complete-library backup, protected Windows vault anchor and
shared owned-process runner. It does not configure a publisher, trust root,
endpoint, renewal policy or signing key. The normal client review dialog prepares or resumes a verified package. An explicitly
configured installation can then review Apply and an optional restart through
the same external maintenance host and protected transaction described below.
The existing trust CLI now provides foreground `apply-managed-update` and
`recover-managed-update` commands in an independently trusted installed host
outside the program directory. They reuse this same transaction and native
setup owner. Foreground commands do not detach children or stop unrelated work; actual
application and resource leases refuse busy admission.


## Complete desktop runtime and separate maintenance owner

The existing FULL lock now contains 57 dependency pins. Its single sealed
installation includes the unchanged six reviewed trusted-client versions,
including TUF and securesystemslib, as well as the Word client and the bounded automatic OCR language detector. With the selected
spelling component the existing builder produces 58 runtime SBOM components and
59 wheels including the application. Check and Download execute in that actual
desktop interpreter; the external host does not lend it Python dependencies.
The ordinary offline bootstrap installs and verifies this complete closure once.
No package is added to an installed application and no second installer exists.

The core17 installation and separately prepared trusted20 maintenance profile
remain unchanged. A profile lacking a required reviewed trusted dependency
refuses the optional configured controller before advertising working checks or
creating its update cache. Reading, saving, export, backup and recovery remain
available. Runtime availability alone never enables an update source or creates
either protected anchor.

The external maintenance environment is still independently provisioned and
sealed outside the replaceable FULL application. The owner must supply its
existing trust root, policy, selected repository, two protected identities and
explicit configuration digest. Current installed-runtime checks verify package
bytes, versions and retained notices without contacting a publisher or activating
anything. Actual configured A-to-B execution, manual NVDA, signing and each
package's transfer rights remain separate acceptance requirements.


## Foreground installed maintenance host

Provision the external Python environment and its exact application wheel through
the installation's reviewed owner process. Install that wheel with
`pip install --no-index --no-deps --no-compile <reviewed-wheel>`, alongside the
independently reviewed pinned trusted-client dependencies. This command is a
preparation example, not permission to obtain or trust an arbitrary wheel.

The application wheel carries exactly seven existing maintenance source files
under `share/resonance-maintenance`, in their original relative layout. The
source-wheel verifier checks this fixed map against committed source bytes and
the complete wheel RECORD. The foreground command checks the fixed installed
inventory, every helper hash and its own command-module hash in the selected
wheel's RECORD. RECORD is provenance inside the already trusted host, not a new
publisher trust anchor. An extra file, helper bytecode, changed helper, missing
entry or alternate module path is refused. The host runs with `-I -B -X utf8`;
`-B` does not make previously compiled helper bytecode acceptable. An explicit
external Python bytecode-cache prefix is refused as well.

Keep the external environment separate from the program being replaced, research
data and recovery work. Supply the existing independently pinned TUF bootstrap,
product/channel/build policy and two separately provisioned Windows vault
identities. The commands never create, reset or infer missing protected
credentials. A current existing research schema is required. Host construction
refuses older or missing schemas through the existing SQLite owner before any
migration or update backup; ordinary application schema migration behavior is
unchanged. A future unsupported data migration still requires separate review.

A normal external PowerShell invocation has this shape; replace the placeholders
only with the installation's independently reviewed configuration:

```powershell
$trustedHost = 'C:\TrustedResonanceHost\Scripts\python.exe'
$maintenanceInputs = @(
  '--bootstrap', 'C:\ReviewedPublisher\root.json',
  '--bootstrap-sha256', '<independently-pinned-root-sha256>',
  '--product', '<configured-product>', '--channel', '<configured-channel>',
  '--current-build', '<installed-build-number>',
  '--program-root', 'C:\Program\Resonance',
  '--data-root', 'C:\Research\Library',
  '--work', 'C:\Maintenance\Recovery',
  '--active-reference', '<provisioned-active-reference>',
  '--active-binding', '<provisioned-active-binding>',
  '--active-profile', '<provisioned-active-profile>',
  '--pending-reference', '<separate-provisioned-pending-reference>',
  '--pending-binding', '<separate-provisioned-pending-binding>',
  '--pending-profile', '<separate-provisioned-pending-profile>'
)
& $trustedHost -I -B -X utf8 -m carr_library.security apply-managed-update @maintenanceInputs `
  --repository 'C:\ReviewedPublisher\OfflineRepository' `
  --cache 'C:\Maintenance\DownloadCache' --target '<reviewed-signed-target>' `
  --reviewed-sha256 '<reviewed-target-sha256>'
```

Finish current work and close the installed application first. The command
revalidates the signed release and package; a bare pathname or hash cannot
authorize execution. The existing resource broker holds its real maintenance
admission lock, refuses any live reservation and prevents new reservations or
policy changes until the transaction ends. Its separate short snapshot gate
still permits the real complete-library backup. The standard installation's
exclusive native lease then excludes all ordinary installed entrypoints.
Nothing is killed or forcibly detached to obtain either lease.

Recover an interrupted activation from the same trusted environment and the
same protected owner configuration:

```powershell
& $trustedHost -I -B -X utf8 -m carr_library.security recover-managed-update @maintenanceInputs
```

Recovery needs neither the repository nor a new download. It uses the immutable
record selected by the protected pending anchor, restores A before commitment
or finishes committed B, and never automatically downgrades a protected build.
The command returns ASCII-safe JSON containing the exact original Unicode paths
and a separate installed-helper receipt. Keep the program, retained versions and
recovery directory if it reports failure; do not reset credentials or remove a
pending record to force another attempt.

These commands provide the local production entrypoint. Actual publisher service
configuration, external host provisioning, signing and distribution clearance
remain independent owner inputs. The running desktop does not silently spawn
or authorize an update when the user only chooses Download.

## Configured desktop Apply

The desktop accepts a prepared, data-only owner configuration and its independently
recorded SHA256:

```powershell
& 'C:\Program\Resonance\app\.venv\Scripts\python.exe' -I -B -X utf8 -m carr_library `
  --data-dir 'C:\Research\Library' `
  --update-configuration 'C:\ReviewedOwner\update-host.json' `
  --update-configuration-sha256 '<independently-recorded-configuration-sha256>'
```

Both arguments are required together. An invalid configuration disables this
update route while ordinary reading, saving, export, backup and recovery remain
available. The configuration must name the already selected library. There is
no default site, publisher, credential provisioning, host-building command or
arbitrary helper-module path in this flow.

The existing offline schema-1 object has these fields:

| Field | Required contents |
| --- | --- |
| `kind` | `carr-managed-update-host` |
| `runtime` | `root`, `manifest`, `sha256`, `python` |
| `installation` | Existing standard `root` and separate recovery `work` |
| `library` | The existing current-schema research directory |
| `publisher` | `product`, `channel`, base64 `bootstrap`, `bootstrap_sha256`, `current_build`, `data_schema`, `max_package_bytes`, `max_unpacked_bytes`, `max_files` |
| `repository` | `endpoint: null`, signed `target`, `tls_ca_pem: null`, integer `timeout` from 1 to 3600 |
| `anchors` | Distinct `active` and `pending` objects, each with `reference`, `binding`, `profile_id` |
| `close_timeout` | Integer seconds from 1 to 300 |
| `operation_timeout` | Cooperative operation seconds from 60 to 7200; native setup/health caps remain at most 1800 seconds |

The runtime is independently installed and sealed outside the target program,
research library and recovery work. Its manifest is a separately retained
`{"schema":1,"files":{"relative/path":"sha256",...}}` object outside every managed
payload root. The exact complete inventory is bounded to 100,000 files, 4 GiB per
file and 32 GiB in total. The chosen venv interpreter and all seven installed
maintenance data files must be included; unsealed files, links, bytecode in the
fixed helper tree and changed directory identities refuse. The helper layout
is derived only from the selected venv prefix and the existing seven-file
loader. On Windows, a venv's independently sealed `pyvenv.cfg` must point to
its real base interpreter within this same sealed runtime root. The fixed
supervisor starts that interpreter directly with the reviewed venv route, so
the READY process ID is the actual owned supervisor rather than a launcher
which has already exited. No base-runtime path outside the seal is accepted.

Use the existing reviewed Windows runtime and installation/wheel tooling to
provision this external environment. Install the application wheel with
`--no-compile`, and run with `-I -B -X utf8` and no external bytecode cache.
Configuration and seal creation belong to the installation owner; neither
Update nor Apply copies the running application into a new trust authority.

In Help, Check for updates, choose the offline repository, review the exact
release and download its verified package. The subsequent Apply dialog shows
the installation, original library and backup/recovery behavior. Restart is
unchecked and Cancel is the default. Preparation captures only the freshly
verified offline metadata/target, launches the fixed installed supervisor and
requires its exact request digest, release and live process ID in READY.
READY is not an application change or an activation receipt.

When preparation returns, the original window closes through its normal
Close event and unsaved-work decisions. A veto or stale/changed library cancels
and reaps the uncommitted supervisor through the existing desktop executor.
The original application lease remains held until its event loop and all
prepared-owner cleanup finish. Only an accepted normal Close publishes the
exact durable COMMIT. If publication becomes uncertain, the desktop retains
the supervisor's report location and does not kill a possibly committed owner.

After COMMIT, the supervisor calls the same foreground CLI factory. That factory
uses the fixed installed helper loader, both already provisioned protected
stores, same-connection current-schema admission and the real resource broker's
idle lease. The supervisor then waits for the actual exclusive installation lease
from that exact returned adapter's helper module. The captured native lease is
borrowed only in that same process/thread by the exact returned transaction; it is never serialized as recovery authority or relabeled
for another installation. Backup, activation, complete health, protected commit
and rollback remain the existing transaction's work. Deadline expiry preserves
the existing native-family cleanup and protected recovery rather than abandoning
a live installer.

The bounded `result.json` records the actual result and transaction phase.
A selected restart rechecks the completed B ownership and interpreter under a
shared installation lease and supplies the original library and configuration.
Its spawn receipt says `STARTED_NOT_QUALIFIED`: observing a successful new
desktop is a separate native acceptance requirement. The foreground recovery
command above remains available if the desktop or host was interrupted.
Portable handoff tests use real TUF, files, leases, Futures and owned short-lived
processes with explicit native setup/credential boundaries; they do not establish
Windows setup, audible output, NVDA or publisher qualification.

## Captured transaction

1. The configured TUF client verifies the independently pinned publisher root,
   metadata, version, expiry, product/channel/schema, target length and digest.
   The target has exactly `ResonanceSetup.exe` and `setup-build.json`.
2. The external host acquires its idle guard and the actual exclusive
   installation lease. A live application holds a shared lease and refuses this
   admission. A PID or pathname alone cannot stand in for that lease.
3. The transaction captures A's original marker, ownership receipt, fixed
   uninstall files, exact registry values and three shortcut byte strings. Its
   data-only proof binds the selected A and B setup/bundle hashes to one root
   and one random transaction. The complete research backup is verified by the
   existing backup implementation before activation.
4. The exact B setup receives a duplicate of the live lease. The fixed helper
   verifies its final path and exclusive sharing mode. A shared application
   handle cannot be relabelled exclusive. A's `app` and maintenance cache move
   to a retained sibling; B bootstraps at its final application path.
5. The marker remains `updating` while Inno installs its wrapper. The external
   owner waits for the exact process family to stop before health checks,
   recovery, stream closure or lease release. No ordinary application may enter
   a pending environment. State and readiness are read under its shared lease.
6. B's complete inventory, source/wheel identity, runtime self-test, package
   version and native wrapper must match. Only then does the protected anchor
   advance. The complete marker is the final application admission step.

Before the anchor advances, a failure restores all of A's app/cache, ownership,
uninstaller, registration and shortcuts. Failed B files remain in a separate
retained sibling. An absent or empty failed registration can be captured as
inert evidence and repaired. Recovery writes and flushes the exact original
`InstallLocation` first, so an interrupted replay can be recognized on retry.
A nonempty registration with another or missing root binding requires review;
it is not treated as permission to overwrite unrelated values.

After the protected anchor advances, recovery checks and completes B. It never
lowers the protected build or pretends that returning to older code preserved
the accepted authority. A and the research backup remain available for reviewed
recovery. The transaction never restores, retargets or deletes the live research
directory as a side effect of replacing program files.

## Protected recovery records

`ManagedUpdateTransaction` requires the explicit `pending_anchor` keyword in
addition to its existing active build anchor. The owner provisions two distinct
protected stores. In Windows these use separate `WindowsVaultAnchor` references
and bindings through the existing credential vault; the updater never creates,
resets or silently adopts a missing protected credential. Equal active/pending
objects or vault identities are refused. Rebinding a live transaction's stores,
vault backend, roots or policy also refuses.
Both stores remain under the existing transaction lock. A configured store must
compare the expected value freshly and invoke the final guard before writing;
the guard checks retained bytes and owner bindings without recursively loading
that store.

The active anchor keeps its existing TUF build/target identity. A separate
pending generation selects one immutable recovery record, bounded to 16 KiB,
for the existing prepared, activating, health-checked, complete or rolled-back
phase. The record binds the program/work/research directory identities, trusted
publisher policy, protected-store configuration, original wrapper and setup
proof hashes, backup and authenticated release. Each publication first writes
and syncs those exact bytes, then advances the pending anchor by compare-and-set,
then writes `managed-activation.json` as a readable hint. Pending generations
remain monotonic across terminal records and a retry of the same B package.

Fresh recovery derives authority only from the protected pending record. A
missing, stale or coherently replaced local hint cannot change that selection.
The retained original wrapper is checked against its independently protected
digest before any restoration. Missing or changed protected records and original
wrapper bytes require owner review. A failed final hint write remains
recoverable from the protected record. An old unprotected journal, including a
claimed terminal phase, is never promoted into trusted recovery state. Owner
review is required for that legacy situation.

This checkpoint protection keeps the existing exclusive borrowed lease, owned
child cleanup, full-wrapper rollback and protected active-build commit order.
A pending record cannot authorize a new package or lower the active build. The
native acceptance fixture explicitly provisions its own second random temporary
vault identity and deletes both only after the complete native flow succeeds;
an interrupted fixture retains the available protected identities for recovery.
The correction requires its own exact-source portable and native follow-through;
previous A-to-B receipts do not qualify these new checkpoints.

## Source-bound transfer target

`packaging/windows_installer/create_update_target.py` accepts a complete local
`build_setup.py` output and an exact expected source commit. It rechecks the
sealed payload manifest, application wheel, template, helper inventory, compiled
setup and receipt. It calls the existing delivery audio-inventory gate before
creating any transfer target. Both `audio/` and `audio-runtime/` layouts, and
audio flags without those paths, remain refused until their existing rights
requirements are satisfied. Wrapping those bytes in an EXE does not authorize
their transfer. Use an eligible core bundle and configure local audio separately.

```powershell
python packaging/windows_installer/create_update_target.py `
  --prepared C:\Build\ExactSetupB `
  --source-commit <exact-40-character-commit> `
  --output C:\Build\NewUnsignedTarget
```

The new directory contains `managed-update.zip` and `target-build.json`. The ZIP
has exactly the setup and its receipt. Final cancellation, changed compiler
inputs, mutated staging and an occupied output destination refuse publication.
The report is an unsigned build record, not TUF approval, Authenticode, native
acceptance or a production release. The existing independent publisher must
authorize the exact ZIP digest in its own signed repository metadata.

## Validation and native gate

The portable suites use actual official TUF verification, signed synthetic local
repositories, real filesystem backups and actual operating-system leases. The
setup executable, bootstrap and registry in those tests are explicitly synthetic.
They cover A→B, complete-wrapper rollback, missing-app recovery, committed-anchor
recovery, live application exclusion, interrupted registry replay, exact legacy
helper inventories, opaque-setup audio transfer refusal and final publication
races. They do not establish native Inno acceptance.

`scripts/windows_managed_update_smoke.py` requires two distinct real compiled
setups in an otherwise clean isolated Windows account, the exact prepared B
directory, a source-bound installed host wheel and the optional hash-locked
trusted-client dependencies. It installs A, creates an original synthetic
library, verifies actual app-lease exclusion, applies real B with one explicit
post-health refusal to prove full A wrapper recovery. It also interrupts a second
real B activation before rollback and uses the actual external production
recovery command to restore A. It then applies B through that same foreground
production CLI, confirms committed B through recovery,
verifies/restores its research backup, then uses B's actual Repair and Uninstall.
The temporary Windows vault anchor is removed only after the successful native
flow; an interrupted probe keeps its recovery identity and protected anchor for
review. Synthetic publisher keys stay in memory and are not production keys.

```powershell
python -I -B -X utf8 scripts/windows_managed_update_smoke.py `
  --setup-a C:\Build\SetupA\compiled\ResonanceSetup.exe `
  --build-a C:\Build\SetupA\setup-build.json `
  --prepared-b C:\Build\ExactSetupB `
  --source-a <exact-A-commit> --source-b <exact-B-commit> `
  --work C:\NativeProof\NewManagedWork `
  --report C:\NativeProof\NewManagedReport
```

The probe must actually finish on Windows before `managed-update.json` can say
PASS. Native setup/update, Authenticode, production publisher configuration and
NVDA are separate evidence. The source implementation and Linux regression
results do not turn those pending acceptance requirements into success.


## Optional owner-configured HTTPS acquisition

The default installation still has no publisher key, update endpoint or account
configured. The transport implementation does not invent or activate any of
those inputs. An owner may explicitly provision a **schema-2** configuration
with the same runtime, installation, research-library, publisher, protected
anchor and deadline fields described above. Schema 1 remains offline-only.

For schema 2, the existing `repository` object contains:

| Field | Required meaning |
| --- | --- |
| `endpoint` | One canonical HTTPS origin and trailing-slash base path, for example an owner-controlled equivalent of `https://updates.example.invalid/stable/`. This documentation address is not a service. |
| `target` | The selected signed target, using canonical ASCII path components. The client appends only the fixed `metadata/` or `targets/` namespace beneath the configured base. |
| `tls_ca_pem` | `null` for the platform's verified CA roots, or at most eight public CA certificate PEM blocks within 32 KiB. Private keys, credentials and TLS-disable settings are refused. |
| `timeout` | An integer from 1 to 3600 seconds for each complete metadata check or package download, not a new allowance for every response. |

The independent owner-configuration SHA256 binds these fields together with the
existing publisher/bootstrap policy. The TLS certificate authenticates the
configured server connection; it does **not** replace TUF's independent root,
role signatures, rollback protection, expiry, product/channel/schema admission,
signed target length or target digest. The six reviewed trusted-client
dependency pins are unchanged. The public Python client remains
`LocalRepositoryClient`, with an optional `HTTPSRepository` configuration and
explicit `allow_network=True` only for a user-approved online operation.

In Help → License and signed updates, the existing offline-folder action remains
available. An explicitly configured HTTPS source adds **Check configured HTTPS
repository**. Its confirmation shows the exact configured address and defaults
to No. Checking only retrieves signed metadata. The later download review
states that it will contact that same source again. Apply separately discloses
and approves its final online recheck before preparing the verified **offline**
handoff. None of these operations changes the default reading, saving, export,
backup or recovery permissions.

The endpoint cannot be edited by repository metadata or a document. The client
refuses redirects, alternate origins, credentials in URLs, query/fragment
aliases, percent-encoded traversal, proxy configuration, cookies, content
encoding and ambiguous HTTP framing. The fixed HTTPS worker uses certificate
and hostname verification with TLS 1.2 or later. Only GET requests beneath the
configured base are admitted; no library documents are sent. An operation has
at most 40 requests and one parent-owned monotonic deadline. The existing native
process-family owner bounds DNS, connect, TLS handshake, headers and slow body
delivery and confirms cleanup before closing its private files. Native file
hashing and TUF validation keep their existing integrity checks.

A cancelled or interrupted target retains its inactive local prefix under the
existing signed-digest checkpoint name. A fresh check still verifies current
metadata. Retrying reads the source again, compares the saved prefix, appends
only the missing suffix and passes the complete stream to TUF before any
package is published. This is verified local resume; it does not claim HTTP
Range transfer or avoided network bandwidth. A changed or foreign checkpoint is
preserved for explicit review, never silently accepted as publisher approval.

The configured external maintenance host remains **network-free**. Its request
still names only the exact private offline metadata/target snapshot. It
reverifies that snapshot and uses the same seven packaged helpers, protected
active/pending anchors, same-connection current-schema admission, installation
lease, resource broker, backup, health and recovery transaction. Schema 2 grants
no network authority to the host and does not introduce a second updater.

Portable policy/consent controls and the explicit
`tests/loopback/test_update_repository_https.py` suite exercise synthetic keys,
real loopback TLS, certificate/hostname refusal, signed metadata and target
failures, deadline/cancellation, retained resume and owned-child cleanup. The
required runner admits numeric loopback only for this exact suite and its two
previous local-service fixtures; unlisted suites and external names remain
offline. These controls do not qualify a real publisher endpoint, account,
production deployment, signing service or private authority. Those remain
**NOT_CONFIGURED** until the owner supplies and separately qualifies them.
