"""Qualify complete mutable-JSON reader ownership regressions on both platforms.

This source-only gate uses a fresh CPython 3.11.9 venv and the existing owned
process boundary. It runs only the two complete 26/34-case modules and both
original failed cases. No model inference, installed application, desktop or
full product acceptance is claimed.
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
  "source_commit": "ab5947bbf65c0a7f8754c45588a2a78f0a983294",
  "source_tree": "078d8a32a0f6df88dbb72e3aa7cf1a84dfce8d1e",
  "required": {
    "carr-library/tests/audio/test_job_integrity.py": "6e8ef3b94b49c2a23fdd52dcc9f158bc2bcd2a37",
    "carr-library/tests/storage/test_state_json_reader.py": "7a4aac4898cf57687ec190b02dcc4218a556e288",
    "carr-library/src/carr_library/audio/jobs.py": "d542630569f30541e30fa628e3f3435fb19f746f",
    "carr-library/src/carr_library/audio/ffmpeg.py": "2895e13568f04be6b6627eb71205c50ca9066729",
    "carr-library/src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "carr-library/src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "carr-library/src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "carr-library/src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "carr-library/scripts/ci_check.py": "8d34103e95bd52863b54789f56646abaeefdfc5f",
    "carr-library/pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "carr-library/tests/conftest.py": "2251b28b216497cf8a4b31a0bbef50d3c09ae58e"
  },
  "suites": {
    "tests/audio/test_job_integrity.py": 26,
    "tests/storage/test_state_json_reader.py": 34
  },
  "required_nodes": [
    "tests/audio/test_job_integrity.py::test_json_read_stays_bounded_when_file_grows_after_stat",
    "tests/storage/test_state_json_reader.py::test_in_place_mutation_during_read_is_rejected_before_json_decoding"
  ],
  "build_requirements": [
    "setuptools==84.2.1",
    "wheel==0.48.0",
    "packaging==26.0"
  ],
  "test_requirements": [
    "pytest==9.0.2",
    "packaging==26.0"
  ],
  "original_failure": {
    "application_commit": "f53bea7e118cc79288c6f9c834b24ef9b7ea19db",
    "production_jobs_unchanged": "d542630569f30541e30fa628e3f3435fb19f746f",
    "old_fixture_blobs": [
      {
        "path": "carr-library/tests/audio/test_job_integrity.py",
        "sha": "423c7c0e48126d6c5f718a2208071c5309f7ed04"
      },
      {
        "path": "carr-library/tests/storage/test_state_json_reader.py",
        "sha": "9c9fcf8f8e9d88f7bd8ca531f771f702c9e02b67"
      }
    ],
    "observed": "Two obsolete contextmanager test doubles lacked the fileno/read/close owned-stream interface. Corrected fixtures retain actual mutations, the exact three-byte read bound, decode refusal and now assert underlying stream closure."
  }
}''')
MAX_LOG = 16 * 1024 * 1024
MAX_SOURCE_FILE = 32 * 1024 * 1024
MAX_SOURCE_TOTAL = 256 * 1024 * 1024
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
import hashlib, importlib.metadata, importlib.util, json, os, platform, struct, sys
from pathlib import Path
expected = Path(sys.argv[1]).resolve(strict=True)
executable = Path(sys.executable).resolve(strict=True)
prefix, base = Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()
assert sys.version_info[:3] == (3, 11, 9)
assert platform.python_implementation() == "CPython" and struct.calcsize("P") == 8
assert prefix == expected and prefix != base
assert executable == (expected / ("Scripts/python.exe" if os.name == "nt" else "bin/python")).resolve()
assert importlib.util.find_spec("carr_library") is None
assert importlib.util.find_spec("bootstrap") is None
assert importlib.metadata.version("pytest") == "9.0.2"
assert importlib.metadata.version("filelock") == "3.29.0"
configuration = expected / "pyvenv.cfg"
value = {"version": platform.python_version(), "implementation": platform.python_implementation(),
    "bits": 64, "executable": str(executable), "prefix": str(prefix), "base_prefix": str(base),
    "base_executable": str(Path(sys._base_executable).resolve(strict=True)),
    "pyvenv_cfg_sha256": hashlib.sha256(configuration.read_bytes()).hexdigest(),
    "application_installed": False, "interpreter_pid": os.getpid(),
    "pytest": importlib.metadata.version("pytest"), "filelock": importlib.metadata.version("filelock")}
print(json.dumps(value, sort_keys=True))
"""

