# Standard managed updates

The existing portable updater continues to reject an `app` directory beside
`managed-install.ini`. A standard installation also owns a cached setup, an
uninstaller, a fixed per-user registration and three Start-menu shortcuts.
Replacing only `app` cannot update or recover that complete installation.

`security.managed_installation.ManagedUpdateTransaction` uses the existing
TUF client, complete-library backup, protected Windows vault anchor and
shared owned-process runner. It does not configure a publisher, trust root,
endpoint, renewal policy or signing key. The client review dialog prepares a verified package and offers a separate,
explicit Apply action when an independently configured external maintenance
host is available. That host uses the existing transaction and must remain
outside the program and research directories. It never stops an unrelated
application or job.


## Configure the explicit signed-update flow

The current integration accepts a selected local, signed repository and an
optional owner-configured HTTPS repository. The same independent TUF publisher
policy authenticates both routes. The application discovers no endpoint and
supplies no publisher keys. Both the owner configuration and its independently
supplied SHA256 are required. An unavailable update configuration leaves reading,
saving, export, backups and recovery available.

Launch the desktop through its verified installed Python entrypoint when
supplying these arguments:

```powershell
& 'C:\Program Files\Resonance\app\.venv\Scripts\python.exe' -I -B -m carr_library `
  --data-dir 'D:\Research\MyLibrary' `
  --update-configuration 'D:\UpdatePolicy\prepared-owner.json' `
  --update-configuration-sha256 <independently-supplied-64-character-sha256>
