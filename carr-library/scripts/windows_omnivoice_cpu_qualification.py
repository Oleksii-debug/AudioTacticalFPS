"""Qualify one supplied OmniVoice CPU candidate through the original product worker.

This private-evidence probe runs in the actual installed standalone-f317 Windows
environment. It does not add a qualified manifest, create a voice profile, copy
models, acquire inputs, or attest listening quality. The caller independently
pins the complete candidate and the successful earlier native-recovery receipt.
The carrier must retain actual OS egress enforcement before and after this probe.
"""
from __future__ import annotations

import argparse
import array
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha1, sha256
import json
import math
import os
from pathlib import Path
import re
import runpy
import struct
import sys
import time
import traceback
import wave

from carr_library.audio import engines, kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.jobs import (
    atomic_json, checked_directory, file_identity, regular_file, verified_reader,
)
from carr_library.audio.model_manifest import _read_json_snapshot, digest_file, local_path, offline_environment
from carr_library import local_companion_host as host
from carr_library.installation_lease import application_lease, plain

NATIVE_SCHEMA = "resonance-omnivoice-cpu-native-recovery/1"
NATIVE_PRODUCT = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
NATIVE_PROFILE = "same-source-cpu-avx2-fma"
REFERENCE_PHRASE = ("This is a synthetic reference for a local bilingual speech test. "
                    "The same voice will speak English and Ukrainian.")
