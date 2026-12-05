"""Exact, isolated Windows CPU admission for the MADLAD7B-BT diagnostic.

This is a standalone quality-screen runtime, not installed application or
portable-owner qualification. No native/model package is imported at import.
The full model is read only after wheel CRC/RECORD/dependency admission.
"""
from contextlib import ExitStack, contextmanager
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import importlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import ssl
import stat
import struct
import sys
import time
import types
from urllib.parse import urljoin, urlsplit
import zipfile

GIB = 1024 ** 3
COMMIT_ADMISSION_BYTES = 28 * GIB
COMMIT_PROBE_MAX_SECONDS = 60
COMMIT_PROBE_ALLOCATED = False
AUDITOR_BLOB = "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245"
AUDITOR_BYTES = 39005
AUDITOR_SHA256 = "22a8e878c9f43423d812a4a69b0a3812c3632a3b75ae5d69e4a76bb7fbeccb62"
METADATA_BYTES = 20572
METADATA_SHA256 = "bb805950200114d3c03d3ad2d9bd08c176ba60e1b52298becfbb92eafd33b25a"
REPOSITORY = "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32"
REVISION = "3a41f00d28a9018ca7106a47c5bb789f1b237718"
MODEL_FILES = {
    "README.md": {
        "bytes": 10733,
        "sha256": "18c6b0586b759b10129e93bed4e4f7f8099aa983082d4b5875d5063b5c3aef62"
    },
    "config.json": {
        "bytes": 224,
        "sha256": "90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece"
    },
    "model.bin": {
        "bytes": 8312279065,
        "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"
    },
    "shared_vocabulary.json": {
        "bytes": 5477099,
        "sha256": "c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8"
    },
    "spiece.model": {
        "bytes": 4427844,
        "sha256": "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c"
    }
}
WHEELS = [
    {
        "name": "pyyaml",
        "version": "6.0.4",
        "filename": "pyyaml-6.0.4-cp311-cp311-win_amd64.whl",
        "bytes": 161819,
        "sha256": "0db75f402e99c25239003a499c214a61947b4ef5312af34711d4c63e5c179318",
        "url": "https://files.pythonhosted.org/packages/7f/c6/ffe94f3159f3543b1ea1702519e1e0a74a67f3a255c286c1f00d51780b82/pyyaml-6.0.4-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "ctranslate2",
        "version": "4.9.1",
        "filename": "ctranslate2-4.9.1-cp311-cp311-win_amd64.whl",
        "bytes": 23103840,
        "sha256": "29b882c2b3e30e1a93b06b551263d8e469770ae9d6b1d02d9d5c2a998b304873",
        "url": "https://files.pythonhosted.org/packages/56/0b/ff6c26d55f0a2d7ded8be4b9d183952d7568be94240a3227df00c9fed453/ctranslate2-4.9.1-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "numpy",
        "version": "2.4.6",
        "filename": "numpy-2.4.6-cp311-cp311-win_amd64.whl",
        "bytes": 12608406,
        "sha256": "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147",
        "url": "https://files.pythonhosted.org/packages/c5/31/7fc6239c12bce7e931463251cca4426c465e1876ba3cc785402ef4dd8f4e/numpy-2.4.6-cp311-cp311-win_amd64.whl"
    },
    {
        "name": "sentencepiece",
        "version": "0.2.3",
        "filename": "sentencepiece-0.2.3-cp311-cp311-win_amd64.whl",
        "bytes": 1653925,
        "sha256": "a01e76cf49a0c1abc527c4e5fd6d3a87a3139a1d3ad2d5761567179a70805cce",
        "url": "https://files.pythonhosted.org/packages/c1/ed/8c25ed68a0e9380813f880b0bc3d986f232191e0989d035253c8deb8cfbf/sentencepiece-0.2.3-cp311-cp311-win_amd64.whl"
    }
]
VERSIONS = {row["name"]: row["version"] for row in WHEELS}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
           "device": "cpu", "compute_type": "int8_float32",
           "intra_threads": 2, "inter_threads": 1}
HOSTS = frozenset(("huggingface.co", "cdn-lfs.huggingface.co",
    "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
    "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co",
    "files.pythonhosted.org"))
MAX_MANIFEST = 4 * 1024 ** 2
MAX_SITE = 600 * 1024 ** 2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))


def canonical(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       indent=2, allow_nan=False) + "\n").encode("ascii")


def plain(path, *, directory=False):
    path = Path(path).absolute()
    for item in (path, *path.parents):
        info = item.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "linked runtime path")
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "wrong runtime path type")
    if not directory:
        require(info.st_nlink == 1, "hardlinked runtime file")
    return info


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def digest_stream(stream, expected_size):
    stream.seek(0)
    result, total = hashlib.sha256(), 0
    while block := stream.read(1024 ** 2):
        total += len(block)
        require(total <= expected_size, "runtime file exceeds pinned size")
        result.update(block)
    require(total == expected_size, "runtime file size changed")
    return result.hexdigest()


def digest(path):
    path = Path(path).absolute()
    before = plain(path)
    with path.open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before),
                "runtime file changed before hashing")
        result = digest_stream(stream, before.st_size)
        require(stamp(os.fstat(stream.fileno())) == stamp(before),
                "runtime file changed while hashing")
    require(stamp(plain(path)) == stamp(before), "runtime file changed after hashing")
    return result


