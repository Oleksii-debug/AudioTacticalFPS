"""Bounded measurements of the selected actual sqlite-vec backend.

All vectors are synthetic numeric controls, never language-quality evidence.
The ordinary production query_native path is timed once per case. A separate
fresh owned process calls the same production _child to record its own OS peak
RSS; these two executions are reported separately and must return equal pools.
No benchmark result grants source, quotation, model or publication authority.
"""
import argparse
from contextlib import closing
from hashlib import sha256
import importlib
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory, gettempdir
import time
import tomllib

CASES = (("normal-1024", 1024, False), ("normal-8192", 8192, False),
         ("normal-32768", 32768, False), ("ties-4097", 4097, True))
K = 32
SOURCE = Path(__file__).resolve().parents[1]
MODULES = ("carr_library.search.vector_index", "carr_library.audio.capture_process",
           "carr_library.audio.capture_types", "carr_library.audio.jobs",
           "carr_library.audio.windows_job")
MAX_JSON = 256 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def _offline():
    def deny(event, args):
        if event in ("socket.connect", "socket.connect_ex", "socket.bind", "socket.sendto",
                     "socket.sendmsg", "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyaddr", "socket.getnameinfo"):
            raise OSError("Network access is disabled during native-vector measurements.")
    sys.addaudithook(deny)


def _select(mode):
    if not sys.flags.isolated:
        raise ValueError("Run this measurement with Python -I.")
    if mode == "source":
        sys.path[:0] = [str(SOURCE / "src"), str(SOURCE)]
    elif mode != "installed":
        raise ValueError("Choose an explicit source or installed mode.")
    _offline()
    import carr_library
    import bootstrap
    selected = {"carr_library": Path(carr_library.__file__).resolve().parent,
                "bootstrap": Path(bootstrap.__file__).resolve().parent}
    if mode == "installed" and any(path.is_relative_to(SOURCE) for path in selected.values()):
        raise ValueError("Installed measurement refused source-shadowed packages.")
    if mode == "source" and selected != {
            "carr_library": (SOURCE / "src/carr_library").resolve(),
            "bootstrap": (SOURCE / "bootstrap").resolve()}:
        raise ValueError("Source measurement resolved another application.")
    return selected


def _origins(selected):
    result = {}
    for name in MODULES:
        module = importlib.import_module(name)
        path = Path(module.__file__).resolve(strict=True)
        package = name.split(".", 1)[0]
        relative = path.relative_to(selected[package]).as_posix()
        raw = path.read_bytes()
        if not 0 < len(raw) <= 512 * 1024:
            raise ValueError("Unbounded native measurement source.")
        result[name] = {"relative": relative, "sha256": sha256(raw).hexdigest()}
    return result


def _packaged_identity(selected):
    """Same explicit package inventory as current source/installed acceptance."""
    config = tomllib.loads((SOURCE / "pyproject.toml").read_text(encoding="utf-8"))
    declared = config["tool"]["setuptools"]["packages"]
    if (type(declared) is not list or not declared or len(declared) != len(set(declared))
            or any(type(name) is not str or not all(part.isidentifier() for part in name.split("."))
                   for name in declared)):
        raise ValueError("An exact declared package inventory is required.")
    result = {}
    for package, relative in (("carr_library", "src/carr_library"), ("bootstrap", "bootstrap")):
        source, installed = SOURCE / relative, selected[package]
        expected = {}
        for name in declared:
            if name == package or name.startswith(package + "."):
                directory = source.joinpath(*name.split(".")[1:])
                if not directory.is_dir():
                    raise ValueError("A declared source package is missing.")
                for path in directory.glob("*.py"):
                    expected[path.relative_to(source).as_posix()] = path
        if installed != source.resolve():
            actual = {path.relative_to(installed).as_posix() for path in installed.rglob("*.py")}
            if actual != set(expected):
                raise ValueError("Installed measurement package inventory differs.")
        for name, source_path in expected.items():
            raw = source_path.read_bytes()
            target = installed / name
            if target.is_symlink() or not target.is_file() or target.read_bytes() != raw:
                raise ValueError("Native measurement source/package bytes differ.")
            result[package + "/" + name] = sha256(raw).hexdigest()
    return result


