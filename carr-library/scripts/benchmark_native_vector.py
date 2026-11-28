#!/usr/bin/env python3
"""Measured sqlite-vec candidate; synthetic vectors are not model-quality evidence.

Acquisition is explicit and hash pinned. Evaluation then uses the installed
application's existing owned-child boundary and an independent streaming cosine
oracle. This optional experiment does not enable a production vector backend.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
from hashlib import sha256
import heapq
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import random
import shutil
import sqlite3
import stat
import struct
import sys
import tarfile
import time
import urllib.request

VERSION = "0.1.9"
UPSTREAM_COMMIT = "e9f598abfa0c06b328d8fe5da9c3760cce74be10"
DIMENSION = 384
ROW_BYTES = DIMENSION * 4
BATCH = 128
TOP_K = 10
SCORE_TOLERANCE = 0.000003
ASSETS = {
    "Windows": ("sqlite-vec-0.1.9-loadable-windows-x86_64.tar.gz", 143162,
                "51581189d52066b4dfc6631f6d7a3eab7dedc2260656ab09ca97ab3fb8165983", "vec0.dll"),
    "Linux": ("sqlite-vec-0.1.9-loadable-linux-x86_64.tar.gz", 61507,
              "b959baa1d8dc88861b1edb337b8587178cdcb12d60b4998f9d10b6a82052d5d7", "vec0.so"),
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    value = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_json(path, value):
    path = Path(path)
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
    require(len(raw) <= 4 * 1024**2, "The bounded vector receipt is too large.")
    temp = path.with_name(path.name + ".new")
    with temp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def read_json(path):
    path = Path(path)
    require(path.is_file() and path.stat().st_size <= 4 * 1024**2, "Missing or oversized receipt.")
    return json.loads(path.read_text(encoding="utf-8"))


def regular(path):
    info = Path(path).lstat()
    require(stat.S_ISREG(info.st_mode) and not Path(path).is_symlink(),
            "Only a regular owned file can be selected.")
    return info


def selected_asset():
    require(platform.machine().lower() in ("amd64", "x86_64"), "This experiment pins only x86-64.")
    require(platform.system() in ASSETS and sys.byteorder == "little",
            "This experiment requires the declared little-endian Windows or Linux profile.")
    return ASSETS[platform.system()]


def acquire(work):
    name, size, expected, basename = selected_asset()
    work.mkdir(parents=False, exist_ok=False)
    url = "https://github.com/asg017/sqlite-vec/releases/download/v" + VERSION + "/" + name
    deadline = time.monotonic() + 180
    parts, count = [], 0
    with urllib.request.urlopen(url, timeout=30) as response:
        while True:
            require(time.monotonic() < deadline, "Fixed native acquisition exceeded its deadline.")
            block = response.read(min(65536, size + 1 - count))
            if not block:
                break
            count += len(block)
            require(count <= size, "Native archive exceeds the pinned byte count.")
            parts.append(block)
    raw = b"".join(parts)
    require(len(raw) == size and sha256(raw).hexdigest() == expected,
            "The official native archive differs from its independently pinned release digest.")
    selected, entries, expanded = None, 0, 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for member in archive:
            entries += 1
            path = PurePosixPath(member.name)
            require(entries <= 64 and not path.is_absolute() and ".." not in path.parts
                    and "\\" not in member.name and ":" not in member.name,
                    "Unexpected native archive member.")
            if member.isdir():
                continue
            require(member.isfile() and not member.issym() and not member.islnk(),
                    "Native archive links and special files are not admitted.")
            expanded += member.size
            require(0 <= member.size <= 8 * 1024**2 and expanded <= 16 * 1024**2,
                    "Native archive expansion exceeds its bounded profile.")
            if path.name == basename:
                require(selected is None, "Ambiguous pinned native library.")
                stream = archive.extractfile(member)
                require(stream is not None, "Missing native member stream.")
                with stream:
                    selected = stream.read(member.size + 1)
                require(len(selected) == member.size and len(selected) > 1024,
                        "Incomplete native library.")
    require(selected is not None, "The pinned release contains no exact expected native library.")
    library = work / basename
    with library.open("xb") as stream:
        stream.write(selected)
    license_source = Path(__file__).resolve().parent.parent / "docs/licenses/sqlite-vec-MIT.txt"
    regular(license_source)
    shutil.copyfile(license_source, work / "LICENSE-MIT.txt")
    receipt = dict(schema=1, version=VERSION, upstream_commit=UPSTREAM_COMMIT,
        platform=platform.system(), architecture=platform.machine(), archive_url=url,
        archive_bytes=size, archive_sha256=expected, native_file=basename,
        native_bytes=len(selected), native_sha256=sha256(selected).hexdigest(),
        license_sha256=digest(work / "LICENSE-MIT.txt"), archive_members=entries,
        acquisition="explicit pinned official release; no runtime dependency or backend enabled")
    write_json(work / "runtime.json", receipt)
    return receipt


def verified_runtime(work):
    receipt = read_json(work / "runtime.json")
    name, size, expected, basename = selected_asset()
    require(receipt.get("schema") == 1 and receipt.get("version") == VERSION
            and receipt.get("upstream_commit") == UPSTREAM_COMMIT
            and receipt.get("archive_sha256") == expected and receipt.get("archive_bytes") == size
            and receipt.get("native_file") == basename, "Native selection is not this pinned release.")
    library = work / basename
    info = regular(library)
    require(info.st_size == receipt["native_bytes"] and digest(library) == receipt["native_sha256"],
            "The selected native library changed after explicit acquisition.")
    require(digest(work / "LICENSE-MIT.txt") == receipt["license_sha256"], "License receipt changed.")
    return library, receipt


def deny_python_network():
    def audit(event, args):
        if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto"):
            raise RuntimeError("Python network operations are disabled during the offline experiment.")
    sys.addaudithook(audit)


def connection(path, runtime, *, readonly=False):
    library, receipt = verified_runtime(runtime)
    if readonly:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    else:
        db = sqlite3.connect(path, timeout=10)
    try:
        db.enable_load_extension(True)
        try:
            db.load_extension(str(library.resolve(strict=True)))
        finally:
            db.enable_load_extension(False)
        version, = db.execute("select vec_version()").fetchone()
        require(version.lstrip("v") == VERSION, "The actual loaded native version is not pinned.")
        if not readonly:
            db.execute("pragma journal_mode=DELETE")
            db.execute("pragma synchronous=FULL")
        return db
    except BaseException:
        db.close()
        raise


def unit(values):
    values = tuple(float(x) for x in values)
    require(len(values) == DIMENSION and all(map(math.isfinite, values)), "Invalid finite vector.")
    norm = math.hypot(*values)
    require(math.isfinite(norm) and norm > 0, "Invalid vector norm.")
    return tuple(x / norm for x in values)


def blob(values):
    return struct.pack("<384f", *unit(values))


def vector_at(path, row):
    with path.open("rb") as stream:
        stream.seek((row - 1) * ROW_BYTES)
        raw = stream.read(ROW_BYTES)
    require(len(raw) == ROW_BYTES, "Source vector is incomplete.")
    return raw


def generate(path, rows):
    rng = random.Random(20261128)
    first = None
    started = time.perf_counter()
    with path.open("xb") as stream:
        for row in range(1, rows + 1):
            raw = first if row == 2 else blob(rng.uniform(-1, 1) for _ in range(DIMENSION))
            if row == 1:
                first = raw
            stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return dict(rows=rows, dimension=DIMENSION, bytes=path.stat().st_size,
                sha256=digest(path), generation_seconds=time.perf_counter() - started)


def expected_state(source, rows, runtime):
    _, receipt = verified_runtime(runtime)
    require(regular(source).st_size == rows * ROW_BYTES, "Source corpus size changed.")
    return dict(schema=1, rows=rows, dimension=DIMENSION, source_sha256=digest(source),
                native_sha256=receipt["native_sha256"], version=VERSION, scope=1)


def state(db):
    value = db.execute("select value from checkpoint where id=1").fetchone()
    require(value is not None, "No committed coverage checkpoint.")
    return json.loads(value[0])


def check_coverage(db, expected):
    value = state(db)
    require(value.get("identity") == expected, "The current corpus identity differs from the checkpoint.")
    position = value.get("position")
    require(type(position) is int and 0 <= position <= expected["rows"], "Invalid durable position.")
    rows = db.execute("select id from vectors where corpus=1 order by id").fetchall()
    require([row[0] for row in rows] == list(range(1, position + 1)),
            "Bound native rows are not exactly contiguous committed coverage.")
    require(value.get("complete") is (position == expected["rows"]), "Coverage completion is inconsistent.")
    return value


def build(source, database, runtime, rows, interrupt):
    expected = expected_state(source, rows, runtime)
    started = time.perf_counter()
    with closing_connection(database, runtime) as db:
        db.execute("create table if not exists checkpoint(id integer primary key check(id=1), value text not null)")
        if db.execute("select count(*) from checkpoint").fetchone()[0] == 0:
            db.execute("create virtual table vectors using vec0(id integer primary key, "
                       "corpus integer partition key, embedding float[384] distance_metric=cosine)")
            db.execute("insert into checkpoint values(1,?)",
                       (json.dumps(dict(identity=expected, position=0, complete=False)),))
            db.commit()
        initial = check_coverage(db, expected)["position"]
        position = initial
        with source.open("rb") as stream:
            stream.seek(position * ROW_BYTES)
            while position < rows:
                batch = []
                for row in range(position + 1, min(rows, position + BATCH) + 1):
                    raw = stream.read(ROW_BYTES)
                    require(len(raw) == ROW_BYTES, "Truncated source vector.")
                    unit(struct.unpack("<384f", raw))
                    batch.append((row, 1, raw))
                db.execute("begin immediate")
                db.executemany("insert into vectors(id,corpus,embedding) values(?,?,?)", batch)
                if interrupt and position == 2 * BATCH:
                    # Actual process death leaves this third transaction uncommitted.
                    os._exit(71)
                position += len(batch)
                db.execute("update checkpoint set value=? where id=1",
                    (json.dumps(dict(identity=expected, position=position, complete=position == rows)),))
                db.commit()
        final = check_coverage(db, expected)
    return dict(initial_position=initial, final=final, seconds=time.perf_counter() - started,
                peak_process_rss_bytes=peak_rss())


@contextmanager
def closing_connection(path, runtime, **kwargs):
    db = connection(path, runtime, **kwargs)
    try:
        yield db
    finally:
        db.close()


def peak_rss():
    if os.name == "nt":
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        require(psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb),
                "Actual Windows process memory observation failed.")
        return int(counters.PeakWorkingSetSize)
    import resource
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)


def owner_settled(child):
    streams = all(pipe is None or pipe.closed for pipe in (child.stdin, child.stdout, child.stderr))
    handles = True
    if os.name == "nt":
        handles = child._job is None and not child._process.hProcess and not child._process.hThread
    return dict(pid=child.pid, returncode=child.poll(), streams_closed=streams,
                native_handles_closed=bool(handles))


def owned_child(arguments, work, *, expected_exit=0, cancelled=lambda: False):
    from unittest.mock import patch
    from carr_library.audio import capture_process
    from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioCleanupPending
    if os.name == "nt":
        from carr_library.audio import windows_job
        module, attribute = windows_job, "JobProcess"
    else:
        module, attribute = capture_process.subprocess, "Popen"
    original, children = getattr(module, attribute), []
    def observe(*args, **kwargs):
        child = original(*args, **kwargs)
        children.append(child)
        return child
    started = time.perf_counter()
    was_cancelled = False
    result = None
    try:
        with patch.object(module, attribute, observe):
            try:
                result = capture_process.run_process(
                    [str(Path(sys.executable).resolve()), "-I", "-B", str(Path(__file__).resolve()), *arguments],
                    budget=AudioBudget(timeout=1200, max_output_bytes=2 * 1024**3,
                        max_log_bytes=1024**2, reserve_disk_bytes=32 * 1024**2, max_staging_files=1000),
                    cancelled=cancelled, owned_tree=True, allow_failure=True,
                    cwd=str(work), watch=(work,))
            except AudioCleanupPending as error:
                capture_process.wait_for_cleanup(error)
                raise
            except AudioCancelled:
                was_cancelled = True
    finally:
        owners = [owner_settled(child) for child in children]
        require(len(owners) == 1 and all(item["returncode"] is not None and item["streams_closed"]
                and item["native_handles_closed"] for item in owners),
                "The existing child owner did not release the complete process and stream boundary.")
    if expected_exit is None:
        require(was_cancelled, "The active native worker was not actually cancelled.")
    else:
        require(not was_cancelled and result is not None and result.returncode == expected_exit,
                "Unexpected native child exit: " + (result.stderr.decode("utf-8", "replace")[-4000:]
                                                   if result is not None else "no receipt"))
    receipt = dict(owners=owners, elapsed_seconds=time.perf_counter() - started, cancelled=was_cancelled)
    if result is not None and result.stdout.strip():
        receipt["child"] = json.loads(result.stdout.decode("utf-8"))
    return receipt


def native_query(db, raw, k=TOP_K, scope=1):
    rows = db.execute("select id,distance from vectors where embedding match ? and k=? and corpus=?",
                      (raw, k, scope)).fetchall()
    require(len(rows) == k and all(type(row[0]) is int and math.isfinite(row[1]) for row in rows),
            "Native retrieval returned incomplete or nonfinite results.")
    return sorted(rows, key=lambda row: (row[1], row[0]))


def oracle(source, raw):
    query = unit(struct.unpack("<384f", raw))
    heap = []
    with source.open("rb") as stream:
        row = 0
        while True:
            value = stream.read(ROW_BYTES)
            if not value:
                break
            row += 1
            require(len(value) == ROW_BYTES, "Oracle source has an incomplete vector.")
            vector = unit(struct.unpack("<384f", value))
            score = math.fsum(a * b for a, b in zip(query, vector))
            item = (score, -row)
            if len(heap) < TOP_K:
                heapq.heappush(heap, item)
            elif item > heap[0]:
                heapq.heapreplace(heap, item)
    return [(-identity, score) for score, identity in sorted(heap, reverse=True)]


def quantile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def verify_image(database, seal):
    require(regular(database).st_size == seal["bytes"] and digest(database) == seal["sha256"],
            "The completed derived image changed; rebuilding is required.")


def cancellation_loop(database, runtime, ready, raw):
    with closing_connection(database, runtime, readonly=True) as db:
        native_query(db, raw)
        write_json(ready, dict(pid=os.getpid(), first_actual_native_query="PASS"))
        while True:
            native_query(db, raw)


def profile(work, runtime, count):
    work.mkdir(parents=False, exist_ok=False)
    source, database = work / "synthetic-float32.bin", work / "derived.sqlite"
    report = dict(rows=count, dimension=DIMENSION, status="FAIL", checks=[], native_candidate="sqlite-vec " + VERSION)
    def checked(name, condition):
        require(condition and name not in report["checks"], name)
        report["checks"].append(name)
    try:
        report["source"] = generate(source, count)
        common = ["--runtime", str(runtime), "--source", str(source), "--database", str(database),
                  "--rows", str(count)]
        interrupted = owned_child(["build", *common, "--interrupt"], work, expected_exit=71)
        identity = expected_state(source, count, runtime)
        with closing_connection(database, runtime) as db:
            checkpoint = check_coverage(db, identity)
        checked("actual uncommitted native build is discarded and durable cursor survives",
                checkpoint["position"] == 2 * BATCH and not checkpoint["complete"])
        resumed = owned_child(["build", *common], work)
        checked("fresh installed child resumes every remaining vector and reaches actual EOF",
                resumed["child"]["initial_position"] == 2 * BATCH
                and resumed["child"]["final"]["position"] == count
                and resumed["child"]["final"]["complete"] is True)
        report["interrupted_build"], report["resumed_build"] = interrupted, resumed
        rng = random.Random(90210)
        queries = [vector_at(source, row) for row in (1, 17, 101, 503, 991)]
        queries += [blob(rng.uniform(-1, 1) for _ in range(DIMENSION)) for _ in range(2)]
        oracle_seconds, native_seconds, comparisons = [], [], []
        with closing_connection(database, runtime) as db:
            check_coverage(db, identity)
            for index, raw in enumerate(queries):
                started = time.perf_counter()
                exact = oracle(source, raw)
                oracle_seconds.append(time.perf_counter() - started)
                observed = None
                for repeat in range(5):
                    started = time.perf_counter()
                    current = native_query(db, raw)
                    native_seconds.append(time.perf_counter() - started)
                    if observed is not None:
                        require(current == observed, "Native repeat order or scores changed within one image.")
                    observed = current
                exact_map = dict(exact)
                threshold = exact[-1][1]
                errors = []
                for row, distance in observed:
                    require(1 <= row <= count, "Foreign scope escaped native retrieval.")
                    values = unit(struct.unpack("<384f", vector_at(source, row)))
                    query = unit(struct.unpack("<384f", raw))
                    score = math.fsum(a * b for a, b in zip(query, values))
                    require(score >= threshold - SCORE_TOLERANCE, "Native recall misses the exact top-k boundary.")
                    errors.append(abs((1 - distance) - score))
                require(max(errors) <= SCORE_TOLERANCE, "Native float32 distance exceeds the declared oracle tolerance.")
                comparisons.append(dict(query=index, returned=[row for row, _ in observed],
                    exact=[row for row, _ in exact], exact_identity_recall=len(set(dict(observed)) & set(exact_map)) / TOP_K,
                    max_score_error=max(errors), cutoff_score=threshold))
            checked("seven native queries agree with the independent streaming cosine oracle", len(comparisons) == 7)
            before = native_query(db, queries[0])
            db.executemany("insert into vectors(id,corpus,embedding) values(?,?,?)",
                           [(count + i, 2, queries[0]) for i in range(1, 33)])
            db.commit()
            checked("closer foreign-scope duplicates cannot change the selected scope",
                    native_query(db, queries[0]) == before
                    and all(row > count for row, _ in native_query(db, queries[0], scope=2)))
            ties = native_query(db, queries[0], k=32, scope=2)
            checked("complete tie cohort has a deterministic explicit identity order",
                    [row for row, _ in ties] == list(range(count + 1, count + 33)))
            try:
                db.execute("insert into vectors(id,corpus,embedding) values(?,?,?)",
                           (count + 100, 1, b"\0" * (ROW_BYTES - 4)))
            except sqlite3.DatabaseError:
                db.rollback()
            else:
                raise RuntimeError("The native store admitted the wrong vector dimension.")
            checked("native storage refuses the wrong vector dimension", True)
            for row in (1, 17, count):
                stored = db.execute("select embedding from vectors where id=?", (row,)).fetchone()[0]
                require(bytes(stored) == vector_at(source, row), "Native storage changed bound float32 bytes.")
            checked("bound window identities retain their exact source vector bytes", True)
        seal = dict(bytes=database.stat().st_size, sha256=digest(database))
        verify_image(database, seal)
        with closing_connection(database, runtime, readonly=True) as db:
            checked("sealed reopen retains exact native query results", native_query(db, queries[0]) == before)
        damaged = work / "changed-derived.sqlite"
        shutil.copyfile(database, damaged)
        with damaged.open("r+b") as stream:
            stream.seek(0)
            stream.write(b"changed")
        try:
            verify_image(damaged, seal)
        except RuntimeError:
            checked("changed derived image is refused before native query", True)
        else:
            raise RuntimeError("Changed derived bytes were admitted.")
        damaged.unlink()
        ready = work / "active-native-query.json"
        first_ready = [None]
        def cancelled():
            if ready.is_file():
                if first_ready[0] is None:
                    first_ready[0] = time.perf_counter()
                return time.perf_counter() - first_ready[0] >= 0.2
            return False
        cancellation = owned_child(["cancel-worker", *common, "--ready", str(ready)], work,
                                   expected_exit=None, cancelled=cancelled)
        ack = time.perf_counter() - first_ready[0] if first_ready[0] is not None else None
        ready_value = read_json(ready)
        checked("active native query worker cancels through the existing complete child owner",
                ack is not None and ack < 15 and ready_value["first_actual_native_query"] == "PASS"
                and cancellation["owners"][0]["pid"] == ready_value["pid"])
        verify_image(database, seal)
        checked("cancelled read-only worker leaves the completed native image unchanged", True)
        report.update(status="PASS", image=seal, query_count=7, native_repeats_per_query=5,
            exact_baseline="streaming 384D unit vectors and math.fsum cosine; same mathematical rule as semantic.py",
            score_tolerance=SCORE_TOLERANCE, queries=comparisons,
            native_seconds=dict(p50=quantile(native_seconds, .5), p95=quantile(native_seconds, .95),
                                observations=native_seconds),
            exact_python_seconds=dict(p50=quantile(oracle_seconds, .5), p95=quantile(oracle_seconds, .95),
                                      observations=oracle_seconds),
            cancellation=dict(**cancellation, after_ready_seconds=ack),
            parent_peak_rss_bytes=peak_rss(),
            logical_file_bytes=sum(path.stat().st_size for path in work.iterdir() if path.is_file()),
            limitations=["synthetic vectors, not actual model inference or language relevance",
                "warm repeated native query timings; no OS cache eviction",
                "process RSS is per process, not simultaneous aggregate memory",
                "ties beyond requested native k need a production tie policy before adoption",
                "derived fixture image seal is separate from product raw-source authorization"])
        return report
    finally:
        write_json(work / "profile.json", report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("acquire", "evaluate", "build", "cancel-worker"))
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--rows", type=int, choices=(1000, 10000, 50000))
    parser.add_argument("--interrupt", action="store_true")
    parser.add_argument("--ready", type=Path)
    args = parser.parse_args(argv)
    args.runtime = args.runtime.absolute()
    require(sys.flags.isolated == 1 and sys.dont_write_bytecode, "Use the installed isolated -I -B profile.")
    if args.mode == "acquire":
        result = acquire(args.runtime)
    else:
        deny_python_network()
        verified_runtime(args.runtime)
        if args.mode == "build":
            require(args.source is not None and args.database is not None and args.rows is not None,
                    "Build requires exact source, database and row count.")
            result = build(args.source, args.database, args.runtime, args.rows, args.interrupt)
        elif args.mode == "cancel-worker":
            require(args.ready is not None and args.source is not None and args.database is not None,
                    "Cancellation worker requires its exact retained inputs.")
            cancellation_loop(args.database, args.runtime, args.ready, vector_at(args.source, 1))
            raise AssertionError("The cancellation worker cannot complete normally.")
        else:
            require(args.work is not None, "Evaluation needs a private empty work directory.")
            args.work = args.work.absolute()
            args.work.mkdir(parents=False, exist_ok=False)
            result = dict(schema=1, status="FAIL", candidate="sqlite-vec", version=VERSION,
                upstream_commit=UPSTREAM_COMMIT, runtime=read_json(args.runtime / "runtime.json"),
                platform=platform.platform(), python=sys.version, sqlite=sqlite3.sqlite_version,
                profiles=[], adoption="NOT_ENABLED; measured candidate review required",
                python_network="denied after explicit acquisition",
                native_os_network_trace="NOT_RUN", actual_neural_quality="NOT_RUN")
            try:
                for count in (1000, 10000, 50000):
                    result["profiles"].append(profile(args.work / str(count), args.runtime, count))
                result["status"] = "PASS"
            finally:
                write_json(args.work / "native-vector-candidate.json", result)
    print(json.dumps(result, sort_keys=True, ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