def read_pinned(path, size, checksum, git=None):
    path = Path(path).absolute()
    require(plain(path).st_size == size and digest(path) == checksum,
            "source or metadata identity changed")
    raw = path.read_bytes()
    require(len(raw) == size and hashlib.sha256(raw).hexdigest() == checksum
            and digest(path) == checksum, "source changed during read")
    if git is not None:
        require(hashlib.sha1(b"blob " + str(size).encode() + b"\0" + raw).hexdigest() == git,
                "source Git identity changed")
    return raw


def write_new(path, value, *, limit=16 * 1024 ** 2):
    path = Path(path).absolute()
    plain(path.parent, directory=True)
    raw = canonical(value)
    require(len(raw) <= limit, "runtime evidence exceeds bound")
    with path.open("xb") as stream:
        require(stream.write(raw) == len(raw), "short evidence write")
        stream.flush()
        os.fsync(stream.fileno())
    require(path.read_bytes() == raw, "runtime evidence readback differs")
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def auditor():
    path = Path(__file__).absolute().with_name("wheel_admission.py")
    raw = read_pinned(path, AUDITOR_BYTES, AUDITOR_SHA256, AUDITOR_BLOB)
    module = types.ModuleType("_madlad7_exact_wheel_auditor")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def native_architecture():
    """Observe this process and native Windows architecture without env hints."""
    require(sys.platform == "win32", "native Windows architecture observation required")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.IsWow64Process2.argtypes = [wintypes.HANDLE,
        ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.WORD)]
    kernel.IsWow64Process2.restype = wintypes.BOOL
    process_machine, native_machine = wintypes.WORD(), wintypes.WORD()
    require(kernel.IsWow64Process2(kernel.GetCurrentProcess(),
            ctypes.byref(process_machine), ctypes.byref(native_machine)),
            "native architecture observation failed")
    require(process_machine.value == 0 and native_machine.value == 0x8664,
            "native AMD64 process and operating system required")
    return {"api": "IsWow64Process2", "process_machine": process_machine.value,
            "native_machine": native_machine.value, "machine": "AMD64"}


def host():
    require(sys.platform == "win32" and sys.implementation.name == "cpython"
            and sys.version_info[:2] == (3, 11) and struct.calcsize("P") == 8
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            "use isolated no-site Windows x64 CPython3.11")
    architecture = native_architecture()
    executable = Path(sys.executable).absolute()
    require(executable.resolve(strict=True) == executable, "linked host interpreter")
    return {"version": sys.version, "version_info": list(sys.version_info[:3]),
            "executable": str(executable), "executable_sha256": digest(executable),
            "platform": sys.platform, "machine": architecture["machine"],
            "native_architecture": architecture,
            "scope": "Standalone setup-python host; not installed CORE"}

class MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in ("ullTotalPhys", "ullAvailPhys",
        "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
        "ullAvailExtendedVirtual")]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize",
        "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
        "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]


def memory():
    require(os.name == "nt", "Windows memory observation required")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
    kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
    state = MemoryStatus()
    state.dwLength = ctypes.sizeof(state)
    require(kernel.GlobalMemoryStatusEx(ctypes.byref(state)), "memory observation failed")
    return {"total_physical_bytes": state.ullTotalPhys,
            "available_physical_bytes": state.ullAvailPhys,
            "total_commit_bytes": state.ullTotalPageFile,
            "available_commit_bytes": state.ullAvailPageFile,
            "logical_processors": os.cpu_count()}


def process_memory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE,
        ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    state = ProcessMemory()
    state.cb = ctypes.sizeof(state)
    require(psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),
            ctypes.byref(state), state.cb), "process memory observation failed")
    return {"peak_working_set_bytes": state.PeakWorkingSetSize,
            "working_set_bytes": state.WorkingSetSize,
            "private_commit_bytes": state.PrivateUsage,
            "peak_pagefile_bytes": state.PeakPagefileUsage}