```

The ordinary native launcher keeps its existing argument contract. Do not pass
these configuration arguments to that launcher or substitute an ambient Python.
The library in the configuration must equal the current selected library.
Changing its object, root, configuration or captured directory identity makes a
pending review stale; it cannot close a replacement library.

The owner supplies one of two bounded, data-only JSON documents:

| Document | Required authority and paths | Effect |
| --- | --- | --- |
| `carr-managed-update-provision`, schema 1 | Exact A bundle, ownership and setup hashes; independent publisher policy; selected library; separate program, recovery and new external runtime paths; new runtime-manifest and prepared-configuration paths; protected anchor reference and binding | Enables **Prepare update host**. It grants no permission to Apply. |
| `carr-managed-update-host`, schema 1 | Exact external-runtime manifest and its digest; fixed interpreter and maintenance paths; the same publisher, library, program, recovery and protected-anchor identities | Enables a separate Apply review after the package has been verified. |

The publisher policy contains its independent TUF bootstrap bytes and digest,
product, channel, current build, data schema, package/unpacked byte limits and
file limit. The repository object has the exact target name and an integer
`timeout` from 1 through 3600 seconds. Keep `endpoint: null` and
`tls_ca_pem: null` for offline-only selection. An online configuration supplies
one explicit HTTPS base URL ending in `/`; user information, query strings,
fragments, path aliases and redirects are refused. Optional `tls_ca_pem` is a
bounded, explicitly supplied CA certificate, permitted only with that endpoint.
An omitted CA uses the platform TLS trust store. TLS and TUF are separate checks:
a valid TLS connection never grants publisher authority or verifies a package.

Each check or download has one original absolute transfer deadline across its
metadata requests, target bytes and resume attempt. A redirect, malformed
response, unexpected encoding, failed certificate or changed target is a
refusal, with no fallback to another site. The anchor object contains only its
protected reference, binding and profile ID; it does not contain a credential or
create a new authority. A missing Windows vault anchor must be resolved by the
owner through the existing provisioning policy.

Program, research library, recovery work and external runtime must be separate.
Recovery work must share the installation filesystem. The owner document and
external runtime manifest stay outside every managed payload, so replacing the
application or retaining a failed attempt cannot rewrite its authority.

### Manual checks and optional idle metadata checks

Checks remain manual by default. **Allow idle signed-update checks** requires
an explicit confirmation whose default is No. Consent is saved against the exact
selected configuration digest. It must be reviewed again after the preparation
recipe becomes a different prepared-host configuration. Invalid or stale saved
consent leaves checks manual.

An enabled timer uses the desktop's existing serial worker only while the host
is idle, at most once an hour, with its original 60-second outer allowance.
It rereads the saved consent and current configuration before contact and at
the existing cancellation checkpoints. It reads signed metadata only: it cannot
download a target, Apply an update, close work, open a review dialog or move
focus. An available release becomes a readable status for later manual review.
License renewal has its separate existing consent and provider.

### Pause, resume and discard a damaged retained download

**Cancel current operation** stops the owned transfer and keeps only an
unverified private prefix. Choosing **Download or resume verified package**
again reviews current signed metadata, resumes the same target where the server
supports the requested byte range, and verifies the complete signed length and
hash before publication. A server that returns a full body starts that
unverified prefix over. A 100-percent byte count alone is not success; measured
progress stays below completed until the verified package receipt returns.

A damaged full-length prefix can fail the whole-target TUF hash check again on
every retry. Repeating Download does not repair or authenticate those bytes.
The application deliberately does not delete retained material automatically.
There is no discard button in this integration. Use this narrow manual recovery:

1. Cancel the current operation, wait for its owned process to settle, and close
   the application. Do not remove files while a download, preparation or Apply
   is active.
2. Obtain the exact recovery-work directory from the independently reviewed
   owner configuration and the full 64-character package SHA256 from the signed
   release review. Do not use a path or digest supplied by an error page.
3. For an HTTPS prefix, inspect only
   `<work>/download-cache/online/downloads/partial/<SHA256>/`.
   Remove its ordinary `response.part` and `request.json` files, if present,
   then remove that directory only if it is empty. Never use recursive deletion.
   If it has another entry, a link, a reparse point or an unexpected type, leave
   it for owner review.
4. If the error explicitly says **Cached package is corrupt**, inspect only
   `<work>/download-cache/online/downloads/<SHA256>.zip` for an HTTPS selection,
   or `<work>/download-cache/offline/downloads/<SHA256>.zip` for a local
   selection. Remove only that ordinary corrupt cache file. A successfully
   verified cached package needs no removal.
5. Reopen with the same independent configuration, check the signed release
   again, and choose Download. The entire target must pass TUF verification
   again before it can become a package capability.

Do not delete the cache's `metadata` directory, trust bootstrap, configuration,
protected anchor, handoff/transaction records, installed application, backups
or research library. This recovery discards only the named unverified prefix or
explicitly corrupt cached target; it does not change trust or reverse an Apply.

### Prepare the external host

Open **Help → License and signed updates → Prepare update host** when an explicit
preparation recipe is configured. Review the displayed destination and source
bundle hash. The confirmation defaults to **No**. Preparation runs in the
desktop's existing cancellable worker.

Preparation takes a real shared installation lease, verifies the complete
manifest-declared A distribution and its ownership receipt, and copies only
those verified distribution files. It copies the current seven maintenance
helpers: `maintenance.py`, `installation_lease.py`, `bundle_verifier.py`,
`managed_installation.py`, `windows_job.py`, `cleanup.py` and
`capture_types.py`. The active virtual environment, private models, voices,
references, state and research library are excluded. Exact reviewed pip
implementation files under the packaged runtime remain subject to the same
ownership, path and hash checks; this is not an admission for arbitrary
`models` directories.

The existing offline installer creates a fresh environment at its final
external path using the current owned-process runner. The host then checks its
actual installed updater/TUF/cryptography imports, seals the complete runtime,
and publishes the new manifest and owner configuration without replacing a
competing destination. A failed attempt is retained for review. A visible
configuration remains reported as published even if its final acknowledgment
fails; retrying does not silently replace it.

The same explicit preparation is available without opening the desktop:

```powershell
& 'C:\Program Files\Resonance\app\.venv\Scripts\python.exe' -I -B -m carr_library `
  prepare-update-host --recipe 'D:\UpdatePolicy\approved-recipe.json' `
  --recipe-sha256 <independently-supplied-64-character-sha256>
