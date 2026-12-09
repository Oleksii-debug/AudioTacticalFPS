# Reviewed provider plans and durable history — 9 December 2026

## Original scope

This implements the two remaining user functions in V3-11 / owner section 14:
an executable HYBRID job and inspectable cost/provenance history with explicit
no-charge reconciliation. The existing translation planner already supports a
bounded set of chunks under one approval; this implementation does not replace
or change its receipts, language inventory or budget-report schema.

## User workflow

The provider-plans dialog holds at most 16 independent steps. A step selects an
existing account, immutable typed request, new result filename and explicit
estimate. LOCAL ONLY permits local steps; APPROVED REMOTE permits external
steps; HYBRID requires both. Local steps reserve zero remote cost. The final
default-No review lists every account/endpoint/model, input byte count and hash,
destination, per-step allocation and total. Nothing is sent while preparing or
opening the dialog. Model output never becomes a later request automatically.

The job stores the complete reviewed input snapshots, original root/ledger
identities and individual gateway approvals. Restart requires an explicit
review of that saved plan. Already completed steps are verified against the
original ledger and retained result files. A reserved, uncertain or reconciled
operation is never resent. A definitely unsent cancellation can continue only
with the same approval, request, identity and allocation. Changes to an account,
input, approved output parent or saved plan stop execution without fallback.

Canonical PCM-WAV transcription and voice-registration requests reuse
`ProviderAudioRequest`; their JSON result is retained unchanged. OCR uses the
separate typed image request. Existing generic text, speech, music and sound
effect requests retain their established gateway semantics. Translation stays
in its existing dedicated multi-chunk workflow.

## Provenance and result retention

Before reservation/dispatch, history records non-secret account/model/capability
metadata, exact profile/request hashes, mode, consent allocation, original
library/ledger binding and the selected output. It does not record vault
references, keys or request text. The private reviewed plan does retain its
selected inputs so that an approved continuation cannot reread changed files.

After the gateway settles a successful operation, the library retains both raw
response and decoded artifact with SHA-256 receipts. History distinguishes an
estimate from actual billing, which stays unknown. Only bounded numeric usage
counters reported by a response are displayed. Input/speaker permission is
shown as explicitly confirmed only when the typed request records it. Output
licensing remains unverified; no additional rights are invented.

If the private history volume fails after provider completion, the typed
`ProviderResponse` still carries the validated raw bytes. A verified, fsynced
raw recovery file is attempted in the original reviewed output directory. The
caller can preserve the original result there. The plan stops with attention
and reports partial history instead of ordinary success; its completed ledger
entry still prevents billing replay. A simultaneous failure of all available
storage cannot be represented as a durably saved result.

The history dialog can export a verified retained artifact to a newly selected
file. Its separate default-No action records the user's confirmation that the
exact operation incurred no charge. It calls the existing ledger method,
preserves the operation and never resends it or manufactures a missing result.
That action requires the original root and ledger identity and exact reviewed
context; restored history is read-only for spending/reconciliation.

## Full backup and restore

The typed `state/provider-jobs` component includes reviewed plans, progress,
history, raw responses and decoded artifacts. The snapshot takes the component's
job and history locks. An active task/update fails promptly with a clear message;
it cannot produce an accepted partial snapshot. Component inventory, sizes,
receipt hashes, operation/plan relationships and the final inventory are checked.
Unknown, missing or contradictory retained results are not silently omitted.

A partial raw file with no accepted receipt can survive as diagnostic bytes but
is never exposed as a verified result. Restoring preserves the original binding
verbatim; profiles, credentials and the live budget ledger are excluded. Results
can be exported offline even when their original external files no longer exist.
Neither restore nor rebackup revives network or reconciliation permission.

If the process dies after publishing the immutable plan but before its first
progress record, the saved-plan list keeps the original review visible and
continues to show other plans. The incomplete entry displays inactive permission
and an unknown completed count. Its exact input/details remain inspectable;
continuation and execution refuse without manufacturing a state file or replay.
Missing progress is never treated as proof that no earlier call occurred.