REQUESTS = (
    ("en", "The local voice speaks clearly in both languages."),
    ("uk", "Локальний голос чітко говорить обома мовами."),
)
CI_CHECK_BLOB = "23cb8be8e56e5500c5041ca88226249f08737878"
MAX_RECEIPT = 1024**2
MAX_REPORT = 2 * 1024**2
MAX_TAIL = 64 * 1024
SEGMENT_SECONDS = 600
_HEX = re.compile(r"[0-9a-f]{64}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(value, label):
    require(type(value) is str and _HEX.fullmatch(value) is not None,
            "Use the exact lowercase SHA256 for " + label + ".")
    return value


def native_input_record():
    """Read the held source pin, never infer derivative authority from submitted bytes."""
    path = Path(__file__).resolve().parents[1] / "packaging/omnivoice-cpu-native-inputs.json"
    value, observed = _read_json_snapshot(path, max_bytes=65536)
    require(observed == cpu.NATIVE_INPUTS_SHA256,
            "The independently reviewed CPU derivative input record changed.")
    require(type(value) is dict and value.get("profile") == cpu.PROFILE_ID
            and value.get("source_commit") == cpu.SOURCE_COMMIT
            and value.get("ggml_commit") == cpu.GGML_COMMIT,
            "The native derivative record belongs to another CPU profile.")
    return value


def validate_native_receipt(value, *, dll_sha256, reference_sha256):
    """Bind the earlier C ABI proof without promoting it to a product proof."""
    checksum(dll_sha256, "the reviewed CPU native library")
    checksum(reference_sha256, "the original synthetic reference")
    original = native_input_record()
    require(dll_sha256 == original["files"][cpu.NATIVE_DLL]["sha256"]
            and reference_sha256 == original["native_receipt"]["reference_sha256"],
            "Use only the actual reviewed derivative library and its original synthetic reference.")
    expected = {
        "schema": NATIVE_SCHEMA, "status": "PASS", "native_windows": "PASS",
        "application_commit": NATIVE_PRODUCT, "upstream_commit": cpu.SOURCE_COMMIT,
        "ggml_commit": cpu.GGML_COMMIT, "profile": NATIVE_PROFILE,
        "product_admission": "NOT_ADMITTED",
        "reference_provenance": "SYNTHETIC_WINDOWS_SAPI_NOT_OWNER_RECORDING",
        "owner_voice_quality": "NOT_RUN", "human_listening": "NOT_RUN",
    }
    require(type(value) is dict and all(value.get(key) == item for key, item in expected.items()),
            "The original native recovery receipt has a different source, result or scope.")
    require(type(value.get("abi_version")) is int and value["abi_version"] == 4
            and type(value.get("actual_model_inferences")) is int and value["actual_model_inferences"] == 2
            and value.get("original_adapter_modified") is False
            and value.get("same_synthetic_reference") is True
            and value.get("complete_candidate_unchanged") is True
            and value.get("original_model_inputs_unchanged") is True
            and value.get("catalog_is_quality") is False
            and value.get("reference_sha256") == reference_sha256,
            "The original native receipt lacks its exact ABI, reference or unchanged-input evidence.")
    require(type(value.get("loaded_version")) is str
            and value["loaded_version"].startswith(cpu.SOURCE_COMMIT[:7]),
            "The original loaded native version differs from the pinned source.")
    files = value.get("candidate_files")
    require(type(files) is dict and 1 <= len(files) <= 512,
            "The original native receipt has no bounded complete candidate inventory.")
    normalized = {}
    for name, row in files.items():
        require(type(row) is dict and set(row) == {"bytes", "sha256"}
                and type(row["bytes"]) is int and 0 < row["bytes"] <= 256 * 1024**2,
                "The original native candidate row is malformed.")
        normalized[name] = checksum(row["sha256"], "an original native inventory row")
    host._files(normalized)
    for name, expected_sha in {
        cpu.NATIVE_DLL: dll_sha256,
        "native/libc++.dll": cpu.ORIGINAL_ASSETS["native/libc++.dll"],
        "native/libunwind.dll": cpu.ORIGINAL_ASSETS["native/libunwind.dll"],
    }.items():
        require(normalized.get(name) == expected_sha,
                "The supplied native library or original support DLL differs from its prior receipt.")
    require("native-inputs.json" in normalized,
            "The original native receipt does not retain its exact input lock.")
    require(files == original["files"],
            "The original native receipt differs from the complete retained candidate inventory.")
    derivative = value.get("source_derivative")
    require(type(derivative) is dict
            and json.dumps({key: derivative.get(key) for key in original["source_derivative"]},
                           sort_keys=True, allow_nan=False)
                == json.dumps(original["source_derivative"], sort_keys=True, allow_nan=False)
            and derivative.get("product_admission") == "NOT_ADMITTED",
            "The native receipt omitted or changed the separately reviewed const-load derivative.")
    rows = value.get("results")
    require(type(rows) is list and len(rows) == 2
            and [row.get("language") if type(row) is dict else None for row in rows] == ["en", "uk"],
            "The original native receipt must contain its exact English and Ukrainian results.")
    for row in rows:
        require(type(row.get("frames")) is int and 2400 <= row["frames"] <= 60 * 24000
                and row.get("sample_rate") == 24000
                and row.get("format") == "IEEE_FLOAT32_PRESERVED_WITHOUT_GAIN_OR_CLIPPING",
                "The original native result has a different audio geometry or conversion.")
        for field, threshold in (("peak", 1e-4), ("rms", 1e-6)):
            metric = row.get(field)
            require(type(metric) in (int, float) and math.isfinite(metric) and metric > threshold,
                    "The original native result lacks a finite audible signal.")
        checksum(row.get("sha256"), "an original native output")
    return {"native_receipt_scope": "C_ABI_ONLY_NOT_PRODUCT_ADMISSION",
            "native_dll_sha256": dll_sha256, "reference_sha256": reference_sha256,
            "upstream_commit": cpu.SOURCE_COMMIT, "ggml_commit": cpu.GGML_COMMIT,
            "derivative_input_sha256": cpu.NATIVE_INPUTS_SHA256,
            "source_derivative": original["source_derivative"],
            "legacy_binary_identity_claim": False}


@contextmanager
def admitted_candidate(root, manifest_sha256, native_dll_sha256, *, cancelled=lambda: False):
    """Use a caller-pinned candidate authority, never the production allowlist."""
    checksum(manifest_sha256, "the supplied complete candidate")
    checksum(native_dll_sha256, "the independently reviewed CPU native library")
    root = checked_directory(local_path(root))
    path = root / cpu.MANIFEST
    held, primary, recheck = ExitStack(), None, None
    try:
        info = plain(path)
        held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
        manifest, observed = _read_json_snapshot(path, max_bytes=cpu.MAX_MANIFEST)
        require(observed == manifest_sha256, "The supplied candidate manifest changed.")
        files = cpu._manifest_files(manifest)
        require(files[cpu.NATIVE_DLL] == native_dll_sha256,
                "The complete pack contains a different candidate native library.")
        cpu._inventory(root, path, files, observed, cancelled)
        admitted = held.enter_context(host.admitted_companion_host(
            "voice-cpu", root, expected_manifest_sha256=observed, cancelled=cancelled))
        total = admitted["runtime_bytes"]
        for name, expected in sorted(files.items()):
            if name.startswith("runtime/"):
                continue
            require(plain(root / name).st_size > 0 or name != cpu.NATIVE_DLL,
                    "The candidate native library is empty.")
            total += host._hold_bytes(held, root / name, expected,
                min(cpu._payload_limit(name), cpu.MAX_TOTAL_BYTES - total), cancelled)
        catalog = held.enter_context(verified_reader(root / cpu.CATALOG))
        languages = frozenset(omni._catalog(catalog))
        require({"en", "uk"} <= languages, "The original catalog lacks the required bilingual probe.")
        recheck = lambda: cpu._inventory(root, path, files, observed, cancelled)
        recheck()
        yield {
            "root": root, "python": admitted["python"], "files": files,
            "manifest_sha256": observed, "native_dll_sha256": native_dll_sha256,
            "binding": root / cpu.BINDING, "binding_sha256": cpu.ORIGINAL_ASSETS[cpu.BINDING],
            "models": root / "models", "native": root / "native",
            "host": admitted, "languages": sorted(languages),
            "total_bytes": total, "file_count": len(files),
        }
    except BaseException as error:
        primary = error
        raise
    finally:
        cpu._close(held, recheck, primary)


def worker_command(admitted, language, output):
    require(language in ("en", "uk"), "Choose one explicit qualified probe language.")
    return [admitted["python"], "-I", "-B", "-X", "utf8", "-c", omni._WORKER,
            admitted["binding"], admitted["binding_sha256"], admitted["models"],
            admitted["native"], "CPU", language, "1", output]


def pcm_receipt(path):
    """Read actual PCM bytes; duration or a success label alone is insufficient."""
    info = regular_file(path)
    require(0 < info.st_size <= 120 * 24000 * 2 + 4096,
            "The original worker output exceeds its PCM bound.")
    with verified_reader(path, expected_identity=file_identity(info)):
        with wave.open(str(path), "rb") as audio:
            frames = audio.getnframes()
            require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                     audio.getcomptype()) == (1, 2, 24000, "NONE")
                    and 1 <= frames <= 120 * 24000,
                    "The original worker output has unexpected PCM geometry.")
            raw = audio.readframes(frames + 1)
            require(len(raw) == frames * 2, "The original worker PCM is truncated or inconsistent.")
        values = array.array("h")
        values.frombytes(raw)
        if sys.byteorder != "little":
            values.byteswap()
        require(any(values), "The original worker returned silent PCM.")
        peak = max(abs(value) for value in values)
        rms = math.sqrt(sum(value * value for value in values) / len(values))
        sha = digest_file(path, max_bytes=120 * 24000 * 2 + 4096)
    return {"frames": frames, "sample_rate": 24000, "channels": 1, "sample_width": 2,
            "seconds": frames / 24000, "peak_pcm16": peak, "rms_pcm16": rms,
            "bytes": info.st_size, "sha256": sha,
            "conversion": "EXACT_ORIGINAL_PRODUCT_WORKER_PCM16"}