```

Keep the returned configuration path and SHA256. Later desktop launches must
select that exact prepared configuration. Its external files are reverified
before the supervisor is launched; an earlier successful preparation is not a
lasting exemption from file identity checks.

### Review, close and transfer

1. Open **Help → Check for updates / Update**. Choose **Check offline update
   repository** and select the signed repository folder, or choose **Check
   configured website for updates** when the owner selected an HTTPS endpoint.
   Review the exact release, product, channel, source commit, size and package
   digest, then choose **Download or resume verified package**.
2. In **Apply reviewed update**, review the installation and research-library
   paths. **Cancel** is the default. The optional **Restart this verified
   library after successful update** checkbox is initially clear.
3. Choose **Close application and apply this update**. The current worker
   captures the exact signed metadata and target into a private handoff and
   starts the independently sealed supervisor. READY is bound to the actual
   live process, complete release and exact request digest. READY does not
   permit installation.
4. The desktop asks its existing windows to close normally. A native veto,
   unsaved-work refusal, cancellation or changed library aborts the prepared
   supervisor. Only an accepted Close with the host's actual closing state
   publishes the durable COMMIT decision.
5. The supervisor freshly verifies the retained release and waits for the real
   exclusive installation lease. The existing transaction then owns backup,
   setup, full wrapper health, protected-anchor advancement and recovery.
   A still-running application or worker prevents this admission.

The desktop creates no second executor. The current `run_job` returns its actual
Future, while retaining its existing callback/error behavior. A callback
suppressed after a library switch or forced Close cannot discard a prepared
owner: the main entrypoint drains that same worker and settles uncommitted
supervisors before its application lease exits. A committed supervisor is an
explicit ownership transfer and is never described as a child the desktop has
already reaped.

If COMMIT publication becomes uncertain, the retained handoff receipt says so;
the desktop does not kill a supervisor that may have observed approval. Its
fixed protocol still requires the exact COMMIT before any setup child exists.
Use the retained report and transaction journal to establish the outcome.

When restart was explicitly selected, the completed host rechecks B's full
owned installation, exact installed interpreter and original library, then
uses `-I -B -X utf8 -m carr_library` through that installed Python. It passes the
same independently hashed update configuration and the selected library.
The restart receipt says `STARTED_NOT_QUALIFIED`: starting a process is not proof
that its native window, accessibility or complete user workflow succeeded.

### Retained outcome and recovery

A prepared receipt is not an activation receipt. Each private handoff retains
its request, decision and bounded `result.json`; its transaction phase comes
from the existing journal. Do not infer success from READY, normal application
exit or the disappearance of a process.

A pending transaction can be recovered only through the same sealed external
runtime and exact owner configuration:

```powershell
& 'D:\UpdateHost\app\.venv\Scripts\python.exe' -I -B -m carr_library.security.update_host `
  --configuration 'D:\UpdatePolicy\prepared-owner.json' `
  --configuration-sha256 <independently-supplied-64-character-sha256> --recover
```

Recovery obtains the existing exclusive lease and follows the recorded
transaction phase. It does not lower a committed protected anchor, retarget
research data, select another publisher, or request a restart implicitly.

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

The added configured-flow suites exercise real TUF, filesystem/lease, exact
runtime-seal and short-process boundaries. Current desktop delivery tests execute
the actual run_job/on_close/finalizer bodies with the current ThreadPoolExecutor
and a real prepared child; their native controls are inert observers. They do
not qualify wx focus, a compiled setup or restart. The current configured
Prepare/Apply/restart native cycle remains required. Historical results from a
different execution stack do not establish it for this implementation.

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
post-health refusal to prove full A wrapper recovery, applies B successfully,
verifies/restores its research backup, then uses B's actual Repair and Uninstall.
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
