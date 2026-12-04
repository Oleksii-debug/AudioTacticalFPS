"""Observe a public synthetic native-child cache boundary on disposable runtimes.

This is not an application build, an installer qualification, or a historical
cause assertion. Four arms invoke one unchanged original positive test. Only its
in-memory child PID record gains read-only observations. The deliberately stale
cache arms are authored controls; pristine arms preserve original archive bytes.
"""
from __future__ import annotations

import argparse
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
import urllib.parse
import urllib.request

SOURCE = "4633cfb4791dc081e58efd66fd77a0ae21f1c521"
SOURCE_TREE = "e1bea9c1614ef31c2ca944059edf3dd816b3c79c"
PINS = {
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/windows-cp311.lock": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "tests/__init__.py": "6cb70d1a964de7a5d84e0cef9e1cbc075d3fa331",
    "tests/audio/test_dordiai_native_child.py": "8ec04890c8d7893755b09612291a86f9720bf313",
    "tests/audio/test_dordiai_discovery.py": "2b579fc2486cc39d64c914d9bf3f6d06fd0f5599",
    "tests/audio/test_owned_audio_processes.py": "7933c55f8e7240766e18ec2c5b803411648055d0",
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/audio/engines.py": "dcc94b74cb4462f15cd8c6f66054440e13ac396c",
    "src/carr_library/audio/model_manifest.py": "020c17afb5aca0582683b851c43b99495b464536",
    "src/carr_library/audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/audio/dordiai_worker.py": "da0a4bde7734fc0a2fdea98fd5a5b2080c260fdd",
    "src/carr_library/audio/dordiai_discovery.py": "950cb851039120f4b2051154dfd0a837db74eac3",
    "src/carr_library/audio/jobs.py": "0f837dcf54b2385e7042ea7602f13b78006ecbec",
    "src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "src/carr_library/audio/models.py": "ac5ee95acb8ed49994e8b37e4c6d621354b7e0d3",
    "src/carr_library/audio/ffmpeg.py": "7fa1564461d3fb3feff29eeef2f02e35f38b5c0e",
    "src/carr_library/audio/mp3_gapless.py": "cacbc88cbcccc913c8ac70152fea51d514176b12",
    "src/carr_library/audio/paths.py": "232c3ab4368962433fa17c4cc2487776cbf76c8f",
    "src/carr_library/native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18"
}
URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
       "20261110/cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
ARCHIVE_SHA = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
ARCHIVE_SIZE = 25470122
TEST = "test_manifest_capability_runs_only_owned_reviewed_child_and_reaps_it"
CACHE = "Lib/__pycache__/base64.cpython-311.pyc"
SOURCE_FILE = "Lib/base64.py"
ARMS = ("pristine_original", "pristine_fixture_flag",
        "stale_original", "stale_fixture_flag")
MAX_FILES, MAX_BYTES = 20000, 1024**3
OBSERVED_PID = ("{'pid':os.getpid(),'argv':sys.argv,'executable':sys.executable,"
                "'base_prefix':sys.base_prefix,'dont_write_bytecode':sys.dont_write_bytecode,"
                "'base64_file':base64.__file__,'base64_cached':base64.__cached__,"
                "'dont_write_env':os.environ.get('PYTHONDONTWRITEBYTECODE')}")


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
    require(len(data) >= 16, "The original base64 cache has no complete header.")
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


def make_stale(root):
    before = cache_state(root)
    cached = root / CACHE
    original = raw(cached, 1024 * 1024)
    stamp = before["source"]["mtime_integer"] ^ 1
    changed = original[:4] + struct.pack("<III", 0, stamp,
                                        before["source"]["size"] & 0xffffffff) + original[16:]
    cached.write_bytes(changed)
    after = cache_state(root)
    require(not after["cache"]["timestamp_and_size_match"]
            and before["source"] == after["source"]
            and raw(cached, 1024 * 1024)[16:] == original[16:], "Stale control was not exact.")
    return {"authored_control": "Only the original pyc header is replaced with a mismatching timestamp.",
            "before": before, "after": after}


def source_path(source, dependencies=None):
    paths = [str(source / "src"), str(source)]
    if dependencies is not None:
        paths.append(str(ordinary(dependencies, directory=True)))
    sys.path[:0] = paths