def _admit_commit(initial, record):
    """One optional commit probe; the owned process bounds the native API call.

    MEM_COMMIT charges system commit without touching the allocated pages.
    The post-return 60-second check does not asynchronously interrupt Win32.
    No allocation address or exception text is retained.
    """
    global COMMIT_PROBE_ALLOCATED
    started = time.monotonic()
    record.update({"status": "STARTED", "required_available_bytes": COMMIT_ADMISSION_BYTES,
        "allocation_bytes": COMMIT_ADMISSION_BYTES,
        "allocation_attempted": False, "allocation_succeeded": False,
        "release_attempted": False, "release_succeeded": False,
        "allocation_error_code": None, "release_error_code": None,
        "pages_touched": False, "system_settings_changed": False,
        "before": {"global": dict(initial)}, "held": None, "released": None})
    try:
        record["phase"] = "before_process_observation"
        record["before"]["process"] = process_memory()
        if initial["available_commit_bytes"] >= COMMIT_ADMISSION_BYTES:
            record.update(status="NOT_NEEDED", phase="complete",
                          elapsed_seconds=time.monotonic() - started)
            return initial
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                       wintypes.DWORD, wintypes.DWORD]
        kernel.VirtualAlloc.restype = ctypes.c_void_p
        kernel.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
        kernel.VirtualFree.restype = wintypes.BOOL
        address = None
        primary = cleanup = None
        after = {}
        try:
            record["phase"] = "allocation"
            record["allocation_attempted"] = True
            ctypes.set_last_error(0)
            address = kernel.VirtualAlloc(None, COMMIT_ADMISSION_BYTES, 0x3000, 0x04)
            record["allocation_succeeded"] = bool(address)
            if not address:
                record["allocation_error_code"] = int(ctypes.get_last_error())
                raise ValueError("commit probe allocation refused")
            COMMIT_PROBE_ALLOCATED = True
            record["phase"] = "held_observation"
            record["held"] = {"global": memory()}
            record["held"]["process"] = process_memory()
        except BaseException as error:
            primary = error
            record["primary_error_type"] = type(error).__name__
            record["primary_failure_phase"] = record["phase"]
        finally:
            if address:
                record["release_attempted"] = True
                try:
                    ctypes.set_last_error(0)
                    record["release_succeeded"] = bool(kernel.VirtualFree(address, 0, 0x8000))
                    if not record["release_succeeded"]:
                        record["release_error_code"] = int(ctypes.get_last_error())
                        raise ValueError("commit probe release refused")
                except BaseException as error:
                    cleanup = error
                    record["release_error_type"] = type(error).__name__
            record["phase"] = "released_observation"
            record["after_attempt"] = after
            try:
                after["global"] = memory()
                after["process"] = process_memory()
                if record["release_succeeded"]:
                    record["released"] = after
            except BaseException as error:
                record["after_observation_error_type"] = type(error).__name__
                if cleanup is None:
                    cleanup = error
            record["elapsed_seconds"] = time.monotonic() - started
        if primary is not None:
            raise primary
        if cleanup is not None:
            raise cleanup
        record["phase"] = "post_release_admission"
        require(record["release_succeeded"], "commit probe was not released")
        require(0 <= record["elapsed_seconds"] <= COMMIT_PROBE_MAX_SECONDS,
                "commit probe exceeded its post-return time bound")
        require(after["global"]["available_commit_bytes"] >= COMMIT_ADMISSION_BYTES,
                "insufficient measured available commit after probe release")
        record.update(status="PASS_RELEASED", phase="complete")
        return after["global"]
    except BaseException as error:
        record["status"] = "FAIL"
        record["error_type"] = type(error).__name__
        raise


def capacity(parent, *, downloading, evidence=None):
    record = {"schema": "resonance-madlad7-capacity/2", "status": "STARTED",
              "downloading": downloading, "commit_probe": {}}
    try:
        parent = Path(parent).absolute()
        plain(parent, directory=True)
        record["phase"] = "initial_memory"
        state = memory()
        record["initial"] = state
        weight = MODEL_FILES["model.bin"]["bytes"]
        record["phase"] = "physical_cpu_disk"
        require(type(state["logical_processors"]) is int and state["logical_processors"] >= 2,
                "two logical CPU processors required")
        require(state["available_physical_bytes"] >= weight + 3 * GIB,
                "insufficient measured available physical memory")
        disk = shutil.disk_usage(parent).free
        needed = (sum(row["bytes"] for row in MODEL_FILES.values())
                  + sum(row["bytes"] for row in WHEELS) + MAX_SITE + 2 * GIB
                  if downloading else 2 * GIB)
        record.update(free_disk_bytes=disk, required_disk_bytes=needed)
        require(disk >= needed, "insufficient measured disk reserve")
        record["phase"] = "commit"
        state = _admit_commit(state, record["commit_probe"])
        record["phase"] = "fresh_physical_cpu_disk"
        require(type(state["logical_processors"]) is int and state["logical_processors"] >= 2
                and state["available_physical_bytes"] >= weight + 3 * GIB,
                "physical memory or CPU admission changed during commit probe")
        disk = shutil.disk_usage(parent).free
        record["released_free_disk_bytes"] = disk
        require(disk >= needed, "insufficient measured disk reserve after commit probe")
        result = {**state, "free_disk_bytes": disk, "required_disk_bytes": needed,
            "physical_admission_bytes": weight + 3 * GIB,
            "commit_admission_bytes": COMMIT_ADMISSION_BYTES,
            "intra_threads": 2, "inter_threads": 1,
            "memory_estimate_is_not_actual_peak": True,
            "commit_admission_is_not_a_peak_guarantee": True,
            "historical_v1_peak_process_commit_bytes": 26313523200,
            "historical_v1_peak_working_set_bytes": 14366752768,
            "process_peak_includes_capacity_probe": COMMIT_PROBE_ALLOCATED,
            "commit_probe": record["commit_probe"]}
        record.update(status="PASS", phase="complete", admission=result)
    except BaseException as error:
        record.update(status="FAIL", error_type=type(error).__name__)
        if evidence is not None:
            try:
                write_new(evidence, record, limit=64 * 1024)
            except BaseException as evidence_error:
                error.add_note("capacity evidence retention failed: " + type(evidence_error).__name__)
        raise
    if evidence is not None:
        write_new(evidence, record, limit=64 * 1024)
    return result


def allowed(url, *, first=False):
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname in HOSTS
            and parsed.port in (None, 443) and parsed.username is None
            and parsed.password is None and not parsed.fragment,
            "fixed acquisition left reviewed HTTPS authorities")
    if first:
        expected = {"https://huggingface.co/" + REPOSITORY + "/resolve/" + REVISION + "/" + name
                    for name in MODEL_FILES}
        expected.update(row["url"] for row in WHEELS)
        require(url in expected, "unreviewed initial acquisition URL")
    return parsed


