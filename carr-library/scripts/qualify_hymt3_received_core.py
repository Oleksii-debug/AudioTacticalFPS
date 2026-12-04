"""Qualify the original Hy-MT3 workstation against the same received canonical core.

The root receiver owns archive admission, the actual offline installation and its
core policy closure. This derivative acquires only the original five public Hy-MT
inputs, then uses the original shipped preparation and four-post GUI scenario.
No application wheel, bundle, runtime or second installation is constructed here.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import time
from types import SimpleNamespace, ModuleType
import urllib.error
import urllib.parse
import urllib.request
import zipfile

CONFIG = {
  "source_commit": "1771dde9c662e3d781824a70a829d32bdf430300",
  "source_tree": "a02951d7f2ce4305d91b8dd031ab5960e65d8fd7",
  "required": {
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/packaging/build_windows_bundle.py": "a3853716f2db5edfc91a981d748eef1ad3342adb",
    "carr-library/packaging/install_windows.py": "cf4c47db526c68b820ea7630cb9ecaa3b55db9f8",
    "carr-library/packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "carr-library/packaging/windows-semantic-cp311.lock": "1179b719c5e61dd8098ffe353d3160ddc5599b8e",
    "carr-library/packaging/windows-semantic-sbom.cdx.json": "a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415",
    "carr-library/packaging/setup_local_native.py": "23e320e961667c60231eb340ca7185dce556eedf",
    "carr-library/packaging/setup_local_translation.py": "279adfef1273ae235ee08fec734e109b2f327541",
    "carr-library/packaging/hymt3-setup/source-lock.json": "66ab06fcd18ba7bf1c7f7a0e28a9b86744b55a04",
    "carr-library/packaging/hymt3-setup/resonance_hymt3_protocol.py": "8e887a131e31d5dbad5132fcbb347581dff99cf2",
    "carr-library/packaging/hymt3-setup/resonance_hymt3_bridge.py": "4e96c1818275c7ad42d127f2b9cc6b63f106b9cc",
    "carr-library/packaging/hymt3-setup/NOTICES.txt": "ff56100d2ad7a8ae1b41ef77d8944be98e792811",
    "carr-library/packaging/SetupLocalTranslator.cmd": "8f058527087fc73a0662f7a4d9f8489378ff59be",
    "carr-library/packaging/StartLocalTranslator.cmd": "9fd67a9a70353f7e6bbc47697fc52bc54d85a4d3",
    "carr-library/scripts/ci_check.py": "edbfc9f09d45ad5ba93bd3cd4f4b741e8df41bb5",
    "carr-library/scripts/res09_local_runtime_probe.py": "c6c5faec1c7f6764eb4936ea4bdb346f8aedf9a1",
    "carr-library/src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "carr-library/src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "carr-library/src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473"
  }
}

CONTROL = Path(__file__).resolve().parents[2]
GIT = shutil.which("git")
GIB = 1024**3
MAX_LOG = 16 * 1024**2
MAX_SOURCE_FILE = 32 * 1024**2
MAX_SOURCE_TOTAL = 256 * 1024**2
WRAPPER_NAME = "res09_installed_hymt3_service.py"
WRAPPER_SHA256 = "ff3ae2c2ed27ef9e162388c8ed4be9f351f9cbb8776a8c35b0339060722a9287"
OBSERVER_NAME = "res09_installed_hymt3_observer.py"
OBSERVER_SHA256 = "ec510f7e8e7d41367a53f1a865c6963f1c484e43d13e7e65d3d1db870998435c"
OBSERVER_CHECKS = "check_installed_hymt3_observer.py"
LOCK_SHA256 = "18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51"
SOURCE_FILE_COUNT = 4143
INSTALLED_PYTHON_FILES = 480

WORKSTATION_NAME = "windows_hymt3_workstation_smoke.py"
WORKSTATION_SHA256 = "2f9ef365296ce6ec2630ffc1eeff8c64ee758ae35f1ad761ecb29a1bdc88823f"
RECEIVER_NAME = "receive_canonical_core.py"
RECEIVER_BLOB = "cf469597d4a1856c606dad78b6054d0b5bcf54a6"
HELD_READER_PINS = {
    "native_file_metadata": "148a20112a70b0543d14782061c83a9426246a18",
    "audio.paths": "232c3ab4368962433fa17c4cc2487776cbf76c8f",
    "audio.jobs": "d542630569f30541e30fa628e3f3435fb19f746f",
}
CORE_PROOF_NAMES = ("native-core-plan.json", "evidence/native-core.json",
                    "evidence/firewall-native-core-final.json")
CONTROL_PINS = {
    "carr-library/scripts/receive_canonical_core.py": RECEIVER_BLOB,
    "carr-library/scripts/qualify_hymt3_workstation_public.py": "bbae67969f907e180d0a09368a9790a1106419a9",
    ".github/scripts/invoke-canonical-receiver-offline.ps1": "70ba2c90649d8ea2fd14b67c98df297ae35d293f",
    "carr-library/scripts/windows_hymt3_workstation_smoke.py": "4eb1e69f51f19e5189f0d9863addf3e9cc628870",
    "carr-library/tests/ui/test_hymt3_workstation_probe.py": "8902aa2bd4ca463cec7181b40f55bd16a2381cdd",
    "carr-library/scripts/res09_installed_hymt3_service.py": "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f",
    "carr-library/scripts/res09_installed_hymt3_observer.py": "1d6409ff6de0621b2fa1727af01b5e40bf908102",
    "carr-library/scripts/check_installed_hymt3_observer.py": "07f7c758c1a858f804ea0c0b7d92cafc4a20dcb5",
    "carr-library/scripts/windows_local_companion_gui_smoke.py": "8e5743a771cb936707f1607e1ece33e0840c71e0",
}

def require(condition, message):
    if not condition:
        raise ValueError(message)



def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")



def environment():
    result = dict(os.environ)
    for key in tuple(result):
        folded = key.casefold()
        if (folded.startswith(("python", "pytest", "pip_"))
                or folded in ("virtual_env", "carr_ci_allow_loopback",
                              "carr_ffmpeg", "carr_ffprobe", "ffreport", "sslkeylogfile")):
            result.pop(key, None)
    result.update(
        PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1",
        OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1", ORT_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1",
        GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    return result



def git(product, *arguments):
    require(GIT is not None, "Git is required for the exact source admission.")
    result = subprocess.run(
        [GIT, "-c", "core.fsmonitor=false", "-C", str(product), *arguments],
        env=environment(), stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        check=False)
    require(result.returncode == 0 and len(result.stdout) <= 4 * 1024 * 1024
            and len(result.stderr) <= 128 * 1024, "Exact Git source read failed.")
    return result.stdout



def ordinary_bytes(path, maximum=MAX_SOURCE_FILE):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "Expected a bounded ordinary source file.")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                == (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns),
                "Source file changed before reading.")
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    require(len(raw) == before.st_size
            and (after.st_size, after.st_mtime_ns) == (opened.st_size, opened.st_mtime_ns),
            "Source file changed while reading.")
    return raw



def source_snapshot(product):
    require(git(product, "rev-parse", "HEAD").decode("ascii").strip()
            == CONFIG["source_commit"], "The product checkout is not the frozen source.")
    require(git(product, "rev-parse", "HEAD^{tree}").decode("ascii").strip()
            == CONFIG["source_tree"], "The product tree differs from the frozen tree.")
    require(not git(product, "status", "--porcelain=v1", "--untracked-files=all"),
            "The product checkout must be clean.")
    rows, aliases, total = {}, set(), 0
    for entry in git(product, "ls-tree", "-rz", "--full-tree", "HEAD").split(b"\0"):
        if not entry:
            continue
        header, encoded = entry.split(b"\t", 1)
        mode, kind, oid = header.decode("ascii").split()
        name = encoded.decode("utf-8")
        parts = PurePosixPath(name).parts
        require(mode == "100644" and kind == "blob" and parts
                and not name.startswith("/") and "\\" not in name
                and all(part not in ("", ".", "..") for part in parts),
                "Unsupported tracked source entry.")
        require(name.casefold() not in aliases and len(rows) < 10000,
                "Duplicate source path or source inventory bound exceeded.")
        aliases.add(name.casefold())
        path = product.joinpath(*parts)
        for parent in path.parents:
            if parent == product:
                break
            info = parent.lstat()
            require(stat.S_ISDIR(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "A tracked source parent is not an ordinary directory.")
        raw = ordinary_bytes(path)
        total += len(raw)
        require(total <= MAX_SOURCE_TOTAL, "Source byte budget exceeded.")
        actual_oid = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(actual_oid == oid, "Checked-out bytes differ from Git: " + name)
        rows[name] = {"git_blob": oid, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(rows, "No tracked source files were admitted.")
    for name, oid in CONFIG["required"].items():
        require(name in rows and rows[name]["git_blob"] == oid,
                "A required qualification input differs: " + name)
    return {"source_commit": CONFIG["source_commit"], "source_tree": CONFIG["source_tree"],
            "file_count": len(rows), "bytes": total, "files": rows}



def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "Cannot load the reviewed tooling module.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module



def affinity():
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.GetProcessAffinityMask.argtypes = (
            wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t))
        kernel.GetProcessAffinityMask.restype = wintypes.BOOL
        kernel.SetProcessAffinityMask.argtypes = (wintypes.HANDLE, ctypes.c_size_t)
        kernel.SetProcessAffinityMask.restype = wintypes.BOOL
        process = kernel.GetCurrentProcess()
        current, system = ctypes.c_size_t(), ctypes.c_size_t()
        require(kernel.GetProcessAffinityMask(process, ctypes.byref(current), ctypes.byref(system)),
                "Cannot read the process affinity.")
        selected = [bit for bit in range(ctypes.sizeof(ctypes.c_size_t) * 8)
                    if current.value & (1 << bit)][:2]
        require(selected and kernel.SetProcessAffinityMask(
            process, sum(1 << bit for bit in selected)), "Cannot bound the process to two CPUs.")
        require(kernel.GetProcessAffinityMask(process, ctypes.byref(current), ctypes.byref(system))
                and current.value == sum(1 << bit for bit in selected), "Affinity readback differs.")
    elif sys.platform.startswith("linux"):
        selected = sorted(os.sched_getaffinity(0))[:2]
        require(selected, "No available CPU.")
        os.sched_setaffinity(0, selected)
        require(set(os.sched_getaffinity(0)) == set(selected), "Affinity readback differs.")
    else:
        raise ValueError("Only Windows and Linux are admitted.")
    return selected



class Commands:
    def __init__(self, product, work, evidence, report):
        self.work, self.evidence, self.report = work, evidence, report
        self.env = environment()
        self.ci = load_module("_translator_ci_owner",
                              product / "carr-library/scripts/ci_check.py")
        self.owner = self.ci._process_owner()
        self.report.setdefault("commands", [])

    def run(self, label, command, *, timeout=900, cwd=None):
        require(re.fullmatch(r"[a-z0-9-]+", label), "Invalid command evidence label.")
        argv = list(map(str, command))
        require(Path(argv[0]).is_absolute(), "Commands require an explicit executable.")
        directory = self.work if cwd is None else cwd
        row = {"label": label, "argv": argv, "cwd": str(directory),
               "timeout_seconds": timeout, "status": "RUNNING"}
        self.report["commands"].append(row)
        write_json(self.evidence / "commands.json", self.report["commands"])
        stdout_path, stderr_path = (self.evidence / (label + suffix)
                                   for suffix in (".stdout.txt", ".stderr.txt"))
        started = time.monotonic()
        process = None
        primary = None
        try:
            with stdout_path.open("x+b") as output, stderr_path.open("x+b") as errors:
                try:
                    process = self.owner.start_owned_process(
                        argv, cwd=directory, env=self.env, stdout=output, stderr=errors)
                    row["owned_launcher_pid"] = process.pid
                    while True:
                        require(all(os.fstat(stream.fileno()).st_size <= MAX_LOG
                                    for stream in (output, errors)), "Command output budget exceeded.")
                        require(time.monotonic() - started < timeout, "Command deadline exceeded.")
                        try:
                            row["returncode"] = process.wait(timeout=.1)
                            break
                        except subprocess.TimeoutExpired:
                            pass
                except BaseException as exc:
                    primary = exc
                finally:
                    if process is not None:
                        try:
                            self.owner.stop_owned_process(process)
                            row["family_quiescent"] = bool(getattr(process, "_carr_family_quiescent", False))
                            require(row["family_quiescent"], "Owned command family did not settle.")
                        except BaseException as cleanup_error:
                            if primary is None:
                                primary = cleanup_error
                            else:
                                primary.add_note("Owned command cleanup: " + repr(cleanup_error)[:2048])
                if primary is not None:
                    raise primary
                require(all(os.fstat(stream.fileno()).st_size <= MAX_LOG
                            for stream in (output, errors)), "Command output budget exceeded.")
                output.flush()
                errors.flush()
            stdout = ordinary_bytes(stdout_path, MAX_LOG)
            stderr = ordinary_bytes(stderr_path, MAX_LOG)
            row["stdout"] = {"file": stdout_path.name, "bytes": len(stdout),
                             "sha256": hashlib.sha256(stdout).hexdigest()}
            row["stderr"] = {"file": stderr_path.name, "bytes": len(stderr),
                             "sha256": hashlib.sha256(stderr).hexdigest()}
            require(row["returncode"] == 0, "Command failed: " + label)
            row["status"] = "PASS"
            return stdout.decode("utf-8", errors="strict")
        except BaseException as exc:
            row["status"] = "FAIL"
            row["error"] = type(exc).__name__ + ": " + str(exc)
            for path in (stdout_path, stderr_path):
                if path.is_file():
                    with path.open("rb") as stream:
                        size = os.fstat(stream.fileno()).st_size
                        payload = stream.read(min(size, 1024 * 1024))
                        truncated = size > len(payload)
                        tail = b""
                        if truncated:
                            stream.seek(max(len(payload), size - 12000))
                            tail = stream.read(12000)
                    text = payload.decode("utf-8", errors="replace")
                    chunks = [text[index:index + 8192]
                              for index in range(0, len(text), 8192)] or [""]
                    print(json.dumps({"failed_command": label, "log": path.name,
                        "original_bytes": size, "emitted_prefix_bytes": len(payload),
                        "prefix_sha256": hashlib.sha256(payload).hexdigest(),
                        "truncated": truncated, "chunks": len(chunks)}, ensure_ascii=True), flush=True)
                    for index, chunk in enumerate(chunks):
                        print(json.dumps({"failed_command": label, "log": path.name,
                            "chunk": index, "text": chunk}, ensure_ascii=True), flush=True)
                    if truncated:
                        print(json.dumps({"failed_command": label, "log": path.name,
                            "tail": tail.decode("utf-8", errors="replace")},
                            ensure_ascii=True), flush=True)
            raise
        finally:
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            write_json(self.evidence / "commands.json", self.report["commands"])



def public_url(url):
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ''
    permitted = (host in {'huggingface.co', 'github.com', 'api.github.com',
                          'raw.githubusercontent.com', 'release-assets.githubusercontent.com',
                          'cdn-lfs.huggingface.co', 'cdn-lfs.hf.co',
                          'us.aws.cdn.hf.co', 'us.gcp.cdn.hf.co',
                          'cdn-lfs-us-1.hf.co', 'cdn-lfs-eu-1.hf.co'}
                 or host.endswith('.xethub.hf.co'))
    require(parsed.scheme == 'https' and permitted and not parsed.username
            and not parsed.password and parsed.port in (None, 443)
            and not parsed.fragment, 'Public asset URL escaped its finite HTTPS origins.')



def origin(url):
    """Never retain signed query strings, paths, userinfo or authorization."""
    parsed = urllib.parse.urlsplit(url)
    return {'scheme': parsed.scheme, 'host': parsed.hostname, 'port': parsed.port}



class Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 6
    max_repeats = 3
    def redirect_request(self, request, response, code, message, headers, newurl):
        print('HYMT_PUBLIC_REDIRECT ' + json.dumps({'from': origin(request.full_url),
              'to': origin(newurl), 'status': code}, ensure_ascii=True), flush=True)
        public_url(newurl)
        return super().redirect_request(request, response, code, message, headers, newurl)



def acquire(url, target, *, maximum, seconds, expected_bytes=None, expected_sha256=None):
    public_url(url)
    require(not os.path.lexists(target), 'Never overwrite acquired public bytes.')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
    total, hashed, deadline = 0, sha256(), time.monotonic() + seconds
    request = urllib.request.Request(url, headers={'User-Agent': 'Resonance-public-model-qualification/1',
                                                 'Accept-Encoding': 'identity'})
    with opener.open(request, timeout=min(60, seconds)) as source, target.open('xb') as output:
        public_url(source.geturl())
        require(source.status == 200 and source.headers.get('Content-Encoding') in (None, 'identity'),
                'Public source returned unexpected encoding/status.')
        length = source.headers.get('Content-Length')
        if length is not None:
            require(0 < int(length) <= maximum, 'Public download declared an excessive length.')
        while True:
            require(time.monotonic() < deadline, 'Public acquisition deadline exceeded.')
            chunk = source.read(1024**2)
            if not chunk:
                break
            total += len(chunk)
            require(total <= maximum, 'Public acquisition byte bound exceeded.')
            output.write(chunk)
            hashed.update(chunk)
    require(total > 0 and (expected_bytes is None or total == expected_bytes)
            and (expected_sha256 is None or hashed.hexdigest() == expected_sha256),
            'The acquired public file differs from its exact pin.')
    return {'bytes': total, 'sha256': hashed.hexdigest(), 'source_url': url}




def blob_id(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def plain_directory(path):
    path = Path(path).absolute()
    require(path.is_absolute(), "An absolute ordinary directory is required.")
    for current in [*reversed(path.parents), path]:
        info = current.lstat()
        require(stat.S_ISDIR(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "An owned directory crosses a reparse or non-directory path.")
    return path


def memory_capacity(*, enforce=True):
    class Memory(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                    *[(name, ctypes.c_ulonglong) for name in
                      ("total_physical", "available_physical", "total_page",
                       "available_page", "total_virtual", "available_virtual",
                       "available_extended")]]
    value = Memory()
    value.length = ctypes.sizeof(value)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = (ctypes.POINTER(Memory),)
    kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
    require(kernel.GlobalMemoryStatusEx(ctypes.byref(value)), "Cannot observe actual host memory.")
    result = {"total_physical_bytes": value.total_physical,
              "available_physical_bytes": value.available_physical,
              "minimum_available_bytes": 10 * GIB}
    require(not enforce or value.available_physical >= 10 * GIB,
            "The unchanged local model needs at least 10 GiB actual available RAM.")
    return result


def allowed_work():
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS",
            "This source-built qualification is restricted to its public disposable Windows CI.")
    run_id, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
            and re.fullmatch(r"[1-9][0-9]{0,5}", attempt), "Invalid owned CI identity.")
    candidates = []
    for value in (os.environ.get("RUNNER_TEMP"),
                  str(Path(os.environ["LOCALAPPDATA"]) / "Temp") if os.environ.get("LOCALAPPDATA") else None):
        if value is None:
            continue
        parent = plain_directory(Path(value))
        if any(os.path.normcase(str(parent)) == os.path.normcase(row["parent"]) for row in candidates):
            continue
        usage = shutil.disk_usage(parent)
        candidates.append({"parent": str(parent), "volume": parent.anchor,
                           "total_bytes": usage.total, "free_bytes": usage.free})
    require(candidates, "No existing ordinary CI work volume is available.")
    chosen = max(candidates, key=lambda row: (row["free_bytes"], row["parent"]))
    leaf = "hymt3-installed-" + run_id + "-" + attempt
    return Path(chosen["parent"]) / leaf, {"candidates": candidates, "selected": chosen, "leaf": leaf}


def work_admission(work, *, existing):
    _, receipt = allowed_work()
    require(work.name == receipt["leaf"]
            and any(os.path.normcase(str(work.parent)) == os.path.normcase(row["parent"])
                    for row in receipt["candidates"]),
            "Work must be the exact run-attempt leaf of an admitted volume.")
    plain_directory(work.parent)
    if existing:
        plain_directory(work)
    else:
        require(not os.path.lexists(work), "Use one fresh owned work directory.")
    return receipt


def controller_identity():
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode
            and sys.implementation.name == "cpython" and sys.maxsize > 2**32,
            "Use the explicit isolated UTF-8 x64 controller.")
    commit = git(CONTROL, "rev-parse", "HEAD").decode("ascii").strip()
    require(commit == os.environ.get("GITHUB_SHA"), "The workflow/controller revision differs.")
    paths = (str(Path(__file__).relative_to(CONTROL).as_posix()),
             ".github/scripts/invoke-canonical-hymt-received-offline.ps1",
             ".github/workflows/resonance-canonical-hymt-received.yml",
             *CONTROL_PINS)
    require(len(set(paths)) == len(paths), "The exact control inventory is ambiguous.")
    rows = {}
    for relative in paths:
        raw = ordinary_bytes(CONTROL / relative)
        expected = git(CONTROL, "rev-parse", "HEAD:" + relative).decode("ascii").strip()
        require(blob_id(raw) == expected, "Checked-out controller bytes differ.")
        if relative in CONTROL_PINS:
            require(expected == CONTROL_PINS[relative], "The fixed public diagnostic source differs.")
        rows[relative] = {"git_blob": expected, "bytes": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest()}
    require(rows["carr-library/scripts/" + WRAPPER_NAME]["sha256"] == WRAPPER_SHA256
            and rows["carr-library/scripts/" + OBSERVER_NAME]["sha256"] == OBSERVER_SHA256
            and rows["carr-library/scripts/" + WORKSTATION_NAME]["sha256"] == WORKSTATION_SHA256,
            "An independently pinned original observer or workstation changed.")
    return {"workflow_commit": commit, "files": rows}


def stream_hash(path, *, maximum, deadline):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and 0 <= info.st_size <= maximum, "A retained original is not an independent admitted file.")
    identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)
    digest, count = hashlib.sha256(), 0
    with path.open("rb", buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, opened.st_nlink)
                == identity, "An original changed while opening.")
        while True:
            require(time.monotonic() < deadline, "Original readback exceeded its finite time.")
            chunk = stream.read(1024**2)
            if not chunk:
                break
            count += len(chunk)
            require(count <= maximum, "Original byte bound exceeded.")
            digest.update(chunk)
        after = os.fstat(stream.fileno())
    final = path.lstat()
    require(count == info.st_size
            and (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_nlink) == identity
            and (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_nlink) == identity,
            "A retained original changed while reading.")
    return {"bytes": count, "sha256": digest.hexdigest()}


def exact_assets(project):
    raw = ordinary_bytes(project / "carr-library/packaging/hymt3-setup/source-lock.json", 128 * 1024)
    require(hashlib.sha256(raw).hexdigest() == LOCK_SHA256, "The accepted source lock changed.")
    lock = json.loads(raw)
    require(lock["family"] == "hy-mt3-7b-q8_0-llama-cpu-1"
            and lock["qualification"]["status"] == "ACCEPTED_FOR_EN_UK_PROFILE"
            and lock["qualification"]["review_required"] is True,
            "The fixed supervised machine-translation profile is required.")
    rows = [lock["runtime"], *lock["assets"].values()]
    require(len(rows) == 5 and len({row["filename"] for row in rows}) == 5
            and sum(row["bytes"] for row in rows) == 8751068761,
            "The exact five public-original byte inventory changed.")
    return lock, rows


def original_readback(work, rows):
    root = plain_directory(work / "assets")
    require({path.name for path in root.iterdir()} == {row["filename"] for row in rows},
            "The original asset inventory changed.")
    result, deadline = {}, time.monotonic() + 900
    for row in rows:
        actual = stream_hash(root / row["filename"], maximum=row["bytes"], deadline=deadline)
        require(actual == {key: row[key] for key in ("bytes", "sha256")},
                "An original public input changed.")
        result[row["filename"]] = actual
    return result


def native_inventory(project, archive_path, pin):
    protocol = load_module("_installed_hymt3_archive_protocol",
                           project / "carr-library/packaging/hymt3-setup/resonance_hymt3_protocol.py")
    result = {}
    before = archive_path.lstat()
    with archive_path.open("rb", buffering=0) as original:
        opened = os.fstat(original.fileno())
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_nlink)
                == (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, 1)
                and opened.st_size == pin["bytes"]
                and hashlib.file_digest(original, "sha256").hexdigest() == pin["sha256"],
                "The held native ZIP differs from its exact original pin.")
        original.seek(0)
        archive = zipfile.ZipFile(original)
        for info in protocol.archive_members(archive):
            hashed, size = hashlib.sha256(), 0
            with archive.open(info) as stream:
                while chunk := stream.read(1024**2):
                    size += len(chunk)
                    require(size <= info.file_size, "Native member expanded beyond its admitted length.")
                    hashed.update(chunk)
            require(size == info.file_size, "Native archive member is incomplete.")
            result["native/" + info.filename] = {"bytes": size, "sha256": hashed.hexdigest()}
        archive.close()
        original.seek(0)
        require(hashlib.file_digest(original, "sha256").hexdigest() == pin["sha256"],
                "The held native ZIP changed during member admission.")
        after = os.fstat(original.fileno())
    final = archive_path.lstat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
            == (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns)
            and final.st_nlink == after.st_nlink == 1,
            "Native archive changed during complete member readback.")
    require(result and any(name.endswith("/llama-server.exe") for name in result),
            "No original native server was admitted.")
    return result


def require_source_unchanged(project, expected, target):
    actual = source_snapshot(project)
    write_json(target, actual)
    require(actual == expected and actual["file_count"] == SOURCE_FILE_COUNT,
            "Complete immutable application source changed.")
    return actual


def receiver():
    path = CONTROL / "carr-library/scripts" / RECEIVER_NAME
    raw = ordinary_bytes(path, 256 * 1024)
    require(blob_id(raw) == RECEIVER_BLOB, "The fixed original receiver changed.")
    name = "_hymt_received_canonical_core"
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None, "Cannot describe the exact original receiver.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True,
                 optimize=sys.flags.optimize), module.__dict__)
    require(ordinary_bytes(path, 256 * 1024) == raw,
            "The admitted original receiver changed while being loaded.")
    require(module.SOURCE_COMMIT == CONFIG["source_commit"]
            and module.SOURCE_TREE == CONFIG["source_tree"],
            "Bind the exact same-product receiver before this diagnostic is eligible.")
    return module


def received_context(project, receiver_work, core_plan_sha256, *, controller_process=True):
    """Delegate complete authority to the original received-core verifier."""
    original = receiver()
    args = SimpleNamespace(product=project, work=receiver_work,
        plan=receiver_work / "native-core-plan.json", plan_sha256=core_plan_sha256)
    control, publisher, core_plan, before, manifest_raw = original.read_plan(
        args, controller_process=controller_process)
    require(core_plan["operation"] == "native-core"
            and core_plan["application_commit"] == CONFIG["source_commit"]
            and core_plan["application_tree"] == CONFIG["source_tree"],
            "Only the original completed native-core operation admits this same bundle.")
    native, policy = original.core_receipts(receiver_work, core_plan, core_plan_sha256)
    require(native["installed_identity_before"] == native["installed_identity_after"]
            and native["installed_identity_after"]["full_shipped_python_files"] == INSTALLED_PYTHON_FILES
            and native["installed_identity_after"]["identity"]["python_files"] == INSTALLED_PYTHON_FILES,
            "The received core lacks its complete original installed-byte closure.")
    bundle = Path(core_plan["bundle"])
    plain_directory(bundle / ".venv")
    plain_directory(bundle / ".venv/Scripts")
    original.read_bound(bundle / ".venv/.installation-complete", 64 * 1024)
    raw = {name: original.read_bound(receiver_work / name) for name in CORE_PROOF_NAMES}
    require(hashlib.sha256(raw["native-core-plan.json"]).hexdigest() == core_plan_sha256,
            "The received core plan changed during admission.")
    proofs = {name: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
              for name, value in raw.items()}
    require(blob_id(ordinary_bytes(CONTROL / "carr-library/scripts" / RECEIVER_NAME, 256 * 1024))
            == RECEIVER_BLOB, "The original receiver source changed during admission.")
    return original, publisher, core_plan, before, manifest_raw, native, policy, raw, proofs


def original_held_reader(project):
    """Load only the three original stdlib file-guard modules in a private namespace."""
    root = plain_directory(project / "carr-library/src/carr_library")
    namespace = "_hymt_received_files_" + CONFIG["source_commit"][:12]
    for name, path in ((namespace, root), (namespace + ".audio", root / "audio")):
        plain_directory(path)
        package = ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    modules = {}
    for relative, pin in HELD_READER_PINS.items():
        path = root.joinpath(*relative.split(".")).with_suffix(".py")
        raw = ordinary_bytes(path)
        require(blob_id(raw) == pin, "The original received-file reader source differs.")
        name = namespace + "." + relative
        spec = importlib.util.spec_from_file_location(name, path)
        require(spec is not None, "Cannot describe the original file guard.")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        exec(compile(raw, str(path), "exec", dont_inherit=True,
                     optimize=sys.flags.optimize), module.__dict__)
        require(ordinary_bytes(path) == raw, "The original file guard changed while loading.")
        modules[relative] = module
    return modules["audio.jobs"].verified_reader


def held_hash(stream, size):
    # Bypass any primed BufferedReader cache while rereading the same original fd.
    stream.seek(0, os.SEEK_END)
    os.lseek(stream.fileno(), 0, os.SEEK_SET)
    value, count = hashlib.sha256(), 0
    try:
        while block := os.read(stream.fileno(), min(1024**2, size - count + 1)):
            count += len(block)
            require(count <= size, "A held interpreter input grew.")
            value.update(block)
        require(count == size, "A held interpreter input was truncated.")
        return value.hexdigest()
    finally:
        stream.seek(0, os.SEEK_END)
        stream.seek(0)


def expected_venv_configuration(raw, bundle):
    """The exact cf4c installer uses stock CPython3.11.18 EnvBuilder without pip."""
    runtime = plain_directory(bundle / "runtime")
    environment = plain_directory(bundle / ".venv")
    base = (runtime / "python.exe").resolve(strict=True)
    expected = {
        "home": str(runtime), "include-system-site-packages": "false",
        "version": "3.11.18", "executable": str(base),
        "command": str(base) + " -m venv --without-pip " + str(environment),
    }
    lines = raw.decode("utf-8", errors="strict").splitlines()
    require(len(lines) == len(expected), "The original venv configuration field count differs.")
    actual = {}
    for line in lines:
        key, separator, value = line.partition(" = ")
        require(separator == " = " and key in expected and key not in actual,
                "The original venv configuration has duplicate or unknown fields.")
        actual[key] = value
    require(actual == expected, "The received redirector points outside the original sealed runtime.")
    return actual


@contextmanager
def held_received_interpreters(project, context):
    """Keep the actual original launch images/config until owned family settlement."""
    _, publisher, plan, _, manifest_raw, _, _, _, _ = context
    bundle = Path(plan["bundle"])
    manifest = publisher._manifest(manifest_raw, CONFIG["source_commit"])
    reader = original_held_reader(project)
    stack, rows, primary = ExitStack(), [], None

    def hold(path, checksum, maximum):
        require(re.fullmatch(r"[0-9a-f]{64}", checksum or ""),
                "An independently sealed interpreter checksum is required.")
        plain_directory(path.parent)
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and not getattr(info, "st_file_attributes", 0) & 0x400
                and 0 < info.st_size <= maximum, "Expected one bounded ordinary interpreter input.")
        stream = stack.enter_context(reader(path))
        require(os.fstat(stream.fileno()).st_size == info.st_size
                and os.fstat(stream.fileno()).st_nlink == 1
                and held_hash(stream, info.st_size) == checksum,
                "The received interpreter image/config differs before launch: " + path.name)
        row = {"bytes": info.st_size, "sha256": checksum}
        rows.append((path, stream, row))
        return stream

    try:
        for name in ("python.exe", "pythonw.exe"):
            base = "runtime/" + name
            redirector = "runtime/Lib/venv/scripts/nt/" + name
            require(base in manifest["files"] and redirector in manifest["files"],
                    "The original complete manifest lacks a stock interpreter image.")
            hold(bundle / base, manifest["files"][base], 16 * 1024**2)
            hold(bundle / redirector, manifest["files"][redirector], 16 * 1024**2)
            hold(bundle / ".venv/Scripts" / name, manifest["files"][redirector], 16 * 1024**2)
        cfg_path = bundle / ".venv/pyvenv.cfg"
        cfg_raw = ordinary_bytes(cfg_path, 8192)
        expected_venv_configuration(cfg_raw, bundle)
        cfg = hold(cfg_path, hashlib.sha256(cfg_raw).hexdigest(), 8192)
        require(cfg.read(len(cfg_raw) + 1) == cfg_raw, "The held original venv configuration changed.")
        yield {path.relative_to(bundle).as_posix(): row for path, _, row in rows}
    except BaseException as error:
        primary = error
    finally:
        try:
            for path, stream, row in rows:
                require(os.fstat(stream.fileno()).st_nlink == path.lstat().st_nlink == 1
                        and held_hash(stream, row["bytes"]) == row["sha256"],
                        "A held received interpreter input changed after its owned child.")
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note("Final received interpreter readback also failed: " + repr(error)[:2048])
        try:
            stack.close()
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note("Original received interpreter guards also failed: " + repr(error)[:2048])
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def run_received(commands, label, argv, project, context, *, timeout):
    # Commands.run returns only after the unchanged original stop_owned_process.
    with held_received_interpreters(project, context) as images:
        result = commands.run(label, argv, timeout=timeout)
        commands.report.setdefault("received_interpreter_launches", []).append(
            {"label": label, "images": images, "original_owned_family_settled": True})
        return result


def exact_copy(path, raw):
    require(not os.path.lexists(path), "A retained original must use a fresh path.")
    with path.open("xb", buffering=0) as stream:
        require(stream.write(raw) == len(raw), "The original receipt copy was incomplete.")
        stream.flush()
        os.fsync(stream.fileno())
    require(ordinary_bytes(path, 8 * 1024**2) == raw, "The original receipt copy changed.")


def publish_final(path, value, primary):
    try:
        write_json(path, value)
    except BaseException as error:
        if primary is None:
            raise
        primary.add_note("Final Hy-MT receipt retention also failed: " + repr(error)[:2048])
    return primary


def bundle_admission(project, work, *, expected_manifest=None, expected_plan=None):
    plan_raw = ordinary_bytes(work / "plan.json", 2 * 1024**2)
    plan = json.loads(plan_raw)
    require(expected_plan is not None and plan == expected_plan,
            "The same admitted Hy-MT plan must survive every received-core recheck.")
    bound = plan["received_core"]
    context = received_context(project, Path(bound["work"]), bound["plan_sha256"])
    _, publisher, core_plan, _, raw, _, _, _, proofs = context
    require(proofs == bound["proofs"] and plan["bundle"] == core_plan["bundle"]
            and plan["bundle_manifest_sha256"] == core_plan["bundle_manifest_sha256"]
            and (expected_manifest is None or expected_manifest == core_plan["bundle_manifest_sha256"]),
            "The original receiver, installed bundle or retained core proof changed.")
    return publisher._manifest(raw, CONFIG["source_commit"]), core_plan["bundle_manifest_sha256"]


def installed_proof(project, work, receiver_work, core_plan_sha256, observation):
    """Run only in the actual received environment; no new installation or socket."""
    require(observation in ("before", "after"), "Unknown fixed installed identity observation.")
    context = received_context(project, receiver_work, core_plan_sha256, controller_process=False)
    original, _, core_plan, _, _, native, _, _, proofs = context
    bundle = Path(core_plan["bundle"])
    require(Path(sys.executable).resolve(strict=True).is_relative_to(bundle / ".venv"),
            "The identity-only child must use the already received installed interpreter.")
    identity_path = CONTROL / "carr-library/scripts" / WRAPPER_NAME
    identity_raw = original.read_bound(identity_path)
    require(hashlib.sha256(identity_raw).hexdigest() == WRAPPER_SHA256,
            "The original installed-byte verifier changed.")
    identity = original.load_checked("_hymt_received_installed_identity",
        identity_path, CONTROL_PINS["carr-library/scripts/" + WRAPPER_NAME])

    @identity.installed_entrypoint
    def observe(_arguments):
        with identity.verified_reader(identity_path) as held:
            require(held.read(len(identity_raw) + 1) == identity_raw,
                    "The held installed identity verifier changed.")
            manifest, details = identity.installed_identity(
                bundle, project, CONFIG["source_commit"], CONFIG["source_tree"],
                core_plan["bundle_manifest_sha256"])
            require(details["python_files"] == INSTALLED_PYTHON_FILES
                    and details == native["installed_identity_after"]["identity"],
                    "The received installed bytes differ from the original completed core.")
            require(identity.installed_identity(bundle, project, CONFIG["source_commit"],
                    CONFIG["source_tree"], core_plan["bundle_manifest_sha256"]) == (manifest, details),
                    "The installed identity changed during the original verifier readback.")
            write_json(work / "evidence" / ("received-installed-" + observation + ".json"),
                {"schema": "resonance.received-hymt3-installed-identity/1", "status": "PASS",
                 "source_commit": CONFIG["source_commit"], "source_tree": CONFIG["source_tree"],
                 "bundle": str(bundle), "bundle_manifest_sha256": core_plan["bundle_manifest_sha256"],
                 "identity": details, "received_core_proofs": proofs,
                 "scope": "Original installed byte verifier; no install, socket or inference."})
        return 0

    return observe([])


def prepare(project, work, receiver_work, core_plan_sha256):
    require(sys.version_info[:3] == (3, 11, 9), "Use the selected actual Windows CPython3.11.9 controller.")
    volume = work_admission(work, existing=False)
    work.mkdir()
    evidence = work / "evidence"
    evidence.mkdir()
    admission = evidence / "admission"
    admission.mkdir()
    report = {"schema": "resonance.received-core-hymt3-preparation/1",
              "status": "FAIL", "scope": "same_received_already_installed_core",
              "application_commit": CONFIG["source_commit"], "application_tree": CONFIG["source_tree"],
              "control": controller_identity(), "host": {"python": sys.version, "executable": sys.executable},
              "volume_selection": volume, "models_executed": False,
              "application_builds": 0, "bundle_builds": 0, "additional_installations": 0}
    before, primary = None, None
    try:
        report["available_before_inputs"] = memory_capacity()
        report["affinity"] = affinity()
        context = received_context(project, receiver_work, core_plan_sha256)
        original, publisher, core_plan, before, manifest_raw, native, policy, raw, proofs = context
        bundle = Path(core_plan["bundle"])
        require(not work.is_relative_to(receiver_work) and not receiver_work.is_relative_to(work),
                "The new Hy-MT input area cannot overlap the original received core.")
        write_json(evidence / "source-before.json", before)
        for name, retained in zip(CORE_PROOF_NAMES,
                ("received-core-plan.json", "received-core-native.json", "received-core-policy.json")):
            exact_copy(evidence / retained, raw[name])
        commands = Commands(project, work, admission, report)
        run_received(commands, "received-installed-before", [
            bundle / ".venv/Scripts/python.exe", "-I", "-B", "-X", "utf8",
            Path(__file__).resolve(), "installed-proof", "--product", project, "--work", work,
            "--receiver-work", receiver_work, "--core-plan-sha256", core_plan_sha256,
            "--observation", "before"], project, context, timeout=120)
        installed = json.loads(ordinary_bytes(evidence / "received-installed-before.json", 2 * 1024**2))
        require(installed["status"] == "PASS"
                and installed["identity"] == native["installed_identity_after"]["identity"]
                and installed["received_core_proofs"] == proofs,
                "The current installed byte proof differs from the original completed core.")
        report["received_installed_before"] = installed
        lock, rows = exact_assets(project)
        available = shutil.disk_usage(work).free
        needed = sum(row["bytes"] for row in rows) + 12 * GIB
        report["asset_capacity"] = {"actual_free_bytes": available, "required_bytes": needed,
                                    "volume": work.anchor, **memory_capacity()}
        write_json(evidence / "capacity-before-originals.json", report["asset_capacity"])
        require(available >= needed, "Originals and unchanged 12 GiB preparation reserve need more disk.")
        assets = work / "assets"
        assets.mkdir()
        report["originals"] = {}
        # Small immutable originals precede the sole model, without executing any code.
        for row in sorted(rows, key=lambda item: item["bytes"]):
            require(shutil.disk_usage(work).free >= row["bytes"] + 12 * GIB,
                    "Actual remaining disk cannot retain the next original and preparation reserve.")
            if row["bytes"] > GIB:
                report["immediately_before_model"] = memory_capacity()
            report["originals"][row["filename"]] = acquire(
                row["url"], assets / row["filename"], maximum=row["bytes"],
                seconds=1800 if row["bytes"] > GIB else 600,
                expected_bytes=row["bytes"], expected_sha256=row["sha256"])
        report["original_readback"] = original_readback(work, rows)
        native = native_inventory(project, assets / lock["runtime"]["filename"], lock["runtime"])
        programs = [
            bundle / "runtime/python.exe", bundle / "runtime/pythonw.exe",
            bundle / ".venv/Scripts/python.exe", bundle / ".venv/Scripts/pythonw.exe",
            Path(sys.executable),
            Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe",
            Path(os.environ["SystemRoot"]) / "SysWOW64/WindowsPowerShell/v1.0/powershell.exe",
            *[work / "prepared" / name for name in native if name.casefold().endswith(".exe")]]
        plan = {"schema": "resonance.received-core-hymt3-plan/1",
                "application_commit": CONFIG["source_commit"], "application_tree": CONFIG["source_tree"],
                "control": report["control"], "work": str(work), "product": str(project),
                "bundle": str(bundle), "bundle_manifest_sha256": core_plan["bundle_manifest_sha256"],
                "received_core": {"work": str(receiver_work), "plan_sha256": core_plan_sha256,
                                  "proofs": proofs, "receiver_blob": RECEIVER_BLOB},
                "source_before_sha256": hashlib.sha256(ordinary_bytes(evidence / "source-before.json")).hexdigest(),
                "originals": rows, "native_files": native, "wrapper_sha256": WRAPPER_SHA256,
                "installed_before_sha256": hashlib.sha256(
                    ordinary_bytes(evidence / "received-installed-before.json")).hexdigest(),
                "firewall_programs": sorted({str(path.absolute()) for path in programs}, key=str.casefold)}
        require(len(plan["firewall_programs"]) == 29, "The original fixed29-program policy is required.")
        write_json(work / "plan.json", plan)
        report["plan_sha256"] = hashlib.sha256(ordinary_bytes(work / "plan.json")).hexdigest()
        report["bundle_manifest_sha256"] = plan["bundle_manifest_sha256"]
        report["received_core"] = plan["received_core"]
        report["remaining_capacity"] = {"actual_free_bytes": shutil.disk_usage(work).free, **memory_capacity()}
        require(report["remaining_capacity"]["actual_free_bytes"] >= 12 * GIB,
                "The unchanged shipped setup needs its full remaining preparation reserve.")
        require(received_context(project, receiver_work, core_plan_sha256)[-1] == proofs,
                "Original received-core authority changed while acquiring only the Hy-MT inputs.")
        bundle_admission(project, work, expected_manifest=plan["bundle_manifest_sha256"], expected_plan=plan)
        report["status"] = "PREPARED_FOR_SAME_RECEIVED_INSTALLATION"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        if before is not None:
            try:
                require_source_unchanged(project, before, evidence / "source-after-build.json")
                report["source_after_equal"] = True
            except BaseException as error:
                report["source_after_equal"] = False
                report["status"] = "FAIL"
                if primary is None:
                    primary = error
                else:
                    primary.add_note("Final same-source readback also failed: " + repr(error)[:2048])
        primary = publish_final(evidence / "preparation.json", report, primary)
    if primary is not None:
        raise primary
    return {"status": report["status"], "work": str(work), "plan_sha256": report["plan_sha256"]}


def read_plan(project, work, expected_sha):
    work_admission(work, existing=True)
    raw = ordinary_bytes(work / "plan.json", 2 * 1024**2)
    require(hashlib.sha256(raw).hexdigest() == expected_sha, "Exact prepared plan required.")
    plan = json.loads(raw)
    require(plan["schema"] == "resonance.received-core-hymt3-plan/1"
            and plan["application_commit"] == CONFIG["source_commit"]
            and plan["application_tree"] == CONFIG["source_tree"]
            and plan["product"] == str(project) and plan["work"] == str(work)
            and plan["control"] == controller_identity()
            and plan["wrapper_sha256"] == WRAPPER_SHA256,
            "Prepared source/control/path identity changed.")
    core = plan["received_core"]
    require(type(core) is dict and set(core) == {"work", "plan_sha256", "proofs", "receiver_blob"}
            and core["receiver_blob"] == RECEIVER_BLOB
            and re.fullmatch(r"[0-9a-f]{64}", core["plan_sha256"]),
            "The exact original received-core authority is required.")
    for name, retained in zip(CORE_PROOF_NAMES,
            ("received-core-plan.json", "received-core-native.json", "received-core-policy.json")):
        original = ordinary_bytes(work / "evidence" / retained, 2 * 1024**2)
        require(core["proofs"][name] == {"bytes": len(original), "sha256": hashlib.sha256(original).hexdigest()},
                "A retained original core authority record changed.")
    raw_before = ordinary_bytes(work / "evidence/source-before.json", 4 * 1024**2)
    require(hashlib.sha256(raw_before).hexdigest() == plan["source_before_sha256"],
            "Original source receipt changed.")
    installed = ordinary_bytes(work / "evidence/received-installed-before.json", 2 * 1024**2)
    require(hashlib.sha256(installed).hexdigest() == plan["installed_before_sha256"],
            "The original actual installed-byte observation changed.")
    bundle_admission(project, work, expected_manifest=plan["bundle_manifest_sha256"], expected_plan=plan)
    return plan, json.loads(raw_before)


SOCKET_CODE = "import json, socket\nvalue = socket.socket()\nvalue.settimeout(3)\ntry:\n    value.connect((\"1.1.1.1\", 443))\nexcept OSError as error:\n    result = {\"external_socket\": \"DENIED\", \"errno\": error.errno, \"winerror\": getattr(error, \"winerror\", None)}\n    print(json.dumps(result, ensure_ascii=True), flush=True)\n    if result[\"winerror\"] != 10013:\n        raise SystemExit(\"The socket did not fail with Windows access denied.\")\nelse:\n    raise SystemExit(\"An external socket succeeded despite the required firewall.\")\nfinally:\n    value.close()\n"
INSTALLED_SOCKET_CODE = "import hashlib, pathlib, sys, types\npath = pathlib.Path(sys.argv[1])\nraw = path.read_bytes()\nif hashlib.sha256(raw).hexdigest() != \"ff3ae2c2ed27ef9e162388c8ed4be9f351f9cbb8776a8c35b0339060722a9287\":\n    raise SystemExit(\"The exact public installed verifier changed.\")\nidentity = types.ModuleType(\"canonical_hymt_socket_identity\")\nidentity.__file__ = str(path)\nexec(compile(raw, str(path), \"exec\"), identity.__dict__)\nbundle, product = pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])\ncommit, tree, manifest_sha = sys.argv[4:7]\n@identity.installed_entrypoint\ndef observe(_arguments):\n    with identity.verified_reader(path) as held:\n        if held.read(len(raw) + 1) != raw:\n            raise SystemExit(\"The held public verifier changed.\")\n        before = identity.installed_identity(bundle, product, commit, tree, manifest_sha)\n        exec(\"import json, socket\\nvalue = socket.socket()\\nvalue.settimeout(3)\\ntry:\\n    value.connect((\\\"1.1.1.1\\\", 443))\\nexcept OSError as error:\\n    result = {\\\"external_socket\\\": \\\"DENIED\\\", \\\"errno\\\": error.errno, \\\"winerror\\\": getattr(error, \\\"winerror\\\", None)}\\n    print(json.dumps(result, ensure_ascii=True), flush=True)\\n    if result[\\\"winerror\\\"] != 10013:\\n        raise SystemExit(\\\"The socket did not fail with Windows access denied.\\\")\\nelse:\\n    raise SystemExit(\\\"An external socket succeeded despite the required firewall.\\\")\\nfinally:\\n    value.close()\\n\", {\"__name__\": \"actual_external_socket\"})\n        if identity.installed_identity(bundle, product, commit, tree, manifest_sha) != before:\n            raise SystemExit(\"The installed socket interpreter identity changed.\")\n    return 0\nraise SystemExit(observe())\n"


def execute(project, work, expected_sha):
    require(sys.version_info[:3] == (3, 11, 9), "Use the bounded actual host controller.")
    require(os.environ.get("HYMT_OFFLINE_ENFORCED") == expected_sha,
            "The exact outer firewall admission must precede installed execution.")
    plan, before = read_plan(project, work, expected_sha)
    evidence = work / "evidence"
    execution = evidence / "execution"
    execution.mkdir()
    report = {"schema": "resonance.received-core-hymt3-workstation/1",
              "status": "FAIL", "scope": "same_received_core_installed_native_gui",
              "application_commit": CONFIG["source_commit"], "application_tree": CONFIG["source_tree"],
              "private_zip_receiving": "NOT_RUN", "new_linguistic_quality_review": "NOT_RUN",
              "setup_console_keyboard": "NOT_RUN", "nvda_physical": "NOT_RUN",
              "wrapper_sha256": WRAPPER_SHA256, "workstation_sha256": WORKSTATION_SHA256,
              "model_corpus64_or96_repeated": False, "prior_backend_45_posts_repeated": False,
              "bundle_manifest_sha256": plan["bundle_manifest_sha256"],
              "additional_installations": 0, "received_core": plan["received_core"]}
    primary, deadline = None, time.monotonic() + 135 * 60
    try:
        report["affinity"] = affinity()
        commands = Commands(project, work, execution, report)
        context = received_context(project, Path(plan["received_core"]["work"]),
                                   plan["received_core"]["plan_sha256"])
        report["originals_before"] = original_readback(work, plan["originals"])
        def run(label, argv, allowance):
            remaining = deadline - time.monotonic() - 60
            require(remaining > 0, "The complete installed qualification deadline expired.")
            return run_received(commands, label, argv, project, context,
                                timeout=min(allowance, remaining))
        bundle = Path(plan["bundle"])
        bootstrap, installed = bundle / "runtime/python.exe", bundle / ".venv/Scripts/python.exe"
        require((bundle / ".venv").is_dir(), "Use the original received installation without rebuilding.")
        require((bundle / ".venv/.installation-complete").is_file(),
                "The unchanged installer did not complete its native checks and self-test.")
        wrapper = CONTROL / "carr-library/scripts" / WRAPPER_NAME
        common = ["--bundle", bundle, "--product", project,
                  "--source-commit", CONFIG["source_commit"], "--source-tree", CONFIG["source_tree"],
                  "--bundle-manifest-sha256", plan["bundle_manifest_sha256"]]
        report["capacity_before_prepare"] = {"actual_free_bytes": shutil.disk_usage(work).free,
                                            **memory_capacity()}
        require(report["capacity_before_prepare"]["actual_free_bytes"] >= 12 * GIB,
                "The exact shipped preparation reserve is unavailable.")
        run("actual-shipped-prepare", [installed, "-I", "-B", "-X", "utf8", wrapper, "prepare", *common,
            "--probe-sha256", WRAPPER_SHA256, "--evidence", evidence / "prepare", "--assets", work / "assets",
            "--output", work / "prepared", "--accept-licenses"], 900)
        prepare_report = json.loads(ordinary_bytes(evidence / "prepare/acceptance.json", 8 * 1024**2))
        require(prepare_report["status"] == "PASS"
                and prepare_report["source_commit"] == CONFIG["source_commit"]
                and prepare_report["source_tree"] == CONFIG["source_tree"]
                and prepare_report["source_after_equal"] is True
                and prepare_report["installed"]["python_files"] == INSTALLED_PYTHON_FILES,
                "The actual installed helper/source preparation proof is incomplete.")
        prepared = work / "prepared"
        for name, pin in plan["native_files"].items():
            actual = stream_hash(prepared / name, maximum=pin["bytes"], deadline=time.monotonic() + 120)
            require(actual == pin, "Prepared native bytes differ from the original archive.")
        bundle_admission(project, work, expected_manifest=plan["bundle_manifest_sha256"], expected_plan=plan)
        report["external_sockets"] = []
        socket_commands = (
            ("bootstrap", bootstrap, [bootstrap, "-I", "-S", "-B", "-X", "utf8", "-c", SOCKET_CODE]),
            ("installed", installed, [installed, "-I", "-B", "-X", "utf8", "-c", INSTALLED_SOCKET_CODE,
                wrapper, bundle, project, CONFIG["source_commit"], CONFIG["source_tree"], plan["bundle_manifest_sha256"]]))
        for role, program, argv in socket_commands:
            raw = run(role + "-external-socket", argv, 30)
            observed = json.loads(raw)
            require(set(observed) == {"external_socket", "errno", "winerror"}
                    and observed["external_socket"] == "DENIED" and observed["winerror"] == 10013,
                    "Actual external denial must be Windows access denied, not a timeout.")
            report["external_sockets"].append({"role": role, "program": str(program), "observation": observed})
        report["capacity_before_runtime"] = memory_capacity()
        gui = CONTROL / "carr-library/scripts" / WORKSTATION_NAME
        run("actual-installed-workstation", [installed, "-I", "-B", "-X", "utf8", gui, *common,
            "--probe-sha256", WORKSTATION_SHA256, "--support", CONTROL / "carr-library/scripts",
            "--evidence", evidence / "workstation", "--manifest", prepared / "local-translator-runtime.json",
            "--allow-loopback"], 3600)
        actual = json.loads(ordinary_bytes(evidence / "workstation/qualification.json", 4 * 1024**2))
        require(actual["schema"] == "resonance.installed-hymt3-native-workstation/1"
                and actual["status"] == "PASS" and actual["source_commit"] == CONFIG["source_commit"]
                and actual["source_tree"] == CONFIG["source_tree"]
                and actual["held_contexts_exited"] is True and actual["source_and_installed_after_equal"] is True
                and actual["installed"]["python_files"] == INSTALLED_PYTHON_FILES
                and set(actual["locales"]) == {"en", "uk"}
                and actual["prior_45_post_backend_repeated"] is False
                and actual["corpus64_or96_repeated"] is False
                and actual["native_or_product_authority_modified"] is False,
                "The actual held installed GUI proof is incomplete.")
        reports = {}
        for locale in ("en", "uk"):
            row = actual["locales"][locale]
            require(row["status"] == row["cleanup"] == "PASS"
                    and row["source_immutable"] is True and row["posts"] == 2 and row["gets"] == 1
                    and row["native_after_stop"]["stopped"] is True
                    and len(row["native_owners"]) == 1 and row["native_owners"][0]["family_quiescent"] is True
                    and row["completed_job"]["schema"] == "carr-translation-job/6"
                    and row["completed_job"]["status"] == "complete"
                    and row["cancelled_job"]["status"] == "attention" and row["cancelled_job"]["pending"] is not None
                    and not row["cancelled_job"]["receipts"] and len(row["export"]["files"]) == 6,
                    "A native locale lost its approved task, export, pending-cancel or owned-close proof.")
            directory = evidence / "workstation" / locale / "native-observer"
            index = json.loads(ordinary_bytes(directory / "index.json", 2 * 1024**2))
            require(index["status"] == "OBSERVED" and not index["errors"] and index["application_posts"] == 2
                    and index["inference_results_changed"] is False and index["retries_added"] is False
                    and index["timeouts_or_native_guards_changed"] is False,
                    "The original observer did not retain the unchanged two real POSTs.")
            require(0 < len(index["files"]) <= 416, "Original observer file inventory is invalid.")
            for name, pin in index["files"].items():
                require(Path(name).name == name and pin["file"] == name and 0 <= pin["bytes"] <= 2 * 1024**2,
                        "An original raw observation escaped its fixed bounds.")
                raw = ordinary_bytes(directory / name, 2 * 1024**2)
                require(len(raw) == pin["bytes"] and hashlib.sha256(raw).hexdigest() == pin["sha256"],
                        "The original held application/native observation changed.")
            require(index["files"]["application-001.response.json"]["sha256"] == row["responses"][0][0],
                    "The native GUI derivative does not match the retained raw application response.")
            reports[locale] = {"status": "PASS", "posts": row["posts"], "gets": row["gets"],
                "checks": row["checks"], "providers": row["providers"], "export": row["export"],
                "source_immutable": True, "owned_cleanup": row["cleanup"], "observer_index": index}
        run("received-installed-after", [installed, "-I", "-B", "-X", "utf8",
            Path(__file__).resolve(), "installed-proof", "--product", project, "--work", work,
            "--receiver-work", plan["received_core"]["work"],
            "--core-plan-sha256", plan["received_core"]["plan_sha256"],
            "--observation", "after"], 120)
        identity_before = ordinary_bytes(evidence / "received-installed-before.json", 2 * 1024**2)
        identity_after = ordinary_bytes(evidence / "received-installed-after.json", 2 * 1024**2)
        require(identity_after == identity_before,
                "The original received installed byte proof changed during the real workstation.")
        report["received_installed_after_equal"] = True
        report["installed_python_files"] = INSTALLED_PYTHON_FILES
        report["locales"] = reports
        report["capacity_after_runtime"] = memory_capacity(enforce=False)
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        try:
            report["originals_after"] = original_readback(work, plan["originals"])
            require(report["originals_after"] == report.get("originals_before"),
                    "Original public inputs changed after installed execution.")
            bundle_admission(project, work, expected_manifest=plan["bundle_manifest_sha256"], expected_plan=plan)
            require_source_unchanged(project, before, evidence / "source-after.json")
            require(controller_identity() == plan["control"], "The exact qualification controls changed.")
            report.update(source_after_equal=True, bundle_after_equal=True, original_inputs_after_equal=True)
        except BaseException as error:
            report["status"] = "FAIL"
            report["readback_error"] = type(error).__name__ + ": " + str(error)[:2000]
            if primary is None:
                primary = error
            else:
                primary.add_note("Final source/installation/input readback: " + repr(error)[:2048])
        primary = publish_final(evidence / "acceptance.json", report, primary)
    if primary is not None:
        raise primary
    return {key: report[key] for key in ("status", "scope", "application_commit", "installed_python_files")}


def retain(project, work):
    """Select original public diagnostic text, never library databases or payloads."""
    import base64
    work_admission(work, existing=True)
    source = plain_directory(work / "evidence")
    target = work / "retained-text"
    require(not os.path.lexists(target), "Never replace an earlier retained-text directory.")
    target.mkdir(mode=0o700)
    selected = []
    def add(path, relative):
        if not os.path.lexists(path):
            return
        require(not Path(relative).is_absolute() and ".." not in Path(relative).parts
                and "\\" not in relative, "Retained text escaped its relative output namespace.")
        plain_directory(path.parent)
        selected.append((path, relative))
    for name in ("preparation.json", "source-before.json", "source-after-build.json",
                 "capacity-before-originals.json", "prerequisite-attempt.json", "prerequisite.json",
                 "source-after-prerequisite.json", "acceptance.json", "source-after.json",
                 "firewall-owned-request.json", "firewall-before.json", "firewall-final.json",
                 "firewall-cleanup.json", "firewall-always-cleanup.json", "workstation-controller.txt",
                 "received-core-plan.json", "received-core-native.json", "received-core-policy.json",
                 "received-installed-before.json", "received-installed-after.json"):
        add(source / name, name)
    add(work / "plan.json", "plan.json")
    for directory, labels in (("admission", ("received-installed-before",)),
            ("execution", ("actual-shipped-prepare", "bootstrap-external-socket",
                            "installed-external-socket", "actual-installed-workstation", "received-installed-after"))):
        add(source / directory / "commands.json", directory + "/commands.json")
        for label in labels:
            for suffix in (".stdout.txt", ".stderr.txt"):
                add(source / directory / (label + suffix), directory + "/" + label + suffix)
    add(source / "prepare/acceptance.json", "prepare/acceptance.json")
    add(source / "workstation/qualification.json", "workstation/qualification.json")
    for locale in ("en", "uk"):
        root = source / "workstation" / locale
        for number in range(24):
            name = "providers-%02d.json" % number
            add(root / name, "workstation/" + locale + "/" + name)
        observer = root / "native-observer"
        if observer.exists():
            plain_directory(observer)
            for path in sorted(observer.iterdir()):
                name = path.name
                fixed = name in ("index.json", "events.log", "native-stdout.json",
                                 "native-stderr.json", "partial-application.json")
                match = re.fullmatch(r"(application|native)-([0-9]{3})\.(request\.json|response\.json|error\.txt)", name)
                require(fixed or (match is not None and 1 <= int(match[2]) <= (50 if match[1] == "application" else 152)),
                        "An unexpected observation file cannot be retained.")
                add(path, "workstation/" + locale + "/native-observer/" + name)
        exports = root / "exports"
        if exports.exists():
            plain_directory(exports)
            add(exports / "owned-parent.txt", "workstation/" + locale + "/exports/owned-parent.txt")
            children = [p for p in exports.iterdir() if p.name != "owned-parent.txt"]
            require(len(children) <= 1, "The tiny native export has more than one output folder.")
            for folder in children:
                plain_directory(folder)
                allowed = {"bilingual.txt", "original.txt", "structured-bilingual.html",
                           "structured-translation.json", "translated.txt", "translation.narration.json",
                           "translation-provenance.json"}
                for path in folder.iterdir():
                    require(path.name in allowed, "An unexpected derivative cannot be retained.")
                    add(path, "workstation/" + locale + "/exports/" + folder.name + "/" + path.name)
    source_records = CONTROL.parent / "canonical-hymt-source"
    for name in ("source-before.json", "dependencies.json", "source-contracts.txt",
                 "source-after.json", "qualification.json"):
        add(source_records / name, "source-contracts/" + name)
    require(0 < len(selected) <= 480 and len({name.casefold() for _, name in selected}) == len(selected),
            "The retained text inventory is empty, ambiguous or oversized.")
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)
    rows, held_rows, total, output_total, display_total = {}, [], 0, 0, 0
    inline = {"acceptance.json", "preparation.json", "prerequisite.json",
              "firewall-final.json", "firewall-cleanup.json", "firewall-always-cleanup.json",
              "workstation/qualification.json", "source-contracts/source-contracts.txt",
              "source-contracts/qualification.json", "execution/actual-installed-workstation.stdout.txt",
              "execution/actual-installed-workstation.stderr.txt"}
    with ExitStack() as held:
        for path, relative in selected:
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and not getattr(info, "st_file_attributes", 0) & 0x400
                    and 0 <= info.st_size <= 16 * 1024**2, "Expected original bounded ordinary diagnostic text.")
            stream = held.enter_context(path.open("rb", buffering=0))
            require(identity(os.fstat(stream.fileno())) == identity(info), "Original text changed before holding.")
            raw = stream.read(info.st_size + 1)
            require(len(raw) == info.st_size and identity(os.fstat(stream.fileno())) == identity(info)
                    and identity(path.lstat()) == identity(info), "Original text changed during read.")
            total += len(raw)
            require(total <= 64 * 1024**2, "Original diagnostic text exceeds its fixed complete bound.")
            checksum = hashlib.sha256(raw).hexdigest()
            held_rows.append((path, stream, info, checksum))
            try:
                text = raw.decode("utf-8", errors="strict")
                encoded, suffix, representation = raw, "", "EXACT_UTF8_ORIGINAL"
            except UnicodeError:
                encoded = (json.dumps({"original_file": relative, "bytes": len(raw), "sha256": checksum,
                    "encoding": "EXACT_RAW_BASE64", "base64": base64.b64encode(raw).decode("ascii")},
                    ensure_ascii=True, sort_keys=True) + "\n").encode("utf-8")
                text, suffix, representation = None, ".raw.json", "EXACT_RAW_BASE64"
            output = target.joinpath(*PurePosixPath(relative + suffix).parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as retained:
                retained.write(encoded)
            output_total += len(encoded)
            require(output_total <= 64 * 1024**2, "Encoded retained text exceeds its fixed archive bound.")
            rows[relative] = {"original_bytes": len(raw), "original_sha256": checksum,
                "file": output.relative_to(target).as_posix(), "bytes": len(encoded),
                "sha256": hashlib.sha256(encoded).hexdigest(), "representation": representation}
            if relative in inline:
                shown = raw if len(raw) <= 256 * 1024 else raw[-32768:]
                display_total += len(shown)
                require(display_total <= 2 * 1024**2, "Bounded inline diagnostics exceeded their fixed total.")
                try:
                    display, encoding = shown.decode("utf-8"), "UTF8"
                except UnicodeError:
                    display, encoding = base64.b64encode(shown).decode("ascii"), "EXACT_RAW_BASE64"
                chunks = [display[i:i + 8192] for i in range(0, len(display), 8192)] or [""]
                print(json.dumps({"workstation_original_record": relative, "bytes": len(raw), "sha256": checksum,
                    "selected_bytes": len(shown), "complete": len(shown) == len(raw),
                    "representation": encoding, "parts": len(chunks)}, ensure_ascii=True), flush=True)
                for number, chunk in enumerate(chunks):
                    print(json.dumps({"workstation_original_record": relative, "part": number,
                                      "data": chunk}, ensure_ascii=True), flush=True)
        # Fresh reads from the same unbuffered held descriptors precede any artifact eligibility.
        for path, stream, before, expected in held_rows:
            stream.seek(0)
            actual, size = hashlib.sha256(), 0
            while block := stream.read(1024**2):
                size += len(block)
                require(size <= before.st_size, "A held original diagnostic grew.")
                actual.update(block)
            require(size == before.st_size and actual.hexdigest() == expected
                    and identity(os.fstat(stream.fileno())) == identity(before)
                    and identity(path.lstat()) == identity(before), "A held original diagnostic changed after copying.")
        for row in rows.values():
            raw = ordinary_bytes(target / row["file"], 32 * 1024**2)
            require(len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"],
                    "The retained diagnostic copy changed.")
    receipt = {"schema": "resonance.public-canonical-hymt-workstation-text/1",
        "status": "RETAINED_TEXT_ONLY", "source_commit": CONFIG["source_commit"],
        "source_tree": CONFIG["source_tree"], "workflow_commit": os.environ.get("GITHUB_SHA"),
        "files": rows, "original_bytes": total, "retained_bytes": output_total,
        "model_native_payloads": "NOT_SELECTED", "library_databases": "NOT_SELECTED",
        "qualification_inferred_from_retention": False}
    write_json(target / "text-retention.json", receipt)
    return {"status": "RETAINED_TEXT_ONLY", "path": str(target), "files": len(rows), "bytes": output_total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("choose-work", "prepare", "installed-proof", "execute", "retain"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--receiver-work", type=Path)
    parser.add_argument("--core-plan-sha256")
    parser.add_argument("--observation", choices=("before", "after"))
    args = parser.parse_args()
    product = plain_directory(args.product)
    controller_identity()
    if args.mode == "choose-work":
        work, volume = allowed_work()
        print(json.dumps({"work": str(work), "volume": volume}, ensure_ascii=True), flush=True)
        return 0
    require(args.work is not None, "An exact owned work path is required.")
    work = args.work.absolute()
    if args.mode in ("prepare", "installed-proof"):
        require(args.receiver_work is not None
                and re.fullmatch(r"[0-9a-f]{64}", args.core_plan_sha256 or ""),
                "Bind the actual same-run core before any model acquisition or execution.")
        core_work = plain_directory(args.receiver_work)
        if args.mode == "installed-proof":
            work_admission(work, existing=True)
            return installed_proof(product, work, core_work, args.core_plan_sha256, args.observation)
        result = prepare(product, work, core_work, args.core_plan_sha256)
    elif args.mode == "retain":
        result = retain(product, work)
    else:
        require(re.fullmatch(r"[0-9a-f]{64}", args.plan_sha256 or ""), "An exact prepared plan hash is required.")
        result = execute(product, work, args.plan_sha256)
    print("HYMT_RECEIVED_RESULT " + json.dumps(result, ensure_ascii=True, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
