"""Read the current Windows host C++ prerequisite; never prepare or install it."""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time
import types
import urllib.error
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
BRANCH = "verification/current-windows-host-cpp-20261205"
WORKFLOW = ".github/workflows/current-windows-host-cpp.yml"
JOB = "Windows 2022 / observe existing C++ prerequisite"
HELPER = "carr-library/packaging/setup_local_native.py"
HELPER_BLOB = "23e320e961667c60231eb340ca7185dce556eedf"
HELPER_SHA256 = "04977a5b914b568c8a038b7200a8c5ddf24b5ea2205ff44d879fbfb30b8241cf"
REGISTRY = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
DLLS = ("msvcp140.dll", "msvcp140_1.dll")
MAX_TEXT = 65536
SECONDS = 120
START = time.monotonic()


def check():
    remaining = SECONDS - (time.monotonic() - START)
    if remaining <= 0:
        raise TimeoutError("The read-only host observation exceeded 120 seconds.")
    return min(15, remaining)


def fingerprint(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}


def error_value(error):
    return {"type": type(error).__name__, "message": str(error)[:2048]}


def source(path):
    check()
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_size > 256 * 1024:
        raise ValueError("Expected a bounded ordinary source file.")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(256 * 1024 + 1)
        after = os.fstat(stream.fileno())
    identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_mode)
    if not (identity(before) == identity(opened) == identity(after) == identity(path.lstat())) or len(raw) != before.st_size:
        raise ValueError("Source changed during observation.")
    check()
    return raw


def git(root, *arguments):
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=NUL",
                             "-C", str(root), *arguments], env=environment, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=check(), check=True)
    check()
    if len(result.stdout) > MAX_TEXT or len(result.stderr) > MAX_TEXT:
        raise ValueError("Git identity output exceeded its bound.")
    return result.stdout.decode("utf-8").strip()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, request, response, code, message, headers):
        return response
    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def api(relative, token):
    url = "https://api.github.com/repos/" + REPOSITORY + relative
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json", "Accept-Encoding": "identity",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Resonance-read-only-host-prerequisite"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    response, first, raw = None, None, None
    try:
        try:
            response = opener.open(request, timeout=check())
        except urllib.error.HTTPError as error:
            response = error
            raise
        if response.status != 200 or response.geturl() != url:
            raise ValueError("Unexpected read-only metadata response.")
        raw = response.read(MAX_TEXT + 1)
        check()
        if len(raw) > MAX_TEXT:
            raise ValueError("Metadata exceeded its fixed text bound.")
    except BaseException as error:
        first = error
    finally:
        if response is not None:
            try:
                response.close()
            except BaseException as error:
                if first is None:
                    first = error
        try:
            check()
        except BaseException as error:
            if first is None:
                first = error
    if first is not None:
        raise first
    return json.loads(raw), fingerprint(raw)


def observe(call):
    try:
        check()
        value = call()
        check()
        return {"status": "OBSERVED", "value": value}
    except Exception as error:
        return {"status": "ERROR", "error": error_value(error)}


def registry_rows():
    import winreg
    rows = []
    for name, view in (("32", winreg.KEY_WOW64_32KEY), ("64", winreg.KEY_WOW64_64KEY)):
        def read():
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY, 0, winreg.KEY_READ | view) as key:
                values = {}
                for field in ("Installed", "Major", "Minor", "Bld", "Rbld", "Version"):
                    try:
                        value, kind = winreg.QueryValueEx(key, field)
                        values[field] = {"value": value, "registry_type": kind}
                    except OSError as error:
                        values[field] = {"error": error_value(error)}
                return values
        rows.append({"hive": "HKEY_LOCAL_MACHINE", "key": REGISTRY, "view": name, **observe(read)})
    return rows


def system_directory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buffer.value)