def fetch(row, path, deadline):
    path = Path(path).absolute()
    plain(path.parent, directory=True)
    require(not path.exists() and not path.is_symlink(), "acquisition target must be new")
    url = row["url"]
    allowed(url, first=True)
    created = None
    try:
        for _ in range(6):
            require(time.monotonic() < deadline, "input acquisition deadline")
            parsed = allowed(url)
            connection = http.client.HTTPSConnection(parsed.hostname, 443,
                timeout=min(30, max(.1, deadline - time.monotonic())),
                context=ssl.create_default_context())
            response = None
            try:
                route = parsed.path + ("?" + parsed.query if parsed.query else "")
                connection.request("GET", route,
                    headers={"Accept-Encoding": "identity", "User-Agent": "Resonance-MADLAD7-diagnostic/1"})
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    require(type(location) is str and location, "missing redirect")
                    url = urljoin(url, location)
                    allowed(url)
                    continue
                require(response.status == 200 and response.getheader("Content-Encoding", "identity") == "identity",
                        "complete unencoded model input required")
                length = response.getheader("Content-Length")
                require(length is not None and re.fullmatch("[0-9]+", length)
                        and int(length) == row["bytes"], "pinned response length differs")
                require(response.getheader("Transfer-Encoding") is None
                        and response.getheader("Content-Range") is None,
                        "partial or ambiguous input framing")
                total, checksum = 0, hashlib.sha256()
                with path.open("xb") as stream:
                    created = stamp(os.fstat(stream.fileno()))
                    while True:
                        require(time.monotonic() < deadline, "input acquisition deadline")
                        require(shutil.disk_usage(path.parent).free >= GIB, "input disk reserve reached")
                        block = response.read1(min(1024 ** 2, row["bytes"] - total + 1))
                        if not block:
                            break
                        total += len(block)
                        require(total <= row["bytes"], "input exceeds pinned size")
                        require(stream.write(block) == len(block), "short input write")
                        checksum.update(block)
                    stream.flush()
                    os.fsync(stream.fileno())
                require(total == row["bytes"] and checksum.hexdigest() == row["sha256"]
                        and digest(path) == row["sha256"], "downloaded input identity differs")
                return {"bytes": total, "sha256": checksum.hexdigest(),
                        "final_host": parsed.hostname, "status": "PASS"}
            finally:
                if response is not None:
                    response.close()
                connection.close()
        raise ValueError("too many fixed input redirects")
    except BaseException as error:
        # Only our exclusive newly-created file is removed; no signed URLs are retained.
        if created is not None and path.exists() and not path.is_symlink():
            current = plain(path)
            if (current.st_dev, current.st_ino) == created[:2]:
                path.unlink()
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        raise RuntimeError("fixed input acquisition refused: " + type(error).__name__) from None


def version(value):
    require(type(value) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,5}", value),
            "unsupported release version syntax")
    result = tuple(int(piece) for piece in value.split("."))
    return result + (0,) * (6 - len(result))


def satisfies(selected, spec):
    actual = version(selected)
    require(type(spec) is str and len(spec) <= 160, "invalid bounded version constraint")
    if not spec.strip():
        return True
    for part in spec.split(","):
        match = re.fullmatch(r"\s*(>=|<=|==|>|<)\s*([0-9]+(?:\.[0-9]+){0,5})\s*", part)
        require(match is not None, "unreviewed dependency version expression")
        op, wanted = match.group(1), version(match.group(2))
        require({">=": actual >= wanted, "<=": actual <= wanted,
                 "==": actual == wanted, ">": actual > wanted, "<": actual < wanted}[op],
                "fixed dependency version is incompatible")
    return True


def closure(audits, python_version):
    require(len(audits) == len(WHEELS) == 4
            and {row["name"]: row["version"] for row in audits} == VERSIONS,
            "complete four-wheel identity required")
    # No optional extra is requested by this fixed four-wheel runtime.
    # These five exact declarations are from the admitted SentencePiece 0.2.3 wheel.
    inactive_extras = {
        'numpy; extra == "numpy"': ("numpy", "numpy"),
        'protobuf; extra == "protobuf"': ("protobuf", "protobuf"),
        'pytest; extra == "test"': ("pytest", "test"),
        'numpy; extra == "test"': ("numpy", "test"),
        'protobuf; extra == "test"': ("protobuf", "test"),
    }
    resolved, inactive = [], []
    for audit in audits:
        require(audit["wheel_version"] == "1.0"
                and audit["root_is_purelib"] == "false"
                and audit["wheel_tags"] == ["cp311-cp311-win_amd64"],
                "wrong Windows311 wheel tags")
        require(type(audit["requires_python"]) is str
                and satisfies(python_version, audit["requires_python"]),
                "wheel requires a different Python")
        requirements = audit["requires_dist"]
        require(len(requirements) <= 16 and len(set(requirements)) == len(requirements),
                "ambiguous dependency metadata")
        for item in requirements:
            require(type(item) is str and len(item) <= 256, "invalid dependency")
            if ";" in item:
                require(audit["name"] == "sentencepiece" and item in inactive_extras,
                        "unreviewed optional dependency marker")
                name, extra = inactive_extras[item]
                inactive.append({"distribution": audit["name"], "requirement": item,
                                 "name": name, "extra": extra, "active": False})
                continue
            match = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)\s*(.*)", item)
            require(match is not None, "invalid dependency name")
            name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
            spec = match.group(2).strip()
            if spec.startswith("(") and spec.endswith(")"):
                spec = spec[1:-1]
            require(name in VERSIONS and satisfies(VERSIONS[name], spec),
                    "pinned site misses an active dependency")
            resolved.append({"distribution": audit["name"], "requirement": item,
                             "selected": name, "version": VERSIONS[name]})
    require({(row["distribution"], row["selected"]) for row in resolved}
            == {("ctranslate2", "numpy"), ("ctranslate2", "pyyaml")},
            "unexpected four-wheel dependency graph")
    return {"status": "PASS", "python_version": python_version,
            "active_dependencies": resolved, "inactive_optional_requirements": inactive,
            "selected_extras": [], "optional_or_host_dependencies_used": False,
            "parser": "finite release-only constraints; only five exact unselected SentencePiece extra markers admitted"}