def _read_json(path, bound=MAX_JSON):
    from carr_library.audio.jobs import file_identity, regular_file, verified_reader
    path = Path(path)
    info = regular_file(path)
    if info.st_nlink != 1 or not 0 < info.st_size <= bound:
        raise ValueError("A bounded private JSON file is required.")
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        raw = stream.read(bound + 1)
    if len(raw) != info.st_size or len(raw) > bound:
        raise ValueError("Native measurement JSON changed.")
    def unique(pairs):
        value = {}
        for key, child in pairs:
            if key in value:
                raise ValueError("Duplicate native measurement field.")
            value[key] = child
        return value
    return json.loads(raw, object_pairs_hook=unique)


def _write_json(path, value):
    raw = canonical(value)
    if len(raw) > MAX_JSON:
        raise ValueError("Native measurement output exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw + b"\n")
    return {"sha256": sha256(raw + b"\n").hexdigest(), "bytes": len(raw) + 1}


def peak_rss_bytes():
    if os.name == 'nt':
        # Microsoft documents PeakWorkingSetSize in bytes:
        # https://learn.microsoft.com/windows/win32/api/psapi/ns-psapi-process_memory_counters
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                        *[(name, ctypes.c_size_t) for name in (
                            'PeakWorkingSetSize', 'WorkingSetSize',
                            'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                            'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
                            'PagefileUsage', 'PeakPagefileUsage')]]
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.argtypes = []
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters),
                                             wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),
                                          ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)
    import resource
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == 'darwin' else value * 1024)


def rss_method():
    if os.name == 'nt':
        return 'GetProcessMemoryInfo(PROCESS_MEMORY_COUNTERS).PeakWorkingSetSize; bytes'
    units = 'bytes' if sys.platform == 'darwin' else 'KiB converted to bytes'
    return 'resource.getrusage(RUSAGE_SELF).ru_maxrss; ' + units



def _vector(index, count, ties):
    cosine = .5 if ties else .9 - 1.8 * index / (count - 1)
    return (cosine, math.sqrt(1.0 - cosine * cosine), *((0.0,) * 382))


def _reference(count, ties, check):
    query = (1.0,) + (0.0,) * 383
    result = []
    for index in range(count):
        check()
        # Independent little-endian rounding and scalar cosine; no native
        # distance function, production packer or candidate result is reused.
        values = struct.unpack("<384f", struct.pack("<384f", *_vector(index, count, ties)))
        dot = math.fsum(a * b for a, b in zip(values, query))
        distance = 1.0 - dot / math.sqrt(math.fsum(value * value for value in values))
        result.append((index + 1, distance))
    return tuple(sorted(result, key=lambda row: (row[1], row[0]))[:K])


def _native_request(path, generation, native):
    from base64 import b64encode
    from carr_library.audio.jobs import file_identity, regular_file
    return {"schema": "carr-native-index-request/1", "database": str(path),
            "identity": list(file_identity(regular_file(path))),
            "generation": generation, "native": native,
            "query": b64encode(struct.pack("<384f", 1.0, *((0.0,) * 383))).decode("ascii"),
            "limit": K, "timeout": 60.0}


def _native_measure(request_path, selected):
    from carr_library.search import vector_index
    before = _origins(selected)
    started = time.perf_counter()
    result = vector_index._child(_read_json(request_path, vector_index.MAX_REQUEST))
    elapsed = time.perf_counter() - started
    if _origins(selected) != before:
        raise ValueError("Native measurement origin changed.")
    return {"schema": "carr-native-scope-rss/1", "result": result,
            "native_scan_seconds": elapsed, "native_scan_peak_rss_bytes": peak_rss_bytes(),
            "rss_method": rss_method(), "origins": before,
            "measurement": "fresh owned process calling actual production _child"}


def _owned(args, *, timeout, watch=()):
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    result = run_process([str(Path(sys.executable).resolve()), "-I", "-B", "-X", "utf8",
                          str(Path(__file__).resolve()), *args],
        owned_tree=True, watch=watch,
        budget=AudioBudget(timeout=timeout, max_output_bytes=256 * 1024**2,
                           max_log_bytes=MAX_JSON, reserve_disk_bytes=64 * 1024**2),
        env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                 PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1",
                 HF_HUB_DISABLE_TELEMETRY="1", ORT_DISABLE_TELEMETRY="1"))
    if len(result.stdout) > MAX_JSON or len(result.stderr) > MAX_JSON:
        raise ValueError("Owned native measurement output exceeds its bound.")
    return json.loads(result.stdout)


