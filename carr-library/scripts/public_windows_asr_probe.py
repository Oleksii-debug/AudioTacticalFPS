"""Public Windows ASR dependency/model compatibility QA, not supplied-worker acceptance.

Only public pinned Python, wheels, the existing reviewed private-use native
supplement and public model assets are acquired. The supplied private worker and
user media are never inputs. Evidence contains generated speech and observations;
downloaded runtime/native binaries, notices and model weights stay in runner work.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave


ROOT = Path(__file__).resolve().parents[1]
MODEL_REPOSITORY = "Systran/faster-whisper-small"
MODEL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
MODEL_FILES = {
    "README.md": (1998, "329373481008c7c38654aff8ecdcf0163c211557cc7ba8e2ef6f2f84b4f75ec8"),
    "config.json": (2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    "tokenizer.json": (2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    "vocabulary.txt": (459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
}
# The exact closure previously resolved with the repository's pinned uv. PyPI
# metadata independently admits each downloaded filename; this lock fingerprint
# additionally binds the entire resulting graph to the reviewed closure.
EXPECTED_LOCK_SHA256 = "6b8a0b23a508166441e25a7667589e05c3ab88d091377f1b01ac1bca58e3789a"
WHEELS = (
    "annotated_doc-0.0.7-py3-none-any.whl",
    "annotated_types-0.8.0-py3-none-any.whl",
    "anyio-4.16.0-py3-none-any.whl",
    "av-17.1.0-cp311-abi3-win_amd64.whl",
    "certifi-2026.11.20-py3-none-any.whl",
    "colorama-0.4.6-py2.py3-none-any.whl",
    "ctranslate2-4.8.0-cp311-cp311-win_amd64.whl",
    "faster_whisper-1.2.1-py3-none-any.whl",
    "filelock-3.29.0-py3-none-any.whl",
    "flatbuffers-25.12.19-py2.py3-none-any.whl",
    "fsspec-2026.9.0-py3-none-any.whl",
    "h11-0.16.0-py3-none-any.whl",
    "hf_xet-1.8.0-cp38-abi3-win_amd64.whl",
    "httpcore-1.0.9-py3-none-any.whl",
    "httpx-0.28.1-py3-none-any.whl",
    "huggingface_hub-1.16.1-py3-none-any.whl",
    "idna-3.20-py3-none-any.whl",
    "markdown_it_py-4.3.0-py3-none-any.whl",
    "mdurl-0.1.2-py3-none-any.whl",
    "numpy-2.3.5-cp311-cp311-win_amd64.whl",
    "onnxruntime-1.32.0-cp311-cp311-win_amd64.whl",
    "packaging-26.4-py3-none-any.whl",
    "protobuf-7.36.2-cp310-abi3-win_amd64.whl",
    "pydantic-2.14.4-py3-none-any.whl",
    "pydantic_core-2.50.5-cp311-cp311-win_amd64.whl",
    "pygments-2.21.0-py3-none-any.whl",
    "pyyaml-6.0.4-cp311-cp311-win_amd64.whl",
    "rich-15.0.0-py3-none-any.whl",
    "setuptools-84.2.1-py3-none-any.whl",
    "shellingham-1.5.4-py2.py3-none-any.whl",
    "tokenizers-0.23.3-cp310-abi3-win_amd64.whl",
    "tqdm-4.70.1-py3-none-any.whl",
    "typer-0.29.3-py3-none-any.whl",
    "typing_extensions-4.16.0-py3-none-any.whl",
    "typing_inspection-0.4.5-py3-none-any.whl",
)
PHRASE = (
    "Resonance is ready for local transcription. "
    "This is a public test of the small speech recognition model."
)
KEYWORDS = {"resonance", "local", "transcription", "public", "speech", "recognition", "model"}
MAX_DOWNLOAD = 1024**3
ZSTANDARD_VERSION = "0.25.0"
WINDOWS_BASELINE_CRT = {"msvcrt.dll", "ucrtbase.dll", "msvcp_win.dll"}


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def download(url, path, checksum, size=None):
    if not re.fullmatch("[0-9a-f]{64}", checksum):
        raise ValueError("An exact SHA256 is required for every download.")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Expected a public HTTPS source URL.")
    path = Path(path)
    partial = path.with_name(path.name + ".part")
    count, digest = 0, hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "Resonance-public-runtime-QA"})
    try:
        with urllib.request.urlopen(request, timeout=60) as incoming, partial.open("xb") as outgoing:
            while True:
                block = incoming.read(1024 * 1024)
                if not block:
                    break
                count += len(block)
                if count > MAX_DOWNLOAD or (size is not None and count > size):
                    raise ValueError("A public download exceeds its reviewed size.")
                outgoing.write(block)
                digest.update(block)
        if (size is not None and count != size) or digest.hexdigest() != checksum:
            raise ValueError("A public download differs from its reviewed bytes: " + path.name)
        if path.exists():
            raise FileExistsError(path)
        partial.rename(path)
    finally:
        if partial.exists():
            partial.unlink()
    return {"file": path.name, "bytes": count, "sha256": checksum, "source_url": url}


def acquire_wheel(filename, directory):
    from packaging.utils import parse_wheel_filename

    name, version, _build, _tags = parse_wheel_filename(filename)
    metadata_url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(metadata_url, timeout=60) as stream:
        raw = stream.read(4 * 1024**2 + 1)
    if len(raw) > 4 * 1024**2:
        raise ValueError("Public package metadata exceeds its allowance.")
    metadata = json.loads(raw)
    matches = [item for item in metadata["urls"] if item["filename"] == filename]
    if len(matches) != 1:
        raise ValueError("The exact public wheel is unavailable: " + filename)
    item = matches[0]
    if urllib.parse.urlsplit(item["url"]).hostname != "files.pythonhosted.org":
        raise ValueError("The wheel URL is not the official PyPI file host.")
    if type(item["size"]) is not int or not 0 < item["size"] <= MAX_DOWNLOAD:
        raise ValueError("Invalid public wheel size.")
    result = download(item["url"], directory / filename, item["digests"]["sha256"], item["size"])
    result.update(metadata_url=metadata_url, metadata_sha256=hashlib.sha256(raw).hexdigest(),
                  yanked=bool(item.get("yanked")))
    return result


def inventory(root):
    result = {}
    for directory, children, files in os.walk(root, followlinks=False):
        for name in children:
            if (Path(directory) / name).is_symlink():
                raise ValueError("Unexpected linked directory in public runtime QA.")
        for name in files:
            path = Path(directory) / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Unexpected linked or nonregular runtime file.")
            result[path.relative_to(root).as_posix()] = sha(path)
    return result


def native_module_flags(name):
    """Distinguish OS CRT components from versioned VC/OpenMP prerequisites.

    Microsoft documents msvcrt.dll as the legacy Windows CRT and the UCRT as an
    OS component. Keep those observations; never copy or redistribute OS DLLs.
    """
    normalized = name.casefold()
    return {
        "windows_baseline_crt": normalized in WINDOWS_BASELINE_CRT,
        "vc_or_openmp": bool(re.match(
            r"^(msvcp\d|msvcr\d|vcruntime\d|concrt\d|vcomp\d|libiomp|libomp|libgomp)",
            normalized)),
    }


def loaded_modules(runtime):
    """Observe actual loaded Windows modules, including external VC prerequisites."""
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    modules = (wintypes.HMODULE * 4096)()
    needed = wintypes.DWORD()
    handle = kernel.GetCurrentProcess()
    if not psapi.EnumProcessModulesEx(handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 3):
        raise ctypes.WinError(ctypes.get_last_error())
    if needed.value > ctypes.sizeof(modules):
        raise ValueError("Loaded native module inventory exceeds its allowance.")
    rows = []
    for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        buffer = ctypes.create_unicode_buffer(32768)
        length = psapi.GetModuleFileNameExW(handle, module, buffer, len(buffer))
        if not length or length >= len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        path = Path(buffer.value)
        rows.append({"name": path.name, "path": str(path), "sha256": sha(path),
                     "in_bundled_runtime": path.is_relative_to(runtime),
                     **native_module_flags(path.name)})
    return sorted(rows, key=lambda row: row["path"].casefold())


def require_bundled_native_modules(report, runtime, *, phase):
    """Record all observed modules and reject borrowed VC/OpenMP prerequisites."""
    modules = loaded_modules(runtime)
    external = [row for row in modules if row["vc_or_openmp"] and not row["in_bundled_runtime"]]
    report.update(loaded_native_modules=modules, external_vc_or_openmp_modules=external,
                  loaded_vc_or_openmp_all_bundled=not external)
    report.setdefault("native_closure_observations", []).append({
        "phase": phase, "loaded_native_modules": modules,
        "external_vc_or_openmp_modules": external,
        "loaded_vc_or_openmp_all_bundled": not external,
        "policy": "versioned VC/OpenMP prerequisites must load from the acquired runtime; OS DLLs remain external",
    })
    if external:
        raise ValueError("A versioned VC/OpenMP prerequisite loaded outside the acquired runtime during "
                         + phase + ": " + ", ".join(row["name"] for row in external))


def native_runtime_candidates(runtime):
    """Observe fixed VC prerequisite locations without installing or loading them."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    directories = (runtime, runtime / "DLLs", Path(buffer.value))
    result = {}
    for name in ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        result[name] = [{"path": str(path), "sha256": sha(path),
                         "in_bundled_runtime": path.is_relative_to(runtime)}
                        for directory in directories if (path := directory / name).is_file()]
    return result