def file_version(path, system):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Expected an ordinary System32 DLL.")
    library = ctypes.WinDLL(str(system / "version.dll"), winmode=0x00000800, use_last_error=True)
    library.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    library.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    library.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    library.GetFileVersionInfoW.restype = wintypes.BOOL
    library.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT)]
    library.VerQueryValueW.restype = wintypes.BOOL
    size = library.GetFileVersionInfoSizeW(str(path), None)
    if not 0 < size <= 1024 * 1024:
        raise ValueError("No bounded version resource.")
    buffer = ctypes.create_string_buffer(size)
    if not library.GetFileVersionInfoW(str(path), 0, size, buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    pointer, length = wintypes.LPVOID(), wintypes.UINT()
    if not library.VerQueryValueW(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)) or length.value < 52:
        raise ValueError("No complete fixed version resource.")
    values = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
    if values[0] != 0xFEEF04BD:
        raise ValueError("Invalid fixed version resource.")
    return {"version": [values[2] >> 16, values[2] & 65535, values[3] >> 16, values[3] & 65535],
            "bytes": info.st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (os.environ.get("GITHUB_REPOSITORY") != REPOSITORY or os.environ.get("GITHUB_EVENT_NAME") != "push"
            or os.environ.get("GITHUB_REF") != "refs/heads/" + BRANCH
            or os.environ.get("RUNNER_OS") != "Windows" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or sys.version_info[:3] != (3, 11, 18)):
        raise ValueError("This observation requires its exact public Windows job.")
    root = Path(__file__).absolute().parents[2]
    paths = (Path(__file__).absolute(), root / HELPER, root / WORKFLOW)
    before = {str(path.relative_to(root)).replace("\\", "/"): fingerprint(source(path)) for path in paths}
    helper_raw = source(root / HELPER)
    if fingerprint(helper_raw) != {"bytes": 26235, "sha256": HELPER_SHA256, "git_blob": HELPER_BLOB}:
        raise ValueError("The existing c3 helper changed.")
    head, tree = git(root, "rev-parse", "HEAD"), git(root, "rev-parse", "HEAD^{tree}")
    if head != os.environ.get("GITHUB_SHA") or git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("The diagnostic checkout is not the genuine clean control.")
    run_id, attempt = os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", "")
    if not re.fullmatch(r"[1-9][0-9]*", run_id) or not re.fullmatch(r"[1-9][0-9]*", attempt):
        raise ValueError("Missing actual run identity.")
    token = os.environ.pop("HOST_OBSERVATION_GITHUB_TOKEN", "")
    if not token:
        raise ValueError("Read-only metadata token was not supplied.")
    route = "/actions/runs/" + run_id + "/attempts/" + attempt
    run, run_fp = api(route, token)
    jobs, jobs_fp = api(route + "/jobs?per_page=100", token)
    del token
    rows = jobs.get("jobs", [])
    if (run.get("id") != int(run_id) or run.get("run_attempt") != int(attempt)
            or run.get("head_sha") != head or run.get("head_branch") != BRANCH or run.get("event") != "push"
            or run.get("path") != WORKFLOW or jobs.get("total_count") != 1 or len(rows) != 1):
        raise ValueError("Actual run/job metadata does not match the observation.")
    job = rows[0]
    if (job.get("name") != JOB or job.get("head_sha") != head or job.get("run_id") != int(run_id)
            or job.get("run_attempt") != int(attempt) or type(job.get("runner_id")) is not int or job["runner_id"] <= 0
            or job.get("runner_name") != os.environ.get("RUNNER_NAME") or "windows-2022" not in job.get("labels", [])):
        raise ValueError("The assigned runner differs from this actual process.")
    helper = types.ModuleType("reviewed_read_only_cpp_helper")
    helper.__file__ = str(root / HELPER)
    exec(compile(helper_raw, helper.__file__, "exec"), helper.__dict__)
    calls = {name: observe(getattr(helper, name)) for name in ("_windows", "_installed_version", "_native_check")}
    registry = registry_rows()
    system = observe(lambda: str(system_directory()))
    dlls = []
    if system["status"] == "OBSERVED":
        directory = Path(system["value"])
        dlls = [{"path": str(directory / name), **observe(lambda name=name: file_version(directory / name, directory))} for name in DLLS]
    after = {str(path.relative_to(root)).replace("\\", "/"): fingerprint(source(path)) for path in paths}
    if before != after or git(root, "rev-parse", "HEAD") != head or git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Source changed during host observation.")
    present = (calls["_windows"]["status"] == "OBSERVED"
               and calls["_native_check"]["status"] == "OBSERVED"
               and calls["_native_check"]["value"].get("status") == "PASS")
    value = {"schema": "resonance-windows-host-cpp-observation/1",
        "status": "HOST_PREREQUISITE_PRESENT" if present else "NOT_READY",
        "scope": "THIS_OBSERVED_PUBLIC_WINDOWS_RUNNER_ONLY", "product_acceptance": "NOT_ASSESSED",
        "installation": "NOT_REQUESTED", "download": "NOT_REQUESTED", "required_version": list(helper.VERSION),
        "observed_at": datetime.now(timezone.utc).isoformat(), "python": sys.version, "machine": platform.machine(),
        "control": {"commit": head, "tree": tree, "workflow": WORKFLOW},
        "actual_run": {key: run.get(key) for key in ("id", "run_attempt", "head_sha", "head_branch", "event", "path", "status", "conclusion")},
        "actual_job": {key: job.get(key) for key in ("id", "run_id", "run_attempt", "head_sha", "name", "runner_id", "runner_name", "labels", "status", "conclusion", "started_at")},
        "api_original_fingerprints": {"run": run_fp, "jobs": jobs_fp}, "helper_calls": calls,
        "independent_read_only_registry": registry, "independent_read_only_system_directory": system,
        "independent_read_only_system_libraries": dlls, "source_before": before, "source_after": after}
    check()
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) > MAX_TEXT:
        raise ValueError("Observation exceeds the fixed text bound.")
    with args.output.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    check()
    pieces = [raw[offset:offset + 6144] for offset in range(0, len(raw), 6144)]
    for index, piece in enumerate(pieces):
        print("HOST_CPP_OBSERVATION_CHUNK " + json.dumps({"index": index, "chunks": len(pieces),
            "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "data": base64.b64encode(piece).decode("ascii")}, separators=(",", ":")), flush=True)
        check()
    print("HOST_CPP_OBSERVATION_COMPLETE " + value["status"], flush=True)
    check()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
