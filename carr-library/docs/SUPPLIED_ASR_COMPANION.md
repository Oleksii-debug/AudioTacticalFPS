# Private supplied-ASR companion for Windows

`packaging/build_supplied_asr_companion.py` assembles an offline Windows x64 / CPython 3.11 runtime for the existing supplied V4.3 transcription worker. The original owner-supplied source stays private. The builder applies the existing exact-source preparation, copies the current bridge, installs the reviewed Windows wheel closure, and seals the interpreter, code, dependencies, model and provenance in the existing complete local runtime manifest.

Recognition and transcript formats remain in the supplied worker. The preparation result is `PREPARED`; Windows execution and acoustic acceptance are recorded as `NOT_RUN`. A successful build alone does not establish installer, transcription, speaker attribution, accessibility or release acceptance.

## Reviewed local inputs

Keep every private input and the resulting companion outside the public checkout. The output must be a new local directory separate from the input directories. Existing installations are never replaced.

| Input | Admission |
|---|---|
| Original worker | Exact original bytes and SHA-256 accepted by `scripts/prepare_supplied_asr.py`; the current deterministic transformation is reused. |
| Windows Python archive | Exact Windows x64 CPython 3.11.18 archive declared by `packaging/windows-python.json`. |
| Private native supplement | Explicit `--native-runtime` directory admitted by the existing `verify_native_runtime`: exact eight-file inventory, inner manifest, pinned MSVCP DLLs, original Microsoft license files and reviewed source lock. |
| Windows wheels | One compatible wheel per exact named requirement, all hashes admitted by the reviewed lock. |
| Dependency lock | Exact reviewed SHA-256 supplied explicitly; root pins are faster-whisper 1.2.1, ctranslate2 4.8.0 and av 17.1.0. Shared packages retain the exact versions in the existing complete Windows inference profile, `packaging/windows-semantic-cp311.lock`. |
| Local model | Existing `LocalModelManifest` schema with a complete ordinary-file inventory, exact model revision, explicit review flags and exact manifest SHA-256. |
| Optional acquisition receipts | Bounded local records copied into the final provenance inventory. They do not replace the input hash checks. |

The builder has no downloader, model search, remote fallback or identity-override option. It rejects links, hard links, unknown files in a reviewed model tree, changed input bytes, unsupported wheel platforms, missing Windows dependencies, and unsafe archive paths. Private source ownership or redistribution rights are not inferred by packaging.

## Resolve and review the Windows wheel closure

Obtain wheels through the ordinary approved package acquisition process. Independently compare every filename, size and SHA-256 with its official release metadata before writing the filename-to-SHA approval manifest. A hash computed only from an unreviewed download is not independent approval.

Use the existing pinned Windows resolver, documented in [WINDOWS_WHEELHOUSE.md](../packaging/WINDOWS_WHEELHOUSE.md), to produce the hash lock from the reviewed local wheelhouse. Its root requirement file is:

```text
faster-whisper==1.2.1
ctranslate2==4.8.0
av==17.1.0
```

Resolve for Windows x64 and Python 3.11, even when building on Linux. For example, colorama is activated by a Windows dependency marker and can be missed by host-only resolution. The companion builder independently checks active Windows markers, transitive extras and `Requires-Python` before installation.

The companion has its own interpreter and uses one complete product profile for shared inference dependencies: `windows-semantic-cp311.lock`. This is the existing ONNX/tokenizer/NumPy inference profile and contains all core package names. The core-only desktop profile is a separate alternative; currently it selects NumPy 2.4.6 while the inference profile selects 2.3.5. Requiring both versions in one interpreter is impossible. The companion therefore requires 2.3.5 and rejects a different version even if that version appears in the alternative core profile. No product pin is changed. The chosen profile and its SHA-256 are preserved in companion provenance alongside the separately reviewed, complete ASR lock.

Keep the resolver log, approved wheel inventory and official acquisition receipt outside the checkout. Supply the receipt with `--provenance` when assembling the companion.

## Admit the existing private C++ supplement

Prepare the supplement from the exact locally supplied package using the existing `packaging/prepare_native_runtime.py --package <reviewed local package> --output <new private native directory>` workflow. That preparer does not download, install or execute a Microsoft binary; it preserves the original license files and the existing `private-local-installation` scope. The source/package/file identities remain those in `packaging/native-runtime/source-lock.json`.

Pass the prepared directory explicitly with `--native-runtime`. The companion builder reuses `native_runtime.verify_native_runtime`, copies the complete admitted eight-file inventory and inner manifest, verifies the copied supplement again, and places only its two approved MSVCP DLLs beside the ASR `python.exe`. It checks the pinned CPython `HOST_DLLS` before and after this step and never replaces VCRUNTIME, UCRT, an existing MSVCP destination, or a case alias. Every preserved notice and app-local copy enters the final complete runtime manifest.