def module_record(path, root, files):
    """A loaded sealed basename cannot borrow bytes from another directory."""
    path, root = Path(path).resolve(strict=True), Path(root).resolve(strict=True)
    sealed_names = {Path(name).name.casefold() for name in files}
    native_dependency = re.match(r"^(msvcp\d|msvcr\d|vcruntime\d|concrt\d|vcomp\d|libiomp|libomp|libgomp)",
                                 path.name.casefold()) is not None
    inside = path.is_relative_to(root)
    require(inside or not (path.name.casefold() in sealed_names or native_dependency),
            "The actual worker borrowed a sealed or versioned native dependency: " + path.name)
    observed = None
    if inside:
        relative = path.relative_to(root).as_posix()
        expected = {name.casefold(): value for name, value in files.items()}.get(relative.casefold())
        require(expected is not None, "The actual worker loaded an unlisted companion file.")
        observed = digest_file(path, max_bytes=256 * 1024**2)
        require(observed == expected, "An actually loaded companion module changed.")
    return {"path": str(path), "name": path.name, "in_candidate": inside,
            "sha256": observed, "versioned_vc_or_openmp": native_dependency}


class NativeChild:
    """Observe only the PID returned by the unchanged existing owned start."""
    def __init__(self, process, admitted):
        require(os.name == "nt", "Native worker observation requires actual Windows.")
        self.process, self.admitted, self.rows = process, admitted, {}
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        declarations = (
            (self.kernel, "OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            (self.kernel, "CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
            (self.kernel, "GetProcessId", [wintypes.HANDLE], wintypes.DWORD),
            (self.kernel, "WaitForSingleObject", [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            (self.kernel, "QueryFullProcessImageNameW",
             [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            (self.psapi, "EnumProcessModulesEx",
             [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
              ctypes.POINTER(wintypes.DWORD), wintypes.DWORD], wintypes.BOOL),
            (self.psapi, "GetModuleFileNameExW",
             [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD], wintypes.DWORD),
        )
        for api, name, arguments, result in declarations:
            method = getattr(api, name)
            method.argtypes, method.restype = arguments, result
        self.handle = self.kernel.OpenProcess(0x100000 | 0x1000 | 0x0400 | 0x0010, False, process.pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            require(self.kernel.GetProcessId(self.handle) == process.pid,
                    "The retained native handle belongs to another process.")
            path, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            if not self.kernel.QueryFullProcessImageNameW(self.handle, 0, path, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            require(Path(path.value).resolve() == Path(admitted["python"]).resolve(),
                    "The actual owned child is not the supplied f317 interpreter.")
            require(not self.exited(), "The native child exited before observation.")
        except BaseException:
            self.close()
            raise

    def exited(self):
        result = self.kernel.WaitForSingleObject(self.handle, 0)
        require(result in (0, 258), "The retained native process handle cannot be observed.")
        return result == 0

    def refresh(self):
        if self.exited():
            return
        modules, needed = (wintypes.HMODULE * 4096)(), wintypes.DWORD()
        if not self.psapi.EnumProcessModulesEx(
                self.handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 3):
            error = ctypes.get_last_error()
            # A just-resumed loader can be between module-list updates. These
            # observations never count as native readiness or reset a deadline.
            if self.exited() or error in (24, 299):
                return
            raise ctypes.WinError(error)
        require(0 < needed.value <= ctypes.sizeof(modules)
                and needed.value % ctypes.sizeof(wintypes.HMODULE) == 0,
                "The native module inventory is incomplete or exceeds its bound.")
        for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            buffer = ctypes.create_unicode_buffer(32768)
            length = self.psapi.GetModuleFileNameExW(self.handle, module, buffer, len(buffer))
            if not 0 < length < len(buffer):
                error = ctypes.get_last_error()
                if self.exited() or error in (24, 299):
                    return
                raise ctypes.WinError(error)
            path = Path(buffer.value).resolve(strict=True)
            identity = str(path).casefold()
            if identity not in self.rows:
                self.rows[identity] = module_record(path, self.admitted["root"], self.admitted["files"])
            require(len(self.rows) <= 4096, "The observed native module union exceeds its bound.")

    def loaded_candidate_engine(self):
        names = {row["name"].casefold() for row in self.rows.values() if row["in_candidate"]}
        return "libomnivoice.dll" in names

    def close(self):
        if self.handle:
            handle, self.handle = self.handle, None
            if not self.kernel.CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())


class WorkerObservation:
    """Bounded diagnostics around exact original start/stop; no ownership substitute."""
    def __init__(self, command):
        self.command = [str(value) for value in command]
        self.process = None
        self.streams = {}
        self.errors, self.tails = [], {}
        self.starts = self.stops = 0
        self.family_quiescent = False
        self.exit_code = None

    def started(self, process, args, kwargs):
        try:
            self.starts += 1
            if self.starts != 1 or list(args[0]) != self.command:
                raise ValueError("The original worker used a different or repeated start.")
            self.process = process
            self.streams = {name: kwargs.get(name) for name in ("stderr", "stdout")}
        except Exception as error:
            self.errors.append("Start observation: " + type(error).__name__ + ": " + str(error))

    def stopped(self, process):
        try:
            self.stops += 1
            if process is not self.process:
                raise ValueError("Cleanup observation received another process.")
            self.exit_code = process.poll()
            self.family_quiescent = (self.exit_code is not None
                                     and getattr(process, "_carr_family_quiescent", False) is True)
            if not self.family_quiescent:
                raise ValueError("The original owned family has not confirmed cleanup.")
            remaining = MAX_TAIL
            for name, stream in self.streams.items():
                if stream is None:
                    continue
                position = stream.tell()
                try:
                    size = os.fstat(stream.fileno()).st_size
                    retained = min(size, remaining)
                    stream.seek(size - retained)
                    raw = stream.read(retained)
                    remaining -= len(raw)
                    self.tails[name] = {"total_bytes": size, "retained_bytes": len(raw),
                        "sha256": sha256(raw).hexdigest(),
                        "text": raw.decode("utf-8", errors="backslashreplace")}
                finally:
                    stream.seek(position)
        except Exception as error:
            self.errors.append("Stop observation: " + type(error).__name__ + ": " + str(error))

    def receipt(self):
        return {"pid": getattr(self.process, "pid", None),
                "original_start_calls": self.starts, "original_stop_calls": self.stops,
                "exit_code": self.exit_code, "family_quiescent": self.family_quiescent,
                "diagnostic_errors": list(self.errors), "diagnostic_tails": dict(self.tails)}


@contextmanager
def observe_original_owner(command):
    """Delegate each actual start and stop once, retaining only bounded observations."""
    observation = WorkerObservation(command)
    original_start, original_stop = engines.start_owned_process, engines._stop

    def start(*args, **kwargs):
        process = original_start(*args, **kwargs)
        try:
            observation.started(process, args, kwargs)
        except Exception as error:
            observation.errors.append("Start observer failed: " + type(error).__name__ + ": " + str(error)[:4096])
        return process

    def stop(process):
        try:
            return original_stop(process)
        finally:
            try:
                observation.stopped(process)
            except Exception as error:
                observation.errors.append("Stop observer failed: " + type(error).__name__ + ": " + str(error)[:4096])

    engines.start_owned_process, engines._stop = start, stop
    try:
        yield observation
    finally:
        if engines.start_owned_process is not start or engines._stop is not stop:
            observation.errors.append("The scoped diagnostic hooks changed during this original worker.")
        engines.start_owned_process, engines._stop = original_start, original_stop


def installed_identity(source, commit, tree):
    """Require the actual installed full bundle, not a hosted control-wheel venv."""
    require(os.name == "nt" and sys.platform == "win32"
            and sys.version_info[:3] == (3, 11, 18) and struct.calcsize("P") == 8
            and sys.flags.isolated and sys.flags.utf8_mode and sys.dont_write_bytecode,
            "Use the actual installed f317 Windows x64 Python with -I -B -X utf8.")
    from carr_library.installed_setup import _running_installation
    from carr_library.native_checks import _manifest
    import importlib
    installation, environment = _running_installation()
    manifest = _manifest(installation)
    require(manifest.get("source_commit") == commit and manifest.get("source_tree") == tree
            and manifest.get("bundled_python") is True
            and manifest.get("bundled_native_runtime") is True,
            "The installed full bundle differs from the exact supplied application source.")
    require(Path(sys.base_prefix).resolve() == (installation / "runtime").resolve()
            and Path(sys.executable).resolve() == (environment / "Scripts/python.exe").resolve(),
            "The qualifier is not running through the real installed standalone-f317 environment.")
    helper = source / "scripts/ci_check.py"
    with verified_reader(helper) as stream:
        raw = stream.read(256 * 1024 + 1)
    require(sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == CI_CHECK_BLOB,
            "The original installed-source verifier changed.")
    namespace = {}
    exec(runpy.run_path(str(helper))["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(importlib.import_module(name).__file__).resolve().parent
                for name in ("carr_library", "bootstrap")}
    require(all(path.is_relative_to(environment / "Lib/site-packages") for path in packages.values()),
            "The product packages are not imported from the installed environment.")
    count = namespace["verify_packaged_python"](source, packages)
    return {"installation": str(installation), "environment": str(environment),
            "python": str(Path(sys.executable).resolve()), "source_commit": commit,
            "source_tree": tree, "python_files": count, "base_prefix": str(Path(sys.base_prefix).resolve()),
            "package_roots": {name: str(path) for name, path in packages.items()}}


def run_case(admitted, folder, reference, transcript, language, message, *, cancel_after_native, report, persist):
    """Execute the unedited worker through the unedited existing process runner."""
    require(omni._run is engines._run, "The original product process runner was replaced.")
    folder.mkdir()
    wav, text_path, output = folder / "sample.wav", folder / "sample.txt", folder / "speech.wav"
    _, reference_sha = omni._copy_input(reference, wav, maximum=omni._REF_BYTES, cancelled=lambda: False)
    _, transcript_sha = omni._copy_input(transcript, text_path, maximum=16000, cancelled=lambda: False)
    command = worker_command(admitted, language, output)
    environment = offline_environment()
    environment.update(TEMP=str(folder), TMP=str(folder), OMP_NUM_THREADS="1",
                       OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    result = {"language": language, "kind": "CANCEL" if cancel_after_native else "RENDER",
              "status": "FAIL", "request_sha256": sha256(message.encode("utf-8")).hexdigest(),
              "reference_sha256": reference_sha, "transcript_sha256": transcript_sha,
              "original_worker_sha256": sha256(omni._WORKER.encode("utf-8")).hexdigest(),
              "model_execution": "NOT_CONFIRMED"}
    report["cases"].append(result)
    persist()
    began, child, primary = time.monotonic(), None, None
    cancelled_live = False
    with observe_original_owner(command) as observation:
        def cancelled():
            nonlocal child, cancelled_live
            if observation.errors:
                raise ValueError("Original worker observation failed: " + "; ".join(observation.errors))
            if observation.process is None:
                return False
            if child is None:
                child = NativeChild(observation.process, admitted)
            child.refresh()
            if cancel_after_native and not cancelled_live and child.loaded_candidate_engine():
                require(not child.exited() and observation.process.poll() is None and not output.exists(),
                        "The original worker completed before actual in-flight cancellation was observed.")
                cancelled_live = True
                return True
            return cancelled_live

        try:
            with verified_reader(wav), verified_reader(text_path):
                try:
                    omni._run(command, data=message.encode("utf-8"), cwd=folder,
                        env=environment, output=output, timeout=SEGMENT_SECONDS, cancelled=cancelled)
                except InterruptedError:
                    require(cancel_after_native and cancelled_live,
                            "The original worker stopped without the required live native cancellation.")
                else:
                    require(not cancel_after_native,
                            "The cancellation case completed without acknowledging the requested stop.")
            require(observation.starts == observation.stops == 1
                    and observation.family_quiescent and not observation.errors,
                    "The exact original owned worker did not settle with complete observations.")
            require(child is not None and child.loaded_candidate_engine() and child.exited(),
                    "The actually loaded candidate engine or process exit was not observed.")
            require(digest_file(wav, max_bytes=omni._REF_BYTES) == reference_sha
                    and digest_file(text_path, max_bytes=16000) == transcript_sha,
                    "The original worker changed its supplied reference or transcript.")
            if cancel_after_native:
                result.update(status="PASS", cancellation="LIVE_NATIVE_CHILD_STOPPED",
                              output_published=False, staged_output_present=output.exists(),
                              model_execution="CANCELLED_AFTER_NATIVE_LOAD")
            else:
                result.update(status="PASS", output=pcm_receipt(output),
                              model_execution="ACTUAL_ORIGINAL_BINDING_AND_MODELS")
        except BaseException as error:
            primary = error
            result.update(error_type=type(error).__name__, error=str(error)[:4096])
            raise
        finally:
            result.update(observation.receipt(), elapsed_seconds=time.monotonic() - began)
            if child is not None:
                result["loaded_native_modules"] = sorted(child.rows.values(), key=lambda row: row["path"].casefold())
                try:
                    child.close()
                except BaseException as error:
                    result["status"] = "FAIL"
                    result["native_observer_close"] = type(error).__name__ + ": " + str(error)
                    if primary is None:
                        raise
                    primary.add_note("The native observation handle also failed to close: " + str(error))
            try:
                persist()
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note("Qualification diagnostic persistence also failed: " + str(error))
    require(not observation.errors, "The scoped original-worker observations changed during cleanup.")
    return result


def qualify(args, report, persist):
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    original_allowlist = cpu.QUALIFIED_MANIFESTS
    original_worker = omni._WORKER
    installation = installed_identity(args.source, args.source_commit, args.source_tree)
    report["installed_before"] = installation
    for retained in (args.candidate, args.source, Path(installation["installation"])):
        require(not args.output.is_relative_to(retained) and not retained.is_relative_to(args.output),
                "Keep qualification evidence separate from the candidate, product and source.")
    for retained in (args.reference, args.transcript, args.native_receipt):
        require(not retained.is_relative_to(args.output),
                "Keep supplied reference/receipt inputs outside the new evidence directory.")
    with ExitStack() as inputs:
        inputs.enter_context(application_lease(prefix=Path(sys.prefix)))
        for path, maximum in ((args.native_receipt, MAX_RECEIPT),
                              (args.reference, omni._REF_BYTES), (args.transcript, 16000)):
            info = plain(path)
            require(0 < info.st_size <= maximum, "A supplied qualification input exceeds its bound.")
            inputs.enter_context(verified_reader(path, expected_identity=file_identity(info)))
        receipt, observed = _read_json_snapshot(args.native_receipt, max_bytes=MAX_RECEIPT)
        require(observed == args.native_receipt_sha256
                == native_input_record()["native_receipt"]["sha256"],
                "The independently pinned original native receipt changed.")
        reference_sha = digest_file(args.reference, max_bytes=omni._REF_BYTES)
        require(args.transcript.read_bytes() == REFERENCE_PHRASE.encode("utf-8"),
                "Use the exact transcript of the original synthetic SAPI reference.")
        report["native_prerequisite"] = validate_native_receipt(
            receipt, dll_sha256=args.native_dll_sha256, reference_sha256=reference_sha)
        report["native_prerequisite"]["receipt_sha256"] = observed
        omni._reference(args.reference)
        persist()
        with admitted_candidate(args.candidate, args.manifest_sha256, args.native_dll_sha256) as admitted:
            report["candidate"] = {
                "manifest_sha256": admitted["manifest_sha256"], "native_dll_sha256": args.native_dll_sha256,
                "files": admitted["file_count"], "bytes": admitted["total_bytes"],
                "original_assets": dict(cpu.ORIGINAL_ASSETS), "host": dict(admitted["host"]),
                "product_admission": "NOT_PRODUCT_ADMITTED",
            }
            persist()
            for language, message in REQUESTS:
                run_case(admitted, args.output / ("original-worker-" + language),
                    args.reference, args.transcript, language, message,
                    cancel_after_native=False, report=report, persist=persist)
            run_case(admitted, args.output / "original-worker-cancel",
                args.reference, args.transcript, "uk", REQUESTS[1][1],
                cancel_after_native=True, report=report, persist=persist)
            cpu._inventory(args.candidate, args.candidate / cpu.MANIFEST,
                           admitted["files"], args.manifest_sha256, lambda: False)
        # All candidate/host readers have now performed their final identity
        # checks. This receipt does not change the application's allowlist.
        require(cpu.QUALIFIED_MANIFESTS == original_allowlist and omni._WORKER == original_worker,
                "The qualification changed product admission or the original worker.")
        report["installed_after"] = installed_identity(args.source, args.source_commit, args.source_tree)
        require(report["installed_after"] == installation, "Installed product identity changed during qualification.")
        require(digest_file(args.reference, max_bytes=omni._REF_BYTES) == reference_sha
                and args.transcript.read_bytes() == REFERENCE_PHRASE.encode("utf-8"),
                "The original supplied reference or transcript changed.")
    report.update(complete_candidate_unchanged=True, installed_product_unchanged=True,
                  original_reference_unchanged=True, production_allowlist_unchanged=True,
                  actual_original_worker_inferences=2, owned_native_cancellation="PASS")
    # Keep the actual installed DLL-directory handles alive through every child.
    del native_handle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "native-receipt", "reference", "transcript", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("manifest-sha256", "native-receipt-sha256", "native-dll-sha256",
                 "source-commit", "source-tree"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--authorized-synthetic-reference", action="store_true")
    args = parser.parse_args(argv)
    if args.authorized_synthetic_reference is not True:
        parser.error("Explicitly authorize the exact synthetic reference before qualification.")
    for name in ("manifest_sha256", "native_receipt_sha256", "native_dll_sha256"):
        checksum(getattr(args, name), name)
    for name in ("source_commit", "source_tree"):
        require(re.fullmatch(r"[0-9a-f]{40}", getattr(args, name)) is not None,
                "Use the exact complete application commit and tree.")
    for name in ("candidate", "native_receipt", "reference", "transcript", "source"):
        setattr(args, name, local_path(getattr(args, name)))
    args.output = local_path(args.output, must_exist=False)
    checked_directory(args.output.parent)
    args.output.mkdir()
    identity = file_identity(args.output.lstat())[:2]
    report = {"schema": "resonance-omnivoice-cpu-candidate-qualification/1",
              "status": "FAIL", "product_admission": "NOT_PRODUCT_ADMITTED",
              "profile": cpu.PROFILE_ID, "source_commit": args.source_commit,
              "source_tree": args.source_tree, "manifest_sha256": args.manifest_sha256,
              "native_dll_sha256": args.native_dll_sha256, "cases": [],
              "human_listening": "NOT_RUN", "voice_similarity": "NOT_RUN",
              "linguistic_quality": "NOT_RUN", "product_profile_registration": "NOT_RUN",
              "os_egress": "REQUIRES_SEPARATE_CARRIER_BEFORE_AFTER_PROOF"}
    def persist():
        current = checked_directory(args.output).lstat()
        require((current.st_dev, current.st_ino) == identity,
                "The owned qualification evidence directory changed.")
        raw = json.dumps(report, ensure_ascii=True, allow_nan=False, default=str).encode("utf-8")
        require(len(raw) <= MAX_REPORT, "The qualification report exceeds its bound.")
        atomic_json(args.output / "qualification.json", json.loads(raw))
    persist()
    try:
        qualify(args, report, persist)
        report["status"] = "PASS"
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error)[:4096],
                      traceback=traceback.format_exc()[-16384:])
    finally:
        persist()
    print(json.dumps(report, ensure_ascii=True, allow_nan=False, default=str), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