def _case(name, directory, mode, script_digest, selected):
    from carr_library.application import _SearchBudget
    from carr_library.audio.jobs import checked_directory, regular_file
    from carr_library.search import vector_index
    choices = {label: (count, ties) for label, count, ties in CASES}
    count, ties = choices[name]
    before = _origins(selected)
    directory = checked_directory(directory)
    path = directory / "vectors.sqlite3"
    generation = sha256(canonical({"case": name, "count": count,
                                  "contract": vector_index.CONTRACT})).hexdigest()
    build_deadline = time.monotonic() + 60.0

    def check_build():
        if time.monotonic() >= build_deadline:
            raise TimeoutError("Synthetic native build exceeded its fixed allowance.")

    started = time.perf_counter()
    with closing(sqlite3.connect(path)) as db:
        native = vector_index.load_extension(db, check=check_build)
        db.execute("CREATE TABLE index_state(id INTEGER PRIMARY KEY,generation TEXT,"
                   "complete INTEGER,windows INTEGER,native TEXT)")
        db.execute("CREATE TABLE vector_window(id INTEGER PRIMARY KEY)")
        db.execute("CREATE VIRTUAL TABLE vectors USING vec0("
                   "embedding float[384] distance_metric=cosine)")
        for index in range(count - 1, -1, -1):
            check_build()
            db.execute("INSERT INTO vector_window VALUES(?)", (index + 1,))
            db.execute("INSERT INTO vectors(rowid,embedding) VALUES(?,?)",
                       (index + 1, struct.pack("<384f", *_vector(index, count, ties))))
        db.execute("INSERT INTO index_state VALUES(1,?,1,?,?)",
                   (generation, count, vector_index.canonical(native).decode("ascii")))
        db.commit()
    build_seconds = time.perf_counter() - started
    database_bytes = regular_file(path).st_size
    if not 0 < database_bytes <= 256 * 1024**2:
        raise ValueError("Synthetic native index exceeds its fixed storage budget.")
    reference_deadline = time.monotonic() + 30.0

    def check_reference():
        if time.monotonic() >= reference_deadline:
            raise TimeoutError("Independent scalar reference exceeded its allowance.")

    reference_started = time.perf_counter()
    expected = _reference(count, ties, check_reference)
    reference_seconds = time.perf_counter() - reference_started
    before_file = sha256(path.read_bytes()).hexdigest()
    started = time.perf_counter()
    rows, pool_digest = vector_index.query_native(path, generation=generation, native=native,
        vector=(1.0,) + (0.0,) * 383, limit=K, budget=_SearchBudget(60, lambda: False))
    owner_query_seconds = time.perf_counter() - started
    expected_ids = [identity for identity, _ in expected]
    actual_ids = [identity for identity, _ in rows]
    error = max(abs(actual[1] - oracle[1]) for actual, oracle in zip(rows, expected, strict=True))
    if actual_ids != expected_ids or error > 2e-6:
        raise ValueError("Actual native candidates differ from the independent float32 reference.")
    request = directory / "request.json"
    _write_json(request, _native_request(path, generation, native))
    measured = _owned(["--mode", mode, "--script-sha256", script_digest,
                       "--native-measure", str(request)], timeout=65, watch=(directory,))
    expected_result = {"schema": "carr-native-index-result/1", "generation": generation,
                       "rows": [list(row) for row in rows], "pool_sha256": pool_digest}
    if (type(measured) is not dict or measured.get("schema") != "carr-native-scope-rss/1"
            or measured.get("result") != expected_result or measured.get("origins") != before
            or type(measured.get("native_scan_peak_rss_bytes")) is not int
            or measured["native_scan_peak_rss_bytes"] <= 0):
        raise ValueError("The independent native memory execution did not reproduce the exact pool.")
    if _origins(selected) != before or sha256(path.read_bytes()).hexdigest() != before_file:
        raise ValueError("Native query mutated its completed numeric fixture or source.")
    return {"schema": "carr-native-scope-case/1", "case": name, "count": count,
            "dimensions": 384, "k": K, "native": native, "generation": generation,
            "database_bytes": database_bytes, "build_seconds": build_seconds,
            "reference_seconds": reference_seconds, "owner_query_seconds": owner_query_seconds,
            "native_scan_seconds": measured["native_scan_seconds"],
            "native_scan_peak_rss_bytes": measured["native_scan_peak_rss_bytes"],
            "case_process_peak_rss_bytes": peak_rss_bytes(), "rss_method": rss_method(),
            "recall_at_k": len(set(actual_ids) & set(expected_ids)) / K,
            "exact_order": True, "max_distance_error": error, "pool_sha256": pool_digest,
            "cutoff_tie": ties, "origins": before, "database_unchanged": True,
            "language_quality": "NOT_RUN", "model_inference": "NOT_RUN"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("source", "installed"), required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--case", choices=tuple(row[0] for row in CASES))
    parser.add_argument("--case-dir", type=Path)
    parser.add_argument("--native-measure", type=Path)
    parser.add_argument("--script-sha256")
    args = parser.parse_args()
    script_digest = sha256(Path(__file__).read_bytes()).hexdigest()
    if args.script_sha256 is not None and args.script_sha256 != script_digest:
        raise ValueError("The owned measurement script changed.")
    selected = _select(args.mode)
    if args.native_measure is not None:
        if args.case is not None or args.output_dir is not None or args.case_dir is not None:
            raise ValueError("Native scan measurement accepts only its exact request.")
        value = _native_measure(args.native_measure, selected)
    elif args.case is not None:
        if args.case_dir is None or args.output_dir is not None:
            raise ValueError("A numeric case requires one private directory.")
        value = _case(args.case, args.case_dir, args.mode, script_digest, selected)
    else:
        if args.output_dir is None or args.case_dir is not None:
            raise ValueError("Choose one new report directory.")
        from carr_library.audio.jobs import checked_directory
        output = args.output_dir.absolute()
        if output.exists() or checked_directory(output.parent) != output.parent:
            raise ValueError("The measurement report directory must be new and local.")
        output.mkdir()
        before = _packaged_identity(selected)
        origins = _origins(selected)
        reports, report_files = [], {}
        for name, count, ties in CASES:
            with TemporaryDirectory(prefix="carr-native-vector-measure-",
                                    dir=checked_directory(Path(gettempdir()))) as temporary:
                report = _owned(["--mode", args.mode, "--script-sha256", script_digest,
                                 "--case", name, "--case-dir", temporary],
                                timeout=240, watch=(Path(temporary),))
            # A result is admitted only after the real owned family and private
            # database directory have both been retired.
            if (type(report) is not dict or report.get("schema") != "carr-native-scope-case/1"
                    or report.get("case") != name or report.get("count") != count
                    or report.get("cutoff_tie") is not ties or report.get("recall_at_k") != 1.0
                    or report.get("exact_order") is not True or report.get("origins") != origins):
                raise ValueError("The bounded native case did not complete its exact contract.")
            report_files[name + ".json"] = _write_json(output / (name + ".json"), report)
            reports.append(report)
        if _packaged_identity(selected) != before or _origins(selected) != origins:
            raise ValueError("The declared installed/source package changed during measurement.")
        value = {"schema": "carr-native-scope-measurement/1", "status": "PASS",
                 "mode": args.mode, "script_sha256": script_digest,
                 "declared_python_count": len(before), "origins": origins,
                 "case_files": report_files,
                 "cases": [{key: report[key] for key in (
                     "case", "count", "database_bytes", "build_seconds", "reference_seconds",
                     "owner_query_seconds", "native_scan_seconds", "native_scan_peak_rss_bytes",
                     "case_process_peak_rss_bytes", "recall_at_k", "max_distance_error",
                     "cutoff_tie", "pool_sha256")} for report in reports],
                 "physical_language_quality": "NOT_RUN", "model_inference": "NOT_RUN",
                 "whole_library_capacity": "NOT_ASSESSED",
                 "memory_scope": "separate actual _child process and enclosing numeric-case process"}
        _write_json(output / "summary.json", value)
    raw = canonical(value)
    if len(raw) > MAX_JSON:
        raise ValueError("Native measurement summary exceeds its bound.")
    sys.stdout.buffer.write(raw + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
