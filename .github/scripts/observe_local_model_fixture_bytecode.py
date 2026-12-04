"""Observe the exact local-model test's Python descendant bytecode boundary.

Two fresh copies of the original public CPython run both unchanged cancel and
interrupt fixture cases. The sole treatment adds -B to the authored grandchild
argv in memory. Real ownership, heartbeat and cleanup assertions are preserved.
No application, model, cache repair or historical writer qualification occurs.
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

SOURCE = "1eae3436afd9c7ea78c326e9651d53a6200c4a50"
SOURCE_TREE = "b9f51430941002b7f96ba1121909f03f26c93248"
PINS = {
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/windows-cp311.lock": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "tests/__init__.py": "6cb70d1a964de7a5d84e0cef9e1cbc075d3fa331",
    "tests/packaging/test_local_model_setup.py": "9545eb4e94160ad83ca00bcc597aed4f50c7b277",
    "packaging/setup_local_model.py": "4368425132eb7ac37d9b7e6fd3889ea1f71b1982",
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/offline_policy.py": "8af7970729ebdbad82c2ebc6888b78efd140bbe5",
    "src/carr_library/assistant/translation_qwen.py": "0ac6f4246ef9d76b69e996081132c2c942dcae8e",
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
URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
       "20261110/cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
ARCHIVE_SHA = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
ARCHIVE_SIZE = 25470122
TEST = "test_real_owned_process_and_descendant_settle_after_cancel_or_interrupt"
CACHE = "Lib/__pycache__/copyreg.cpython-311.pyc"
SOURCE_FILE = "Lib/copyreg.py"
ARMS = ("original", "grandchild_no_bytecode")
MAX_FILES, MAX_BYTES = 20000, 1024**3
ORIGINAL_GRANDCHILD = 'subprocess.Popen([sys.executable,"-c",'
FIXED_GRANDCHILD = 'subprocess.Popen([sys.executable,"-B","-c",'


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
        "publisher_asset": 733710929, "test": TEST, "historical_cause": "NOT_ESTABLISHED"})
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
    source = admit_source(args.source)
    arm = ordinary(args.work, directory=True)
    runtime = ordinary(arm / "runtime", directory=True)
    environment = ordinary(arm / ".venv", directory=True)
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 18)
            and Path(sys.base_prefix).resolve() == runtime
            and Path(sys.prefix).resolve() == environment
            and Path(sys.executable).resolve() == environment / "Scripts/python.exe"
            and sys.flags.isolated == 1 and sys.dont_write_bytecode is True,
            "The fixture parent must be the original isolated disposable venv.")
    source_path(source, args.dependencies)
    import pytest
    from importlib.metadata import version
    from carr_library.audio import capture_process, windows_job
    require(version("pytest") == "9.0.2" and version("filelock") == "3.29.0"
            and version("platformdirs") == "4.10.0", "Original fixture dependency identity differs.")
    path = source / "tests/packaging/test_local_model_setup.py"
    original = raw(path)
    require(original.count(ORIGINAL_GRANDCHILD.encode()) == 1, "The exact authored grandchild differs.")
    selected = (original.replace(ORIGINAL_GRANDCHILD.encode(), FIXED_GRANDCHILD.encode())
                if args.arm == "grandchild_no_bytecode" else original)
    require(selected.replace(FIXED_GRANDCHILD.encode(), ORIGINAL_GRANDCHILD.encode()) == original,
            "The fixture treatment contains another source change.")
    fixture = types.ModuleType("_original_local_model_owned_fixture")
    fixture.__file__ = str(path)
    sys.modules[fixture.__name__] = fixture
    exec(compile(selected, str(path), "exec", dont_inherit=True,
                 optimize=sys.flags.optimize), fixture.__dict__)
    setup = fixture.setup
    original_start = setup.start_owned_process
    children, launches, primary = [], [], None
    report = {"schema": "resonance.copyreg-fixture-case/1", "arm": args.arm, "status": "FAIL",
              "original_test": TEST, "parameters": [], "parent_python": sys.executable,
              "parent_base_prefix": sys.base_prefix, "parent_prefix": sys.prefix,
              "parent_isolated": sys.flags.isolated,
              "parent_dont_write_bytecode": sys.dont_write_bytecode,
              "original_module_sha256": sha256(original).hexdigest(),
              "executed_module_sha256": sha256(selected).hexdigest(),
              "sole_treatment": "Authored grandchild argv adds -B" if args.arm != "original" else "NONE",
              "historical_writer": "NOT_ESTABLISHED"}

    def observed_start(command, **options):
        require(command[:4] == [sys.executable, "-I", "-B", "-c"],
                "The original fixture parent argv changed.")
        expected = FIXED_GRANDCHILD if args.arm != "original" else ORIGINAL_GRANDCHILD
        require(expected in command[4]
                and "PYTHONDONTWRITEBYTECODE" not in options["env"],
                "The exact authored descendant or original native environment differs.")
        child = original_start(command, **options)
        children.append(child)
        launches.append({"argv": list(command), "cwd": str(options.get("cwd")),
                         "pid": child.pid, "backend": type(child).__name__,
                         "bytecode_environment": options["env"].get("PYTHONDONTWRITEBYTECODE")})
        return child

    try:
        with pytest.MonkeyPatch.context() as change:
            change.setattr(setup, "start_owned_process", observed_start)
            require("PYTHONDONTWRITEBYTECODE" not in os.environ,
                    "The diagnostic cannot silently supply an environment treatment.")
            for interrupt in (False, True):
                directory = new_directory(arm / ("interrupt" if interrupt else "cancel"))
                started = time.monotonic()
                getattr(fixture, TEST)(directory, interrupt)
                require(len(children) == len(report["parameters"]) + 1
                        and isinstance(children[-1], windows_job.JobProcess)
                        and children[-1].poll() is not None
                        and getattr(children[-1], "_carr_family_quiescent", False) is True,
                        "The original owned fixture family did not settle.")
                report["parameters"].append({"interrupt": interrupt, "status": "PASS",
                    "original_assertions_returned": True, "heartbeat": digest(directory / "heartbeat"),
                    "elapsed_seconds": time.monotonic() - started})
        require(raw(path) == original, "The original fixture was modified on disk.")
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error),
                           "traceback": traceback.format_exc()}
    finally:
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
        report["all_owned_families_settled"] = len(children) == 2 and all(
            getattr(child, "_carr_family_quiescent", False) is True for child in children)
        if primary is None:
            report["status"] = "PASS"
        else:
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

def comparison(before, after):
    require(set(before) <= set(after), "A runtime file disappeared.")
    changed = {name: {"before": before.get(name), "after": after[name]}
               for name in after if before.get(name) != after[name]}
    require(all(name.startswith("Lib/") and "/__pycache__/" in name and name.endswith(".pyc")
                for name in changed), "A non-cache runtime file changed.")
    return changed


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
    results, first_inventory = {}, None
    overall = {"schema": "resonance.copyreg-causal-observation/1", "status": "FAIL",
               "source": SOURCE, "source_tree": SOURCE_TREE, "archive_sha256": ARCHIVE_SHA,
               "historical_writer": "NOT_ESTABLISHED",
               "limits": "Two original cases in each of two pristine runtime copies; no models/application build."}
    primary = None
    try:
        for name in ARMS:
            arm = new_directory(work / name)
            runtime = extract(archive, arm)
            original = inventory(runtime)
            if first_inventory is None:
                first_inventory = original
                write_json(work / "archive-inventory.json", original)
            require(original == first_inventory, "Fresh original runtimes are not byte-identical.")
            environment = {key: value for key, value in os.environ.items()
                           if not key.upper().startswith("PYTHON")}
            environment.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1")
            # Exact cf4c installer constructor, with no pip, application or package install.
            create = [str(runtime / "python.exe"), "-I", "-B", "-X", "utf8", "-c",
                "import sys,venv; venv.EnvBuilder(with_pip=False, clear=False, symlinks=False).create(sys.argv[1])",
                str(arm / ".venv")]
            created = run_process(create, cwd=str(arm), env=environment, owned_tree=True,
                allow_failure=True, budget=AudioBudget(timeout=60, max_log_bytes=1024*1024))
            (arm / "venv-stdout.txt").write_bytes(created.stdout)
            (arm / "venv-stderr.txt").write_bytes(created.stderr)
            require(created.returncode == 0, "Original stock venv creation failed.")
            before, cache_before = inventory(runtime), cache_state(runtime)
            require(before == original, "Diagnostic environment creation changed sealed runtime bytes.")
            write_json(arm / "before-inventory.json", before)
            write_json(arm / "copyreg-before.json", cache_before)
            cfg = raw(arm / ".venv/pyvenv.cfg", 8192)
            write_json(arm / "venv.json", {"argv": create, "returncode": created.returncode,
                "seconds": created.elapsed, "configuration_utf8": cfg.decode("utf-8"),
                "configuration_sha256": sha256(cfg).hexdigest(), "runtime_unchanged": True})
            command = [str(arm / ".venv/Scripts/python.exe"), "-I", "-B", "-X", "utf8",
                       str(Path(__file__).resolve()), "case", "--source", str(source),
                       "--work", str(arm), "--dependencies", str(dependencies), "--arm", name]
            outcome, original_failure, observed_after = None, None, {}
            try:
                outcome = run_process(command, cwd=str(arm), env=environment, owned_tree=True,
                    allow_failure=True, budget=AudioBudget(timeout=60, max_log_bytes=1024*1024))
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
            require(outcome is not None and outcome.returncode == 0, "Original owned fixture failed: " + name)
            case = json.loads(raw(arm / "case.json"))
            require(case["status"] == "PASS" and case["all_owned_families_settled"]
                    and [row["interrupt"] for row in case["parameters"]] == [False, True]
                    and all(row["original_assertions_returned"] for row in case["parameters"]),
                    "Both original cancel/interrupt assertions must complete.")
            changed = comparison(before, after)
            fixed = name == "grandchild_no_bytecode"
            require(not fixed or not changed, "Explicit grandchild -B did not preserve the complete runtime.")
            results[name] = {"status": "PASS", "changed": changed,
                             "copyreg_rewritten": CACHE in changed, "seconds": outcome.elapsed,
                             "test": case, "before": cache_before, "after": cache_after}
            write_json(arm / "result.json", results[name])
        require(digest(archive) == {"size": ARCHIVE_SIZE, "sha256": ARCHIVE_SHA},
                "The retained original archive changed.")
        admit_source(source)
        overall.update(status="OBSERVED", arms=results,
            mechanism=("ORIGINAL_WRITE_AND_FIXED_PRESERVATION_OBSERVED"
                       if results["original"]["copyreg_rewritten"] else "NO_COPYREG_WRITE_REPRODUCED"),
            interpretation="A fresh exact-runtime repetition does not identify the missing historical writer.",
            fixture_only_suppression_preserved_runtime=True)
    except BaseException as error:
        primary = error
        overall.update(arms=results, error={"type": type(error).__name__, "message": str(error),
                                           "traceback": traceback.format_exc()})
        raise
    finally:
        try:
            write_json(work / "summary.json", overall)
        except BaseException as publication:
            if primary is None:
                raise
            primary.add_note("Diagnostic summary also failed: " + str(publication)[:1024])

def emit(work):
    work = ordinary(work, directory=True)
    paths = [work / "authority.json", work / "archive-inventory.json", work / "summary.json"]
    for name in ARMS:
        paths += [work / name / filename for filename in (
            "before-inventory.json", "copyreg-before.json", "venv.json",
            "venv-stdout.txt", "venv-stderr.txt", "case.json", "after-inventory.json",
            "copyreg-after.json", "result.json", "stdout.txt", "stderr.txt")]
    retained = new_directory(work / "retained-text")
    total, records, absent = 0, {}, []
    for path in paths:
        relative = path.relative_to(work).as_posix()
        if not path.exists():
            absent.append(relative)
            print("COPYREG_ABSENT " + json.dumps(relative), flush=True)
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
        print("COPYREG_RECORD " + json.dumps({"name": relative, **pin,
              "encoding": "base64", "chunk_bytes": 8192}, sort_keys=True), flush=True)
        for offset in range(0, len(data), 8192):
            part = data[offset:offset + 8192]
            print("COPYREG_BYTES " + json.dumps({"name": relative, "offset": offset,
                  "bytes": len(part), "sha256": sha256(part).hexdigest(),
                  "base64": base64.b64encode(part).decode("ascii")}, sort_keys=True), flush=True)
        print("COPYREG_END " + json.dumps({"name": relative, **pin}, sort_keys=True), flush=True)
    require({p.relative_to(retained).as_posix() for p in retained.rglob("*") if p.is_file()}
            == set(records), "The fixed retained text has an extra or missing member.")
    write_json(retained / "retention.json", {"schema": "resonance.copyreg-text-retention/1",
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
        supervise(args)
    elif args.mode == "case":
        run_case(args)
    else:
        emit(args.work)


if __name__ == "__main__":
    main()
