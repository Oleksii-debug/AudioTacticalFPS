"""Qualify translator, CPU voice setup and existing integration in source/installed modes.

This is a bounded core-dependency qualification controller, not a desktop,
installer, model, external FFmpeg, listening or full-profile acceptance claim.
All subprocesses after source admission reuse the product's native family owner.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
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
import tomllib

CONFIG = json.loads(r'''{
  "source_commit": "5c855dcea6b536aba860f6406bc1a40c2091b66a",
  "source_tree": "d66875c0eb761bd78e2ccbdb79e16acde2b7f5d0",
  "required": {
    "carr-library/packaging/SetupLocalTranslator.cmd": "8f058527087fc73a0662f7a4d9f8489378ff59be",
    "carr-library/packaging/StartLocalTranslator.cmd": "9fd67a9a70353f7e6bbc47697fc52bc54d85a4d3",
    "carr-library/src/carr_library/installed_setup.py": "b47167f2a0e2885e47852a4c5a91d52645a41c1d",
    "carr-library/src/carr_library/ui/engine_settings.py": "883e7d4064d775bdc7fedec18c2790cf556d3957",
    "carr-library/src/carr_library/ui/engine_settings_labels.py": "0b9d78831fb49c28c814d2e3fc30a1bb5ca63608",
    "carr-library/src/carr_library/ui/menu_localization.py": "d7629339426ef3ae5ec6291d1673db5972dc82f4",
    "carr-library/packaging/build_windows_bundle.py": "eada9b0ab42a23536e718f43d3b6e5a1cad14cdb",
    "carr-library/tests/test_installed_setup.py": "d78d63d155fdd802a75675d3daa6e7b6f547dd01",
    "carr-library/tests/ui/test_engine_settings.py": "f25104d587066227f2363f76c6929a96c30aba98",
    "carr-library/tests/packaging/test_windows_bundle.py": "a54c44499b7aa6c3abd03913df95996b4ae29534",
    "carr-library/tests/packaging/test_res14_staged_wheel_runtime.py": "b07f27cff37d36ccb1121afbf6a070cce0768498",
    "carr-library/scripts/windows_installed_desktop_smoke.py": "fe4e1554cdcb5bfc6766b8f8cad0827ce25e1d7b",
    "carr-library/packaging/setup_local_translation.py": "279adfef1273ae235ee08fec734e109b2f327541",
    "carr-library/packaging/hymt3-setup/resonance_hymt3_protocol.py": "8e887a131e31d5dbad5132fcbb347581dff99cf2",
    "carr-library/packaging/hymt3-setup/resonance_hymt3_bridge.py": "4e96c1818275c7ad42d127f2b9cc6b63f106b9cc",
    "carr-library/tests/packaging/test_local_translation_setup.py": "5d55cb2a95d6a93616325afdde9b21eaf814da4a",
    "carr-library/scripts/ci_check.py": "8d34103e95bd52863b54789f56646abaeefdfc5f",
    "carr-library/tests/packaging/test_ci_check.py": "8e081a57270cab22d03048160f4c653dbc4b54a8",
    "carr-library/scripts/windows_installer_launchers_smoke.py": "4ee09fa8562a77ebb6b3e38e2d6af55d65417660",
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/packaging/source_wheel.py": "8e74ae23a7f299824dcee67c326580738be98651",
    "carr-library/scripts/prepare_musicgen_windows_runtime.py": "80dfea28d6b38324f2b93090ec6f95e20326a032",
    "carr-library/packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "carr-library/packaging/hymt3-setup/NOTICES.txt": "ff56100d2ad7a8ae1b41ef77d8944be98e792811",
    "carr-library/docs/LOCAL_TRANSLATOR_SETUP_UK.txt": "e8e96913f26371fc6447c4f128e8917e9e91c736",
    "carr-library/docs/LOCAL_TRANSLATOR_SETUP_EN.txt": "dbcd3a5c1ddcbd676ec2c6e36d36474d5ff8d519",
    "carr-library/src/carr_library/ui/api_connections.py": "b08414c2e76f1103a94df1aea584e28f2c367416",
    "carr-library/src/carr_library/ui/api_connection_labels.py": "6cc85430618b9f677ef9cb48d7bcd26a4ff20179",
    "carr-library/tests/ui/test_api_connections_locale.py": "42e2cf63ef58bd4e419ba3bf34f83593b9a6db19",
    "carr-library/packaging/hymt3-setup/source-lock.json": "66ab06fcd18ba7bf1c7f7a0e28a9b86744b55a04",
    "carr-library/src/carr_library/audio/omnivoice_cpu_runtime.py": "98dc65388291654d73cf77a4cad95cbbda89f59a",
    "carr-library/src/carr_library/audio/kx47_omnivoice.py": "cad7b67d3a0f89a6c19a46731a008e3bc7bfae28",
    "carr-library/packaging/omnivoice-cpu-setup/omnivoice-cpu-runtime.json": "e1362df8ba374b35b1bcdf967b7102419c3132c2",
    "carr-library/packaging/setup_omnivoice_cpu.py": "09f658b118968c62e6fe3862ef3234f2395c9e76",
    "carr-library/packaging/SetupCpuVoice.cmd": "0c3750d3ed779228dcac8c72063fedf417660a57",
    "carr-library/packaging/omnivoice-cpu-setup/README_UK.txt": "c73ca99edc4191af30a12c1d43ce80bf469aefc5",
    "carr-library/tests/audio/test_omnivoice_cpu_runtime.py": "fcf690f0f0e394afce496e37c7fa6385d5ba1c1d",
    "carr-library/tests/packaging/test_omnivoice_cpu_setup.py": "31ab554d7b2e73fa2cb822c274887766a5e1e1ef"
  },
  "suites": {
    "tests/packaging/test_local_translation_setup.py": 32,
    "tests/test_installed_setup.py": null,
    "tests/ui/test_engine_settings.py": null,
    "tests/packaging/test_windows_bundle.py": null,
    "tests/packaging/test_res14_staged_wheel_runtime.py": null,
    "tests/ui/test_api_connections_locale.py": null,
    "tests/audio/test_omnivoice_cpu_runtime.py": 33,
    "tests/packaging/test_omnivoice_cpu_setup.py": 16
  },
  "loopback_suites": [
    "tests/packaging/test_local_translation_setup.py"
  ],
  "python_sha256": "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f",
  "build_requirements": [
    "setuptools==84.2.1",
    "wheel==0.48.0",
    "packaging==26.0"
  ],
  "test_requirements": [
    "pytest==9.0.2",
    "packaging==26.0",
    "installer==0.7.0"
  ]
}''')
MAX_LOG = 16 * 1024 * 1024
MAX_SOURCE_FILE = 32 * 1024 * 1024
MAX_SOURCE_TOTAL = 256 * 1024 * 1024
PYTHON_VERSION = "3.11.18"
SUITES = CONFIG["suites"]
GIT = shutil.which("git")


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
                        except BaseException as cleanup_error:
                            if primary is not None:
                                cleanup_error.add_note("Primary command failure: " + repr(primary))
                            primary = cleanup_error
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


IDENTITY = r"""
import json, platform, struct, sys
from pathlib import Path
value = {"version": platform.python_version(), "implementation": platform.python_implementation(),
         "bits": struct.calcsize("P") * 8, "executable": str(Path(sys.executable).resolve()),
         "prefix": str(Path(sys.prefix).resolve()), "base_prefix": str(Path(sys.base_prefix).resolve())}
