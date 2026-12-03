# Genuine A0 → A5 → B6 native bridge receiver

This is reviewable receiver source. It does not build packages, create operator
environments, download runtimes or start a workflow. Its native command consumes
already produced, independently admitted artifacts and already prepared
operator environments. No native installation or product outcome has been
executed or established by this candidate.

## Current development identities and the required final rebind

| Role | Exact source | Meaning |
| --- | --- | --- |
| A0 | `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141` | Genuine schema-5 **source baseline**. The commit alone does not establish release, installer signing or publication provenance. |
| A5 | `86444b62b6fcbece9c836be0f68c2a75dcf7d96f` | Genuine schema-5 bridge, including the minimal owned-process startup correction. |
| B6 | `4110ff9924e3d284cbf14f6486b7c50567a43a19` | The exact composed schema-6 source used to implement this receiver. |

These implementation pins intentionally remain separate from later candidate
source and qualification results. The retained ResourceBroker admission-mutex
issue was found while connecting this actual native path. Its source
corrections are genuine A
`091a38bcb776c616e1f734a9064315ec19b1dd8d` and current B
`b70834a5330a77b69118d55c3f4cf22053636179`; their real Windows
paired receiver is a separate qualification. The old A48 and composed source
runs are unchanged.

**Do not admit an installation run from this draft's old development pins.**
After the exact source fixes have their actual platform evidence, the native
receiver, artifact identities and source-proof input contract need one explicit,
reviewed rebind. Old results must keep their original source attribution.
The current code cannot turn a source-only result into installed-update proof,
and no preexisting built artifact is assumed to exist.

## Supplied input contract

`schema_bridge_native_contract.py` is standard-library-only. It runs no
subprocess, application import or database operation. Its immutable result is
a test input observation, not a `VerifiedPackage`, publisher approval or
maintenance lease.

The top-level JSON has exactly these fields:

| Field | Exact meaning |
| --- | --- |
| `schema` | `carr-native-schema-bridge-input/1` |
| `authority` | `ISOLATED_SYNTHETIC_TEST_ONLY` |
| `repositories` | Separate ordinary absolute local checkouts for `a0`, `a5`, `b6`. |
| `builds` | The exact already-produced artifacts below for each of those roles. |
| `hosts` | Two separate already-prepared external operator-host receipts, `a0` and `a5`. |
| `qualification` | The independently retained full Linux and Windows source qualification documents for `a5` and `b6`, with exact source identities. |

Every artifact reference has exactly `path`, positive `bytes` and a complete
lowercase `sha256`. Inputs are ordinary unlinked local files; redirected
parents, aliases, changing file identities, duplicate JSON keys and nonfinite
values are refused. Receipts and archives have explicit finite bounds.

Each build contains:

- `wheel` and `wheel_receipt`. Genuine A0/A5 use the exact six-field result
  of their committed `packaging/source_wheel.py::verify_application_wheel`
  oracle. Current B uses that oracle\'s exact seven-field result, including
  `source_tree` equal to the full selected Git repository tree. A `src` subtree,
  a missing tree, extra fields or adding this new field to an old A receipt is
  refused. The native controller independently repeats the role\'s exact committed
  oracle against Git and requires the complete returned object to equal the
  receipt; no field is discarded.
- `setup` and `setup_receipt`. The actual compiled setup digest, length,
  source commit, application version, bundle digest, toolchain record and all
  seven captured maintenance helper hashes are required. Helper bytes are
  independently matched against the exact selected commit before any installer
  is executed.
- `target` and `target_receipt` for A5 and B6. They must be the existing
  stored two-member managed-update artifact: exactly the admitted
  `ResonanceSetup.exe` and literal `setup-build.json` bytes. The archive,
  receipt, every member length and the complete embedded setup digest are
  independently checked. A0 uses explicit null target fields because its setup
  is installed directly.

No package or receipt is treated as production signing authority. The receiver
uses fresh isolated test keys for its local TUF repository. They authenticate
only the exact test targets and the separately signed, fixed academic
publication-edition 5→6 plan.