Parent-process `AddDllDirectory` activation does not apply to the separately launched ASR interpreter. This app-local placement supplies an explicit private dependency input; actual target-Windows imports and loaded-module origins still determine native compatibility. The builder never borrows System32 DLLs, invokes a Microsoft installer, accepts license terms, or establishes a public redistribution grant.

`add_native_runtime.py` itself targets an application installation bundle with `bundle-manifest.json` and an application wheel. It must not be pointed at the ASR companion's different `runtime-manifest.json` layout.

## Review the local model

Place `model-review.json` beside the actual model files. Use the existing schema, not a second model format:

```json
{
  "schema_version": 1,
  "engine": "supplied-whisper",
  "model_id": "Systran/faster-whisper-small",
  "revision": "<exact reviewed 40- or 64-character revision>",
  "license": "MIT",
  "license_accepted": false,
  "trusted_weights": false,
  "files": {
    "model.bin": "<reviewed SHA-256>",
    "config.json": "<reviewed SHA-256>",
    "tokenizer.json": "<reviewed SHA-256>",
    "vocabulary.txt": "<reviewed SHA-256>",
    "README.md": "<reviewed SHA-256>"
  },
  "settings": {"model": "small", "languages": ["en", "uk"]}
}
```

Replace all placeholders with independently reviewed source values. List every file in that model directory except the review manifest itself. The three required inference files are `model.bin`, `config.json` and `tokenizer.json`; include all other files actually supplied. Declare reviewed explicit language codes; automatic detection is implicit in the existing protocol.

Set the license and trust flags only after the actual model/license review. The builder refuses either unset flag and carries the accepted decision into the final runtime manifest. Compute the exact SHA-256 of that completed review document for `--reviewed-model-sha256`.

## Build without executing the private worker

Run from `carr-library` using a supported build Python and the pinned build tools:

```text
python -m pip install -r packaging/supplied-asr-build-requirements.txt
python -B packaging/build_supplied_asr_companion.py --worker "<private-input>/worker.py" --python-archive "<private-input>/windows-python.tar.gz" --native-runtime "<admitted-private-native-runtime>" --wheelhouse "<private-input>/wheelhouse" --lock "<private-input>/windows-asr-cp311.lock" --reviewed-lock-sha256 "<reviewed lock SHA-256>" --model-manifest "<private-model>/model-review.json" --reviewed-model-sha256 "<reviewed model-review SHA-256>" --provenance "<private-input>/model-acquisition.json" --provenance "<private-input>/wheel-acquisition.json" --output "<new private companion directory>"
```

Build-tool installation is a separate provisioning step. Companion assembly reads only local inputs and does not execute the downloaded Windows binaries or the supplied private worker.