if value["version"] != "3.11.18" or value["implementation"] != "CPython" or value["bits"] != 64:
    raise SystemExit("Qualification requires exact x64 CPython 3.11.18")
if sys.platform == "win32" and not (Path(sys.executable).resolve().parent
        == Path(sys.prefix).resolve() == Path(sys.base_prefix).resolve()):
    raise SystemExit("Windows controller must be the complete pinned physical prefix")
print(json.dumps(value, sort_keys=True))
"""


def bootstrap(product, work):
    require(not work.exists(), "Use a new qualification work directory.")
    work.mkdir(mode=0o700)
    evidence = work / "evidence"
    evidence.mkdir()
    snapshot = source_snapshot(product)
    write_json(evidence / "source-before.json", snapshot)
    report = {"schema": "resonance.local-translator-qualification-bootstrap/1",
              "workflow_commit": os.environ.get("GITHUB_SHA"), "status": "FAIL",
              "affinity_cpus": affinity(), "source_commit": CONFIG["source_commit"],
              "source_tree": CONFIG["source_tree"],
              "bootstrap_python": {"version": sys.version, "executable": sys.executable}}
    commands = Commands(product, work, evidence, report)
    try:
        if os.name == "nt":
            helper = load_module("_translator_python_archive",
                                 product / "carr-library/scripts/prepare_musicgen_windows_runtime.py")
            descriptor = json.loads((product / "carr-library/packaging/windows-python.json")
                                    .read_text(encoding="utf-8"))
            selected = descriptor["download"]
            require(selected["sha256"] == CONFIG["python_sha256"]
                    and (selected["major"], selected["minor"], selected["patch"]) == (3, 11, 18),
                    "Pinned Windows Python descriptor differs.")
            archive = work / "cpython-3.11.18.tar.gz"
            report["python_archive"] = helper.download(selected, archive)
            helper.extract(archive, work / "host", prefix="python")
            interpreter = work / "host/python/python.exe"
        else:
            interpreter = Path(sys.executable).resolve(strict=True)
        report["interpreter"] = json.loads(commands.run(
            "controller-identity", [interpreter, "-I", "-B", "-X", "utf8", "-c", IDENTITY], timeout=60))
        require(source_snapshot(product) == snapshot, "Source changed during interpreter preparation.")
        report["status"] = "PASS"
        with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("TRANSLATOR_PYTHON=" + str(interpreter) + "\n")
    finally:
        write_json(evidence / "bootstrap.json", report)
    print(json.dumps({"bootstrap": report["status"], "interpreter": report["interpreter"]},
                     ensure_ascii=True), flush=True)


ORIGIN = r"""
import importlib.util, json, sys, sysconfig
from pathlib import Path
expected_prefix, product, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
assert Path(sys.prefix).resolve() == expected_prefix.resolve()
assert sys.version_info[:3] == (3, 11, 18)
purelib = Path(sysconfig.get_path("purelib")).resolve()
value = {"executable": sys.executable, "prefix": sys.prefix, "purelib": str(purelib), "mode": mode}
if mode == "source":
    assert importlib.util.find_spec("carr_library") is None
    assert importlib.util.find_spec("bootstrap") is None
    value["application_installed"] = False
