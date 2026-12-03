# FFmpeg 6.0 core MSVC SDK candidate

This is a separately identified source build for the seven libraries required by
unchanged PyAV 11. It does not replace the existing official-vendor SDK
qualification path, the application's FFmpeg command-line runtime, or any model.

## Exact inputs

- Official release: https://ffmpeg.org/releases/ffmpeg-6.0.tar.xz
- 10,234,012 bytes; SHA256
  57be87c22d9b49c112b6d24bc67d42508660e6b718b3db89c44e47e289137082.
- FFmpeg n6.0 commit:
  https://github.com/FFmpeg/FFmpeg/commit/ea3d24bbe3c58b171e55fe2151fc7ffaca3ab3d2
- Primary MSVC build instructions:
  https://github.com/FFmpeg/FFmpeg/blob/ea3d24bbe3c58b171e55fe2151fc7ffaca3ab3d2/doc/platform.texi
- Exact configure implementation:
  https://github.com/FFmpeg/FFmpeg/blob/ea3d24bbe3c58b171e55fe2151fc7ffaca3ab3d2/configure
- PyAV 11's required library/layout contract:
  https://github.com/PyAV-Org/PyAV/blob/de5a3b365fe6e0f5dd7398f1c34a4bfb736d5f4b/setup.py

The checked lock includes source/notice hashes and the complete original archive
counts. The archive was actually read and hashed before the executor outage.
The authored source tests, Windows compilation, native C API checks, PyAV build
and real MusicGen inference are **NOT_RUN** at this draft checkpoint.

## Invocation and ownership

Use the standalone steps in ffmpeg6-msvc-workflow-fragment.yml inside the already
authorized Windows qualification job. The fragment has no trigger and uploads
no artifacts. It reuses existing MSVC x64, MSYS2/make and the job's pinned
controller Python; no compiler is installed by the source helper.

The helper accepts only the fixed release and fixed configure flags. Compilation
uses at most two available CPU cores, an owned process family, a 20-minute
compile limit, a 30-minute total process budget, bounded logs/staging, and two
fresh ordinary output directories outside the checkout. It preserves failed
stages for diagnosis. No existing destination is replaced.

GPL/version3/nonfree, external-library autodetection, hardware integrations,
network, programs and assembly are disabled. The small built-in PCM/FLAC/WAV
and filter selection supports PyAV's audio/resampling boundary. It is not a
general multimedia conversion profile. The actual generated config must also
show every external/hardware dependency from the pinned configure file disabled.

## Output and consumer admission

The SDK has exactly seven versioned x64 DLLs in bin, seven MSVC import libraries
in lib, and original public headers in include. Original export definitions and
pkg-config records move under provenance.

Before publication, an owned fresh Windows process reads each real library's
version, license and configure string. Static PE/import inspection rejects
unexpected machine type and DLL dependencies, including MinGW or an unreviewed
dynamic CRT. All seven must agree with the fixed source/configuration. Unknown
imports fail closed; the allowlist is not relaxed without observing/reviewing
the actual dependency.

The final ffmpeg6-msvc-sdk.json binds the exact first-party commit/tree,
builder bytes, compiler/tool hashes and observed versions, actual commands,
native C API observations, config/logs, complete original source tar and
original license texts. The finite inventory covers every output file.
verify_sdk(path, expected_manifest_sha256=...) performs read-only admission
and returns (sdk_path, manifest); a receipt hash can bind the specific reviewed
build. It does not authenticate an unknown builder or grant redistribution
permission. The caller retains its own immutable-input and process-ownership
controls when consuming the SDK.

No SDK, model, runtime or audio payload is uploaded by these files. A later
private companion needs its own complete source/notices and transfer review.
The recorded native license string is a technical observation, not a legal
conclusion.
