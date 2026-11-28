# Explicit managed maintenance and V5 data migration

This is an operator entry for a separately reviewed Windows maintenance host. It uses the existing local signed-repository client, standard installer owner, protected anchor, library resource coordinator and writer lock. It does not add activation to the installed application, accept a remote repository, or provision a publisher or protected anchor.

## Prepare the independent host

Install the wheel from the exact reviewed checkout into a separate Windows Python environment. Run its interpreter with `-I -B`; do not add the checkout to `PYTHONPATH`. The wrapper compares the complete installed `carr_library` package with the adjacent source and binds the existing installer helper files before and after the operation.

The host checkout, installed package, interpreter and helpers must remain outside the program, research data, recovery and mutable transfer-cache directories. The four operation directories must also be separate, and the selected repository must remain outside each of them. The existing program and research data must already exist; recovery and cache may be new leaves under existing local parents. Links, reparse redirection and network shares are refused.

Obtain the local repository, publisher bootstrap file and independently reviewed bootstrap SHA256, product/channel, current build, target name, reviewed target SHA256 and existing protected-anchor identity from the authorized release process. A downloaded pathname or a checksum alone is not signed publisher authority. Missing protected state is a refusal.

## Apply an explicitly reviewed update

Set the variables below to the reviewed local values. The external host verifies the signed target and reviewed package digest before binding a library or admitting its writable maintenance owners.

```powershell
& $HostPython -I -B -X utf8 `
  "$ReviewedCheckout\carr-library\packaging\windows_installer\managed_update.py" apply `
  --program "$ProgramDir" --data "$DataDir" --recovery "$RecoveryDir" `
  --repository "$RepositoryDir" --bootstrap "$BootstrapFile" `
  --bootstrap-sha256 "$BootstrapSha256" --product "$Product" --channel "$Channel" `
  --current-build $CurrentBuild --cache "$CacheDir" --target "$TargetName" `
  --anchor-profile "$AnchorProfile" --anchor-reference "$AnchorReference" `
  --package-sha256 "$ReviewedPackageSha256"
```

For a library already using the current schema, keep that command unchanged. For the specifically reviewed V5-to-V6 descriptor-index transition, add `--data-migration v5-to-v6-page-descriptor`. A V5 library presented without that selector is refused; this entry does not silently open it through the normal migrating application constructor.

The transition preserves the existing V1–V5 schema definitions and research coordinates. Its only schema change is the current page-descriptor covering index. The maintenance owner retains an exact logical catalog binding and the pre-update V5 backup. Other active library reservations or a running installed application prevent admission.

## Recover an interrupted operation

Run the same command with `recover` instead of `apply`, using the same program/data/recovery and local trust arguments, and omit `--package-sha256`. Retain the explicit migration selector if that operation used it. Recovery reads the existing journal and never creates a download client or accepts a new package approval.

Before the new protected anchor commits, the transaction may reverse only its recorded transition while the guarded catalog and source state still match. Changed or later user data is a refusal boundary; the backup is not copied over a live edited library. After the B anchor commits, recovery completes B and does not reverse the data schema to make A run again. Keep the retained recovery directory and its previous installation until the operation is resolved.

An explicit restore of a verified pre-update V5 backup uses a fresh destination. Passive restoration preserves its V5 bytes; a subsequent normal current application open performs the separately reviewed schema upgrade.

## Review host identity without applying an update

`--describe-host --program PATH --data PATH --recovery PATH` is a nonmutating three-root identity review. It reports the wrapper, interpreter and complete package binding and does not accept transfer or activation options. Actual `apply` and `recover` also bind the explicit cache directory before loading any maintenance helper.

Successful operations emit `carr-managed-maintenance/1` with the local bootstrap digest, target, operation and existing transaction result, followed by `carr-maintenance-host-proof/1` only after the whole host identity still matches. A failure does not become a success merely because earlier native checks printed PASS.

## What the acceptance probes establish

The existing `windows_managed_update_smoke.py` scenario continues to use current-host-created research data. Its original installation, live-application exclusion, rollback, protected-anchor, backup, repair and uninstall checks remain separate from a data-schema migration claim. Its new external-host calls also exercise local bootstrap/package refusal and journal recovery.

The additional `windows_managed_descriptor_migration_smoke.py` fixes A to commit `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`. A's own installed isolated interpreter creates V5 data through its public API. Complete installed A payload bytes are bound to its source-verified sealed wheel before and after seeding. Following an intentional refusal after successful real B health, the restored A interpreter must reopen the same V5 source. A later successful B transition, protected anchor, fresh V5 backup restoration, original source and complete catalog are checked separately.

That additional probe retains twelve fixed criteria and a 660-second owned-operation budget. Its publisher keys and Windows vault identity are synthetic and isolated. It does not establish that an unmodified V5 installed client can accept a V6 target, production publisher readiness, Authenticode signing, or human NVDA acceptance.

These source changes and planned probes require exact-head execution. Results from another source head or from a source-only review do not qualify this implementation.