def audited_wheels(root, python_version):
    root = Path(root).absolute()
    plain(root, directory=True)
    require({path.name for path in root.iterdir()} == {row["filename"] for row in WHEELS},
            "four original wheels required")
    api = auditor()
    totals = {"members": 0, "expanded": 0}
    audits = []
    for row in WHEELS:
        path = root / row["filename"]
        plain(path)
        with zipfile.ZipFile(path) as archive:
            require(all(info.orig_filename == info.filename for info in archive.infolist()),
                    "raw ZIP member name was normalized")
        audits.append(api.audit_archive(path, row, totals))
    require(totals["members"] <= 16000 and totals["expanded"] <= MAX_SITE,
            "fixed site exceeds diagnostic allowance")
    dependencies = closure(audits, python_version)
    expected = api.target_map(audits)
    return api, expected, {"schema": "resonance-madlad7-wheel-audit/1", "status": "PASS",
        "wheels": audits, "dependency_closure": dependencies, "totals": totals}


def extract_site(wheels, site, expected, api):
    site = Path(site).absolute()
    plain(site.parent, directory=True)
    site.mkdir(mode=0o700)
    by_wheel = {}
    for name, row in expected.items():
        by_wheel.setdefault(row["wheel"], []).append((name, row))
    for filename, members in sorted(by_wheel.items()):
        with zipfile.ZipFile(Path(wheels) / filename) as archive:
            for name, row in members:
                path = site / name
                path.parent.mkdir(parents=True, exist_ok=True)
                plain(path.parent, directory=True)
                total, checksum = 0, hashlib.sha256()
                with archive.open(row["member"]) as incoming, path.open("xb") as outgoing:
                    while block := incoming.read(1024 ** 2):
                        total += len(block)
                        require(total <= row["bytes"], "extracted wheel member grew")
                        checksum.update(block)
                        require(outgoing.write(block) == len(block), "short extracted member")
                require(total == row["bytes"] and checksum.hexdigest() == row["sha256"],
                        "extracted wheel member differs")
    return api.audit_target_tree(site, expected)


def inventory(root):
    root = Path(root).absolute()
    plain(root, directory=True)
    result = {}
    for parent, directories, leaves in os.walk(root, followlinks=False):
        plain(Path(parent), directory=True)
        for name in directories:
            plain(Path(parent) / name, directory=True)
        for name in leaves:
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            info = plain(path)
            require(relative not in result and len(result) < 20000, "runtime inventory exceeds bound")
            result[relative] = {"bytes": info.st_size, "sha256": digest(path)}
    return result


PREPARATION_PHASE = "not_started"