The builder uses the existing lock/wheel validators and [PyPA installer](https://installer.pypa.io/en/stable/) for wheel installation. An explicit Windows scheme and `win-amd64` launchers prevent host POSIX entrypoints from entering a Windows companion. Launcher interpreter references use the bundled launcher's relative-path convention. The generated launcher's embedded ZIP metadata uses a fixed date and Windows platform tag before its bytes enter the installed `RECORD`; PyPA's executable stub, relative interpreter reference and generated code are preserved. Wheel-supplied executables are not rewritten. This makes complete rebuilds independent of launcher-generation time and the build host's ZIP platform metadata. Host bytecode is not generated. The extracted runtime's bootstrap site-packages and Scripts directories are replaced inside the owned stage by the exact locked inference closure.

The published directory contains:

- `runtime/python.exe`, its standard library, installed Windows dependencies and admitted app-local `msvcp140.dll` / `msvcp140_1.dll`;
- `supplied_v43.py` prepared by the existing exact-source transformation;
- `supplied_asr_v43_bridge.py` copied from the current product source;
- `models/<selected model>/` with the reviewed model bytes;
- the original private source, review records, dependency lock, wheel inventory and build receipt in `provenance/`, including the entire admitted native supplement at `provenance/native-runtime/`;
- Python notices and the license files preserved by wheel installation;
- `runtime-manifest.json`, which covers every other file in the complete directory.

The complete manifest is verified with independent-file and complete-inventory checks before atomic publication. Every subsequent runtime admission uses that same product verifier. Keep logs, transcriptions, caches and new packages outside the sealed directory. To change it, build and review a new companion.

## Inspect and register in Resonance

Use the application Python and the existing [transcription CLI](TRANSCRIPTION_CLI.md). On the target Windows installation, select the private companion's complete runtime manifest:

```text
python -B -m carr_library.transcription_cli --data-dir "<private library>" inspect-runtime --manifest "<companion>/runtime-manifest.json"
python -B -m carr_library.transcription_cli --data-dir "<private library>" register-runtime --manifest "<companion>/runtime-manifest.json" --reviewed-sha256 "<SHA-256 returned after inspection>" --name "Private Whisper Small"
python -B -m carr_library.transcription_cli --data-dir "<private library>" runtimes
```

Inspection does not register or execute the runtime. Registration requires the exact inspected SHA-256 and preserves the existing explicit review boundary. The initial companion declares CPU, int8 and transcription, with the model and languages from the reviewed model document.

The upstream [CTranslate2 installation requirements](https://opennmt.net/CTranslate2/installation) include the Visual C++ runtime on Windows. Verify the exact native DLL closure on a clean target before claiming a self-contained native runtime. A complete file inventory does not establish that an external Windows prerequisite is installed. Provision additional runtime files through the reviewed installer process and applicable permissions, then include app-local additions in a newly sealed companion. This builder does not invoke a Visual C++ installer.

Run actual target-Windows imports and a real transcription through the registered profile, then verify every requested output through the existing completion receipt. Cancellation/restart, long and batch inputs, automatic language detection and requested subtitle/export formats retain their own acceptance gates. Record their actual results against the complete runtime manifest SHA-256; do not promote `PREPARED` to an execution or release claim.

## Public regression tests

```text
python -m pip install pytest==9.0.2 -r packaging/supplied-asr-build-requirements.txt
python -B -m pytest -q tests/packaging/test_supplied_asr_companion.py
```

Use the repository's ordinary source/installed test runner environment. The test module contains independent synthetic worker/model/Python/wheel fixtures and exercises the real PyPA installation code. It covers Windows dependency selection, transitive extras, relocation, reproducible sealing, changed or untrusted inputs, unsafe archives, and publication ownership. Native cases exercise missing/tampered inputs, preserved original licenses, unchanged host DLLs, case-insensitive collisions and rejection of borrowed versioned prerequisites without removing OS module observations. It contains no private worker or real model assets and does not count as real recognition or Windows runtime execution.

## Optional public Windows runtime probe

The separate `RES-07 public Windows ASR runtime probe` workflow acquires pinned public Python, the exact approved Windows wheel closure, the existing reviewed native source-lock package and the pinned public Small model. For the native package it uses the existing local preparer and the companion builder's same `_stage_native_runtime` helper, preserving the complete eight-file supplement and original notices only in the runner-owned work tree. Its `private-local-installation` scope remains unchanged. The only extra host QA tool is the repository's existing `zstandard==0.25.0` pin; it is not installed into the ASR runtime.

The probe executes actual dependency imports and requires every observed versioned Visual C++/OpenMP prerequisite to load from the acquired runtime. It records all modules and their paths/hashes before enforcing this rule. Windows components `msvcrt.dll`, `ucrtbase.dll` and `msvcp_win.dll` remain separately marked OS observations; they are neither copied nor treated as redistributable MSVCP140/VCRUNTIME140 prerequisites. Microsoft's [CRT explanation](https://learn.microsoft.com/en-us/windows-hardware/drivers/develop/using-the-microsoft-c-runtime-with-user-mode-drivers-and-apps) and [UCRT deployment guidance](https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment) describe the OS/runtime distinction.

The field `loaded_vc_or_openmp_all_bundled` describes only the observed versioned prerequisites, not general native portability. An external versioned VC/OpenMP module fails the probe even when its bytes match an admitted file. Fixed prerequisite candidates, all observed module rows and partial failure evidence remain available. The probe then generates a harmless English SAPI recording and runs CPU/int8 inference with network requests blocked during execution, checking actual loaded-module origins again afterward. The six Ukrainian calls enforce the same rule and preserve their measured output.

The artifact contains source/input identities, native-supplement acquisition and inventory hashes, native-module observations, import/inference logs, generated audio and the actual transcript. Runtime/native binaries, original native license payloads and model weights are excluded; the full admitted supplement and notices remain intact in runner work. This is component compatibility QA on the provisioned Windows runner. It does not execute the private supplied worker, create a product completion receipt, establish a self-contained offline installation, or establish whole-product acceptance. No Microsoft runtime installer or license-acceptance action is invoked.

For bounded natural Ukrainian observations, `scripts/public_windows_asr_uk_quality.py` adds the first three physical rows of the public, exact-revision Google FLEURS Ukrainian test Parquet, with its fixed size/SHA-256 and CC-BY-4.0 attribution. It runs each row with manual `uk` and automatic language selection, then uses the existing `transcription_quality.review_recognized_words` minimum-edit scorer for S/D/I and WER. The QA-only PyArrow reader is separately pinned and installed outside the ASR runtime. Use `--reuse-prepared` only after the English probe completed successfully on the same exact checkout and runner; the helper rechecks runtime/model identities. Six completed inferences establish observations on three inputs, with no arbitrary accuracy threshold or full-corpus acceptance claim. The final validation workflow runs this bounded helper after successful English inference when the same inference flag is enabled; it reuses that job's acquired runtime/model. Imports-only runs do not download or transcribe the Ukrainian corpus.