DEPENDENCIES = r"""
import importlib.metadata, json, platform, sys
print(json.dumps({"python": platform.python_version(), "prefix": sys.prefix,
    "distributions": sorted([{"name": item.metadata["Name"], "version": item.version}
                            for item in importlib.metadata.distributions()], key=lambda row: row["name"].lower())},
    sort_keys=True))
"""


def venv_python(path):
    return path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pip(python, *args):
    return [python, "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated",
            "--disable-pip-version-check", "--no-input", *args]


def wheel_inventory(directory):
    rows = {}
    for path in sorted(directory.iterdir()):
        require(path.suffix == ".whl" and path.is_file(), "Unexpected dependency-wheel entry.")
        raw = ordinary_bytes(path, 256 * 1024 * 1024)
        rows[path.name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    require(rows, "No dependency wheels were prepared.")
    return rows


def strict_result(raw):
    runs = re.findall(r"^RUN: required suite: ([^\r\n]+)\r?$", raw, re.MULTILINE)
    rows = re.findall(
        r"^PASS: ([^\r\n]+): junit_passed=(\d+), failed=0, skipped=0, pytest_exit=0, "
        r"elapsed_seconds=\d+(?:\.\d+)?\r?$", raw, re.MULTILINE)
    observed = {name: int(count) for name, count in rows}
    require(runs == list(SUITES) and len(rows) == len(SUITES)
            and list(observed) == list(SUITES)
            and all(count > 0 and (SUITES[name] is None or count == SUITES[name])
                    for name, count in observed.items()),
            "The complete two modules or their fixed counts did not all pass.")
    collected = [int(count) for count in re.findall(
        r"^(?:collecting \.\.\. )?collected (\d+) items?\r?$", raw, re.MULTILINE)]
    require(collected == list(observed.values()),
            "A complete module collection differs from its strict JUnit count.")
    summaries = re.findall(r"^Required suites complete: (\d+); passed=(\d+); failed=(\d+)\r?$",
                           raw, re.MULTILINE)
    require(summaries == [(str(len(SUITES)), str(len(SUITES)), "0")]
            and not re.search(r"^FAIL:", raw, re.MULTILINE),
            "The strict source runner did not complete every selected module.")
    required_cases = []
    for node in CONFIG["required_nodes"]:
        required = re.findall(r"^" + re.escape(node)
            + r" PASSED(?:\s+\[\s*\d+%\])?\r?$", raw, re.MULTILINE)
        require(len(required) == 1, "An original failed case did not execute exactly once and pass.")
        required_cases.append({"node": node, "executions": 1, "status": "PASS"})
    require("PASS: isolated installed package bytes match" not in raw,
            "This gate must truthfully retain source-only scope.")
    return {"suites": {name: {"passed": count, "failed": 0, "skipped": 0, "pytest_exit": 0}
                       for name, count in observed.items()},
            "passed_cases": sum(observed.values()), "failed_cases": 0, "skipped_cases": 0,
            "original_failed_cases": required_cases,
            "evidence": "Original strict ci_check stdout; temporary JUnit was consumed and removed by ci_check."}


def qualify(product, work):
    require(sys.version_info[:3] == (3, 11, 9), "Use exact host CPython 3.11.9.")
    require(sys.implementation.name == "cpython" and ctypes.sizeof(ctypes.c_void_p) == 8,
            "Use x64 CPython.")
    require(Path(sys.prefix).resolve() == Path(sys.base_prefix).resolve(),
            "The bootstrap must be the physical host, before creating the fresh venv.")
    require(not work.exists(), "Use a new qualification work directory.")
    work.mkdir(mode=0o700)
    evidence = work / "evidence"
    evidence.mkdir()
    report = {"schema": "resonance.json-reader-owner-qualification/1", "status": "FAIL",
              "source_commit": CONFIG["source_commit"], "source_tree": CONFIG["source_tree"],
              "workflow_commit": os.environ.get("GITHUB_SHA"), "platform": sys.platform,
              "host": {"version": sys.version, "executable": sys.executable},
              "affinity_cpus": affinity(), "original_failure": CONFIG["original_failure"],
              "scope": "Complete JSON reader ownership modules26+34; both original failures; Windows3.11.9 fresh venv and Linux3.11.9 source-only.",
              "not_run": ["installed application", "55-package desktop profile", "GUI/NVDA",
                          "models/inference", "physical audio/listening", "full product acceptance"]}
    original = None
    primary = None
    try:
        original = source_snapshot(product)
        write_json(evidence / "source-before.json", original)
        project = product / "carr-library"
        configuration = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
        core = configuration["project"]["dependencies"]
        require(type(core) is list and len(core) == 10 and all(type(item) is str for item in core)
                and "filelock==3.29.0" in core, "The frozen declared core profile differs.")
        report["declared_core_requirements"] = core
        report["build_requirements"] = CONFIG["build_requirements"]
        report["test_requirements"] = CONFIG["test_requirements"]
        commands = Commands(product, work, evidence, report)
        source_env = work / "source-env"
        commands.run("create-source-venv",
                     [sys.executable, "-I", "-B", "-m", "venv", source_env], timeout=300)
        python = venv_python(source_env)
        commands.run("build-tools", pip(python, "install", "--no-compile",
            "--index-url", "https://pypi.org/simple", *CONFIG["build_requirements"]), timeout=600)
        wheelhouse = work / "dependency-wheels"
        wheelhouse.mkdir()
        commands.run("prepare-core-test-wheels", pip(python, "wheel",
            "--no-build-isolation", "--index-url", "https://pypi.org/simple",
            "--wheel-dir", wheelhouse, *core, *CONFIG["test_requirements"]), timeout=900)
        dependencies = wheel_inventory(wheelhouse)
        write_json(evidence / "dependency-wheels.json", dependencies)
        commands.run("install-source-dependencies", pip(python, "install",
            "--no-index", "--no-compile", "--find-links", wheelhouse,
            *core, *CONFIG["test_requirements"]), timeout=600)
        commands.run("source-pip-check", pip(python, "check"), timeout=120)
        before = json.loads(commands.run("source-origin-before",
            [python, "-I", "-B", "-X", "utf8", "-c", IDENTITY, source_env], timeout=60))
        launcher = report["commands"][-1]["owned_launcher_pid"]
        require(report["commands"][-1]["family_quiescent"], "Origin-probe family was not settled.")
        if os.name == "nt":
            require(launcher != before["interpreter_pid"],
                    "The Windows qualification did not exercise the real venv redirector child.")
        report["source_origin_before"] = before
        report["venv_process_route"] = {"owned_launcher_pid": launcher,
            "actual_interpreter_pid": before["interpreter_pid"],
            "redirector_child_observed": launcher != before["interpreter_pid"],
            "family_quiescent": True}
        raw = commands.run("complete-required-suites",
            [python, "-I", "-B", "-X", "utf8", project / "scripts/ci_check.py",
             "--jobs", "1", *SUITES], timeout=1800)
        report["source"] = strict_result(raw)
        after = json.loads(commands.run("source-origin-after",
            [python, "-I", "-B", "-X", "utf8", "-c", IDENTITY, source_env], timeout=60))
        require({key: value for key, value in before.items() if key != "interpreter_pid"}
                == {key: value for key, value in after.items() if key != "interpreter_pid"},
                "The tested venv origin or exact dependencies changed.")
        report["source_origin_after"] = after
        report["dependencies"] = json.loads(commands.run("source-dependency-record",
            [python, "-I", "-B", "-X", "utf8", "-c", DEPENDENCIES], timeout=60))
        require(wheel_inventory(wheelhouse) == dependencies, "Dependency wheel bytes changed.")
        require("carr_library" not in sys.modules and "bootstrap" not in sys.modules,
                "The controller imported application packages into its tooling namespace.")
        report["status"] = "PASS"
    except BaseException as exc:
        primary = exc
        report["error"] = type(exc).__name__ + ": " + str(exc)
    finally:
        try:
            after_source = source_snapshot(product)
            write_json(evidence / "source-after.json", after_source)
            require(original is not None and after_source == original,
                    "Tracked source changed during qualification.")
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
        ("status", "source_commit", "source_tree", "platform", "source", "venv_process_route",
         "tracked_source_unchanged", "error", "source_readback_error")}, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    product = args.product.resolve(strict=True)
    work = args.work.absolute()
    require(not work.is_relative_to(product), "Evidence must stay outside the product checkout.")
    require(re.fullmatch(r"[a-f0-9]{40}", os.environ.get("GITHUB_SHA", "")),
            "Record the workflow identity separately from the product source.")
    qualify(product, work)


if __name__ == "__main__":
    main()