def prepare(root, metadata, evidence):
    global PREPARATION_PHASE
    PREPARATION_PHASE = "host"
    host_identity = host()
    PREPARATION_PHASE = "metadata"
    report = decode(read_pinned(metadata, METADATA_BYTES, METADATA_SHA256))
    require(report["schema"] == "resonance-madlad7-metadata/1"
            and report["status"] == "IMMUTABLE_METADATA_ADMITTED_NO_MODEL_EXECUTION"
            and report["input_contract"]["files"] == MODEL_FILES
            and report["repository"] == REPOSITORY and report["revision"] == REVISION,
            "measured complete metadata required")
    PREPARATION_PHASE = "paths"
    root, evidence = Path(root).absolute(), Path(evidence).absolute()
    plain(root.parent, directory=True)
    plain(evidence, directory=True)
    require(not evidence.is_relative_to(root) and not root.is_relative_to(evidence),
            "preparation evidence must be outside runtime")
    require(not root.exists() and not root.is_symlink(), "diagnostic runtime must be new")
    PREPARATION_PHASE = "capacity"
    capacity_before = capacity(root.parent, downloading=True,
        evidence=evidence / "capacity-before.json")
    PREPARATION_PHASE = "inputs"
    root.mkdir(mode=0o700)
    (root / "wheels").mkdir()
    (root / "model").mkdir()
    acquired, active = {}, None
    deadline = time.monotonic() + 3600
    try:
        for row in WHEELS:
            active = "wheels/" + row["filename"]
            acquired[active] = fetch(row, root / active, deadline)
        python_version = ".".join(str(piece) for piece in sys.version_info[:3])
        api, site, wheel_report = audited_wheels(root / "wheels", python_version)
        write_new(evidence / "wheel-audit.json", wheel_report)
        extract_site(root / "wheels", root / "site", site, api)
        capacity_before_model = capacity(root.parent, downloading=True,
            evidence=evidence / "capacity-before-model.json")
        for name, pinned in MODEL_FILES.items():
            active = "model/" + name
            row = dict(pinned, url="https://huggingface.co/" + REPOSITORY + "/resolve/" + REVISION + "/" + name)
            acquired[active] = fetch(row, root / active, deadline)
        files = inventory(root)
        expected = {"model/" + name: row for name, row in MODEL_FILES.items()}
        expected.update({"wheels/" + row["filename"]: {key: row[key] for key in ("bytes", "sha256")}
                         for row in WHEELS})
        expected.update({"site/" + name: {key: row[key] for key in ("bytes", "sha256")}
                         for name, row in site.items()})
        require(files == expected, "complete prepared runtime inventory differs")
        manifest = {"schema": "resonance-madlad7-diagnostic-runtime/1", "status": "PREPARED",
            "repository": REPOSITORY, "revision": REVISION, "files": files,
            "model": MODEL_FILES, "wheels": WHEELS, "runtime": RUNTIME,
            "python": host_identity, "metadata_sha256": METADATA_SHA256,
            "dependency_closure": wheel_report["dependency_closure"]}
        identity = write_new(root / "manifest.json", manifest, limit=MAX_MANIFEST)
        result = {"schema": "resonance-madlad7-runtime-preparation/1", "status": "PASS",
            "manifest": identity, "files": files, "acquired": acquired,
            "capacity_before": capacity_before, "capacity_before_model": capacity_before_model,
            "model_import": "NOT_RUN", "inference": "NOT_RUN"}
        write_new(evidence / "preparation.json", result)
        return identity
    except BaseException as error:
        write_new(evidence / "preparation-failure.json", {"status": "FAIL",
            "active_input": active, "error_type": type(error).__name__, "acquired": acquired,
            "model_import": "NOT_RUN", "inference": "NOT_RUN"})
        raise


@contextmanager
def held_reader(path):
    """Keep an ordinary input open with Windows deny-write/deny-delete sharing."""
    require(os.name == "nt", "held native inputs require Windows")
    import msvcrt
    path = Path(path).absolute()
    before = plain(path)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    require(handle not in (None, ctypes.c_void_p(-1).value), "input deny-write handle refused")
    descriptor = None
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        handle = None
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            require(stamp(os.fstat(stream.fileno())) == stamp(before)
                    and stamp(plain(path)) == stamp(before), "held input identity changed")
            yield stream
            require(stamp(os.fstat(stream.fileno())) == stamp(before)
                    and stamp(plain(path)) == stamp(before), "held input changed during runtime")
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if handle is not None:
            require(kernel.CloseHandle(handle), "input handle close failed")


def module_paths():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                          wintypes.DWORD]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, wintypes.HMODULE,
                                         wintypes.LPWSTR, wintypes.DWORD]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    process, needed = kernel.GetCurrentProcess(), wintypes.DWORD()
    modules = (wintypes.HMODULE * 4096)()
    require(psapi.EnumProcessModulesEx(process, modules, ctypes.sizeof(modules),
                ctypes.byref(needed), 3) and 0 < needed.value <= ctypes.sizeof(modules)
            and needed.value % ctypes.sizeof(wintypes.HMODULE) == 0,
            "bounded loaded module inventory failed")
    result = []
    for module in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        buffer = ctypes.create_unicode_buffer(32768)
        length = psapi.GetModuleFileNameExW(process, module, buffer, len(buffer))
        require(0 < length < len(buffer), "loaded module path unavailable")
        result.append(str(Path(buffer.value).absolute()))
    require(len(result) == len(set(path.casefold() for path in result)), "duplicate loaded module path")
    return result


def system_directory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    require(0 < length < len(buffer), "Windows system directory unavailable")
    return Path(buffer.value).resolve(strict=True)


def system_image(path):
    # Windows component-store hardlinks are normal OS dependencies, not model inputs.
    before = path.stat()
    require(stat.S_ISREG(before.st_mode), "loaded system image is not a regular file")
    with path.open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "system image changed")
        checksum = digest_stream(stream, before.st_size)
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "system image changed")
    require(stamp(path.stat()) == stamp(before), "system image changed")
    return {"bytes": before.st_size, "sha256": checksum}


def native_inventory(root, files, stack, retained):
    root, base = Path(root).absolute(), Path(sys.base_prefix).resolve(strict=True)
    system = system_directory()
    expected = {str(root / name).casefold(): row for name, row in files.items()}
    result = []
    for name in module_paths():
        path = Path(name).absolute()
        resolved = path.resolve(strict=True)
        if resolved.is_relative_to(system):
            scope = "WINDOWS_SYSTEM32"
            measured = system_image(resolved)
        elif str(path).casefold() in expected:
            scope = "AUDITED_TARGET_SITE"
            measured = expected[str(path).casefold()]
            require(plain(path).st_size == measured["bytes"]
                    and digest(path) == measured["sha256"], "loaded target image differs")
        elif resolved.is_relative_to(base):
            scope = "RECORDED_SOURCE_HOST_PYTHON"
            if str(path).casefold() not in retained:
                stream = stack.enter_context(held_reader(path))
                retained[str(path).casefold()] = (path, stream, plain(path))
            _, stream, info = retained[str(path).casefold()]
            measured = {"bytes": info.st_size, "sha256": digest_stream(stream, info.st_size)}
        else:
            raise ValueError("loaded native image escaped audited site, Python host and System32")
        result.append({"path": str(path), "scope": scope, **measured})
    require(any(row["scope"] == "AUDITED_TARGET_SITE" and
                Path(row["path"]).name.lower().startswith("_ext.")
                for row in result), "actual CT2 native image not loaded")
    require(any(row["scope"] == "AUDITED_TARGET_SITE" and
                "_sentencepiece" in Path(row["path"]).name.lower()
                for row in result), "actual SentencePiece native image not loaded")
    return result


