# Separate public-source OmniVoice runtime: bounded feasibility assessment

## Finding

The pinned official source can support an independently qualified Windows CPU
shared-library runtime without requiring an existing private recording or voice
profile. Its source ABI matches the current loader. The existing build scripts
do not establish a reproducible binary package, and no build or native execution
was performed during this assessment. A new binary must have its own admitted
runtime and profile identity; it cannot replace one of the existing KX-47 pins.

The existing-toolkit receiver remains the unchanged source/test candidate
668720d58c7273068b413c3a82abffd53c575dd1. Its exact three-DLL acquisition requirement
is in [RES02_OMNIVOICE_READER_SOURCE.md](RES02_OMNIVOICE_READER_SOURCE.md).

## Exact source closure inspected

| Source | Immutable identity |
| --- | --- |
| Official omnivoice.cpp | a5bd24f6b675335d1c9c0e945793d0de9fabe9a4 |
| Its exact ggml gitlink | 0d403add5cb6329935290f02462e1072045aacd2 |
| Parent CMakeLists.txt blob | df71b4cd86cfda03351beb654e90cdbb3b8e0427 |
| Parent public ABI header blob | d0170eb91bca6d69d39b9d4b86996564fad71615 |
| Parent Windows Vulkan script blob | 2ae2ba1b59934836785b80434e48e7704b64ca90 |
| Parent version generator blob | a26decfe07b68cec5bb76514f950a2e124b3b6e5 |
| ggml top-level CMake blob | b1018cbbb56ea8ca6e499deed67b032d4243e281 |
| ggml src/CMakeLists.txt blob | 5ff78f240720f99e4c0c3d5f8ff719b746c2cb7e |
| ggml CPU CMake blob | 8327c52e6daec622fc4462ba4eb12f270e4af621 |
| Existing reviewed Python loader blob | 97a040169071fa5c84440853df65c98785e57338 |

