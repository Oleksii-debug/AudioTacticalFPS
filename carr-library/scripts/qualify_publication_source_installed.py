"""Qualify four frozen publication suites from source and a fresh installed wheel.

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
  "source_commit": "32c45a22df69a12a4e9367b2415d36252ad03e42",
  "source_tree": "4f9db72fc606c6b12b26f2c6884a7dde0f7b3fa0",
  "required": {
    "carr-library/src/carr_library/audio/publishing.py": "daefa598e015ff5034eb4147e1a0ed73a11eeac0",
    ".github/workflows/res03-source-audio.yml": "9ed8cf3f6a89bc8943b16017f2d9798895fe6df1",
    "carr-library/tests/audio/test_res03_dialogue_range_cancel.py": "8e6d2e2e11bfe9d8eb0cb5a1fc0298f04a40ff26",
    "carr-library/tests/audio/test_res03_dialogue_pcm_binding.py": "f75d42a3e38b4e79079b25875e5c6be18319da77",
    "carr-library/tests/audio/test_res03_publication_timeline.py": "f0dba27a741aaa8b633c1d89c31f0af475a3fdd9",
    "carr-library/tests/audio/test_res03_publication_verify_boundary.py": "4f38a15b4c49e79c58e58cc93e869b412e7d5a09",
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/packaging/source_wheel.py": "8e74ae23a7f299824dcee67c326580738be98651",
    "carr-library/scripts/ci_check.py": "889d7f304b532f5a2d97a91b92f55e72a642527a",
    "carr-library/scripts/prepare_musicgen_windows_runtime.py": "80dfea28d6b38324f2b93090ec6f95e20326a032",
    "carr-library/packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a"
  },
  "suites": {
    "tests/audio/test_res03_dialogue_range_cancel.py": 18,
    "tests/audio/test_res03_dialogue_pcm_binding.py": 34,
    "tests/audio/test_res03_publication_timeline.py": 67,
    "tests/audio/test_res03_publication_verify_boundary.py": 20
  },
  "python_sha256": "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f",
  "build_requirements": [
    "setuptools==84.2.1",
    "wheel==0.48.0",
    "packaging==26.0"
  ],
  "test_requirements": [
    "pytest==9.0.2",
    "packaging==26.0"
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
        self.ci = load_module("_publication_ci_owner",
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
                        stream.seek(max(0, path.stat().st_size - 12000))
                        tail = stream.read(12000).decode("utf-8", errors="replace")
                    print(json.dumps({"failed_command": label, "log": path.name, "tail": tail},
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
    report = {"schema": "resonance.publication-qualification-bootstrap/1",
              "workflow_commit": os.environ.get("GITHUB_SHA"), "status": "FAIL",
              "affinity_cpus": affinity(), "source_commit": CONFIG["source_commit"],
              "source_tree": CONFIG["source_tree"],
              "bootstrap_python": {"version": sys.version, "executable": sys.executable}}
    commands = Commands(product, work, evidence, report)
    try:
        if os.name == "nt":
            helper = load_module("_publication_python_archive",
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
            stream.write("PUBLICATION_PYTHON=" + str(interpreter) + "\n")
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
spec = importlib.util.spec_from_file_location("_publication_source_wheel", path)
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


def strict_result(raw, *, installed):
    runs = re.findall(r"^RUN: required suite: ([^\r\n]+)\r?$", raw, re.MULTILINE)
    rows = re.findall(
        r"^PASS: ([^\r\n]+): junit_passed=(\d+), failed=0, skipped=0, pytest_exit=0, "
        r"elapsed_seconds=\d+(?:\.\d+)?\r?$", raw, re.MULTILINE)
    require(runs == list(SUITES) and len(rows) == len(SUITES)
            and {name: int(count) for name, count in rows} == SUITES,
            "Exact required suite counts did not all pass.")
    summaries = re.findall(r"^Required suites complete: (\d+); passed=(\d+); failed=(\d+)\r?$",
                           raw, re.MULTILINE)
    require(summaries == [("4", "4", "0")] and not re.search(r"^FAIL:", raw, re.MULTILINE),
            "The strict source runner did not complete all four required suites.")
    identities = re.findall(
        r"^PASS: isolated installed package bytes match this exact source checkout; "
        r"(\d+) declared Python files\r?$", raw, re.MULTILINE)
    require((not identities if not installed else
             len(identities) == 4 and len(set(identities)) == 1 and int(identities[0]) > 0),
            "Installed byte identity was not proved for each suite.")
    return {"suites": {name: {"passed": count, "failed": 0, "skipped": 0, "pytest_exit": 0}
                       for name, count in SUITES.items()},
            "passed_cases": sum(SUITES.values()), "failed_cases": 0, "skipped_cases": 0,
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
    report = {"schema": "resonance.publication-source-installed/1", "status": "FAIL",
              "source_commit": CONFIG["source_commit"], "source_tree": CONFIG["source_tree"],
              "workflow_commit": os.environ.get("GITHUB_SHA"), "platform": sys.platform,
              "affinity_cpus": affinity(), "python": bootstrap_report["interpreter"],
              "scope": "Four full publication unit suites, declared core dependencies, source and freshly installed first-party wheel.",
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
        helper = load_module("_publication_archive_copy",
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
            raw = commands.run(name + "-139-cases",
                [python, "-I", "-B", "-X", "utf8", project / "scripts/ci_check.py",
                 "--jobs", "1", *(["--installed"] if installed else []), *SUITES], timeout=2400)
            report[name] = strict_result(raw, installed=installed)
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