def run_case(args):
    source = admit_source(args.source)
    arm = ordinary(args.work, directory=True)
    runtime = ordinary(arm / "runtime", directory=True)
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 18)
            and Path(sys.base_prefix).resolve() == runtime
            and Path(sys._base_executable).resolve() == runtime / "python.exe"
            and sys.flags.isolated == 1 and sys.dont_write_bytecode is True,
            "The test parent is not the original disposable isolated runtime.")
    source_path(source, args.dependencies)
    import pytest
    from importlib.metadata import version
    from tests.audio import test_dordiai_native_child as fixture
    from tests.audio import test_dordiai_discovery as discovery
    from carr_library.audio import engines, capture_process, windows_job
    require(version("pytest") == "9.0.2" and version("filelock") == "3.29.0"
            and version("platformdirs") == "4.10.0", "Fixture dependency identity differs.")
    original_child = fixture.CHILD
    require(original_child.count("{'pid':os.getpid()}") == 1, "Original PID observation differs.")
    observed_child = original_child.replace("{'pid':os.getpid()}", OBSERVED_PID)
    children, launches, primary = [], [], None
    report = {"schema": "carr.pyc-fixture-case/1", "arm": args.arm, "status": "FAIL",
              "original_test": TEST, "parent_python": sys.executable,
              "parent_isolated": sys.flags.isolated, "parent_dont_write_bytecode": sys.dont_write_bytecode,
              "original_child_sha256": sha256(original_child.encode()).hexdigest(),
              "observed_child_sha256": sha256(observed_child.encode()).hexdigest(),
              "observation_only_change": "Additional fields in the existing PID JSON record."}
    fixture_root = new_directory(arm / "fixture")
    actual_start = engines.start_owned_process

    def observed_start(command, **options):
        child = actual_start(command, **options)
        children.append(child)
        launches.append({"argv": list(command), "cwd": str(options.get("cwd")),
                         "pid": child.pid, "backend": type(child).__name__,
                         "bytecode_environment": options["env"].get("PYTHONDONTWRITEBYTECODE")})
        return child

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(fixture, "CHILD", observed_child)
            patch.setattr(engines, "start_owned_process", observed_start)
            require("PYTHONDONTWRITEBYTECODE" not in os.environ,
                    "The parent must not supply the fixture-only treatment.")
            if args.arm.endswith("fixture_flag"):
                patch.setenv("PYTHONDONTWRITEBYTECODE", "1")
            installed = discovery.installed.__wrapped__(fixture_root, patch)
            # Original test function and original fixtures, assertions, native
            # argv admission, PCM transport and family cleanup all execute.
            getattr(fixture, TEST)(installed, fixture_root, patch)
            native = json.loads(raw(fixture_root / "native-child.json", 32768))
            model = installed[1] / "models/native-demo"
            expected = ["serve-pipe", "--config", str(model / "settings.json"),
                        "--profiles", str(installed[1] / "models/voices/fixture-profiles")]
            require(native["argv"] == expected and Path(native["executable"]).resolve() ==
                    model / "voice-child.exe" and Path(native["base_prefix"]).resolve() == runtime,
                    "Actual native CLI or Python home differs.")
            require(Path(native["base64_file"]).resolve() == runtime / SOURCE_FILE
                    and Path(native["base64_cached"]).resolve() == runtime / CACHE,
                    "The native child used a different standard library.")
            fixed = args.arm.endswith("fixture_flag")
            require(native["dont_write_bytecode"] is fixed
                    and native["dont_write_env"] == ("1" if fixed else None),
                    "The child did not observe the intended fixture-only environment.")
            require(len(children) == 2 and all(isinstance(child, windows_job.JobProcess)
                    and getattr(child, "_carr_family_quiescent", False) is True
                    and child.poll() is not None for child in children),
                    "The actual original Windows families did not settle.")
            report.update(native=native, native_argv=[native["executable"], *native["argv"]],
                          original_test_returned=True, native_not_running=True)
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
                    primary.add_note("Diagnostic family cleanup also failed: " + str(cleanup)[:1024])
        report["launches"] = launches
        report["all_owned_families_settled"] = bool(children) and all(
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
            primary.add_note("Diagnostic report also failed: " + str(publication)[:1024])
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
    overall = {"schema": "carr.pyc-causal-observation/1", "status": "FAIL",
               "source": SOURCE, "archive_sha256": ARCHIVE_SHA,
               "historical_cause": "NOT_ESTABLISHED",
               "limits": "Four original positive fixture calls; no models, full build, or application admission."}
    primary = None
    try:
        for name in ARMS:
            arm = new_directory(work / name)
            runtime = extract(archive, arm)
            original = inventory(runtime)
            if first_inventory is None:
                first_inventory = original
                write_json(work / "archive-inventory.json", original)
            require(original == first_inventory, "Fresh runtime copies are not byte-identical.")
            if name.startswith("stale_"):
                write_json(arm / "stale-control.json", make_stale(runtime))
            before, base64_before = inventory(runtime), cache_state(runtime)
            write_json(arm / "before-inventory.json", before)
            write_json(arm / "base64-before.json", base64_before)
            # Reproduce the original absent bytecode environment explicitly.
            # The treatment is applied only inside the selected test fixture.
            environment = {key: value for key, value in os.environ.items()
                           if not key.upper().startswith("PYTHON")}
            environment.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1")
            command = [str(runtime / "python.exe"), "-I", "-B", str(Path(__file__).resolve()),
                       "case", "--source", str(source), "--work", str(arm),
                       "--dependencies", str(dependencies), "--arm", name]
            outcome = None
            try:
                outcome = run_process(command, cwd=str(arm), env=environment, owned_tree=True,
                    allow_failure=True, budget=AudioBudget(timeout=60, max_log_bytes=1024*1024))
            finally:
                after, base64_after = inventory(runtime), cache_state(runtime)
                write_json(arm / "after-inventory.json", after)
                write_json(arm / "base64-after.json", base64_after)
                if outcome is not None:
                    (arm / "stdout.txt").write_bytes(outcome.stdout)
                    (arm / "stderr.txt").write_bytes(outcome.stderr)
            require(outcome is not None and outcome.returncode == 0, "Original positive fixture failed: " + name)
            case = json.loads(raw(arm / "case.json"))
            require(case["status"] == "PASS" and case["all_owned_families_settled"],
                    "Actual fixture did not establish normal ownership cleanup.")
            changed = comparison(before, after)
            fixed = name.endswith("fixture_flag")
            require(not fixed or not changed, "Fixture-only suppression did not preserve the full runtime.")
            if name == "stale_original":
                require(CACHE in changed and base64_after["cache"]["flags"] == 0
                        and base64_after["cache"]["timestamp_and_size_match"],
                        "The explicit stale-cache control did not recompile base64.")
            if name == "stale_fixture_flag":
                require(not base64_after["cache"]["timestamp_and_size_match"],
                        "The suppressed stale cache was unexpectedly repaired.")
            results[name] = {"status": "PASS", "changed": changed,
                             "base64_rewritten": CACHE in changed, "seconds": outcome.elapsed,
                             "test": case, "before": base64_before, "after": base64_after}
            write_json(arm / "result.json", results[name])
        require(digest(archive) == {"size": ARCHIVE_SIZE, "sha256": ARCHIVE_SHA},
                "Original retained archive changed.")
        admit_source(source)
        overall.update(status="PASS", arms=results, mechanism="CONFIRMED_BY_AUTHORED_STALE_CONTROL",
            pristine_base64_rewrite_observed=results["pristine_original"]["base64_rewritten"],
            interpretation=("A pristine repetition observes this source/runtime path, not the missing "
                            "historical pyc header. The original full-run cause remains unproven."),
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
            "stale-control.json", "before-inventory.json",
            "base64-before.json", "case.json", "after-inventory.json", "base64-after.json",
            "result.json", "stdout.txt", "stderr.txt")]
    total = 0
    for path in paths:
        if not path.exists():
            print("PYC_DIAGNOSTIC_ABSENT " + path.relative_to(work).as_posix(), flush=True)
            continue
        data = raw(path, 8 * 1024**2)
        total += len(data)
        require(total <= 12 * 1024**2, "Fixed diagnostic text exceeds its aggregate bound.")
        print("PYC_DIAGNOSTIC_BEGIN " + json.dumps({"name": path.relative_to(work).as_posix(),
              "size": len(data), "sha256": sha256(data).hexdigest()}, sort_keys=True), flush=True)
        print(data.decode("utf-8", errors="backslashreplace"), end="", flush=True)
        print("\nPYC_DIAGNOSTIC_END", flush=True)
        require(raw(path, 8 * 1024**2) == data, "Emitted diagnostic bytes changed.")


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