The [.gitmodules](https://github.com/ServeurpersoCom/omnivoice.cpp/blob/a5bd24f6b675335d1c9c0e945793d0de9fabe9a4/.gitmodules)
names the official ggml fork. The inspected recursive parent tree fixes its
gitlink and includes the other vendored C/C++ dependencies. Fetching current
branches, selecting another ggml tree, or rebuilding a different release would
not satisfy this source identity.

## Loader feasibility

The official [public header](https://github.com/ServeurpersoCom/omnivoice.cpp/blob/a5bd24f6b675335d1c9c0e945793d0de9fabe9a4/src/omnivoice.h)
declares ABI version 4. Source comparison against the
[reviewed Python loader](https://github.com/Oleksii-debug/kx-47/blob/00010261552b7868d61de503fd56a00a26b69d3b/handoff/resonance/source/multilingual-core/Runtime/unified_model.py)
finds matching field order/types for Init, Audio, Reference and Request, including
the device pointer, uint64 seed, callback pointers and final postprocessing bool.
All ten functions used by that loader are public exports: init defaults/init/free,
last_error, TTS defaults, extract/free voice reference, audio_free, synthesize and
duration_sec_to_tokens. The C implementation's defaults fill the same ABI4 fields.

This is a source-level compatibility observation. A future compiled-layout test
must independently compare sizeof/alignof/offsetof from the real compiler against
ctypes and resolve the actual DLL exports before any model is loaded. Upstream's
test-abi-c target is useful but links its static core; it does not alone verify
the shared DLL, Python structure layout, dependency loading or inference.

## Why the stock script is insufficient

The official [buildvulkan.cmd](https://github.com/ServeurpersoCom/omnivoice.cpp/blob/a5bd24f6b675335d1c9c0e945793d0de9fabe9a4/buildvulkan.cmd)
uses a locally installed Visual Studio 18 BuildTools, CMake, Ninja and Vulkan
toolchain without pinning their actual versions or bytes. It requests
GGML_VULKAN=ON but does not set OMNIVOICE_SHARED. The
[parent CMake](https://github.com/ServeurpersoCom/omnivoice.cpp/blob/a5bd24f6b675335d1c9c0e945793d0de9fabe9a4/CMakeLists.txt)
defaults that shared-library option to OFF.

The [ggml options](https://github.com/ServeurpersoCom/ggml/blob/0d403add5cb6329935290f02462e1072045aacd2/CMakeLists.txt)
also depend on the host: native CPU optimization normally defaults on; shared
dependency defaults differ between MinGW and other Windows compilers; OpenMP
discovery is enabled. The separately enabled OpenMP-fetch path downloads an LLVM
installer and license. KleidiAI has an optional FetchContent path. A bounded CPU
qualification should disable those optional acquisition paths and avoid an
implicit Vulkan SDK or unrecorded dynamic backend.

The version generator uses the Git commit and commit date, not a promised
reproducible compiler/linker environment. Its short Git hash also depends on Git
abbreviation settings and object context. A build receipt must fix or independently
verify that generated identity; no byte-reproducibility claim follows from source
pinning alone.

## Smallest independent acquisition path

The next useful implementation is a third-party-only CPU build/qualification
producer. It should obtain and verify the exact parent and gitlink sources, lock
the compiler/CMake/Ninja and any runtime prerequisites, and write only a new owned
output directory. It must not invoke an application distribution builder or
modify an existing toolkit.

The product already has a pinned Zig 0.14.1 toolchain archive in
[packaging/native-launcher/toolchain.lock.json](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1/carr-library/packaging/native-launcher/toolchain.lock.json):
the Windows archive is 82,229,343 bytes with SHA256
554f5378228923ffd558eac35e21af020c73789d87afeabf4bfd16f2e6feed2c.
It is a concrete existing candidate for an isolated x86_64-windows-gnu C/C++
toolchain. Its accepted launcher use does not establish that it can build this
C++ engine. That compatibility must be tested; an alternative official toolchain
would need its own complete immutable acquisition identity.

Proposed configuration, to be validated before adopting a runtime:

- Enable OMNIVOICE_SHARED and CPU; disable BUILD_SHARED_LIBS and GGML_BACKEND_DL
  for the ggml dependencies.
- Disable GGML_NATIVE and explicitly select the supported x64 instruction set;
  a baseline CPU profile must turn off the optional SSE4.2, AVX, AVX2, BMI2, FMA,
  F16C and newer ISA choices instead of inheriting the builder's hardware.
- Disable Vulkan, CUDA, HIP, SYCL, Metal, RPC, BLAS, KleidiAI, OpenMP fetching,
  optional OpenMP discovery and ccache for this first deterministic CPU scope.
- Build the shared omnivoice target and the ABI/layout evidence targets in an
  otherwise isolated source/build environment. Preserve every command, source
  identity, tool hash, generated version, compile option and output hash.
- Inspect the actual PE architecture, exports and full direct/transitive DLL
  dependency closure. An output rename or a new inventory is recorded explicitly;
  the new package does not pretend to contain the three old KX-47 DLLs.
- Run two independently located builds before claiming identical output bytes.
  If reproducibility fails, retain both results and diagnose timestamps, paths
  or toolchain inputs; do not invent an expected output digest.
- Qualify actual DLL loading and layout, the existing exact public GGUFs, the
  newly generated public Piper reference, and a short real CPU inference. Only
  then define a fixed runtime receipt from observed bytes and consider registry
  integration. CPU latency and linguistic/listening quality remain measured
  scopes; the existing 600-second worker budget is not silently removed.

These are proposed producer requirements. They were not executed during the
read-only assessment. No compiler, source archive, weight or DLL was downloaded.

## Preserving existing identities

The current adapter's _runtime requires the exact DLL inventory and seven _ASSETS
hashes. profile_parameters requires settings.runtime == digest(_ASSETS).
portable_binding includes that runtime digest in a v2 voice identity. Those
existing rules and pins must remain byte-for-byte unchanged for the current
KX-47 family. Existing registered profiles and cached Studio/reader takes must
continue to resolve to their original runtime.

A new source-built family therefore needs an explicit new engine/runtime identity
and its own fixed receipt. Its registration must create a new profile and voice
selection; no silent reassignment, automatic fallback, existing-private-profile
conversion or cache alias is allowed. The new source-built family must also
retain personal/noncommercial admission until independently qualified rights say
otherwise.

After a real third-party producer has supplied an admitted artifact, the bounded
production integration points are the model-manifest engine allowlist, runtime
settings/profile registration and configured VoiceRegistry, plus a separate
adapter using the existing owned worker and complete PCM validation. The current
audio/kx47_omnivoice.py family should remain unchanged. A separately selected
reader receiver can then exercise that new family with the same public reference
and durable reader-state assertions.

## Acceptance status

READ_ONLY_FEASIBILITY: source ABI and build inputs inspected.
THIRD_PARTY_BUILD, BIT_REPRODUCIBILITY, DLL_LOAD, MODEL_INFERENCE, READER,
LISTENING, APPLICATION_BUILD_INSTALL: NOT_RUN.