## Executed source evidence

All fixtures are owned synthetic material. No external account or vendor was
called and no paid request was made.

- `tests/e2e/test_provider_jobs.py`: 25 PASS, 0 FAIL/SKIP. Includes a real owned
  subprocess exiting with code 77 from controlled transport after durable
  reservation, followed by a fresh-process replay refusal; a second real child
  exits with code 78 after immutable plan publication and before its first state,
  preserving the inactive review and all other plan entries; actual gateway
  local/remote HYBRID calls; uncertain/no-charge behavior; immutable inputs;
  private-retention failure with working external result storage; output-loss
  recovery; exact canonical WAV/OCR round trips; inert copies.
- `tests/ui/test_provider_jobs_dialog.py`: 12 PASS, 0 FAIL/SKIP. Executes the
  production dialog event handlers in English and Ukrainian with controlled
  presentation: full-plan default-No/Yes, delayed owner destruction, one-time
  handoff, child-destroy rejection, no-charge default-No/Yes, empty history,
  missing-progress inspection/refusal and the actual translated worker refusal
  after an uncertain request.
  These checks do not claim native widget or screen-reader acceptance.
- `tests/storage/test_provider_jobs_backup.py`: 8 PASS, 0 FAIL/SKIP. Executes
  real complete backup, verification, restore and rebackup with complete,
  pending and uncertain jobs. Deletes original external results and exports
  from the restored private artifacts. Tests active locks, missing/corrupt/
  orphan files, a late inventory change and an unaccepted partial response.
- `tests/ui/test_provider_jobs_native.py`: 18 PASS, 0 FAIL/SKIP. Source-only
  terminal refusal cases reject omitted No decisions, replay, changed transport
  request hashes, reused process, empty component and exported authority. These
  synthetic receipt tests do not constitute native acceptance.
- `tests/storage/test_provider_preferences_backup.py`: existing 2 PASS, 0
  FAIL/SKIP alongside the new component, preserving the elected defaults path.

The latest backend/UI/native-receipt-contract command ran 55 cases on Python
3.12.16 with pytest 9.0.2 and finished in 1.93 seconds, with no failures or skips
(`/dev/shm/provider-jobs-preparation-recovery.xml`). The earlier unchanged typed
backup/UI composition ran 18 cases in 2.79 seconds. These are separate scopes, not a claim that a native candidate
has passed them. The initial source failure revealed empty-history handling;
the initial Ukrainian widget fixture used the wrong test-frame language field.
Both causes were corrected without weakening product guards or assertions.

Native English/Ukrainian keyboard, UIA/MSAA, NVDA/eSpeak and WASAPI acceptance
of these new dialogs remains NOT_RUN at this checkpoint. The isolated
`.github/workflows/plan7-provider-jobs-history.yml` runs
`tests/ui/native_provider_jobs_smoke.py` in two fresh processes per language.
The first performs ordinary native HYBRID review/No/Yes, saved-result export,
uncertain cancellation, replay refusal and no-charge No/Yes. The second restores
the snapshot made before reconciliation, checks exact component bytes and old
inactive permission, refuses continuation and exports a retained result offline.
It reuses the established exact-source/owned-NVDA/signed-audio/cleanup support.
The terminal gate requires the actual transcript and source hashes, complete
UIA/MSAA values, matching WASAPI endpoint and non-silent wave, native default-No
choices, three original owned TCP calls and zero restored calls. Only the
constructor-supplied transport maps the exact synthetic remote profile to the
owned HTTP fixture; real gateway, budget ledger and UI handlers stay intact.
That mapping does not qualify vendor behavior or remote TLS. The final common
candidate, physical human keyboard/hearing/power loss and vendor model quality
are not inferred from source tests. Exact commit and CI receipts are added by
the receiving feature branch after publication.

