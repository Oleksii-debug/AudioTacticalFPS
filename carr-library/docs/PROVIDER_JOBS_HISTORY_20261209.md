# Reviewed provider plans and durable history — 9 December 2026

## Original scope

This implements the reviewed-job and history functions in V3-11 / owner section 14:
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

The Settings entry uses the elected `ProviderPreferenceStore` and `TaskPolicy`.
Every step binds an explicit account override and visible plan mode to the
current project token and physical library scope before the whole-plan consent.
Those same policies are checked again after consent, before deferred dispatch
and at transport cancellation/upload observations. A changed policy cannot
silently refresh an already approved plan. A later explicit continuation reviews
the entire frozen plan against the current policies. A completed paid response
is retained and published before a changed policy stops the next step.

The existing audio/image pickers can prepare a step without sending it. Their
rights decisions, immutable input, estimate and destination stay unchanged;
the final prompt explicitly adds the task to the plan, with no dispatch until
the complete plan is approved. No second picker, registry or preferences store
is introduced.

The ordinary Test connection command uses the selected account's existing
reviewed task route. Text tests show the exact bounded synthetic text and its
hash; typed image/audio tests require the existing permitted input review. Each
notice states that the operation can incur a charge. No credentials-only/free
check, automatic request, retry or fallback is implied.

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

Before collecting the snapshot, the same component locks also protect a bounded
read-only transaction against the original ledger. Matching requires the exact
root and ledger identities, operation, job, request hash, allocation and approval
digest. It refreshes only the passive recorded state. Thus a real process death
after reservation and before the history observer cannot turn an uncertain
operation into a seemingly unsent restored review. A copied root cannot use an
unrelated ledger to rewrite its history, and this snapshot operation never
creates a ledger or restores dispatch authority.

## Executed source evidence

All provider fixtures are owned synthetic material. No external account or
paid vendor operation was called. The evidence below describes its exact
checkpoint; it is not acceptance of an untested later combined candidate.

- Canonical core plus crash-snapshot checkpoint: local `5dddae63893892051d6b43c7a74569f10542054a`,
  published with identical tree as `810a83817e58af1b708086be683a6ac0f4c17018`.
  Core and full-backup suites: 36 PASS, 0 FAIL/SKIP. This includes actual owned
  child exits 77 (after reservation) and 78 (before first progress), complete
  backup/restore/rebackup, exact retained bytes, foreign-ledger refusal and no replay.
- Canonical UI/controller checkpoint: local `b44d590ae0b417a16ae5ad2471ecf8928e9ae70b`,
  published with identical tree as `fdb599e41236663369052d045730e0eb0c3d2467`.
  Eleven complete `ci_check.py` suites: 279 PASS, 0 FAIL/SKIP. Controlled
  presentation executes the real handlers, exact profile/policy checks, ledger,
  history and file publication. It does not claim native widget or speech proof.
- The elected physical-scope preferences from
  `53165da2863dc6c4c2b9c82d51a3bc410d2a82da` were received as their exact change
  from `ad81a2a95dba23ef2670dddb977451ffde7a1aeb`, preserving current OCR/audio and
  the selected-profile/import routes. Ten affected current source suites passed
  255 cases with no failures or skips, including current plan policy boundaries,
  typed pickers, saved translation continuation and inert preference transfer.
- Eight independent currency/root UI cases from
  `4e83cda0dee8e96728c7df8a975a81fe7d08a03c` passed against the actual history
  handlers. The entire 19-case donor and four additional passive/atomic backend
  cases subsequently passed in the full combined gate below.
- The existing native journey and its terminal refusal contracts are reused from
  `db6f179b175867e546815104f757ef3a4535d32b`. The receiving route uses the distinct
  Settings mnemonic J for reviewed plans. The shared native host receives only
  the existing configure/scenario callbacks and its unchanged control observer;
  its ordinary scenario remains the default. The restored-phase observer and
  contracts from `409dd529170162b1c297efbddcb64e4a1a1f9a0a` inspect the current
  account-policy refusal before consent, using the actual dialog details,
  full native selection and fresh owned eSpeak speech. They require no restored
  confirmation, profile, ledger operation, transport call or retained-byte
  change. The original process still requires its six actual default-No/Yes
  decisions. Native deadlines, process phases, exact-source checks, retained
  output export and required speech/audio evidence remain intact.