else:
    import carr_library, bootstrap
    for name, package in (("carr_library", carr_library), ("bootstrap", bootstrap)):
        origin = Path(package.__file__).resolve()
        assert origin.is_relative_to(purelib) and not origin.is_relative_to(product.resolve())
        value[name] = str(origin)
print(json.dumps(value, sort_keys=True))
"""

DEPENDENCIES = r"""
import importlib.metadata, json, platform, sys
print(json.dumps({"python": platform.python_version(), "prefix": sys.prefix,
    "distributions": sorted([{"name": item.metadata["Name"], "version": item.version}
                            for item in importlib.metadata.distributions()], key=lambda row: row["name"].lower())},
    sort_keys=True))
"""

VERIFY_WHEEL = r"""
import importlib.util, json, sys
from pathlib import Path
path, wheel, repository, commit, output = sys.argv[1:]
spec = importlib.util.spec_from_file_location("_translator_source_wheel", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = module.verify_application_wheel(wheel, repository, commit)
Path(output).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(result, sort_keys=True))
"""


def venv_python(path):
    return path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pip(python, *args):
    return [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated",
            "--disable-pip-version-check", "--no-input", *args]


def strict_result(raw, *, installed, suites):
    runs = re.findall(r"^RUN: required suite: ([^\r\n]+)\r?$", raw, re.MULTILINE)
    rows = re.findall(
        r"^PASS: ([^\r\n]+): junit_passed=(\d+), failed=0, skipped=0, pytest_exit=0, "
        r"elapsed_seconds=\d+(?:\.\d+)?\r?$", raw, re.MULTILINE)
    observed = {name: int(count) for name, count in rows}
    require(runs == list(suites) and len(rows) == len(suites)
            and set(observed) == set(suites)
            and all(count > 0 and (SUITES[name] is None or count == SUITES[name])
                    for name, count in observed.items()),
            "The complete required suites or fixed setup32 count did not all pass.")
    summaries = re.findall(r"^Required suites complete: (\d+); passed=(\d+); failed=(\d+)\r?$",
                           raw, re.MULTILINE)
    require(summaries == [(str(len(suites)), str(len(suites)), "0")]
            and not re.search(r"^FAIL:", raw, re.MULTILINE),
            "The strict source runner did not complete every selected suite.")
    identities = re.findall(
        r"^PASS: isolated installed package bytes match this exact source checkout; "
        r"(\d+) declared Python files\r?$", raw, re.MULTILINE)
    require((not identities if not installed else
             len(identities) == len(suites) and len(set(identities)) == 1 and int(identities[0]) > 0),
            "Installed byte identity was not proved for each suite.")
    return {"suites": {name: {"passed": count, "failed": 0, "skipped": 0, "pytest_exit": 0}
                       for name, count in observed.items()},
            "passed_cases": sum(observed.values()), "failed_cases": 0, "skipped_cases": 0,
            "installed_python_files": int(identities[0]) if installed else None,
            "evidence": "Original strict ci_check stdout; temporary JUnit was consumed and removed by ci_check."}


def wheel_inventory(directory):
    rows = {}
    for path in sorted(directory.iterdir()):
        require(path.suffix == ".whl" and path.is_file(), "Unexpected wheelhouse entry.")
        raw = ordinary_bytes(path, 256 * 1024 * 1024)
        rows[path.name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(rows, "No dependency wheels were prepared.")
    return rows


def qualify(product, work):
    evidence = work / "evidence"
    original = json.loads((evidence / "source-before.json").read_text(encoding="utf-8"))
    bootstrap_report = json.loads((evidence / "bootstrap.json").read_text(encoding="utf-8"))
    require(bootstrap_report["status"] == "PASS", "Interpreter preparation was not successful.")
    require(source_snapshot(product) == original, "Source differs before qualification.")
    require(Path(sys.executable).resolve() == Path(bootstrap_report["interpreter"]["executable"]),
            "The selected interpreter differs from the prepared interpreter.")
    require(sys.version_info[:3] == (3, 11, 18), "Exact Python 3.11.18 is required.")
    report = {"schema": "resonance.local-translator-source-installed/1", "status": "FAIL",
              "source_commit": CONFIG["source_commit"], "source_tree": CONFIG["source_tree"],
              "workflow_commit": os.environ.get("GITHUB_SHA"), "platform": sys.platform,
              "affinity_cpus": affinity(), "python": bootstrap_report["interpreter"],
              "scope": "Complete translator32, CPU runtime33/setup16 and five existing integration suites; declared core dependencies, source and fresh installed wheel.",
              "not_run": ["full 55-package desktop profile", "GUI/NVDA", "full installer",
                          "external FFmpeg", "models/inference", "physical audio/listening"]}
    commands = Commands(product, work, evidence, report)
    primary = None
    try:
        if os.name == "nt":
            require(hashlib.sha256(ordinary_bytes(work / "cpython-3.11.18.tar.gz",
                                                 512 * 1024 * 1024)).hexdigest()
                    == CONFIG["python_sha256"], "The pinned interpreter archive changed.")
        project = product / "carr-library"
        configuration = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
        core = configuration["project"]["dependencies"]
        require(type(core) is list and len(core) == 10 and all(type(item) is str for item in core),
                "The frozen declared core dependency profile differs.")
        report["declared_core_requirements"] = core
        report["build_requirements"] = CONFIG["build_requirements"]
        report["test_requirements"] = CONFIG["test_requirements"]
        source_env, installed_env = work / "source-env", work / "installed-env"
        for name, target in (("source", source_env), ("installed", installed_env)):
            commands.run("create-" + name + "-venv",
                         [sys.executable, "-I", "-B", "-m", "venv", target], timeout=300)
        source_python, installed_python = venv_python(source_env), venv_python(installed_env)
        commands.run("build-tools", pip(source_python, "install", "--no-compile",
            "--index-url", "https://pypi.org/simple", *CONFIG["build_requirements"]), timeout=600)
        archive = work / "application-source.tar.gz"
        commands.run("source-archive", [GIT, "-C", product, "archive", "--format=tar.gz",
            "--prefix=carr-library/", "--output=" + str(archive),
            CONFIG["source_commit"] + ":carr-library"], timeout=120)
        helper = load_module("_translator_archive_copy",
                             project / "scripts/prepare_musicgen_windows_runtime.py")
        helper.extract(archive, work / "build-source", prefix="carr-library")
        wheelhouse, application_wheels = work / "dependency-wheels", work / "application-wheels"
        wheelhouse.mkdir()
        application_wheels.mkdir()
        commands.run("build-application-wheel", pip(source_python, "wheel", "--no-deps",
            "--no-build-isolation", "--wheel-dir", application_wheels,
            work / "build-source/carr-library"), timeout=600)
        application_files = list(application_wheels.glob("*.whl"))
        require(len(application_files) == 1, "Expected exactly one new first-party wheel.")
        wheel = application_files[0]
        report["wheel"] = json.loads(commands.run("verify-application-wheel",
            [source_python, "-I", "-B", "-X", "utf8", "-c", VERIFY_WHEEL,
             project / "packaging/source_wheel.py", wheel, product, CONFIG["source_commit"],
             evidence / "wheel-identity.json"], timeout=180))
        commands.run("prepare-core-test-wheels", pip(source_python, "wheel",
            "--no-build-isolation", "--index-url", "https://pypi.org/simple",
            "--wheel-dir", wheelhouse, *core, *CONFIG["test_requirements"]), timeout=900)
        dependencies = wheel_inventory(wheelhouse)
        write_json(evidence / "dependency-wheels.json", dependencies)
        for name, python in (("source", source_python), ("installed", installed_python)):
            commands.run("install-" + name + "-dependencies", pip(python, "install",
                "--no-index", "--no-compile", "--find-links", wheelhouse,
                *core, *CONFIG["test_requirements"]), timeout=600)
        commands.run("install-first-party-wheel", pip(installed_python, "install",
            "--no-index", "--no-deps", "--no-compile", wheel), timeout=300)
        for name, python, prefix in (("source", source_python, source_env),
                                     ("installed", installed_python, installed_env)):
            commands.run(name + "-pip-check", pip(python, "check"), timeout=120)
            report[name + "_origin_before"] = json.loads(commands.run(name + "-origin-before",
                [python, "-I", "-B", "-X", "utf8", "-c", ORIGIN, prefix, product, name], timeout=60))
            installed = name == "installed"
            combined = {}
            total, identities = 0, set()
            groups = (("loopback", CONFIG["loopback_suites"]),
                      ("offline", [suite for suite in SUITES if suite not in CONFIG["loopback_suites"]]))
            for policy, suites in groups:
                raw = commands.run(name + "-" + policy + "-suites",
                    [python, "-I", "-B", "-X", "utf8", project / "scripts/ci_check.py",
                     "--jobs", "1", *(["--installed"] if installed else []),
                     *(["--allow-loopback"] if policy == "loopback" else []), *suites], timeout=2400)
                verdict = strict_result(raw, installed=installed, suites=suites)
                combined.update(verdict["suites"])
                total += verdict["passed_cases"]
                if installed:
                    identities.add(verdict["installed_python_files"])
                report[name + "_" + policy] = verdict
            require(set(combined) == set(SUITES) and (not installed or len(identities) == 1),
                    "A required mode/route was not qualified consistently.")
            report[name] = {"suites": combined, "passed_cases": total,
                "failed_cases": 0, "skipped_cases": 0,
                "installed_python_files": next(iter(identities)) if installed else None}
            if installed:
                require(report["source"]["suites"] == combined,
                        "Source and installed routes did not execute the same complete cases.")
            report[name + "_origin_after"] = json.loads(commands.run(name + "-origin-after",
                [python, "-I", "-B", "-X", "utf8", "-c", ORIGIN, prefix, product, name], timeout=60))
            require(report[name + "_origin_before"] == report[name + "_origin_after"],
                    "Application package origin changed.")
            report[name + "_dependencies"] = json.loads(commands.run(name + "-dependency-record",
                [python, "-I", "-B", "-X", "utf8", "-c", DEPENDENCIES], timeout=60))
        require(wheel_inventory(wheelhouse) == dependencies, "Dependency wheel bytes changed.")
        require(hashlib.sha256(ordinary_bytes(wheel, 64 * 1024 * 1024)).hexdigest()
                == report["wheel"]["wheel_sha256"], "The first-party wheel changed.")
        require("carr_library" not in sys.modules and "bootstrap" not in sys.modules,
                "The controller imported application packages into its tooling namespace.")
        report["status"] = "PASS"
    except BaseException as exc:
        primary = exc
        report["error"] = type(exc).__name__ + ": " + str(exc)
    finally:
        try:
            after = source_snapshot(product)
            write_json(evidence / "source-after.json", after)
            require(after == original, "Tracked source changed during qualification.")
            report["tracked_source_unchanged"] = True
        except BaseException as exc:
            report["status"] = "FAIL"
            report["source_readback_error"] = type(exc).__name__ + ": " + str(exc)
            if primary is None:
                primary = exc
            else:
                primary.add_note(report["source_readback_error"])
        if primary is not None:
            report["status"] = "FAIL"
        write_json(evidence / "acceptance.json", report)
    print(json.dumps({key: report.get(key) for key in
        ("status", "source_commit", "source_tree", "platform", "source", "installed",
         "tracked_source_unchanged", "error", "source_readback_error")}, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("bootstrap", "qualify"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    product = args.product.resolve(strict=True)
    work = args.work.absolute()
    require(not work.is_relative_to(product), "Qualification files must stay outside the source checkout.")
    require(re.fullmatch(r"[a-f0-9]{40}", os.environ.get("GITHUB_SHA", "")),
            "Record the actual workflow commit separately from the frozen product source.")
    (bootstrap if args.mode == "bootstrap" else qualify)(product, work)


if __name__ == "__main__":
    main()