### External host receipt

Each host receipt has exactly:

`schema, source_commit, wheel_sha256, python, prefix, site_packages, python_sha256, python_version, payload_sha256`.

The schema is `carr-native-schema-host-input/1`, the version is the actual
`[3, 11, 18]`, the interpreter is `prefix/Scripts/python.exe`, and the
packages are under `prefix/Lib/site-packages`. The complete actual
`carr_library` and `bootstrap` payloads must equal their exact verified
wheel. The payload checksum hashes canonical sorted ASCII JSON with one
trailing newline, produced by the contract's `json_bytes` function.

The actual child rechecks its executable digest, prefix, package discovery,
distribution version, every package file and all loaded origins. Its exact
source loader compiles the admitted bytes and does not execute a cached pyc.
The A5 maintenance command additionally performs its unchanged committed
wheel/host/helper admission before importing the coordinator. B never supplies
A's maintenance code.

These operator hosts must be prepared by the separately authorized packaging
step. This receiver neither installs a wheel into them nor manufactures a
successful host receipt.

### Source qualification documents

The draft requires the exact complete A48 source records and exact complete B
composed source records. A requires all 48 named full modules, zero failures,
zero skips and a successful runner exit on each OS. B requires all common,
platform, loopback and Windows-media groups from its exact composed source
qualification. Full tree and application-source tree identities must match.

A Windows source-test CPython 3.11.9 observation remains explicitly distinct
from the actual installed/native controller CPython 3.11.18 required here.
A later production rebind must also deliberately update this source-proof
contract; it cannot silently rename an earlier source record.

## Actual native sequence

The command is
`scripts/windows_schema_bridge_native_smoke.py`.
It requires the input file plus its independently retained SHA256, the exact
control commit, new disjoint work and evidence directories, a bounded timeout,
and explicit `--disposable-windows-account`. The account must have no existing
Resonance installation or menu folder. The runtime is Windows x64 CPython
3.11.18 with `-I -B -X utf8`, the existing pinned trusted-client/native-lock
closure, and no installed application in the controller environment.

Receipt, artifact-byte and prepared-host validation completes before even
read-only Git commands. Git then establishes exact clean checkouts and repeats
the committed wheel oracle and captured-helper checks. Only after that complete
admission can the native scenario start.

1. Install the exact already-produced A0 source-baseline setup into its fresh
   owned Unicode path. The copied executable remains under one retained read
   handle through the complete owned installer family; its actual handle/path
   identity, length and SHA256 are rechecked before and after execution, including
   a failed command. An actual installed A0 process creates the synthetic
   Ukrainian/Slovak source and private bibliography note through public APIs.
   Source bytes, quote, original catalog identity and reference identity become
   the independently retained baseline.
2. Provision one fresh nonce-bound test identity in the real Windows Credential
   Vault after proving that identity absent. The actual unchanged A0 ordinary
   TUF client and managed updater perform the **same-schema** hop to A5.
   The source and program identities are rechecked. This is a separate case
   from the later schema transition.
3. Show that the ordinary A5 updater still refuses a schema-6 application
   target. Invoke the real external `schema_bridge.py` host-description and
   `review` commands, retaining their literal source/wheel/host proofs.
4. Start one independently owned fault worker. It waits for the real paired
   transaction journal, validates the exact published preparation, intent,
   program proof and pairing through the genuine shared record parser, and
   acquires a **normal writer lease only on that fresh staged-data root**.
   It revalidates that root's identity and original V5 database before emitting
   the handshake. The parent confirms the actual worker PID remains alive.
5. Run the real external A5 `apply` command while that staged writer remains
   held. Acceptance requires the observed nonzero fixed staged-health-helper
   boundary and the matching handshake. The fault worker releases normally only
   after the actual apply process family has settled. It never touches the live
   root's lease, a journal, migration code or signatures.