The combined required local gate at
`d4f571db555bc78ec5dcc71bb1cd41c4014ac44d` ran every suite from the receiving
source workflow: **35 complete suites, 863 PASS, 0 FAIL, 0 SKIP**, including all
22 elected preference suites. It includes the unchanged 14-case canonical-media
backup donor `5eb39207918db302b6271907fe20a38b2128a726` and the four-path passive/
atomic history fix `a83ea8e6170b0543c28042abe4f264e9f699b25a`. The offline group and
only the three specifically allowlisted TCP suites both returned zero.
Runtime: Python 3.12.16, pytest 9.0.2, filelock 3.29.0, source import without an
application build/install. Log SHA-256:
`0fe6aa5ac25ab78c22cdfb28275007924c200ff8362de81ffaeb321404849469`.
The ordinary current controller is exercised for transcription, voice creation,
OCR and accepted empty results before full restore/rebackup; these are actual
controlled calls through that controller, not a second result producer.

The subsequent bounded receive passed the complete native-contract module:
**45 PASS, 0 FAIL, 0 SKIP**. This includes the donor's 43 refusal/relationship
cases and English/Ukrainian wrapped-paragraph observations. Only whitespace is
normalized when comparing actual speech with required text; raw transcript
bytes, exact widget value/selection, word order, punctuation, owned PIDs,
fresh sequence, eSpeak identity and the 15-second observation bound remain
required. The independent terminal validator applies the same whitespace rule.
Log SHA-256: `ba6df3f5ae138903ac4329fb33344904169a5dde9825a901b50e37da45618176`.
The changed localized labels and capability caption passed the three complete
affected source suites, **86 PASS, 0 FAIL, 0 SKIP**; log SHA-256:
`3b08c05ffb41a54db76c951e37a472fb057331b7531aaca9d5f3ff622d3d7a9f`.
Import/signature admission and the complete scenario-context closure also
passed against the current shared host; this is source verification, not a
native run. Its log SHA-256 is
`e8fa6b0adfcb6bba7ba58012026ea1031ec60d4bb682e1b275decb3424b3975e`.

The selected-translation observer also receives only the two-file whitespace
correction from `c12cd97bf8244677c5cd1a26024ebb355f5dab7d`. Its complete receipt
module passed **107 cases, 0 FAIL, 0 SKIP**, including the exact doubled-space
synthetic speech recorded by the failed original `fdb599e4` native run. The
20-second bound, owned process/sequence filter, exact derivative and raw receipt
remain unchanged. This route observes NVDA-generated text; it does not gain an
audible-speech claim from the separate jobs route. Log SHA-256:
`aabb5598bae610cb7ec21e6ba4d395a29dadda14c5540426a0571c9072a744e5`.

The original donor native run
[48338242523](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48338242523)
failed at the whole-HYBRID-result speech observation. That failure remains FAIL.
The existing owner corrected the observation to wait for the exact completed
status, select that actual owned status with Ctrl+A, and require fresh eSpeak
speech containing both counts and the complete result. It recognizes the pinned
NVDA spoken slash in English/Ukrainian; it does not substitute a source assertion
for native speech. The combined receiving candidate still requires its own
terminal artifacts before native acceptance.

## Combined native qualification

The existing `.github/workflows/plan7-provider-jobs-history.yml` runs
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
That mapping does not qualify vendor behavior or remote TLS.

The existing provider-preferences source workflow also qualifies the same jobs
branch on Windows and Linux, preserving all 22 elected preference suites and
adding the actual jobs/history/Test/OCR composition. Source artifacts remain
separate from native artifacts. Physical human keyboard/hearing/power loss,
paid API acceptance and vendor model quality are not inferred. Full Plan 7 and
its common candidate remain open until all required primary evidence is accepted.
