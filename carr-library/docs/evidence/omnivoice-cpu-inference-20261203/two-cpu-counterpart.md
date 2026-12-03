# Explicit two-CPU counterpart — source candidate

This is a new declared hardware configuration. It does not change or relabel the
completed one-CPU result, and it does not grant a product runtime, voice profile,
listening result or linguistic-quality acceptance.

## Original evidence

The literal one-CPU run 47195588300, head
b0ec941ee06e78769d603382b2f336a5640bb0ae, failed its existing 600-second
native command. Its settled original stderr is 2,081 bytes, SHA256
8c0a8343c5590f6449bf741ca195220272b7432115dd7ae1b5999f7e0389f1f4.
It records an actual CPU thread count of 1 and completed MaskGIT steps 1–6 of 8;
there is no recorded synthesis return or accepted PCM. The command elapsed
600.063 seconds including controller/cleanup observation. Original proof is
918272a03e5ca61173a1cd52daf0b5b3ae9b136f. No per-step duration was recorded.

The counterpart reuses the original synthetic public reference directly from
that run's authenticated artifact 15771916760:
7,611,107 bytes, SHA256
4e47b9b29382278bb742870dfed3b094e313d928e5d0132e91aa7e1c1e623235.
The fixed selected member is
omnivoice-inference-observations/public_piper_reference_24000.wav:
239,708 bytes, SHA256
afd66ffb4fd029c77c6990ffbed25e0dd2676ab62cbffdf5f19f5a9446ff6b68,
119,815 mono PCM16 frames at 24 kHz. Its fixed original request is 770 bytes,
SHA256 181641224e179b652c04d779b7fa3a7dba596bd5350a7e43f01e2a5a8b9121e4.

The existing artifact upload includes that directory. The candidate must still
download and authenticate the complete ZIP, read every member to EOF/CRC, verify
safe original names, retain the archive reader, and verify the exact selected
WAV/request bytes and original source/Piper/held-input receipts. No archive body
or selected member was downloaded by the author during source preparation.
Missing or mismatched original reference bytes stop the counterpart; it does
not regenerate a different reference or use a private recording.

## Fixed inputs and new hardware case

- Same exact4fb product/source and same independently built producer681 DLL,
  models and model revision. Producer two-build/native ABI/affinity receipts are
  still authenticated and recomputed before model use.
- Same 62-codepoint authored Ukrainian text, same original transcript and WAV,
  eight MaskGIT steps, CFG 2, seed 19 and the same 600-second native command.
- The existing default remains the one-CPU path. Only the explicit
  --cpu-slots 2 invocation chooses this counterpart.
- The worker reads its actual permitted Windows process mask and logical
  processor count, chooses two existing bits, calls SetProcessAffinityMask,
  then requires exact GetProcessAffinityMask readback. It refuses insufficient
  permitted CPUs, unavailable observations or a host where the pinned
  derivative's existing heuristic cannot yield exactly two threads.
- OMP_NUM_THREADS, OPENBLAS_NUM_THREADS and MKL_NUM_THREADS are all 2;
  AudioBudget.threads is 2. The actual native CPU-count line must also be
  exactly 2. These declarations do not claim the DLL contains BLAS or that OS
  thread utilization was measured.
- A real exact4fb ResourceBroker owns two CPU slots in a fresh private
  coordinator. Its native-lock lease remains held through the actual child
  family's complete settlement, diagnostic admission and first-error paths.
  Before/held/held-after-command/released snapshots retain real cooperative
  accounting. This is CPU-only reservation accounting, not measured RAM or an
  OS-wide process quota. The worker's separate affinity subset is the native
  CPU restriction.
- Successful output additionally requires identical before/after worker
  affinity/environment, the actual configured-two native log, unchanged held
  inputs, repeated native ABI and complete bounded PCM. A failed command keeps
  its original error even when CPU observation, resource readback or release
  also fails. A timeout never becomes an inference or quality PASS.

## Source gate and execution status

All six original complete modules and their 165 methods remain selected and
unchanged. A seventh complete module adds 12 meaningful planned methods for
native API shape/subset refusal, unchanged one-CPU default, retained original
artifact/WAV/request provenance, real resource contention, pending cleanup,
first-error retention, an actual ordinary child environment, native log
admission and exact full-module verdict rejection. Their native log/API/archive
inputs are explicit synthetic fixtures; they do not qualify an OmniVoice model.

The source job additionally installs the existing exact4fb hash-locked
packaging/windows-sync-test-cp311.lock (blob e3f6eda5976e867abe7267c04e0b867b1fd16f7a):
pytest9.0.2 and its already reviewed complete test-tool closure. The original
unittest-only environment did not include pytest. The native inference job's
third-party closure is unchanged. No application distribution is installed.

The gate also executes the complete historical exact4fb
tests/operations/test_resources.py through that product's unchanged strict
ci_check.py. It retains actual collection counts and original output and
requires one positive complete-module verdict with zero failures/skips and
pytest exit0. This does not borrow currented90 resource fixes. The historical
low-free-space fixture is unchanged.

Source collection/parsing/execution and the two-CPU native counterpart are
NOT_RUN while this candidate is unreferenced. The anticipated 177 unittest
methods must be collected by the real source gate; the historical resource
module's actual count is recorded separately, not guessed here.

The new receiver uses only the literal
verification/res02-omnivoice-cpu-two-20261203 branch, source-first ordering and
read-only GitHub Actions artifact access. The existing one-CPU workflow/ref is
preserved. No application build, install or product profile activation occurs.