6. Independently verify restored A5 program bytes, wrapper/registration and
   genuine live V5 bytes before reopening them with the actual installed A5.
   The protected anchor must still identify A5. Run the real external
   `recover` command and verify/restore the genuine pre-migration backup
   into a separate fresh root.
7. Use new recovery/cache directories and a fresh real review for the successful
   A5→B6 attempt. The separately signed plan, normal native installation lease,
   retained admission/writer owners, installed B staged helper, paired journal
   and protected commit are all the actual production paths.
8. Use an actual installed B process to change the publication edition and
   private note and add another source. Select supported closed WAL mode for
   this fixture. A's external process observes current raw files without
   constructing A's LibraryApp or opening the live V6 database with SQLite.
9. Run the real external A5 `recover` after the successful protected commit.
   Require every current B database/payload byte to remain identical. Reopen
   with actual installed B and verify the later edition, private note and new
   source as well as the unchanged original source and quote.
10. Perform only the owned standard uninstall, remove only the owned test
    credential after uninstall succeeds, and recheck all source/host/input
    identities. If uninstall fails, keep the protected identity available for
    real recovery and retain that failure.

### A0 admission boundary

The exact A0 source baseline has no bridge `_maintenance_gate` API. Its
ordinary updater still uses its unchanged actual installation and writer
guards. The receiver observes the exclusively owned synthetic library idle
before and after that ordinary transaction; it does not claim a retained
A5-style resource gate for this old baseline. It does not shim an API or hold
A0's ordinary gate across the baseline's own backup.

The A5→B6 command must retain all of its genuine owners. The separately found
nested admission-file observation bug is not hidden or bypassed by this
receiver.

### Fault and cleanup evidence

The failed helper's internal stderr is suppressed by the actual existing A
runner. The receiver therefore reports only what it observes:
`fixed_staged_helper_nonzero_after_staged_writer_handshake`.
The hidden child-error reason remains `NOT_OBSERVED`. It does not claim an
unseen particular traceback or inject a false health result.

Every external application/installer/helper command is an actual owned Windows
Job family. Natural completion includes descendants; failure cleanup settles
that same family before the command log closes or the caller releases its
ownership scope. Startup/PID-observation failures retain ownership. Cleanup
and evidence failures cannot overwrite a prior failure or become success.
Original command logs, phase outcomes, source admission, synthetic public
publisher metadata, protected-state observations and final state are retained.

Success requires the complete ordered 20-step scenario, all native families
quiescent, no cleanup error, exact preserved later B bytes and unchanged inputs.
A partial MainLoop/process exit, an unverified failed command, or an incomplete
final record cannot count as native acceptance. The owned work remains for
review rather than being removed with a broad recursive cleanup.

## Portable source contracts and current limits

`tests/schema_transition/test_native_bridge_contract.py` has 14 portable
unittest methods with multiple boundary cases. It uses small actual synthetic
files for artifact/receipt validation and explicit doubles for the controller's
ownership/error boundary. It never runs a setup, Python product process or
native updater. Cases reject missing/mismatched wheel/setup/target receipts
before any external command, altered installed-host files, rebound/partial
source proofs, aliases, unrelated fault results, incomplete final sequences,
postcommit byte loss and lost process/credential ownership.

The original 13 portable methods on exact `a8d6142c24745eeebd299548ad8d0e859efd3d61`
actually passed the independent source-only run `47099262648`, job `144228374772`,
on CPython 3.11.18. That run executed no application, setup or native updater.
This later role-specific wheel-receipt correction adds one method with seven
rejection variants and updates the synthetic B fixture to the actual seven-field
oracle shape. Its 14-method gate is **NOT_RUN**; no old result is transferred.

The actual native sequence remains **NOT_RUN**. This correction creates no
workflow or ref. Actual release provenance, production publisher authorization,
Authenticode qualification, NVDA and deliberate crash-window execution are not
claimed. The final corrected source identities, complete artifact receipts and
already admitted native environments remain prerequisites for the explicit
later installation phase.
