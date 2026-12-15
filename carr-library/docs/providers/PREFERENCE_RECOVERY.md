# Recovering non-secret provider preferences

Complete library backups retain `api-preferences.json` using the existing
`carr-provider-preferences/1` schema. The original library path, saved project
choices, execution modes and exact profile fingerprints remain unchanged in
the backup and the restored copy. Credentials, connection profiles,
`api-task-reviews` and `api-operations.sqlite` remain excluded. Recovering a
default does not recover permission to send a request or spend a budget.

A restored library at a different path cannot use the saved choices until they
are explicitly reviewed. Import or recreate the desired non-secret connection
profiles, reconnect the accounts separately, and choose the current account and
mode for each restored scope. A missing, changed or unsupported account never
falls back to another profile. LOCAL ONLY continues to block remote requests;
an explicit task override and the existing exact task/data/cost review are
separate decisions.

Restoring to a vacated original path may preserve the displayed mode, because
the existing schema binds the path. Connection profiles and old job grants are
still absent; every selected account must be reconnected and every new request
still needs its existing explicit approval. The normal settings editor handles
that same-path case.

## Existing-schema integration API

`provider_preference_transfer.validate_preferences_bytes(raw)` performs bounded
validation using the elected `ProviderPreferences` type. It does not read the
origin path, consult accounts or enable a task. The complete-backup sidecar
allowlist uses this validator; malformed or secret-shaped preference records
fail the backup or restore instead of being silently dropped.

`review_restored_preferences(root)` reads a foreign-root preference record and
returns an immutable review containing the current root identity, original path,
exact byte digest and typed project choices. It performs no profile discovery,
credential read or network access.

`apply_restored_preferences(review, choices)` requires a tuple of
`(project, ProviderPreferences)` entries covering each reviewed scope exactly
once. A native caller must display these explicit choices and obtain the user's
decision before calling it. It rechecks the exact file/root snapshot and every
current selected profile under the same library writer guard used by the normal
settings editor and backup producer. It atomically publishes the reviewed
choices bound to the current library. It does not import profiles or create a
task approval, ledger reservation or saved task review. Its result exposes the
published digest and any directory synchronization warning; published-but-not-
synchronized preferences are never reported as an untouched file.

The existing preference schema and store are the dependency for this companion;
there is no second preference format or provider transport. The Settings route
must consume the review/apply API and qualify its actual native controls before
the user-facing recovery route is marked complete. A full typed snapshot merge
must register this sidecar as library settings, show conflicts and preserve the
same reconnect requirement. Those integration gates are separate from the
backend tests below.

## Verification scope

The original elected core omitted the preference file from a real complete
backup. The new round-trip regression failed on the missing backup member before
the correction. The backend suite covers exact backup/restore bytes, excluded
profiles and actual ledger reservations, explicit current-account rebind,
LOCAL ONLY/task override behavior, stale review and root identity, writer
exclusion, hard-link refusal, malformed/secret-shaped data, rehashed outer
manifests, cross-platform origin labels, and truthful publication failures.

The source-only regression command is:

```text
python -m pytest -q tests/storage/test_provider_preference_transfer.py tests/storage/test_library_backup.py tests/storage/test_library_backup_reading_state.py tests/storage/test_backup_content_revalidation.py
```

Local verification on 2026-12-09 passed all 128 cases: 29 transfer/backup cases
and 99 existing backup regressions, with no failures or skips. This composed
check used the elected preference core with SHA256
`0dba44964d888b0cfc722b86ebed9ad5f48968fa3d282f256678bebe3fe103ba`.
That core belongs to the existing preferences lane and is not duplicated by this
companion change. Exact integrated-revision qualification remains required.

These tests use synthetic local fixtures and forbid network access in the new
module. They do not establish native UI completion, real provider execution,
credential availability, model quality or whole Plan 7 completion.