def target_probe(args):
    """Executed only by the acquired Windows interpreter, with no product worker."""
    report = {
        "scope": "public dependency/model compatibility on the provisioned Windows runner",
        "supplied_worker_execution": "NOT_RUN", "product_completion_receipt": "NOT_RUN",
        "portable_companion_acceptance": "NOT_RUN", "status": "RUNNING",
    }
    try:
        if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:3] != (3, 11, 18):
            raise ValueError("Expected the pinned Windows x64 CPython 3.11.18 interpreter.")
        def audit(event, _arguments):
            if event in {"socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"}:
                raise PermissionError("Network access is forbidden during local public-model QA.")
        sys.addaudithook(audit)
        report["vc_runtime_candidates"] = native_runtime_candidates(Path(sys.executable).parent)
        import av
        import ctranslate2
        import faster_whisper
        import numpy
        import onnxruntime
        from packaging.utils import parse_wheel_filename

        expected = {str(parse_wheel_filename(name)[0]): str(parse_wheel_filename(name)[1]) for name in WHEELS}
        versions = {name: importlib.metadata.version(name) for name in expected}
        if versions != expected:
            raise ValueError("The installed inference closure differs from the exact selected versions.")
        compute = sorted(ctranslate2.get_supported_compute_types("cpu"))
        if "int8" not in compute:
            raise ValueError("The actual Windows CPU runtime does not support requested int8.")
        report.update(python=sys.version, interpreter_sha256=sha(sys.executable),
                      package_versions=versions, supported_cpu_compute_types=compute,
                      imports="PASS", network_policy="Python audit plus offline environment flags")
        require_bundled_native_modules(report, Path(sys.executable).parent, phase="after_imports")
        if not args.imports_only:
            started = time.monotonic()
            model = faster_whisper.WhisperModel(str(args.model), device="cpu", compute_type="int8",
                                               cpu_threads=2, num_workers=1, local_files_only=True)
            generated, info = model.transcribe(str(args.audio), language="en", task="transcribe",
                beam_size=1, vad_filter=False, condition_on_previous_text=False)
            segments = [{"start": segment.start, "end": segment.end, "text": segment.text}
                        for segment in generated]
            transcript = " ".join(segment["text"].strip() for segment in segments).strip()
            matched = sorted(KEYWORDS & set(re.findall("[a-z]+", transcript.lower())))
            if not transcript or len(matched) < 5:
                raise ValueError("Actual model output did not recover enough of the generated public phrase.")
            report.update(model_inference="PASS", elapsed_seconds=time.monotonic() - started,
                          language=info.language, language_probability=info.language_probability,
                          duration=info.duration, matched_keywords=matched, minimum_keywords=5,
                          transcript=transcript, segments=segments)
            (args.report.parent / "actual-transcript.txt").write_text(transcript + "\n", encoding="utf-8")
        else:
            report["model_inference"] = "NOT_RUN"
        require_bundled_native_modules(report, Path(sys.executable).parent,
                                       phase="after_imports_only" if args.imports_only else "after_inference")
        report["status"] = "PASS"
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        if sys.platform == "win32":
            try:
                report["loaded_native_modules_on_failure"] = loaded_modules(Path(sys.executable).parent)
            except Exception as observation_error:
                report["native_module_observation_error"] = str(observation_error)
        write_json(args.report, report)
        raise
    write_json(args.report, report)


