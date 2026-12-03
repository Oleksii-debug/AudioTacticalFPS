# Separately identified OmniVoice CPU affinity derivative

## Original observation and source basis

The completed original consumer run 47167655369, control04ea3a36055562bf1bbdb97025313c011a65a760,
retains its FAILURE under the unchanged600-second limit. All148 source contracts
passed. Its exact14-record phase journal reports model initialization returned
at3.000seconds, reference extraction returned at211.016seconds, and synthesis
entered then never returned. Full originals are retained in proof82220b5859aa91a5fabedc1c219e3c2290e9feab.
This does not prove why synthesis exceeded the bound.

The exact upstream a5bd24f6b675335d1c9c0e945793d0de9fabe9a4 source has a concrete
resource mismatch. In src/backend.h (Git blob2b7dcc0148fed4902ae7cd9c30d6d2c96ba4246c),
backend_cpu_n_threads computes hardware_concurrency()/2 and explicitly sets that
GGML count. The fixed Zig0.14.1 libc++ implementation
lib/libcxx/src/thread.cpp (blob73f22f12d8ccd29fe67be633a32e27932d45bfb2)
uses GetSystemInfo.dwNumberOfProcessors on Windows. Microsoft's
[SYSTEM_INFO](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-system_info)
and [GetProcessAffinityMask](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getprocessaffinitymask)
describe different system-group and permitted-process quantities. Setting the
process affinity to one CPU and setting OMP/BLAS environment variables does not
replace the upstream's explicit GGML count. The ABI4 Init structure has no thread
parameter.

## Exact one-file derivative

This is a new runtime variant, windows-process-affinity-v1. The original upstream
checkout and GGML submodule remain byte-exact and are checked before and after
the build. Each separately located build clone is first admitted by the unchanged
strict original source verifier. Only then its src/backend.h is replaced with
the exact reviewed header.

The complete original header, complete derived header and an independently
applicable unified patch are committed under packaging/omnivoice-cpu/affinity.
Fixed lengths/SHA256 and the original Git blob bind allthree; the actual derived
Git blob is recorded too. Source validation accepts only the one exact unstaged
header modification, verifies the entire index/original inventory and every
current tracked byte, and refuses other modifications, untracked/ignored inputs,
changed index entries, aliases and linked source. The original generic source
verifier remains unchanged.

On Windows, the patch obtains the actual process/system masks, refuses a failed,
empty or inconsistent observation, counts the permitted bits and caps the
existing heuristic to that count. Other platforms keep the existing heuristic.
No model, ABI layout/export, language, compiler, architecture, linker, toolchain,
GPU discovery or product runtime/profile pin changes.

The existing native version string still identifies the upstream component
because its unmodified version.cmake reads the original Git HEAD. It is not an
identity claim for this derivative. Its exact changed-source inventory, variant,
compiler/commands, complete native observations and measured output hash are
separately retained in each build receipt. The source lock explicitly selects
that derivative definition. No new binary digest is invented before building.

## Native count witness and acceptance

Both independently located DLL builds must still pass the original strict PE,
dependency closure, ABI/defaults and raw binary equality checks. Each also runs
the model-free count observer within30seconds under the same owned process
runner. The observer verifies the native ABI, installs the existing ov_log_set
callback, selects only subsets of the process's original allowance, and supplies
one fixed nonexistent model path.

The exact upstream ov_init implementation (blob01b540925741b4864184822144deb3661366a7bc)
initializes/logs the CPU backend before opening that model. Its known NULL/missing
model path cleans the partial context through ov_free. The observer requires
that refusal, captures the configured GGML count, and checks it against both the
actual one-bit mask and the original admitted mask. It restores the original
process affinity and removes the callback before returning, preserving first
errors through cleanup. It never loads model weights, synthesizes or registers
a voice. Configured threads are observed; concurrently active workers are not.

The same observer has an explicitly separate original-count mode for an
independently admitted original DLL; it never gives that mode derivative
acceptance. No original configured-thread count is claimed until that actual
witness runs. The old600-second synthesis failure is not relabelled.

## Source and workflow scope

The existing39 producer source methods remain byte-identical. Ten additional
portable contracts exercise a real inert Git checkout and exact patch,
unrelated/index/ignored mutation refusals, input resealing/link refusal,
first-write/close failure, exact native-log admission and real ctypes callback
dispatch through synthetic Win32/library boundaries. These contracts do not load
a DLL or compile an engine. Both OS source jobs must pass before the two native
third-party builds.

The dedicated branch is verification/res02-omnivoice-cpu-affinity-20261203. The
original producer and existing600-second model consumer remain separately
identified. No application build/install or model execution is introduced here.
A consumer rebind requires actual double-build equality, both native ABI/count
receipts and exact observed artifact metadata. Source parsing, all49 new-control
contracts, derivative compilation and native count observations are NOT_RUN
until this candidate's own execution.

## Allocation-order and workflow review correction

The potentially throwing Windows affinity observation now occurs at the start
of backend_init, before backend_load and before acquiring either native backend.
A failed observation therefore cannot strand a locally acquired backend. The
existing exact-header/real-patch contract also checks this ordering. The separate
derivative workflow preserves any active run (`cancel-in-progress: false`).
These source corrections have not been compiled or executed at this checkpoint.

## Callback handoff ownership correction

The model-free witness marks registration attempted before handing the callback
to native ov_log_set. It always attempts disarm after that boundary, including a
register-then-interrupt failure. If disarm itself raises or is interrupted, the
DLL and actual Python callback remain strongly held at module scope until the
owned diagnostic process exits. The original error stays primary; no release or
successful count is inferred. The existing real-ctypes method now checks these
handoff and retained-lifetime cases without loading any native DLL. The complete
portable method count remains ten.

## Isolated native entry correction

The witness now admits its exact script directory before importing the sibling
ABI helper, and verifies both ABI and PE helper origins. Imports occur before
the CLI parser, so the existing first method's actual independent `-I -B -X utf8
... --help` process exercises this boundary without loading a DLL. The old
in-process test's own sys.path insertion cannot make that child succeed. Ten
complete methods and all native admission conditions remain unchanged.
