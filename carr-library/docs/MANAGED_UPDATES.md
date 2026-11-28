# Standard managed updates

The existing portable updater continues to reject an `app` directory beside
`managed-install.ini`. A standard installation also owns a cached setup, an
uninstaller, a fixed per-user registration and three Start-menu shortcuts.
Replacing only `app` cannot update or recover that complete installation.

`security.managed_installation.ManagedUpdateTransaction` uses the existing
offline TUF client, complete-library backup, protected Windows vault anchor and
shared owned-process runner. It does not configure a publisher, trust root,
endpoint, renewal policy or signing key. The normal client review dialog still
prepares a verified package; applying it requires an external idle maintenance
host outside the program directory. That host must be supplied by the explicit
installation integration and must not stop an unrelated application or job.

## Explicit external apply and recover

The public operator entry is
`packaging/windows_installer/managed_update.py`.
Run it with a separately installed, reviewed Windows Python environment and its
matching source checkout. The host interpreter, package, checkout and fixed
maintenance helpers must all be outside the program, research and recovery
directories. Parent aliases, junctions, overlapping roots, changed helper files,
a source-shadowed package or a different installed package are refused.

The normal installed launcher does not yet dispatch this external command.
The Help download flow ends with a verified package. This external operator
entry provides apply and recover; it does not establish an integrated,
single-launcher activation experience.

Prepare the explicit owner update-source configuration used by the current
download controller. It contains the product/channel/build floor, target,
independently pinned publisher root, separate transfer cache and selected local
or HTTPS repository. Review its exact SHA256 and the signed package SHA256.
The protected vault anchor must already exist with the exact product, profile
and installation binding. This command refuses a missing anchor and never
provisions one automatically.

For example, from the independent maintenance environment:

```powershell
C:\Maintenance\host\Scripts\python.exe -I -B `
  C:\Maintenance\source\carr-library\packaging\windows_installer\managed_update.py apply `
  --program C:\Applications\Resonance --data C:\Research\Library `
  --recovery C:\Recovery\ResonanceUpdate `
  --configuration C:\UpdateSettings\reviewed-source.json `
  --configuration-sha256 <reviewed-configuration-sha256> `
  --package-sha256 <reviewed-signed-package-sha256> `
  --anchor-profile <existing-profile> --anchor-reference <existing-vault-reference>
```

Apply reopens the reviewed configuration, verifies the current signed target
and obtains a new publisher-issued package receipt in that process. A saved
pathname or checksum alone is not authority to install. The current transaction
then holds the actual library admission gate, rejects existing library
operations, holds the library writer and takes the exclusive installed-app
lease. Its nested backup operations borrow only those same live owners in the
same process and thread. Ordinary writer/broker callers retain their existing
non-reentrant behavior. Close the installed application and finish active
library jobs before retrying a refused admission.

Recovery uses the same explicit program/data/recovery/configuration/anchor
arguments with `recover` in place of `apply`, and omits
`--package-sha256`. It reads the existing transaction journal and protected
anchor; it does not create a transfer client or obtain a new release. Keep the
retained previous version, backup, journal and protected anchor intact when an
operation reports incomplete recovery.

Successful commands emit `carr-managed-maintenance/1` followed by
`carr-maintenance-host-proof/1`. The latter binds unchanged complete
source/installed package and helper inventories across the operation. Review
the command exit status and both records; a printed partial record followed by
an error is not success. These records do not establish publisher production
readiness, signing, physical accessibility or automatic activation from the GUI.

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
library, verifies exact configuration/package digest refusals and actual
app-lease exclusion through the public external command, applies real B with
one explicit post-health refusal through the public parser to prove full A
wrapper recovery, then applies B successfully through the external command.
It calls public recovery after both rollback and commit, requires three matching
external host proofs, verifies/restores the research backup, then uses B's
actual Repair and Uninstall.
The temporary Windows vault anchor is removed only after the successful native
flow; an interrupted probe keeps its recovery identity and protected anchor for
review. Synthetic publisher keys stay in memory and are not production keys.

```powershell
python -I scripts/windows_managed_update_smoke.py `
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
