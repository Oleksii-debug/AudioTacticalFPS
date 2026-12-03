# Independent public-source OmniVoice CPU producer

This is an implemented third-party acquisition and qualification path. It does
not build or install Resonance, download voice models, register a voice or change
the existing KX-47 toolkit. All current application files remain at immutable
4fb660975d74a13e4d20b484bfb60d2715fb83b4 / source tree
c0bbd74f553e238af8c39d2030144f75dd8e7620.

The source assessment is in
[RES02_OMNIVOICE_PUBLIC_RUNTIME_DESIGN.md](RES02_OMNIVOICE_PUBLIC_RUNTIME_DESIGN.md).
The existing-toolkit reader probe remains separate. A successfully built DLL is
an observed candidate, not authority to replace an old profile/runtime hash.

## Fixed inputs

The producer requires separately checked-out official source commits:

| Input | Exact commit or archive SHA256 |
| --- | --- |
| omnivoice.cpp | a5bd24f6b675335d1c9c0e945793d0de9fabe9a4 |
| ggml submodule | 0d403add5cb6329935290f02462e1072045aacd2 |
| Zig 0.14.1 Windows x64 ZIP | 554f5378228923ffd558eac35e21af020c73789d87afeabf4bfd16f2e6feed2c |
| CMake 3.31.8 Windows x64 ZIP | 81aa9964dbabd71fe02e7ec50472fd3ad56138c49944515ece9001efbff8d719 |
| Ninja 1.13.2 Windows ZIP | 07fc8261b42b20e71d1720b39068c2e14ffcee6396b76fb7a795fb460b78dc65 |