def synthesize(audio):
    def literal(value):
        return "'" + str(value).replace("'", "''") + "'"
    script = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voice = $speaker.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
    if ($null -eq $voice) { throw 'No installed English SAPI voice is available.' }
    $speaker.SelectVoice($voice.VoiceInfo.Name)
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
    $speaker.SetOutputToWaveFile(AUDIO_PATH, $format)
    $speaker.Speak(PHRASE_TEXT)
    $speaker.SetOutputToNull()
    [pscustomobject]@{ voice = $voice.VoiceInfo.Name; culture = $voice.VoiceInfo.Culture.Name; source = 'generated public SAPI fixture' } | ConvertTo-Json -Compress
} finally {
    $speaker.Dispose()
}
""".replace("AUDIO_PATH", literal(audio)).replace("PHRASE_TEXT", literal(PHRASE))
    result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                            check=True, capture_output=True, encoding="utf-8", timeout=120)
    metadata = json.loads(result.stdout.strip().lstrip("\ufeff"))
    with wave.open(str(audio), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, 16000):
            raise ValueError("The generated SAPI fixture has unexpected PCM geometry.")
        duration = stream.getnframes() / stream.getframerate()
    if not 3 <= duration <= 60:
        raise ValueError("The generated fixture has an unexpected duration.")
    return {**metadata, "phrase": PHRASE, "duration": duration, "sha256": sha(audio)}


def run_child(runtime, evidence, *, model=None, audio=None, imports_only=False):
    from carr_library.audio.model_manifest import offline_environment

    report = evidence / ("imports.json" if imports_only else "inference.json")
    command = [str(runtime / "python.exe"), "-B", "-I", str(Path(__file__).resolve()),
               "--target-probe", "--report", str(report)]
    if imports_only:
        command.append("--imports-only")
    else:
        command.extend(["--model", str(model), "--audio", str(audio)])
    environment = offline_environment()
    for key in list(environment):
        if key.upper().startswith(("PYTHON", "PIP_", "UV_", "CONDA", "VIRTUAL_ENV")):
            environment.pop(key, None)
    environment.update(OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUTF8="1")
    log = evidence / ("imports.log" if imports_only else "inference.log")
    with log.open("w", encoding="utf-8") as output:
        subprocess.run(command, cwd=evidence, env=environment, stdout=output, stderr=subprocess.STDOUT,
                       check=True, timeout=600)
    return json.loads(report.read_text(encoding="utf-8"))


def stage_reviewed_native_supplement(builder, work, evidence, runtime):
    """Acquire one exact existing source lock, then reuse the existing local preparer."""
    if importlib.metadata.version("zstandard") != ZSTANDARD_VERSION:
        raise ValueError("Use the existing pinned QA decompressor zstandard==" + ZSTANDARD_VERSION)
    lock_path = ROOT / "packaging/native-runtime/source-lock.json"
    raw = lock_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != builder.NATIVE.SOURCE_LOCK_SHA256:
        raise ValueError("The reviewed native source lock differs from the product verifier.")
    source = json.loads(raw)
    if source["use_scope"] != "private-local-installation":
        raise ValueError("The native supplement must preserve its existing private-local scope.")
    package = source["package"]
    archive = work / "reviewed-vc14-runtime.conda"
    acquired = download(package["url"], archive, package["sha256"], package["size"])
    preparer_path = ROOT / "packaging/prepare_native_runtime.py"
    preparer = load_module("public_probe_existing_native_preparer", preparer_path)
    prepared = work / "prepared-native-runtime"
    admitted = preparer.prepare(archive, prepared)
    copied = work / "provenance/native-runtime"
    staged = builder._stage_native_runtime(prepared, runtime, copied, admitted)
    write_json(evidence / "native-supplement-acquisition.json", {
        "scope": "runner-owned component QA; private-local-installation",
        "source_lock_sha256": builder.NATIVE.SOURCE_LOCK_SHA256,
        "package": acquired, "preparer_sha256": sha(preparer_path),
        "zstandard_version": ZSTANDARD_VERSION, "admitted": admitted, "staged": staged,
        "preserved_inventory": inventory(copied),
        "app_local_dlls": {name: sha(runtime / name) for name in builder.NATIVE.DLLS},
        "unchanged_host_dlls": {name: sha(runtime / name) for name in builder.NATIVE.HOST_DLLS},
        "license_acceptance_action": "NONE",
        "installer_execution": "NOT_RUN",
        "public_redistribution_permission": "NOT_ESTABLISHED",
        "binary_and_notice_artifacts": "EXCLUDED; preserved only in runner work",
    })
    return staged


def host_probe(args):
    if sys.platform != "win32":
        raise ValueError("This public probe requires a native Windows x64 runner.")
    work = args.work_dir.absolute()
    evidence = args.evidence_dir.absolute()
    work.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=False)
    report = {
        "schema": "res07-public-windows-runtime-probe-v1",
        "scope": "pinned public dependencies, existing private-use native supplement and Small-model compatibility QA",
        "supplied_worker_execution": "NOT_RUN", "private_companion_acceptance": "NOT_RUN",
        "product_release_acceptance": "NOT_RUN", "status": "RUNNING",
    }
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        if head != args.source_commit:
            raise ValueError("The checkout does not match the requested exact source commit.")
        report.update(source_commit=head, probe_script_sha256=sha(__file__))
        builder = load_module("public_probe_companion_builder", ROOT / "packaging/build_supplied_asr_companion.py")
        resolver = load_module("public_probe_wheel_resolver", ROOT / "packaging/windows_wheelhouse.py")
        report["companion_builder_sha256"] = sha(ROOT / "packaging/build_supplied_asr_companion.py")
        wheelhouse = work / "wheelhouse"
        wheelhouse.mkdir()
        with ThreadPoolExecutor(max_workers=4) as pool:
            acquired = list(pool.map(lambda name: acquire_wheel(name, wheelhouse), WHEELS))
        write_json(evidence / "wheel-acquisition.json", acquired)
        approval = work / "approved-wheels.json"
        write_json(approval, {item["file"]: item["sha256"] for item in acquired})
        roots = work / "roots.in"
        roots.write_text("faster-whisper==1.2.1\nctranslate2==4.8.0\nav==17.1.0\n", encoding="utf-8")
        lock = evidence / "windows-asr-cp311.lock"
        resolver.resolve(roots, wheelhouse, lock, approval)
        if sha(lock) != EXPECTED_LOCK_SHA256:
            raise ValueError("The public wheel graph differs from the previously reviewed exact lock.")
        report.update(wheel_count=len(acquired), dependency_lock_sha256=sha(lock), dependency_acquisition="PASS")
        write_json(evidence / "summary.json", report)
        pin = json.loads((ROOT / "packaging/windows-python.json").read_text(encoding="utf-8"))
        archive = work / "windows-python.tar.gz"
        python_acquisition = download(pin["download"]["url"], archive, pin["download"]["sha256"])
        write_json(evidence / "python-acquisition.json", python_acquisition)
        selected, _inventory = builder._stage_wheels(wheelhouse, lock, work / "admitted-wheels")
        runtime = builder._extract_python(archive, work / "extracted")
        builder._install_wheels(selected, runtime)
        native_report = stage_reviewed_native_supplement(builder, work, evidence, runtime)
        report["native_supplement"] = native_report
        before = inventory(runtime)
        write_json(evidence / "runtime-file-inventory.json", before)
        imported = run_child(runtime, evidence, imports_only=True)
        report.update(imports=imported["imports"], native_imports_status=imported["status"],
                      external_vc_or_openmp_modules=imported["external_vc_or_openmp_modules"],
                      loaded_vc_or_openmp_all_bundled=imported["loaded_vc_or_openmp_all_bundled"])
        write_json(evidence / "summary.json", report)
        if args.imports_only:
            report["model_inference"] = "NOT_RUN"
        else:
            model = work / "faster-whisper-small"
            model.mkdir()
            model_records = []
            for name, (size, checksum) in MODEL_FILES.items():
                url = f"https://huggingface.co/{MODEL_REPOSITORY}/resolve/{MODEL_REVISION}/{name}"
                model_records.append(download(url, model / name, checksum, size))
            write_json(evidence / "model-acquisition.json", {
                "repository": MODEL_REPOSITORY, "revision": MODEL_REVISION,
                "license": "MIT", "files": model_records,
            })
            audio = evidence / "generated-public-english.wav"
            write_json(evidence / "generated-public-english.json", synthesize(audio))
            inference = run_child(runtime, evidence, model=model, audio=audio)
            report.update(model_inference=inference["model_inference"],
                          model_revision=MODEL_REVISION, transcript=inference["transcript"],
                          external_vc_or_openmp_modules=inference["external_vc_or_openmp_modules"],
                          loaded_vc_or_openmp_all_bundled=inference["loaded_vc_or_openmp_all_bundled"])
        if builder.NATIVE.verify_native_runtime(work / "provenance/native-runtime") != native_report:
            raise ValueError("The preserved native supplement changed during public compatibility QA.")
        report["native_supplement_unchanged"] = "PASS"
        after = inventory(runtime)
        if before != after:
            raise ValueError("The acquired runtime changed while running the public compatibility probe.")
        report.update(runtime_unchanged="PASS", status="PASS")
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        write_json(evidence / "summary.json", report)
        raise
    write_json(evidence / "summary.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-probe", action="store_true")
    parser.add_argument("--imports-only", action="store_true")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.target_probe:
        if args.report is None or (not args.imports_only and (args.model is None or args.audio is None)):
            parser.error("Target mode needs a report and either imports-only or explicit model/audio.")
        target_probe(args)
    else:
        if args.work_dir is None or args.evidence_dir is None or not re.fullmatch("[0-9a-f]{40}", args.source_commit or ""):
            parser.error("Host mode needs new work/evidence directories and an exact source commit.")
        host_probe(args)


if __name__ == "__main__":
    main()
