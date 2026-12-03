# Genuine schema-5 bridge: retained native ownership corrections

This source receiver qualifies the corrected schema-5 bridge on Linux and
Windows. It does not build or install the application, invoke the installed
schema-6 helper, or claim final managed-update acceptance.

## Original observed results

Run 47050077113 used control 4c25b7d29b8bb6ff38b06b4f456a4713f9c29acb,
genuine A 31fe4695dd15c9a979ae2c2ce120f716a653df63 and
B 2544479576ae11e5041d0ff38a6ad36252f7a0d2. The original outcomes are retained:

| Actual source job | Runtime | Result |
| --- | --- | --- |
| A5 Linux, 144059519062 | CPython 3.11.18 | 43 full modules; 755 passed, 0 failed, 0 skipped |
| A5 Windows, 144059519115 | CPython 3.11.9 | 43 full modules; 713 passed, 42 failed, 0 skipped |
| B6 Linux, 144059518887 | CPython 3.11.18 | 19 full modules; 576 passed, 0 failed, 0 skipped |
| B6 Windows, 144059518858 | CPython 3.11.9 | 19 full modules; 576 passed, 0 failed, 0 skipped |
| Separate large A5-to-B6 handoff, 144059518702 | Linux source processes | SUCCESS on the exact original pair |

The Windows log establishes a real byte-range-lock failure: 39 coordinator and
command cases reached a payload observer which tried to read the empty writer
mutex while retaining its native owner. Two additional preparation assertions
read the same mutex before excluding it in their independent byte oracle.
The last failure was a free-space fixture whose observation changed while
other modules cleaned temporary files.

Original logs and qualification JSON are preserved separately under
docs/evidence/schema-bridge-source-ci-20261203. New results must not replace
or relabel those outcomes. Artifact digests quoted in those observations are
API/upload-reported metadata unless an independent download is explicitly
recorded.

## Actual A48 result and the nested admission boundary

Run 47084060045 used unchanged control
`7f44c620af2583d1321f393d377007ac3146e3f6` and exact source
`86444b62b6fcbece9c836be0f68c2a75dcf7d96f`.

| Actual A48 source job | Runtime | Original result |
| --- | --- | --- |
| Ubuntu, 144175281424 | CPython 3.11.18 | 48 full modules; 838 passed, 0 failed, 0 skipped |
| Windows, 144175281970 | CPython 3.11.9 | 48 full modules; 835 passed, 3 failed, 0 skipped |

The three final Windows failures were all in the complete transition command
module. Its real resource-maintenance owner retains the exact empty nested
admission file while the byte observer runs. The old observer tried to read
byte zero of that locked file. The new two-file source delta admits only that
known empty file under the same real handle/path/regular-file checks and both
cancellation checks. It does not release the resource owner or change any
ordinary update, schema, backup or migration authority.

The new complete eight-case module uses the actual resource-maintenance and
writer owners together. It checks the live native challenger before/after
observation, cancellation with both owners retained, nonempty payload,
similarly named paths and hardlink refusal. The original forty-eight test
modules are byte-identical to A864.

Separate run 47094845597 actually reproduced the old PermissionError with
the exact native witness and original exception. Both A091 and B708 fixed
strict processes ran 8+11 passing cases and exited zero; that receiver's
overall result remains **FAIL** because its parser omitted the existing
elapsed-seconds suffix. The verification-only parser repeat is separate.
None of those results substitutes for this exact A091 full Linux/Windows gate.
Original A48 and retained-admission logs/receipts are preserved unchanged in
evidence commit `36b0a28987f9061d91ba383ff1a87c99d674d7f1`.

## Corrected immutable A

- Commit: 091a38bcb776c616e1f734a9064315ec19b1dd8d.
- Full tree: dbdca6b4d9a465778f9aa43f446783ce6f3eb760.
- Application source tree: b4e5abbcb8ec9475c9dcfef2916989211406c3c4.
- Canonical SQLite schema remains 5, fingerprint
  c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220.
- This is a child of the genuine-A b49f26d console correction. No schema-6
  reader/writer, current product history, ordinary-update schema relaxation,
  or unverified package authority is imported.