The complete URLs, exact archive lengths, source trees and metadata locators are
in packaging/omnivoice-cpu/source-lock.json. Zig reuses the current product's
native-launcher toolchain pin and verified_compiler helper. CMake and Ninja
identities came from their official release-asset metadata
([CMake263311258](https://api.github.com/repos/Kitware/CMake/releases/assets/263311258),
[Ninja318863577](https://api.github.com/repos/ninja-build/ninja/releases/assets/318863577)).
No newly observed output hash is guessed in that lock.

The actual Windows producer runs in an isolated CPython 3.11.18 x64 environment
containing only the standard library. Its existing pinned public standalone
archive is selected by product packaging/windows-python.json (Git blob
3945fc762a831fcf59c66a5f8afe88f7fef6c97a, archive SHA256
f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f).
The bounded extraction follows the already reviewed Qwen source controller;
it creates the environment without pip and installs no application or Python
dependency. The product checkout supplies only existing owned-process and
verified-compiler helpers.

Portable contracts use the available actions/setup-python CPython 3.11.18 on
Linux and 3.11.9 on Windows, and retain the actual interpreter in their receipt.
Windows's setup-python interpreter is only the bootstrap for acquiring the
separately pinned 3.11.18 producer. The official manifest has no Windows asset
for 3.11.18; that does not invalidate the independently admitted standalone
archive. The producer's exact 3.11.18 guard and all source/tool/profile pins
remain unchanged. Immutable availability evidence is retained alongside the
receiver audit.

## Implemented sequence

1. Admit the exact clean control/product/upstream/ggml checkouts. Check tracked
   file bytes against Git blobs even if assume-unchanged hides an edit. Refuse
   ignored/untracked executable additions and unexpected submodules or aliases.
2. Require new external work/evidence directories and at least 8 GiB free disk.
   Acquire only the three fixed public tool ZIPs, verify exact length/hash, safely
   expand complete bounded inventories, and recheck every extracted byte.
3. Invoke the existing verified_compiler helper inside an owned child. Record
   actual Zig, CMake, Ninja, Git and controller identities and exact versions.
4. Create two independent local source clones, build directories and compiler
   caches. Preserve exact Git source identity and deterministic version fields.
   Configure the explicit CPU shared target, static ggml, baseline x64 ISA and
   fixed compiler arguments. Vulkan, CUDA, HIP, SYCL, OpenMP discovery/fetching,
   BLAS, RPC, KleidiAI, host-native ISA and optional FetchContent are disabled.
5. Compile only the third-party shared runtime. Retain full stdout/stderr, exact
   argv, exit status and timing for every command. A failure after child creation
   still settles its owned family before closing log streams. Primary failures
   retain secondary cleanup/receipt errors as notes.
6. Observe the actual x64 PE DLL, all imports and exact ABI exports. Compile a
   separate C11 header-layout observer and compare its real sizeof/alignment/
   offsetof values against independent ctypes declarations. An owned Windows
   child resolves every eager edge and every package-owned delayed edge through
   actual System32 handles. Delayed declarations of resolved System32 modules
   are retained separately without forcing unused OS feature loads. It loads the
   actual candidate DLL, checks its exact source version and guarded defaults,
   frees zero-initialized ABI values, and rechecks all resolved dependency bytes.
   No model/context initialization occurs.
7. Repeat the independent build and compare actual DLL length/hash. A mismatch
   fails qualification while retaining both output artifacts and full logs.
   Recheck original sources and all extracted tools before reporting completion.

The fixed toolchain selects a generated zig-rules.cmake through
CMAKE_USER_MAKE_RULES_OVERRIDE. The official CMake 3.31.8
[override contract](https://github.com/Kitware/CMake/blob/v3.31.8/Help/variable/CMAKE_USER_MAKE_RULES_OVERRIDE.rst)
loads those rules after compiler/platform initialization and before compiler
checks. This is required because its
[Windows GNU platform](https://github.com/Kitware/CMake/blob/v3.31.8/Modules/Platform/Windows-GNU.cmake)
overwrites early archive commands and enables the resource-compiler language.
The post-platform rules use the pinned Zig executable's ar and rc subcommands;
no ambient windres, Windows SDK resource compiler or archiver is selected.
Release flags are initialized at that same documented point, and the exact
override file is retained with each build's evidence.

The portable PE tests use synthetic bytes. Their PASS would not establish that
Zig/CMake can compile this engine or that Windows can load it. The actual producer
fails with its original logs if that toolchain combination is incompatible; it
does not switch silently to an ambient compiler or another runtime.

## Source contracts and control workflow

tests/packaging/test_res02_omnivoice_cpu_producer.py contains 39 portable methods.
They exercise real temporary archives/files and Git repositories, synthetic PE
boundaries, exact download digests/lengths, independent x64 layout values, and
controlled owned-process lifetime/error ordering. No model or compiler runs.

The new workflow .github/workflows/res02-omnivoice-cpu-source.yml has a single
specific push branch: verification/res02-omnivoice-cpu-source-20261203. It first
requires all 39 contracts on Linux and Windows, with zero failures/skips. One
Windows job then performs the third-party producer with an 80-minute cooperative
deadline inside a 90-minute step and 105-minute job. Native helpers retain their
owners during cleanup; the job leaves additional time to preserve artifacts.

The 62 inherited workflow blobs and branch rules were checked against source151;
none receives that proposed branch. The audit is in
[evidence/res02-omnivoice-cpu-source-20261203/receiver-audit.json](evidence/res02-omnivoice-cpu-source-20261203/receiver-audit.json).
No PR, workflow dispatch, ref update or run is created by this candidate.

## Local invocation

Use separate clean control, product and upstream source checkouts. The upstream
ggml subdirectory must contain the exact gitlink commit, without modified or
ignored files. On Windows x64:

    python -I -B -X utf8 control/carr-library/scripts/prepare_res02_omnivoice_cpu.py plan

The actual opt-in producer accepts:

    python -I -B -X utf8 control/carr-library/scripts/prepare_res02_omnivoice_cpu.py build --product ABSOLUTE_PRODUCT_ROOT --control-commit EXACT_CONTROL_SHA --upstream ABSOLUTE_UPSTREAM_ROOT --work NEW_EXTERNAL_WORK --output NEW_EXTERNAL_EVIDENCE --allow-public-build --timeout 4800

The output contains separate build-a/build-b runtime DLLs, C/ctypes ABI and
resolved dependency receipts, generated C source, CMake cache, compile commands,
Ninja build file, toolchain and post-platform rules files, source notices, full command logs and the final
qualification JSON. Compiler archives, source clones and caches remain in the
separate newly owned work directory; their exact identities are preserved.

THIRD_PARTY_BUILD_AND_NATIVE_ABI_PASS is possible only after both complete build
paths, exact binary equality and final source/tool revalidation. It does not
constitute product-profile admission, model inference, listening, redistribution
approval or installed-product acceptance. Those remain distinct requirements.

## Current acceptance

Exact producer `b37fdf23cc872857edff88ffb48814896d9dab56` completed all
39 portable contracts on each OS and both actual Windows C-layout/native ABI
checks. Its final independent full-DLL equality check failed: the two original
2,627,584-byte DLLs differ at 20 byte positions in PDB-derived GUID and timestamp
metadata. The original run remains a failure, and neither DLL is an admitted
reproducible runtime. The observed operands and narrow release-link correction
are retained in the final section below.

The new correction is source-only until its own portable and native jobs
execute. No new DLL hash, successful reproducibility, inference or application
installation is claimed. Existing application `_ASSETS` and private-profile
identities remain unchanged.

## Qualified process-helper source binding

The producer now admits only product `4fb660975d74a13e4d20b484bfb60d2715fb83b4`, tree
`b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c`, source tree
`c0bbd74f553e238af8c39d2030144f75dd8e7620`. This aligns the source closure with
the separately qualified startup-ownership correction used by the CPU inference
consumer. Compared with the old product151 binding, that product commit changes
only `audio/capture_process.py` and adds its real-child startup regression module.

The actual producer calls `start_owned_process`, `stop_owned_process` and
`wait_for_cleanup`; these three function bodies are byte-identical in both
product revisions. It does not call the corrected `run_process` path. This
rebind therefore supplies one qualified ownership closure without attributing
the original `build-a-configure` error to the startup fix. The original producer
run 47080579252, its two successful 39-case portable jobs and its native
configuration failure keep their original identities and evidence.

The helper-only parent `787a0b1805837c5b86081fae627b640c2048b949`
left all 39 methods, compilation flags, official source/tool pins, ABI/PE
observers, exact Python archive and branch triggers unchanged. The original
receiver audit remains a historical151 observation;
`evidence/res02-omnivoice-cpu-source-20261203/source-helper-rebind.json`
records that separate identity rebind. It did not update the inference artifact
selector or claim successful native execution.


## Observed Zig baseline-CPU correction

The read-only collector `7ba12ae8e182a36f7d2615b5822d0c0af2dd0cd2`
completed run 47105985347 and retained the original configure command and both
streams from producer run 47080579252 / job 144210505616. The original compiler
invocation contains `-march=x86-64 -mtune=generic`; Zig reports
`error: unknown target CPU 'generic'` during CMake's first C compiler check.

In the pinned Zig 0.14.1 driver, both `march=` and `mtune=` map to `.mcpu`,
whose parsed value replaces `target_mcpu`. The trailing `generic` therefore
replaces the explicit architecture selection. This is a property of this Zig
driver path; standalone Clang's acceptance of generic tuning is a different
question. The first correction emitted `-march=x86-64 -mtune=x86-64` for both C and
C++. Its own actual follow-up also failed, as retained in the next section. The existing CPU-configuration
regression checks both generated language flag initializers and rejects generic
or native tuning; all 39 complete methods remain selected.

The original command/streams, their literal byte identities, collection receipt
and original collector log are retained under
`evidence/res02-omnivoice-cpu-source-20261203/original-configure/`.
`zig-baseline-correction.json` binds the observation and narrow source change.
No upstream commit, tool archive, CMake backend/ISA switch, command ownership,
resource limit, ABI/PE observer, two-build equality requirement or workflow
trigger is changed by this correction. The actual Windows build must pass afresh
before a new DLL can be bound to the separate inference consumer.

## Observed Zig model-name correction and primary diagnostics

Producer69b78a401864a01bdd46ab78bce096c3f81fc579 completed both original portable
jobs with39 PASS per OS, then failed the first native CMake compiler check in
run47112079785/job144276123366. Read-only collector
cb0c1f72083f85b74d676b89659dcf14de120565 completed
run47115714908/job144286023347 and recovered the literal original stderr:
3371 bytes, SHA256
40fe5da9a29e343b017525f290282b1592bc0726d8e1c26d3676ce4a87b69795.
It reports `error: unknown CPU: 'x86'`, and its actual supported-model list
contains `x86_64`.

The exact Zig0.14.1 [CPU/feature parser](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/lib/std/Target/Query.zig#L256-L275)
ends the CPU name at the first plus or minus. The incoming `x86-64` was
therefore parsed as `x86` before LLVM saw it. The pinned
[model declaration](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/lib/std/Target/x86.zig#L4455-L4472)
names the model `x86_64` and assigns it LLVM name `x86-64`; the exact
[compiler bridge](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/Compilation.zig#L5993-L5997)
passes that LLVM name to Clang.

The producer now uses `-march=x86_64 -mtune=x86_64` for both C and C++.
The existing CPU method requires both pairs and rejects the two actually
failed spellings, generic and host-native selection. The39 complete methods,
compiler/archive/source pins, CPU backend switches, archive/RC rules and
native PE/ABI/two-build acceptance remain unchanged. This spelling correction
does not claim a successful configure, DLL, reproducibility or inference.

The previously reviewed bounded failed-command observer is included. After the
owned family settles and log streams are flushed, a failed command emits each
original stream independently into the primary Actions log. It records exact
length, SHA256 and UTF-8 text or base64 up to256KiB; larger streams remain
complete files with an explicit size-bound observation. Observer/read/printing
errors become notes on the original command failure, and cannot change that
failure into success. Existing tests exercise non-UTF8 bytes, size limits,
unavailable independent streams and primary/secondary failure ordering.

All three original configure files, complete collector receipt and full decoded
collector log are retained in
`evidence/res02-omnivoice-cpu-source-20261203/second-configure/`.
Their literal diagnostic lengths/hashes were independently recomputed from the
collector's emitted bytes before this correction. The source change and its
39-method execution remain NOT_RUN until a new exact gate runs.

## Third observed configure failure and the supported COFF option

Run [47121783050](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47121783050) on exact `cf38687c1e3f04555bbf98d913398389db663690` completed all 39 portable contracts on both OSes. The native job reached a successful C compilation with the corrected `x86_64` CPU model, then failed its first executable link: `unsupported linker arg: --no-insert-timestamp`. The bounded primary-log observer retained the complete original 2,701-byte stderr (SHA256 `e346bca9a4001328ac574a88fdb9dad4a2798dcd6b96689e6d6b38365498aaf1`) directly; no diagnostic rebuild or collector was needed.

Pinned Zig commit `d03a147ea0a590ca711b3db07106effc559b0fc6` explicitly accepts [`-Brepro` in its linker argument parser](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/main.zig#L2664-L2665) and emits [`-BREPRO` to its COFF LLD route](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/link/Coff.zig#L1927-L1929). The correction replaces only that unsupported timestamp switch in the shared/executable CMake flags and the independent C layout observer. ASLR, high-entropy and NX requests remain unchanged.

LLD's reproducible-link mode must not be described as a measured zero timestamp or a successful native build. The original failure remains a failure; the next native configure/build/ABI result is **NOT_RUN** for this correction. Actual PE inspection and byte equality between the two independent outputs remain mandatory. Original primary logs, exact emitted diagnostic JSON and literal streams are preserved under `docs/evidence/res02-omnivoice-cpu-source-20261203/third-configure/`.

The entire actual failed link argument set was checked against that same pinned parser: retained `--dynamicbase`, `--high-entropy-va`, `--nxcompat` and CMake's `--out-implib`, `--major-image-version`, `--minor-image-version` are all explicitly recognized. `--high-entropy-va` is an accepted no-op at this parser boundary; the required actual PE bit remains enforced. Neither the producer nor its PE/ABI receipt validators require a zero timestamp; they record it and retain the independent full-binary comparison.


## Observed DLL subsystem and explicit console recipe

Exact producer `e7ef705b8a4a5a4247c96a8458c93bfa9723d0fa` completed all 39 portable contracts on both platforms in [run47125857571](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47125857571). Its native configure and first DLL compilation completed successfully; the unchanged PE guard then rejected the built image. [Read-only collector47131551499](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47131551499), source `ad44521174a7a4db356dd0ec5baebee8c880f1bc`, authenticated the complete original archive and recovered its original PE observation.

The image is a 2,627,584-byte x64 DLL with SHA256 `4e5720df890431e8a62df9611631ce98b5ccd9bd0f8cc70bbbd5148fb496d949`. It has the exact 16 public exports, protection bits `0x160`, no ordinal-only exports and no delayed imports. Its only rejected guard operand is subsystem `2`; the existing runtime contract requires console subsystem `3`. This is original failed evidence, not a qualified runtime artifact.

Pinned Zig's [actual linker-argument parser](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/main.zig#L2373-L2374) accepts `--subsystem` followed by `console`, and its [COFF route](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/link/Coff.zig#L1997-L2032) sends the explicit Console choice to the linker. The recipe therefore adds `,--subsystem,console` to the existing shared/executable linker flags and the independent C-layout observer. The strict PE guard is unchanged.

A bounded observer now prints the original already-written PE metadata if that guard fails again. It reuses the existing stable original-file observer, preserves exact bytes/hash and the original error, and performs no observation on an accepted image. Read or print failures cannot replace the guard's first exception or turn it into success. The 39-method module retains the exact original rejected PE JSON as a regression fixture and checks the explicit linker selection, literal diagnostics, size bounds and first-error ordering.

All eight recovered textual members, the collector's emitted result and full primary log are retained under `evidence/res02-omnivoice-cpu-source-20261203/fourth-pe-refusal/`. Original full producer logs remain durably retained on the collector source `ad445211`. The next corrected native build/ABI/two-output comparison is **NOT_RUN** until its own actual job completes.


## Observed System32 delay declaration and bounded correction

The exact b5b producer's original native step failed in `dependency_closure` while explicitly resolving `ext-ms-win-security-chambers-l1-1-0.dll`. The permanent primary diagnostic retained all 1,609 original stderr bytes (SHA256 `d9edbcd78231d88d75550fbfa431147ffbfd5a30a95840da66258bdfcd6f8be5`). The old graph did not record the parent or declaration kind of that edge. Its two portable39 jobs passed, while native ABI and the two-build comparison did not complete.

The separate static probe `4fb4fc3a10bc73ec0641e828692fc0da34ae3a08` completed [run47137191985](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47137191985), including all seven inert contracts. Its actual Windows10.0.20348 runner observes this exact name in the **delay-import table** of `C:\\Windows\\System32\\sechost.dll`, 711,968 bytes, SHA256 `6758dbbde6b79d55e76943764dc051302f1effcd56bef158bcbc55cd2dcd2978`. The parent metadata and all three visited files were rechecked; source before/after stayed exact. The candidate DLL was not present or loaded. No explicit request for the failed target was made; loader-internal transitive attempts remain unobserved.

This fresh-runner observation supports the bounded delay-declaration correction, but it does not reconstruct the earlier failed process or qualify a new producer. The source correction's39 methods, actual DLL load/ABI and two independent outputs are **NOT_RUN** until their own exact producer gate.

Microsoft's [delay-load contract](https://learn.microsoft.com/en-us/cpp/build/reference/linker-support-for-delay-loaded-dlls) resolves such a declaration when its function is called. The [API-set loader contract](https://learn.microsoft.com/en-us/windows/win32/apiindex/api-set-loader-operation) permits optional contracts to be unavailable on a device. The candidate therefore keeps every eager dependency and every package-owned delay dependency required, while recording System32 delay declarations without explicitly loading them. It does not convert a failed required edge to a deferred one, nor make any claim about loader-internal transitive attempts.

Every required-edge failure permanently emits its actual parent path/hash/size, package-or-System32 origin, import kind, target basename and original exception. Diagnostic failure remains a note on that same original exception. The two existing graph methods exercise retained eager cycles, declared OS delay edges, strict package-delay/eager refusals, diagnostic error ordering and the combined edge cap; all39 complete methods remain selected. Actual candidate loading, exact C layout/defaults, dependency byte rechecks, both independent builds and full DLL equality remain mandatory.


## Observed PDB-derived mismatch and explicit release debug policy

Original producer [run47138039602](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138039602)
on exact `b37fdf23cc872857edff88ffb48814896d9dab56` passed both 39-case
portable jobs. Its native job `144365845844` finished both builds and both
actual C-layout/native ABI checks, then refused unequal runtime bytes.
Read-only collector `938afd10c4bcb9c7daed53d841d1dde1683547de` completed
[run47143573972](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47143573972),
including its four inert observer contracts. It authenticated the complete
original archive, rechecked every member and both original native receipts,
and inspected the original DLLs without loading or rebuilding them.

The original DLL hashes are
`356d816e415810c55ca2fd3d7983b04de6a41591a8a53494b1798edf57203a4a`
and `60e2ad925cde02134b9f30d2c2b413e41e60209ea71d880a695ca3f318ddf0b9`.
Both are exactly 2,627,584 bytes. Their `.text`, `.rdata`, `.data`,
`.pdata`, `.tls` and `.reloc` section hashes match. The complete raw
comparison finds exactly four differing ranges: 4-byte COFF timestamp at128,
4-byte debug-directory timestamps at2554372 and2554400, and 8-byte CodeView
GUID prefix at2554428. No ranges were omitted. Both embedded PDB paths are the
same literal `libomnivoice.pdb`. Both retained native receipts say
`NATIVE_ABI_PASS` and match the same compiled C layout and upstream version.
Those are bounded successful subchecks within an overall failed producer.

Pinned [Zig0.14.1 COFF code](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/link/Coff.zig#L1865-L1875)
requests debug output and an absolute per-build PDB path unless the selected
debug format is stripped. Its basename-only alternate path explains why the
DLL path strings already match. The same release's
[LLD PDB builder](https://github.com/ziglang/zig-bootstrap/blob/d057fffdd2105c0434afeebf0da04f32404979a9/lld/COFF/PDB.cpp#L1673-L1680)
includes the absolute PDB path in the PDB contents. The
[PDB writer](https://github.com/ziglang/zig-bootstrap/blob/d057fffdd2105c0434afeebf0da04f32404979a9/llvm/lib/DebugInfo/PDB/Native/PDBFileBuilder.cpp#L344-L363)
hashes those contents into the first eight GUID bytes. The
[COFF writer](https://github.com/ziglang/zig-bootstrap/blob/d057fffdd2105c0434afeebf0da04f32404979a9/lld/COFF/Writer.cpp#L2187-L2235)
then hashes the PE, including that GUID, into the reproducible timestamp fields.
This source path accounts for the exact observed field differences; the PDB
contents themselves were not added to the runtime artifact by the producer.

The recipe now explicitly adds `--strip-debug` to both shared/executable
linker settings and the independent C-layout compilation.
[Zig's pinned argument parser](https://github.com/ziglang/zig/blob/d03a147ea0a590ca711b3db07106effc559b0fc6/src/main.zig#L2578-L2583)
maps this supported linker option to the strip debug format. The release link
therefore omits PDB generation at build time. It does not rewrite or normalize
an existing DLL or substitute a timestamp value. The existing CPU method
checks both generated link settings and the actual C-observer command literal;
all 39 complete methods remain selected.

Official source/tool versions, the baseline CPU/ISA settings, explicit console
subsystem, ASLR/high-entropy/NX requests, exact public exports, normal native
loading and dependency closure, C layout/default values, source/tool rechecks
and full raw two-DLL equality remain unchanged. New compilation, native ABI and
reproducibility are **NOT_RUN** for this correction until its exact gate runs.

The full original decoded collector log, its exact emitted comparison and
collection objects, and independently rehashed original ABI/layout/PE/toolchain
files are preserved under
`evidence/res02-omnivoice-cpu-source-20261203/sixth-two-build-refusal/`.
The original producer logs are also retained on collector source938afd10.