def isolated_site(site):
    base = Path(sys.base_prefix).resolve(strict=True)
    require(not any(name == "torch" or name.startswith(("torch.", "transformers."))
                    or name in ("ctranslate2", "sentencepiece", "numpy", "yaml")
                    for name in sys.modules), "runtime package was imported before admission")
    for entry in sys.path:
        path = Path(entry).absolute()
        require(path.is_relative_to(base) and "site-packages" not in path.parts,
                "initial isolated path contains a host package site")
    require(not os.environ.get("HIP_PATH"), "unreviewed HIP runtime environment")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.SetDefaultDllDirectories.argtypes = [wintypes.DWORD]
    kernel.SetDefaultDllDirectories.restype = wintypes.BOOL
    require(kernel.SetDefaultDllDirectories(0x1000), "restricted Windows DLL search unavailable")
    sys.path.insert(0, str(site))


def imported_identity(site, files):
    prefixes = {"ctranslate2", "sentencepiece", "numpy", "yaml"}
    result = {}
    for name, module in tuple(sys.modules.items()):
        if name.split(".", 1)[0] not in prefixes:
            continue
        origin = getattr(module, "__file__", None)
        require(type(origin) is str and origin, "native package has no explicit source")
        path = Path(origin).absolute()
        require(path.is_relative_to(site), "package import escaped audited target site")
        relative = "site/" + path.relative_to(site).as_posix()
        require(relative in files and digest(path) == files[relative]["sha256"],
                "imported package differs from audited wheel")
        result[name] = relative
    require(prefixes <= set(result), "required runtime packages not imported")
    require(not any(name == "torch" or name.startswith(("torch.", "transformers."))
                    for name in sys.modules), "unreviewed conversion stack imported")
    import importlib.metadata
    distributions = list(importlib.metadata.distributions(path=[str(site)]))
    measured = {re.sub(r"[-_.]+", "-", row.metadata["Name"]).lower(): row.version
                for row in distributions}
    require(len(distributions) == 4 and measured == VERSIONS, "target distribution inventory differs")
    return {"versions": measured, "imported_modules": result}


def manifest(root, manifest_sha256):
    require(type(manifest_sha256) is str and re.fullmatch("[0-9a-f]{64}", manifest_sha256),
            "explicit manifest SHA required")
    path = root / "manifest.json"
    size = plain(path).st_size
    require(0 < size <= MAX_MANIFEST, "manifest size exceeds bound")
    value = decode(read_pinned(path, size, manifest_sha256))
    require(value["schema"] == "resonance-madlad7-diagnostic-runtime/1"
            and value["status"] == "PREPARED" and value["repository"] == REPOSITORY
            and value["revision"] == REVISION and value["model"] == MODEL_FILES
            and value["wheels"] == WHEELS and value["runtime"] == RUNTIME
            and value["metadata_sha256"] == METADATA_SHA256 and value["python"] == host(),
            "prepared runtime identity differs")
    api, site, report = audited_wheels(root / "wheels", ".".join(map(str, sys.version_info[:3])))
    api.audit_target_tree(root / "site", site)
    expected = {"model/" + name: row for name, row in MODEL_FILES.items()}
    expected.update({"wheels/" + row["filename"]: {key: row[key] for key in ("bytes", "sha256")}
                     for row in WHEELS})
    expected.update({"site/" + name: {key: row[key] for key in ("bytes", "sha256")}
                     for name, row in site.items()})
    require(value["files"] == expected and value["dependency_closure"] == report["dependency_closure"],
            "manifest differs from original wheel dependency and file closure")
    expected["manifest.json"] = {"bytes": size, "sha256": manifest_sha256}
    require(inventory(root) == expected, "complete runtime inventory differs")
    return value, expected