Only the two existing exact root mutex names and the exact nested
`runtime/resources/.admission.lock` may take the empty-file path.
The observer still opens the real file and applies the existing identity,
replacement, regular-file and reparse checks; it avoids reading the locked byte.
It checks cancellation inside that scope and again after final identity
validation and handle closure. Every nonempty file, every other nested file
and every unknown file remains fully hashed. The retained native owner is never released to make observation
succeed.

The new full snapshot test module contains eleven cases, including real retained
writer and shortcut owners, no-byte-read observation, post-reader cancellation,
growth, replacement, hardlinks and ordinary payload hashing. The independent
preparation oracle excludes only the already-defined empty root mutexes before
reading all other bytes. The free-space fixture freezes only its scoped
disk-space observation; the real same-volume reservation assertions remain.

## Installer child ownership backport

Source inspection of the genuine A bridge found the same concrete acquisition
gap addressed in current-B candidate 4fb660: run_process acquired a real child
before its initial clock read and reader setup entered the cleanup scope.
WindowsBundleAdapter._run_owned uses that function for both installer and
staged-health processes. A failure in that gap could let paired program/data
ownership unwind before the family was settled.

Commit 86444b is a two-file child of the exact mutex correction 038c431f.
It ports only acquisition/cleanup/error ownership and the identical six
real-child regression cases from 4fb660. A's older progress implementation,
ordinary updater and canonical schema are preserved. The new startup cases
have independent emergency cleanup even when exercising the old defect;
Windows owned mode uses the actual native JobProcess.

The three complete existing companion modules cover reader admission, retained
locks, family cleanup, adapter descendants and inherited subprocess environment.
They use controlled actual Python children and require no model, audio device
or native FFmpeg executable.

Current-B 4fb660 is source-reviewed; no current-B runtime result is transferred
to this A commit. The original 44-module control 89f664/run 47080944549 remains
an independent outcome on A038c. This candidate does not cancel or relabel it.
Only root publication may supersede its branch after independent review.

## Qualification receiver

The new source manifest preserves all 44 modules selected by control 89f664,
including the complete original 43 A modules and the new mutex module. It adds
these four full companion modules:

- tests/audio/test_capture_startup_ownership.py.
- tests/audio/test_capture_ownership.py.
- tests/audio/test_owned_audio_processes.py.
- tests/audio/test_subprocess_environment.py.

The final manifest also preserves those complete forty-eight modules in their
original order and appends only
`tests/security/test_schema_transition_admission_snapshot.py` (eight cases).
The driver is unchanged. It now checks all 49 full-module verdicts, positive case
counts, zero failures/skips and an
unchanged exact source checkout before success. It records original logs,
runtime and dependency identities and an explicit completed result; a partial
run cannot become PASS.

The driver retains the bounded copy of the already-executed source driver. Its changes
select only A5 and the new manifest, require isolated/no-bytecode/UTF-8 mode,
use explicit UTF-8 in the child command, and keep final console JSON ASCII-safe.
The original control, its manifest and its driver remain unchanged.

The proposed push branch is verification/res11-schema5-native-mutex-20261203.
All 52 inherited workflows were checked: 46 are byte-identical to their prior
exact-source audit, and six differing workflow files were fetched and their trigger definitions inspected.
None matches this branch. Only the new source workflow is intended to run;
there is no pull-request trigger. Root publication must still perform its
fresh ref/receiver admission.

The workflow checks out the verification controller and literal A source in
separate directories. Git preserves committed LF bytes before checkout.
Windows uses the explicitly available actions/python-versions CPython 3.11.9;
Linux uses 3.11.18. Both are the versions observed in the original gate.
Only pinned third-party dependencies are installed into a fresh venv, followed
by pip check. The application distribution must be absent.

The corresponding current-B shared snapshot change is covered by the separate
composed source qualification. This A-only workflow starts no B, model, native
installation or repeated large-handoff job.

## Status

The exact A091 nested-empty-lock correction has completed independent source
review. The unchanged full forty-eight modules and the additional eight-case
module are selected for this new forty-nine-module qualification. Both exact
A091 platform runs and parsing of this receiver follow-up are **NOT_RUN** at
preparation time. The original A31, A864 and B254 outcomes keep their own exact
source scope; no success is transferred to this corrected source. This change
does not run any build, installation, B matrix or heavy cross-version case.
