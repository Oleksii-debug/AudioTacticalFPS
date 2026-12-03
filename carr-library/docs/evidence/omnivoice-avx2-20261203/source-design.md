# Separate explicit AVX2/FMA qualification source

Status: source implementation checkpoint; Python parsing, C compilation, native capabilities, ABI and performance are NOT_RUN. No refs or profiles have changed.

This separate family starts from the exact source/tool closure at producer 681cb9cbe8cd6f577a69ed70f2888e07efa15835. The existing producer, ABI/PE helpers, affinity recipe, profiles, and application remain byte-identical. Only GGML_AVX, GGML_AVX2, and GGML_FMA change from OFF to ON. GGML_NATIVE, OpenMP, BLAS, F16C, BMI2, AVX-VNNI, AVX512, AMX, all other optional backends and downloads stay disabled by the inherited explicit options. Actual compile_commands must independently show the selected flags for both x86 quantization and repacking kernels.

The source combines the existing exact-affinity backend header with the two fixed const-pointer edits in pinned GGML repack.cpp. Both original and derived byte/hash identities and the exact 698-byte patch are fixed in variant.json. Complete original source inventories are checked before derivation and again after compilation. The root Git status ignores submodule working changes only while the separate complete GGML tree is independently checked against its exact one-file derivative. Both pristine checkouts remain unchanged.

A distinct baseline-ISA capability executable is compiled with the same pinned Zig, explicit x86_64 target, vectorization disabled and AVX/AVX2/FMA disabled for the observer. It inspects every processor in the actual permitted process mask, temporarily selecting only that processor, and restores the original thread mask. Raw CPUID leaves and guarded XGETBV(0) observations are returned; the controller separately requires AVX2, FMA, XSAVE, OSXSAVE, AVX, their SSE predecessors, and XCR0 XMM/YMM state. The optimized DLL is never loaded by this observer.

Each actual ABI/count worker performs its own fresh baseline observer call before the first optimized DLL load, checks the observed mask equals its own process mask, and retains deny-write/delete readers for the observer, candidate DLL and ABI layout until the nested process family is settled and native observation completes. Missing capability, changed files or changed masks refuse admission. There is no CPUID-only fallback or caller-supplied receipt shortcut. Raw observer stdout/stderr, PE, original ABI and count receipts are retained.

The producer requires raw byte equality between two independently located optimized DLLs and between the two baseline observer binaries. No output hash is invented. Model inference, listening, product profile admission and installation remain outside this producer. A later controlled comparison must retain the original reference bytes, model pins, 62-codepoint Ukrainian request, eight steps, CFG 2, seed 19, two reserved CPU slots and 600-second child bound from 3eda; no such new execution is included here.

## Primary source identities

- Zig 0.14.1 bundled lib/include/cpuid.h: 82d995f1b966a3c76d3f74089e3f15f2ae90cea8, identical to LLVM llvmorg-19.1.7 clang/lib/Headers/cpuid.h. It defines the actual CPUID flag bits and leaf helpers used by capability.c.
- LLVM llvmorg-19.1.7 compiler-rt/lib/builtins/cpu_model/x86.c: b1c4abd9d11df42a1989f754890a724807ebb685. Its guarded XGETBV detector requires OSXSAVE/AVX and XCR0 bits 1 and 2 before declaring usable AVX state; capability.c uses the same baseline instruction encoding and records the raw values.
- Pinned GGML 0d403add5cb6329935290f02462e1072045aacd2 src/ggml-cpu/CMakeLists.txt: 8327c52e6daec622fc4462ba4eb12f270e4af621. The GNU/Clang branch independently appends -mfma, -mavx and -mavx2 from those exact options; no automatic native tuning is selected.
- Pinned GGML src/ggml-cpu/arch/x86/repack.cpp: af1cebad131d17118c26634faccb9a6e0c08a6f9, 665038 UTF-8 bytes, SHA-256 c69735f83caf854172cac78eed2cbc022ef81c077e5f6aca55a49d3404a02331. The two const changes yield e839b8b6144a67627e16fb7eeee027f32ed3d95c, 665050 bytes, SHA-256 971c5e716189fd945d7a2a74b3a2fa22453461606ecd97801617f633ae5b580b.

The private AVX2 comparator supplied evidence of these const-parameter compiler errors and a successful separate configuration, not transferable performance or voice-quality acceptance. This new family uses the public source and the current pinned Zig/tool closure; neither the private binary nor any private voice profile is used.

## Source-first receiver

The new literal `verification/res02-omnivoice-avx2-source-20261203` receiver runs the complete unchanged 39 producer and ten affinity methods, then all 24 new AVX2 methods on Linux and Windows. These are planned definitions, not an actual collection result. Each executable test module requires its own actual complete count and zero failures, errors or skips. New contracts include every required CPU/OS flag, per-CPU coverage, loader-mask changes, actual held-input denial/readback, a real harmless child driven through the unchanged Commands timeout/settlement boundary before any mocked DLL call, original-versus-resealed const/guard inputs, complete real Git inventory, actual compiler-command admission, and fresh isolated CLI imports.

Only successful completion of both source jobs enables the third-party native producer. The inherited 63 workflow path/blob identities and complete event blocks were independently read; their 45 push receivers all exclude the new literal branch. No automatic workflow_run/create/repository_dispatch/schedule receiver exists in that base. The candidate adds one push receiver, with cancellation of an active producer disabled. No branch or PR was created by this preparation. Final publication remains a separate root review decision.

The original repack.cpp fixture is retained byte-for-byte for the full transformation contract with its pinned upstream MIT LICENSE. It is source text only, never executed by portable tests.
