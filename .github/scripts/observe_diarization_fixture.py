"""Qualify the five-line diarization fixture correction on the original runtime.

The original 79 assertions run with two explicit synthetic-child -B flags and
three explicit UTF-8 export reads. The original isolated parent still uses
ordinary Windows text encoding. Actual JobProcess initialization is observed
without replacing its class or cleanup. All cases must pass and every original
runtime byte must remain unchanged. This is not a product or speaker-quality
qualification; the original failed observation remains separate evidence.
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
from hashlib import sha1, sha256
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import sys
import tarfile
import time
import traceback
import types
import urllib.parse
import urllib.request

SOURCE = "f0f23b2e22f3252fe98435eb8876d9f072b43f48"
SOURCE_TREE = "6cfeac2f1a082457e5673dcf1c9191b97ad186a4"
HISTORICAL_SOURCE = "1771dde9c662e3d781824a70a829d32bdf430300"
HISTORICAL_RUN = 47332814684
FIXTURE_CHANGES = "TWO_SYNTHETIC_CHILD_B_FLAGS_AND_THREE_UTF8_EXPORT_READS"
PINS = {
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/windows-cp311.lock": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "tests/__init__.py": "6cb70d1a964de7a5d84e0cef9e1cbc075d3fa331",
    "tests/conftest.py": "2251b28b216497cf8a4b31a0bbef50d3c09ae58e",
    "tests/test_transcription_diarization.py": "48d0398ad217517199f84eb91e7269a8e9847189",
    "tests/test_transcription_subtitles.py": "5b7eb42df7f903819cd67bd7b2eeae424e1a6014",
    "tests/test_transcription_service.py": "cf68daa2327eccc2621671df914735f885548f69",
    "src/carr_library/transcription_diarization.py": "d61dbfaf36d858cb53fb3ba35fdccad6c433333f",
    "src/carr_library/transcription_subtitles.py": "707341aa6358f933a40fd4c177e13aeef12a15b4",
    "src/carr_library/transcription_cli.py": "406e960e51e7c71a890015dcf6248807c59e8d53",
    "src/carr_library/transcription_service.py": "3660bf75ac484301672fc6ec3a76250a3b981750",
    "src/carr_library/transcription_state.py": "d7bb4b0556f57cb6cfd552e63fb9b409d8354a45",
    "src/carr_library/transcription_receipt.py": "59d1099caefc936c21802d6a3fb5d23d741aba27",
    "src/carr_library/runtime_settings.py": "b806a85a7520bd8e5df1b8415b96c3d18737ba7e",
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/offline_policy.py": "8af7970729ebdbad82c2ebc6888b78efd140bbe5",
    "src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "src/carr_library/audio/jobs.py": "d542630569f30541e30fa628e3f3435fb19f746f",
    "src/carr_library/audio/model_manifest.py": "15fb8234f64a53b9261765ef42cde9ce7f66f2d2",
    "src/carr_library/audio/paths.py": "232c3ab4368962433fa17c4cc2487776cbf76c8f",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
    "src/carr_library/file_publication.py": "9bdc1b301d6c1d71126a9db1db6730e97e7a4dc8",
    "src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d"
}
PRODUCTION_FILES = 556
PRODUCTION_PYTHON_FILES = 482
PRODUCTION_MAP_SHA256 = "25b3dd478291fb915849f201f6169a0e3efa87c4c73600fa60485ae04a812330"
URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
       "20261110/cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
ARCHIVE_SHA = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
ARCHIVE_SIZE = 25470122
TEST_MODULE = "tests/test_transcription_diarization.py"
EXPECTED_CASES = 79
NINTH_CASE = "tests/test_transcription_diarization.py::test_actual_owned_child_applies_overlaps_and_retains_portable_native_observation"
CACHE = "Lib/__pycache__/copyreg.cpython-311.pyc"
SOURCE_FILE = "Lib/copyreg.py"
ARMS = ("corrected",)
MAX_FILES, MAX_BYTES = 20000, 1024**3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ordinary(path, *, directory=False):
    path = Path(path).absolute()
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        require(not parent.is_symlink() and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Links and reparse points are outside this diagnostic.")
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) if directory else
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected an ordinary owned path.")
    return path.resolve()


def new_directory(path):
    path = Path(path).absolute()
    ordinary(path.parent, directory=True)
    path.mkdir(exist_ok=False)
    return ordinary(path, directory=True)


def raw(path, maximum=16 * 1024**2):
    path = ordinary(path)
    info = path.stat()
    require(info.st_size <= maximum, "Text input exceeds its explicit bound.")
    with path.open("rb", buffering=0) as stream:
        data = stream.read(maximum + 1)
    require(len(data) == info.st_size, "Input changed while being read.")
    return data


def write_json(path, value):
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")
    require(len(data) <= 8 * 1024**2, "Diagnostic JSON exceeds its bound.")
    ordinary(Path(path).parent, directory=True)
    with Path(path).open("xb") as stream:
        stream.write(data)
    require(raw(path, 8 * 1024**2) == data, "Diagnostic write did not read back exactly.")
    return {"size": len(data), "sha256": sha256(data).hexdigest()}


def digest(path):
    path = ordinary(path)
    initial = path.stat()
    require(initial.st_size <= MAX_BYTES, "File exceeds runtime budget.")
    value, size = sha256(), 0
    with path.open("rb", buffering=0) as stream:
        while block := stream.read(1024 * 1024):
            value.update(block)
            size += len(block)
    final = path.stat()
    require((initial.st_dev, initial.st_ino, initial.st_size, initial.st_mtime_ns) ==
            (final.st_dev, final.st_ino, size, final.st_mtime_ns),
            "File changed during inventory.")
    return {"size": size, "sha256": value.hexdigest()}


def inventory(root):
    root = ordinary(root, directory=True)
    result, total = {}, 0
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            ordinary(path, directory=True)
            continue
        require(len(result) < MAX_FILES, "Runtime file budget exceeded.")
        row = digest(path)
        total += row["size"]
        require(total <= MAX_BYTES, "Runtime byte budget exceeded.")
        result[path.relative_to(root).as_posix()] = row
    return result


def cache_state(root):
    source, cached = root / SOURCE_FILE, root / CACHE
    data = raw(cached, 1024 * 1024)
    require(len(data) >= 16, "The original copyreg cache has no complete header.")
    info = source.stat()
    flags = struct.unpack("<I", data[4:8])[0]
    require(flags in (0, 1, 3), "Unexpected original pyc flags.")
    row = {"source": {**digest(source), "mtime_ns": info.st_mtime_ns,
                      "mtime_integer": int(info.st_mtime) & 0xffffffff},
           "cache": {**digest(cached), "header_hex": data[:16].hex(),
                     "magic_hex": data[:4].hex(), "flags": flags}}
    if flags == 0:
        stamp, size = struct.unpack("<II", data[8:16])
        row["cache"].update(source_timestamp=stamp, source_size=size,
                            timestamp_and_size_match=(stamp == int(info.st_mtime) & 0xffffffff
                                                      and size == info.st_size & 0xffffffff))
    else:
        row["cache"]["source_hash_hex"] = data[8:16].hex()
    return row


def admit_source(source):
    source = ordinary(source, directory=True)
    for name, expected in PINS.items():
        data = raw(source / name)
        actual = sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
        require(actual == expected, "Original source blob mismatch: " + name)

    observed = []
    for prefix in ("src/carr_library", "bootstrap"):
        folder = ordinary(source / prefix, directory=True)
        for path in sorted(folder.rglob("*")):
            if path.is_dir():
                ordinary(path, directory=True)
                continue
            data = raw(path, 8 * 1024**2)
            name = path.relative_to(source).as_posix()
            observed.append([name, sha1(b"blob " + str(len(data)).encode("ascii")
                                       + b"\0" + data).hexdigest()])
    observed.sort()
    require(len(observed) == PRODUCTION_FILES
            and sum(name.endswith(".py") for name, _ in observed) == PRODUCTION_PYTHON_FILES
            and sha256(json.dumps(observed, ensure_ascii=True,
                       separators=(",", ":")).encode("ascii")).hexdigest() == PRODUCTION_MAP_SHA256,
            "The entire original production source inventory differs.")
    lock = json.loads(raw(source / "packaging/windows-python.json"))
    require(lock["download"]["url"] == URL and lock["download"]["sha256"] == ARCHIVE_SHA
            and (lock["download"]["major"], lock["download"]["minor"],
                 lock["download"]["patch"]) == (3, 11, 18), "Original runtime lock differs.")
    return source


def prepare(source, work):
    source = admit_source(source)
    work = new_directory(work)
    # Reuse the exact reviewed application rows; no full desktop/model install.
    lock = raw(source / "packaging/windows-cp311.lock").decode("utf-8")
    import re
    blocks = re.split(r"\n(?=[a-z][a-z0-9-]*==)", lock)
    chosen = [block for block in blocks
              if block.startswith(("filelock==", "platformdirs=="))]
    require(len(chosen) == 2 and chosen[0].startswith("filelock==3.29.0 ")
            and chosen[1].startswith("platformdirs==4.10.0 "), "Test dependency rows changed.")
    import tomllib
    project = tomllib.loads(raw(source / "pyproject.toml").decode("utf-8"))["project"]
    require("pytest==9.0.2" in project["optional-dependencies"]["test"]
            and "packaging>=25,<27" in project["optional-dependencies"]["test"],
            "Original test dependency declaration changed.")
    (work / "fixture-deps.lock").write_bytes(("\n".join(chosen) + "\n").encode("ascii"))
    write_json(work / "authority.json", {"source": SOURCE, "source_tree": SOURCE_TREE,
        "source_blobs": PINS, "archive_url": URL, "archive_size": ARCHIVE_SIZE,
        "archive_sha256": ARCHIVE_SHA, "publisher_release": 441136779,
        "publisher_asset": 733710929, "test_module": TEST_MODULE, "expected_cases": EXPECTED_CASES,
        "production_files": PRODUCTION_FILES, "production_map_sha256": PRODUCTION_MAP_SHA256,
        "historical_source": HISTORICAL_SOURCE, "historical_run": HISTORICAL_RUN,
        "fixture_changes": FIXTURE_CHANGES,
        "historical_installed_bulk_failure_traceback": "NOT_RETAINED_BEFORE_TIMEOUT",
        "original_fixture_observation": "78_PASS_1_UTF8_LOCALE_FAILURE_AND_35_CACHE_DIFFERENCES",
        "historical_writer": "NOT_ESTABLISHED"})
    return work


class FixedRedirect(urllib.request.HTTPRedirectHandler):
    count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.count += 1
        parsed = urllib.parse.urlsplit(newurl)
        require(self.count <= 5 and parsed.scheme == "https" and not parsed.username
                and not parsed.password and parsed.port in (None, 443)
                and parsed.hostname in {"github.com", "release-assets.githubusercontent.com",
                                        "objects.githubusercontent.com"}, "Unapproved archive redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(work):
    work = ordinary(work, directory=True)
    target = work / "python-original.tar.gz"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), FixedRedirect())
    start, size, value = time.monotonic(), 0, sha256()
    with opener.open(urllib.request.Request(URL, headers={"User-Agent": "public-pyc-cause/1"}),
                     timeout=30) as response, target.open("xb") as output:
        require(response.status == 200, "Original archive HTTP status differs.")
        if response.headers.get("Content-Length") is not None:
            require(int(response.headers["Content-Length"]) == ARCHIVE_SIZE,
                    "Original archive HTTP length differs.")
        while block := response.read(1024 * 1024):
            size += len(block)
            require(size <= ARCHIVE_SIZE and time.monotonic() - start <= 150,
                    "Archive download exceeds its fixed bound.")
            value.update(block)
            output.write(block)
    require(size == ARCHIVE_SIZE and value.hexdigest() == ARCHIVE_SHA
            and digest(target) == {"size": ARCHIVE_SIZE, "sha256": ARCHIVE_SHA},
            "Original archive bytes differ.")
    return target


def extract(archive, arm):
    unpacked = new_directory(arm / "unpacked")
    with tarfile.open(archive, "r:gz") as opened:
        members, names, total = [], set(), 0
        for member in opened:
            name = member.name.rstrip("/")
            path = PurePosixPath(name)
            require(name and "\\" not in name and ":" not in name
                    and not path.is_absolute() and all(part not in ("", ".", "..") for part in path.parts)
                    and path.parts[0] == "python"
                    and name.casefold() not in names and (member.isdir() or member.isfile()),
                    "Archive contains an unexpected member.")
            names.add(name.casefold())
            total += member.size
            require(len(names) <= MAX_FILES and total <= MAX_BYTES
                    and 0 <= member.size <= 128 * 1024**2, "Archive extraction budget exceeded.")
            members.append(member)
        opened.extractall(unpacked, members=members, filter="data")
    require({p.name for p in unpacked.iterdir()} == {"python"}, "Unexpected archive root.")
    # Same extractall(data) then move as the original full bundle builder.
    shutil.move(str(unpacked / "python"), str(arm / "runtime"))
    unpacked.rmdir()
    return ordinary(arm / "runtime", directory=True)


def source_path(source, dependencies=None):
    paths = [str(source / "src"), str(source)]
    if dependencies is not None:
        paths.append(str(ordinary(dependencies, directory=True)))
    sys.path[:0] = paths


def run_case(args):
    import locale
    import xml.etree.ElementTree as ET
    source = admit_source(args.source)
    arm = ordinary(args.work, directory=True)
    runtime = ordinary(arm / "runtime", directory=True)
    environment = ordinary(arm / ".venv", directory=True)
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 18)
            and Path(sys.base_prefix).resolve() == runtime
            and Path(sys.prefix).resolve() == environment
            and Path(sys.executable).resolve() == environment / "Scripts/python.exe"
            and sys.flags.isolated == 1 and sys.dont_write_bytecode is True
            and sys.flags.utf8_mode == 0,
            "The fixture parent must preserve the original isolated non-UTF8-mode venv.")
    source_path(source)
    import pytest
    from importlib.metadata import version
    import carr_library
    import bootstrap
    from carr_library.audio import capture_process, windows_job
    require(version("pytest") == "9.0.2" and version("filelock") == "3.29.0"
            and version("platformdirs") == "4.10.0",
            "Original fixture dependency identity differs.")
    original = raw(source / TEST_MODULE)
    children, launches, primary = [], [], None
    original_init = windows_job.JobProcess.__init__
    reports, nodes, observer_errors = [], [], []
    result_path = arm / "results.xml"
    report = {"schema": "resonance.diarization-fixture-case/1", "status": "FAIL",
              "source": SOURCE, "source_tree": SOURCE_TREE,
              "test_module": TEST_MODULE, "fixture_modified_in_memory": False,
              "fixture_changes": FIXTURE_CHANGES, "historical_source": HISTORICAL_SOURCE,
              "historical_run": HISTORICAL_RUN,
              "original_module_sha256": sha256(original).hexdigest(),
              "parent_python": sys.executable, "parent_prefix": sys.prefix,
              "parent_base_prefix": sys.base_prefix, "isolated": sys.flags.isolated,
              "dont_write_bytecode": sys.dont_write_bytecode,
              "utf8_mode": sys.flags.utf8_mode, "locale_encoding": locale.getencoding(),
              "preferred_encoding": locale.getpreferredencoding(False),
              "stdout_encoding": sys.stdout.encoding,
              "package_origin": str(Path(carr_library.__file__).resolve()),
              "bootstrap_origin": str(Path(bootstrap.__file__).resolve()),
              "package_scope": "EXACT_SOURCE_APIS_UNDER_ORIGINAL_STOCK_VENV",
              "historical_writer": "NOT_ESTABLISHED",
              "neural_inference_or_full_bundle": "NOT_RUN"}

    def observed_init(child, command, **options):
        # Construct passive metadata before acquisition. Keep the real class,
        # constructor arguments, returned instance and original cleanup paths.
        row = {"argv": [str(item) for item in command],
               "cwd": str(options.get("cwd")),
               "bytecode_environment": (options.get("env") or {}).get("PYTHONDONTWRITEBYTECODE"),
               "utf8_environment": (options.get("env") or {}).get("PYTHONUTF8")}
        returned = original_init(child, command, **options)
        children.append(child)
        row.update(pid=child.pid, backend=type(child).__name__)
        launches.append(row)
        return returned

    class Observe:
        def pytest_collection_finish(self, session):
            nodes.extend(item.nodeid for item in session.items)
            require(len(nodes) == EXPECTED_CASES and len(set(nodes)) == EXPECTED_CASES
                    and all(node.startswith(TEST_MODULE + "::") for node in nodes)
                    and nodes[8] == NINTH_CASE,
                    "The unchanged whole-module collection is not the original 79 cases.")

        def pytest_runtest_logreport(self, report):
            try:
                row = {"nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
                       "duration": report.duration, "wasxfail": getattr(report, "wasxfail", None)}
                if report.failed:
                    row["longrepr"] = str(report.longrepr)
                    row["sections"] = list(report.sections)
                    # ASCII JSON preserves actual Unicode failure text even under
                    # the original cp1252 parent stream. No test outcome changes.
                    print("DIARIZATION_FAILURE " + json.dumps(row, ensure_ascii=True,
                          sort_keys=True, allow_nan=False), flush=True)
                reports.append(row)
            except BaseException as error:
                observer_errors.append(type(error).__name__ + ": " + str(error))

    argv = ["-o", "addopts=", "-o", "pythonpath=", "-o", "xfail_strict=true",
            "--import-mode=importlib", "-vv", "--tb=long",
            "-o", "cache_dir=" + str(arm / "pytest-cache"),
            "--basetemp=" + str(arm / "pytest-temp"),
            "--junitxml=" + str(result_path), TEST_MODULE]
    report["pytest_argv"] = argv
    code = None
    try:
        os.chdir(source)
        with pytest.MonkeyPatch.context() as change:
            change.setattr(windows_job.JobProcess, "__init__", observed_init)
            code = int(pytest.main(argv, plugins=[Observe()]))
        require(code in (0, 1), "Original pytest did not complete ordinary case execution.")
        require(not observer_errors, "Failure-report observation itself failed.")
        cases = list(ET.fromstring(raw(result_path, 4 * 1024**2)).iter("testcase"))
        identifiers = [(item.get("classname"), item.get("name")) for item in cases]
        require(len(cases) == len(set(identifiers)) == EXPECTED_CASES,
                "The original 79 cases did not reach a complete unique JUnit receipt.")
        require(raw(source / TEST_MODULE) == original,
                "The original test module changed during observation.")
        report.update(collected=len(nodes), nodeids=nodes, phase_reports=reports,
                      passed=sum(not any(item.find(tag) is not None
                                 for tag in ("failure", "error", "skipped")) for item in cases),
                      failed=sum(item.find("failure") is not None for item in cases),
                      errors=sum(item.find("error") is not None for item in cases),
                      skipped=sum(item.find("skipped") is not None for item in cases),
                      pytest_exit=code, original_assertions="UNCHANGED",
                      status="OBSERVED_TEST_PASS" if code == 0 else "OBSERVED_TEST_FAILURE")
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error),
                           "traceback": traceback.format_exc()}
    finally:
        # A later emergency cleanup must not manufacture the original
        # operation's successful family-settlement observation.
        originally_settled = bool(children) and all(
            isinstance(child, windows_job.JobProcess)
            and getattr(child, "_carr_family_quiescent", False) is True
            and child.poll() is not None for child in children)
        for child in children:
            try:
                if not getattr(child, "_carr_family_quiescent", False):
                    capture_process.stop_owned_process(child)
            except BaseException as cleanup:
                if primary is None:
                    primary = cleanup
                else:
                    primary.add_note("Original family cleanup also failed: " + str(cleanup)[:1024])
        report["launches"] = launches
        report["original_family_settlement_observed"] = originally_settled
        report["observer_restored"] = windows_job.JobProcess.__init__ is original_init
        report["all_owned_families_settled"] = originally_settled and all(
            isinstance(child, windows_job.JobProcess)
            and getattr(child, "_carr_family_quiescent", False) is True
            and child.poll() is not None for child in children)
        report["observer_errors"] = observer_errors
        if (not report["all_owned_families_settled"] or not report["observer_restored"]) and primary is None:
            primary = ValueError("Actual original owned child families did not settle.")
        if primary is not None:
            report["status"] = "FAIL"
            report["primary_error"] = {"type": type(primary).__name__, "message": str(primary),
                                      "notes": getattr(primary, "__notes__", [])}
        try:
            write_json(arm / "case.json", report)
        except BaseException as publication:
            if primary is None:
                raise
            primary.add_note("Case receipt also failed: " + str(publication)[:1024])
    if primary is not None:
        raise primary
    return code

def comparison(before, after):
    require(set(before) <= set(after), "A runtime file disappeared.")
    changed = {name: {"before": before.get(name), "after": after[name]}
               for name in after if before.get(name) != after[name]}
    require(all(name.startswith("Lib/") and "/__pycache__/" in name and name.endswith(".pyc")
                for name in changed), "A non-cache runtime file changed.")
    return changed


def copy_dependencies(dependencies, environment):
    """Copy only the already acquired test packages outside the sealed runtime."""
    source = ordinary(dependencies, directory=True)
    target = ordinary(environment / "Lib/site-packages", directory=True)
    require(not list(target.iterdir()), "The fresh stock venv site-packages is not empty.")
    before = inventory(source)
    require(before and len(before) <= 4096 and sum(r["size"] for r in before.values()) <= 128 * 1024**2,
            "Original synthetic-test dependencies exceed their bound.")
    for name in before:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        ordinary(destination.parent, directory=True)
        with (source / name).open("rb", buffering=0) as reader, destination.open("xb", buffering=0) as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
        require(digest(destination) == before[name], "Copied test dependency differs.")
    require(inventory(source) == inventory(target) == before,
            "Original or copied synthetic-test dependency bytes changed.")
    return before


def supervise(args):
    source = admit_source(args.source)
    work, dependencies = ordinary(args.work, directory=True), ordinary(args.dependencies, directory=True)
    archive = work / "python-original.tar.gz"
    require(digest(archive) == {"size": ARCHIVE_SIZE, "sha256": ARCHIVE_SHA},
            "The exact original archive is required before execution.")
    require(os.name == "nt" and shutil.disk_usage(work).free >= 2 * 1024**3,
            "An ordinary Windows host with 2 GiB free space is required.")
    source_path(source)
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    overall = {"schema": "resonance.diarization-causal-observation/1", "status": "FAIL",
               "source": SOURCE, "source_tree": SOURCE_TREE, "archive_sha256": ARCHIVE_SHA,
               "historical_writer": "NOT_ESTABLISHED", "fixture_changes": FIXTURE_CHANGES,
               "historical_source": HISTORICAL_SOURCE, "historical_run": HISTORICAL_RUN,
               "limits": "One corrected whole 79-case module; no models or application bundle."}
    primary, pytest_exit = None, None
    try:
        arm = new_directory(work / "corrected")
        runtime = extract(archive, arm)
        original = inventory(runtime)
        require(len(original) == 4019, "The exact original runtime file count differs.")
        write_json(work / "archive-inventory.json", original)
        environment = {key: value for key, value in os.environ.items()
                       if not key.upper().startswith("PYTHON")}
        environment.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        create = [str(runtime / "python.exe"), "-I", "-B", "-X", "utf8", "-c",
            "import sys,venv; venv.EnvBuilder(with_pip=False, clear=False, symlinks=False).create(sys.argv[1])",
            str(arm / ".venv")]
        created = run_process(create, cwd=str(arm), env=environment, owned_tree=True,
            allow_failure=True, budget=AudioBudget(timeout=60, max_log_bytes=1024*1024))
        (arm / "venv-stdout.txt").write_bytes(created.stdout)
        (arm / "venv-stderr.txt").write_bytes(created.stderr)
        require(created.returncode == 0, "Original stock venv creation failed.")
        dependency_inventory = copy_dependencies(dependencies, arm / ".venv")
        write_json(work / "dependency-inventory.json", dependency_inventory)
        before, cache_before = inventory(runtime), cache_state(runtime)
        require(before == original, "Diagnostic environment preparation changed sealed runtime bytes.")
        write_json(arm / "before-inventory.json", before)
        write_json(arm / "copyreg-before.json", cache_before)
        cfg = raw(arm / ".venv/pyvenv.cfg", 8192)
        write_json(arm / "venv.json", {"argv": create, "returncode": created.returncode,
            "seconds": created.elapsed, "configuration_utf8": cfg.decode("utf-8"),
            "configuration_sha256": sha256(cfg).hexdigest(), "runtime_unchanged": True})
        # Exact failed bulk parent flags: -I ignores the ambient PYTHONUTF8.
        # Only the reviewed five-line source fixture correction is selected.
        command = [str(arm / ".venv/Scripts/python.exe"), "-I", "-B",
                   str(Path(__file__).resolve()), "case", "--source", str(source),
                   "--work", str(arm), "--arm", "corrected"]
        outcome, original_failure, observed_after = None, None, {}
        try:
            outcome = run_process(command, cwd=str(arm), env=environment, owned_tree=True,
                allow_failure=True, budget=AudioBudget(timeout=180, max_log_bytes=4*1024*1024))
        except BaseException as error:
            original_failure = error
        for filename, observe in (
                ("after-inventory.json", lambda: inventory(runtime)),
                ("copyreg-after.json", lambda: cache_state(runtime))):
            try:
                value = observe()
                write_json(arm / filename, value)
                observed_after[filename] = value
            except BaseException as secondary:
                if original_failure is None:
                    original_failure = secondary
                else:
                    original_failure.add_note("After-observation also failed (" + filename + "): "
                                              + str(secondary)[:1024])
        if outcome is not None:
            for filename, data in (("stdout.txt", outcome.stdout), ("stderr.txt", outcome.stderr)):
                try:
                    (arm / filename).write_bytes(data)
                except BaseException as secondary:
                    if original_failure is None:
                        original_failure = secondary
                    else:
                        original_failure.add_note("Original stream retention also failed (" + filename + "): "
                                                  + str(secondary)[:1024])
        if original_failure is not None:
            raise original_failure
        after, cache_after = observed_after["after-inventory.json"], observed_after["copyreg-after.json"]
        require(outcome is not None and outcome.returncode in (0, 1),
                "Original whole-module child did not complete ordinary pytest execution.")
        case = json.loads(raw(arm / "case.json"))
        require(case["status"] in ("OBSERVED_TEST_PASS", "OBSERVED_TEST_FAILURE")
                and case["all_owned_families_settled"] is True
                and case["collected"] == EXPECTED_CASES
                and case["pytest_exit"] == outcome.returncode,
                "Original whole-module observation or owned settlement is incomplete.")
        changed = comparison(before, after)
        result = {"status": "OBSERVED", "changed": changed, "copyreg_rewritten": CACHE in changed,
                  "seconds": outcome.elapsed, "case": case,
                  "before": cache_before, "after": cache_after}
        write_json(arm / "result.json", result)
        require(outcome.returncode == 0 and case["status"] == "OBSERVED_TEST_PASS"
                and case["passed"] == EXPECTED_CASES
                and case["failed"] == case["errors"] == case["skipped"] == 0
                and all(row["wasxfail"] is None for row in case["phase_reports"])
                and case["original_family_settlement_observed"] is True
                and case["observer_restored"] is True,
                "The corrected whole 79 cases or original owned settlement did not pass.")
        require(after == before == original and len(after) == 4019 and not changed,
                "The corrected fixtures changed the original sealed runtime.")
        require(digest(archive) == {"size": ARCHIVE_SIZE, "sha256": ARCHIVE_SHA},
                "The retained original archive changed.")
        require(inventory(dependencies) == dependency_inventory,
                "The acquired external dependency inputs changed.")
        admit_source(source)
        pytest_exit = outcome.returncode
        overall.update(status="PASS", pytest_exit=pytest_exit, result=result,
            interpretation="All original 79 assertions passed with the explicit fixture correction; "
                           "the original 4,019 runtime files remained byte-identical. "
                           "The historical failed observation remains FAIL; no complete bundle "
                           "or speaker-quality qualification is inherited.")
    except BaseException as error:
        primary = error
        overall.update(error={"type": type(error).__name__, "message": str(error),
                              "traceback": traceback.format_exc()})
        raise
    finally:
        try:
            write_json(work / "summary.json", overall)
        except BaseException as publication:
            if primary is None:
                raise
            primary.add_note("Diagnostic summary also failed: " + str(publication)[:1024])
    return pytest_exit

def emit(work):
    work = ordinary(work, directory=True)
    paths = [work / "authority.json", work / "archive-inventory.json", work / "dependency-inventory.json", work / "summary.json"]
    for name in ARMS:
        paths += [work / name / filename for filename in (
            "before-inventory.json", "copyreg-before.json", "venv.json",
            "venv-stdout.txt", "venv-stderr.txt", "case.json", "after-inventory.json",
            "copyreg-after.json", "result.json", "results.xml", "stdout.txt", "stderr.txt")]
    retained = new_directory(work / "retained-text")
    total, records, absent = 0, {}, []
    for path in paths:
        relative = path.relative_to(work).as_posix()
        if not path.exists():
            absent.append(relative)
            print("DIARIZATION_ABSENT " + json.dumps(relative), flush=True)
            continue
        data = raw(path, 8 * 1024**2)
        total += len(data)
        require(total <= 12 * 1024**2, "Fixed diagnostic text exceeds its aggregate bound.")
        target = retained / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb", buffering=0) as stream:
            require(stream.write(data) == len(data), "A fixed diagnostic copy was incomplete.")
            stream.flush()
            os.fsync(stream.fileno())
        require(raw(path, 8 * 1024**2) == data == raw(target, 8 * 1024**2),
                "Original or copied diagnostic bytes changed.")
        pin = {"bytes": len(data), "sha256": sha256(data).hexdigest()}
        records[relative] = pin
        print("DIARIZATION_RECORD " + json.dumps({"name": relative, **pin,
              "encoding": "base64", "chunk_bytes": 8192}, sort_keys=True), flush=True)
        for offset in range(0, len(data), 8192):
            part = data[offset:offset + 8192]
            print("DIARIZATION_BYTES " + json.dumps({"name": relative, "offset": offset,
                  "bytes": len(part), "sha256": sha256(part).hexdigest(),
                  "base64": base64.b64encode(part).decode("ascii")}, sort_keys=True), flush=True)
        print("DIARIZATION_END " + json.dumps({"name": relative, **pin}, sort_keys=True), flush=True)
    require({p.relative_to(retained).as_posix() for p in retained.rglob("*") if p.is_file()}
            == set(records), "The fixed retained text has an extra or missing member.")
    write_json(retained / "retention.json", {"schema": "resonance.diarization-text-retention/1",
        "files": records, "bytes": total, "absent": absent, "runtime_model_audio_uploads": "NONE"})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "download", "run", "case", "emit"))
    parser.add_argument("--source", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--dependencies", type=Path)
    parser.add_argument("--arm", choices=ARMS)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.source, args.work)
    elif args.mode == "download":
        download(args.work)
    elif args.mode == "run":
        raise SystemExit(supervise(args))
    elif args.mode == "case":
        raise SystemExit(run_case(args))
    else:
        emit(args.work)


if __name__ == "__main__":
    main()