@contextmanager
def admitted_runtime(root, manifest_sha256, *, threads=2, evidence=None):
    """Yield actual SP/CT2/identity while all original input bytes remain held.

    The caller owns this entire process via the fixed Windows Job lifetime.
    Source-only tests do not satisfy this context. After-audit is always attempted
    before closing held inputs, including an inference or cancellation failure.
    """
    require(type(threads) is int and threads == 2, "fixed two-thread recipe required")
    host_identity = host()
    root = Path(root).absolute()
    plain(root, directory=True)
    evidence = (Path(evidence).absolute() if evidence is not None
                else root.with_name(root.name + "-runtime-evidence"))
    plain(evidence.parent, directory=True)
    require(not evidence.is_relative_to(root) and not root.is_relative_to(evidence),
            "runtime evidence must be outside immutable runtime")
    require(not evidence.exists() and not evidence.is_symlink(), "runtime evidence must be new")
    evidence.mkdir(mode=0o700)
    translator = None
    before = after = None
    primary = cleanup = None
    previous_path = list(sys.path)
    identity = None
    try:
        value, expected = manifest(root, manifest_sha256)
        before = capacity(root.parent, downloading=False,
            evidence=evidence / "capacity-before.json")
        with ExitStack() as stack:
            held = {}
            for name, row in sorted(expected.items()):
                path = root / name
                stream = stack.enter_context(held_reader(path))
                require(digest_stream(stream, row["bytes"]) == row["sha256"],
                        "held original input identity differs")
                held[name] = (stream, row)
            retained = {}
            try:
                isolated_site(root / "site")
                import numpy
                import yaml
                import sentencepiece as sp_module
                import ctranslate2
                require((numpy.__version__, yaml.__version__, sp_module.__version__,
                         ctranslate2.__version__) == ("2.4.6", "6.0.4", "0.2.3", "4.9.1"),
                        "imported runtime version differs")
                imports = imported_identity(root / "site", expected)
                require("int8_float32" in ctranslate2.get_supported_compute_types("cpu"),
                        "CPU does not admit the frozen int8_float32 type")
                sp = sp_module.SentencePieceProcessor()
                require(sp.load(str(root / "model/spiece.model")) and sp.get_piece_size() == 256000
                        and sp.unk_id() == 0 and sp.eos_id() == 2
                        and sp.piece_to_id("<2en>") == 38 and sp.piece_to_id("<2uk>") == 148,
                        "actual stock tokenizer identity differs")
                translator = ctranslate2.Translator(str(root / "model"), device="cpu",
                    compute_type="int8_float32", intra_threads=2, inter_threads=1)
                require(translator.device == "cpu" and translator.compute_type == "int8_float32"
                        and translator.num_translators == 1 and translator.model_is_loaded,
                        "actual translator device or computation type differs")
                modules_before = native_inventory(root, expected, stack, retained)
                identity = {"schema": "resonance-madlad7-admitted-runtime/1", "admission": "PASS",
                    "manifest_sha256": manifest_sha256,
                    "model": {"repository": REPOSITORY, "revision": REVISION, **MODEL_FILES["model.bin"]},
                    "runtime": RUNTIME, "python": host_identity,
                    "input_files": expected, "imported": imports,
                    "capacity_before": before, "memory_after_load": process_memory(),
                    "native_modules_before": modules_before,
                    "held_input_handles": len(held),
                    "scope": "Standalone Windows CPU diagnostic; no installed UI or portable-owner qualification"}
                write_new(evidence / "runtime-admission.json", identity)
                yield sp, translator, identity
            except BaseException as error:
                primary = error
            finally:
                try:
                    pending = {"queued": translator.num_queued_batches,
                               "active": translator.num_active_batches} if translator is not None else None
                    if translator is not None:
                        require(pending == {"queued": 0, "active": 0}, "native work is still pending")
                        translator.unload_model()
                        require(not translator.model_is_loaded, "model unload did not complete")
                    imported = imported_identity(root / "site", expected) if identity is not None else None
                    modules = native_inventory(root, expected, stack, retained) if identity is not None else None
                    for name, (stream, row) in held.items():
                        require(digest_stream(stream, row["bytes"]) == row["sha256"],
                                "held input changed during diagnostic")
                    require(inventory(root) == expected, "runtime inventory changed during diagnostic")
                    for path, stream, info in retained.values():
                        require(stamp(plain(path)) == stamp(info)
                                and stamp(os.fstat(stream.fileno())) == stamp(info),
                                "recorded native Python host image changed")
                    after = {"schema": "resonance-madlad7-runtime-after/1",
                        "status": "PASS_INPUTS_AND_NATIVE_IDLE",
                        "diagnostic_returned": primary is None,
                        "diagnostic_error_type": type(primary).__name__ if primary is not None else None,
                        "manifest_sha256": manifest_sha256, "files": expected,
                        "held_input_after_audit": True, "model_unloaded": translator is not None,
                        "native_pending_before_unload": pending, "imported": imported,
                        "native_modules_after": modules, "process_memory": process_memory(),
                        "process_peak_includes_capacity_probe": COMMIT_PROBE_ALLOCATED,
                        "memory_after": memory(), "parent_job_settlement": "CALLER_REQUIRED"}
                    write_new(evidence / "runtime-after.json", after)
                except BaseException as error:
                    cleanup = error
                    write_new(evidence / "runtime-after-failure.json", {
                        "status": "FAIL", "error_type": type(error).__name__,
                        "diagnostic_error_type": type(primary).__name__ if primary is not None else None,
                        "manifest_sha256": manifest_sha256})
        if primary is not None:
            raise primary
        if cleanup is not None:
            raise cleanup
    finally:
        sys.path[:] = previous_path


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args(argv)
    result = prepare(args.root, args.metadata, args.evidence)
    print(json.dumps({"status": "PREPARED_NO_MODEL_IMPORT", "manifest": result}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        detail = {"phase": PREPARATION_PHASE, "error_type": type(error).__name__}
        raise SystemExit("MADLAD7 runtime preparation refused: "
                         + json.dumps(detail, sort_keys=True)) from None
