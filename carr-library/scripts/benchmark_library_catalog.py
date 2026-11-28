"""Measure real public import, restart, catalog and search workflows.

This is a synthetic-corpus benchmark adapter, not a product importer or index.
All catalog writes use LibraryApp. Read-only SQLite checks are independent
oracles for the original manifest; they never seed or repair product rows.
Run init, import and verify/search in separate invocations for a real restart.
"""
from __future__ import annotations

import argparse
from array import array
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import importlib
import re
import shutil
import sys
from tempfile import gettempdir
import time

from filelock import FileLock

from carr_library.application import LibraryApp
from carr_library.backup_files import local_path, regular
from carr_library.operations._state import atomic_json
from carr_library.audio.jobs import read_json as _read_json
from carr_library.ingest.source_profiles import OriginalTextProfile, profile_from_value
from carr_library.ingest.group_policy import AtomicImportGroup, group_policy_from_value
from carr_library.operations import ResourceBroker, ResourceLimits

SCHEMA = "carr-library-catalog-benchmark/2"
MIB, GIB = 1024**2, 1024**3
MAX_STATE = 64 * 1024
MAX_EVENT_BYTES = 1024 * 1024
MAX_ROWS = 2_000_000
MAX_EVENTS = 200_000
_TITLE = re.compile(r"book-([0-9]{5})\Z")
_ANCHOR = re.compile(r"carrscale([0-9]{5})p([0-9]{4})")
_PAGE = re.compile(r"Segment ([1-9][0-9]*) \(unpaginated\)\Z")
_ID = re.compile(r"[0-9a-f]{32}\Z")

# Import exactly the adjacent authored generator, without changing sys.path.
_generator_path = Path(__file__).with_name("benchmark_library_scale.py")
_spec = importlib.util.spec_from_file_location("_carr_scale_generator", _generator_path)
if _spec is None or _spec.loader is None:
    raise RuntimeError("The exact fixture generator is unavailable.")
fixture = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = fixture
_spec.loader.exec_module(fixture)

_ORIGINS = (
    "application", "catalog.intake", "ingest.batches", "ingest.batch_scan",
    "ingest.scan_pages", "ingest.worker", "ingest.pipeline", "ingest.source_profiles",
    "ingest.streamed_text", "ingest.streamed_ingest", "ingest.publication_identity",
    "ingest.retained_assets", "ingest.writer_guard", "ingest.snapshot_guard",
    "ingest.group_policy", "ingest.group_publication", "storage.revisions",
    "citations.streamed_text_attestation", "search.pagination", "search.ranking",
    "search.ranked_scope", "search.federated", "search.federated_pages",
    "audio.capture_process", "audio.capture_types", "audio.jobs", "audio.cleanup",
    "backup_files", "operations._state", "operations.admission", "operations.broker",
)


def read_json(path, *, maximum):
    """Use the current bounded held-descriptor reader with this report's limit."""
    return _read_json(path, limit=maximum)



def implementation_identity():
    result = {}
    for name in _ORIGINS:
        module = importlib.import_module("carr_library." + name)
        path = Path(module.__file__).resolve()
        result[name] = dict(path=str(path), sha256=fixture.digest_file(path)[0])
    for name, path in (("benchmark_script", Path(__file__)), ("fixture_generator", _generator_path)):
        result[name] = dict(path=str(path.resolve()), sha256=fixture.digest_file(path)[0])
    return result


def _implementation_bytes(value):
    return {name: record["sha256"] for name, record in value.items()}


def worker_peaks(directory, deadline):
    count, peak = 0, 0
    methods = set()
    with os.scandir(directory / "benchmark" / "worker-peaks") as entries:
        for entry in entries:
            deadline.check()
            if not entry.name.endswith(".json"):
                raise ValueError("Unexpected worker measurement entry.")
            count += 1
            if count > MAX_EVENTS:
                raise ValueError("The worker measurement inventory exceeds its bound.")
            value = read_json(Path(entry.path), maximum=8192)
            if (type(value) is not dict or type(value.get("pid")) is not int or value["pid"] <= 0
                    or type(value.get("peak_bytes")) is not int or value["peak_bytes"] <= 0):
                raise ValueError("Invalid actual worker memory measurement.")
            peak = max(peak, value["peak_bytes"])
            methods.add(value["method"])
    return dict(measured_worker_exits=count, maximum_worker_own_peak_bytes=peak if count else None,
                methods=sorted(methods), simultaneous_family_peak_bytes=None,
                note="Actual per-worker exit peaks; concurrent family peak is not measured.")


class Deadline:
    def __init__(self, seconds, cancelled=lambda: False):
        if (type(seconds) not in (int, float) or not math.isfinite(seconds)
                or not .1 <= seconds <= 86400 or not callable(cancelled)):
            raise ValueError("Choose a finite benchmark operation allowance.")
        self.end = time.monotonic() + seconds
        self.cancelled = cancelled

    def stopped(self):
        return bool(self.cancelled()) or time.monotonic() >= self.end

    def check(self):
        if self.stopped():
            raise InterruptedError("Benchmark cancelled or its explicit allowance elapsed.")

    def remaining(self):
        self.check()
        return self.end - time.monotonic()


def _require(value, message):
    if not value:
        raise AssertionError(message)


def _root(directory):
    selected = local_path(Path(directory).absolute(), exists=True)
    regular(selected, directory=True)
    return selected


def _identity(path):
    value = regular(path, directory=True)
    return [value.st_dev, value.st_ino, value.st_mode,
            getattr(value, "st_file_attributes", 0)]


def _generation(directory, cancelled=lambda: False):
    value = read_json(directory / "generation.json", maximum=MAX_STATE)
    if (type(value) is not dict or value.get("schema") != fixture.SCHEMA
            or value.get("status") != "FIXTURE_GENERATED_NOT_BENCHMARKED"
            or type(value.get("segments")) is not int
            or not 1 <= value["segments"] <= MAX_ROWS):
        raise ValueError("A complete, bounded generated fixture is required.")
    # Validate the complete original manifest and every selected original.
    fixture.verify_originals(directory, value, cancelled=cancelled)
    return value


def _state(directory):
    state = read_json(directory / "benchmark" / "state.json", maximum=MAX_STATE)
    if (type(state) is not dict or state.get("schema") != SCHEMA
            or state.get("fixture") != str(directory)
            or not _ID.fullmatch(str(state.get("workspace", "")))
            or not _ID.fullmatch(str(state.get("collection", "")))
            or type(state.get("foreign_workspaces")) is not list
            or len(state["foreign_workspaces"]) > 24
            or any(not _ID.fullmatch(str(item)) for item in state["foreign_workspaces"])
            or state.get("library_identity") != _identity(directory / "library")
            or type(state.get("events")) is not int or not 0 <= state["events"] <= MAX_EVENTS):
        raise ValueError("The private benchmark profile or state changed.")
    profile = profile_from_value(state["source_profile"])
    if type(profile) is not OriginalTextProfile:
        raise ValueError("The benchmark needs its explicit original-field profile.")
    ResourceLimits.from_dict(state["resource_limits"])
    group = state.get("atomic_group")
    if group is not None:
        group = group_policy_from_value(group)
        admitted_group = state["admission"].get("atomic_group")
        if not isinstance(admitted_group, dict) or admitted_group.get("policy") != group.to_dict():
            raise ValueError("The saved explicit atomic group allowance changed.")
    elif state["admission"].get("atomic_group") is not None:
        raise ValueError("The saved explicit group mode was removed.")
    if (type(state["worker_seconds"]) not in (int, float)
            or not math.isfinite(state["worker_seconds"])
            or not .1 <= state["worker_seconds"] <= 600
            or type(state["slice_items"]) is not int or not 1 <= state["slice_items"] <= 1000):
        raise ValueError("The saved current worker policy changed.")
    for key in ("first_batch", "current_batch"):
        if not _ID.fullmatch(str(state.get(key, ""))):
            raise ValueError("The saved public batch identity changed.")
    if fixture.digest_file(directory / "generation.json")[0] != state["generation_sha256"]:
        raise ValueError("The completed generation record changed.")
    if _implementation_bytes(implementation_identity()) != _implementation_bytes(state["implementation"]):
        raise ValueError("The measured application or benchmark implementation bytes changed.")
    generation = read_json(directory / "generation.json", maximum=MAX_STATE)
    if (generation.get("manifest_sha256") != state["manifest_sha256"]
            or generation.get("completed_books") != state["books"]
            or generation.get("segments") != state["segments"]):
        raise ValueError("The benchmark source population changed.")
    return state, generation


def _save(directory, state):
    atomic_json(directory / "benchmark" / "state.json", state, replace=True)


@contextmanager
def _locked(directory):
    directory = _root(directory)
    regular(local_path(directory / "benchmark", exists=True), directory=True)
    with FileLock(directory / "benchmark" / "run.lock", timeout=0, thread_local=False):
        yield directory


def _event(directory, state, kind, **values):
    index = state["events"]
    if index >= MAX_EVENTS:
        raise ValueError("The benchmark event allowance is full.")
    event = dict(schema=SCHEMA, index=index, kind=kind, pid=os.getpid(),
                 monotonic=time.monotonic(), **values)
    path = directory / "benchmark" / "events" / f"{index:06d}.json"
    # Events are immutable. A previous interrupted state save is preserved.
    while path.exists():
        index += 1
        if index >= MAX_EVENTS:
            raise ValueError("The benchmark event allowance is full.")
        path = path.with_name(f"{index:06d}.json")
    event["index"] = index
    if len(json.dumps(event, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_EVENT_BYTES:
        raise ValueError("The actual operation event exceeds its finite byte bound.")
    atomic_json(path, event)
    state["events"] = index + 1
    _save(directory, state)
    print(json.dumps(event, ensure_ascii=False, sort_keys=True), flush=True)
    return event


def _profile(generation):
    spec = generation["spec"]
    if spec["kind"] == "corpus":
        source = spec["segments_per_book"] * spec["segment_bytes"] + spec["segments_per_book"] + 2
        segment, segments = spec["segment_bytes"], spec["segments_per_book"]
    elif spec["kind"] == "large_text":
        source, segments = spec["source_bytes"], spec["segments"]
        segment = max(fixture.LargeTextSpec(source, segments).sizes())
    else:
        raise ValueError("Unknown generated source profile.")
    # Preserve the actual original form-feed fields and BOM allowance. The
    # current explicit profile is not the separate 64 Ki-character chunk profile.
    return OriginalTextProfile(source, segment + len(b"\xef\xbb\xbf"), segments)


def _import_admission(directory, generation, profile, *, memory_bytes,
                      search_memory_bytes, search_disk_bytes, reserve_bytes,
                      atomic_group=None, page_files=1000, slice_items=1000,
                      cancelled=lambda: False):
    from carr_library.operations.admission import document_request
    temporary = local_path(Path(gettempdir()), exists=True)
    temporary_info = regular(temporary, directory=True)
    fixture_info = regular(directory, directory=True)
    primary_disk = max(GIB, profile.maximum_bytes * 10 + 128*MIB)
    plan = fixture.capacity_plan(generation["generated_bytes"],
        generation["completed_books"], generation["segments"],
        search_spool_budget_bytes=search_disk_bytes, free_reserve_bytes=reserve_bytes,
        memory_headroom_bytes=max(memory_bytes, search_memory_bytes) + 256*MIB)
    group_admission = None
    if atomic_group is not None:
        if type(atomic_group) is not AtomicImportGroup or generation["spec"]["kind"] != "corpus":
            raise ValueError("Atomic benchmark groups require an explicit corpus and typed policy.")
        maximum_source = 0
        for source in fixture.source_records(directory, generation["manifest_sha256"], cancelled=cancelled):
            atomic_group.check_usage(requests=1, source_bytes=source["size_bytes"],
                                     fragments=profile.maximum_fragments)
            maximum_source = max(maximum_source, source["size_bytes"])
        members = min(atomic_group.maximum_requests, page_files, slice_items,
                      generation["completed_books"],
                      atomic_group.maximum_fragments // profile.maximum_fragments)
        if members < 1:
            raise ValueError("The explicit group cannot admit one authored source.")
        source_upper = min(atomic_group.maximum_source_bytes, maximum_source * members)
        catalog_allowance = max(64*MIB, plan.catalog_estimate_bytes)
        primary_disk = max(primary_disk, catalog_allowance + 10*source_upper
                           + 2*atomic_group.maximum_checkpoint_bytes + 128*MIB)
        group_admission = dict(policy=atomic_group.to_dict(),
            maximum_actual_source_bytes=maximum_source, maximum_members=members,
            selected_group_source_upper_bound_bytes=source_upper,
            complete_catalog_estimate_bytes=plan.catalog_estimate_bytes,
            selected_catalog_allowance_bytes=catalog_allowance, catalog_floor_bytes=64*MIB,
            primary_disk_allowance_bytes=primary_disk,
            note=("Caller allowance uses the complete authored catalog estimate with an explicit "
                  "64 MiB metadata floor and bounded "
                  "actual source sizes. Every real group independently admits its observed "
                  "current catalog and actual members; an estimate is not a reservation."))
    limits = ResourceLimits(cpu_slots=1, memory_bytes=memory_bytes,
        disk_bytes=primary_disk + 512*MIB, min_free_disk_bytes=reserve_bytes)
    request = replace(document_request(directory, temporary, limits), disk_bytes=primary_disk)
    if request.memory_bytes > memory_bytes or request.total_disk_bytes > limits.disk_bytes:
        raise ValueError("The selected policy cannot admit the current native document worker.")
    admission = fixture.preflight(directory, plan)
    usage, temp_usage = shutil.disk_usage(directory), shutil.disk_usage(temporary)
    same_volume = fixture_info.st_dev == temporary_info.st_dev
    additional_temp = sum(size for _, size in request.additional_disks)
    # The declared worker reservation already covers retained/checkpoint growth.
    # Compare that independent requirement with the complete fixture estimate;
    # do not add overlapping declarations and call them measured disk usage.
    required_fixture = max(plan.required_disk_bytes,
        request.disk_bytes + (additional_temp if same_volume else 0) + reserve_bytes)
    required_temp = additional_temp + reserve_bytes
    if usage.free < required_fixture or (not same_volume and temp_usage.free < required_temp):
        admission.update(status="NOT_RUN", reason="insufficient measured current worker-volume headroom")
    admission["disk"].update(free_bytes=usage.free, used_bytes=usage.used,
        total_bytes=usage.total, required_estimate_bytes=required_fixture,
        device=fixture_info.st_dev, inode=fixture_info.st_ino,
        comparison="maximum of complete fixture estimate and current declared worker reservation")
    admission["worker_request"] = request.to_dict()
    admission["atomic_group"] = group_admission
    admission["temporary"] = dict(path=str(temporary), same_volume=same_volume,
        free_bytes=temp_usage.free, used_bytes=temp_usage.used, total_bytes=temp_usage.total,
        required_bytes=required_temp, device=temporary_info.st_dev, inode=temporary_info.st_ino)
    admission["memory"]["note"] = (
        "Current document requests declare 3 GiB; physical/cgroup admission is measured. "
        "This is not a Windows OS address-space cap or a family-RSS measurement.")
    return limits, admission

def initialize(directory, *, page_files=1000, slice_items=1000,
               slice_seconds=600.0, memory_bytes=3*GIB, search_disk_bytes=2*GIB,
               search_memory_bytes=None,
               reserve_bytes=GIB, foreign_libraries=21, cancelled=lambda: False,
               atomic_group=None):
    """Create a new current-owner profile and its first genuine review page."""
    directory = _root(directory)
    if (type(page_files) is not int or not 1 <= page_files <= 1000
            or type(slice_items) is not int or not 1 <= slice_items <= 1000
            or type(slice_seconds) not in (int, float) or not math.isfinite(slice_seconds)
            or not .1 <= slice_seconds <= 600
            or type(memory_bytes) is not int or not 3*GIB <= memory_bytes <= 16*GIB
            or type(foreign_libraries) is not int or not 1 <= foreign_libraries <= 24
            or type(search_disk_bytes) is not int or not 16*MIB <= search_disk_bytes <= 64*GIB
            or type(reserve_bytes) is not int or reserve_bytes < 0
            or (search_memory_bytes is not None and (
                type(search_memory_bytes) is not int
                or not 16*MIB <= search_memory_bytes <= 16*GIB))):
        raise ValueError("Invalid explicit benchmark profile.")
    if atomic_group is not None and type(atomic_group) is not AtomicImportGroup:
        raise ValueError("Choose an explicit typed atomic import group.")
    generation = _generation(directory, cancelled)
    profile = _profile(generation)
    minimum_search_memory = max(64*MIB, profile.maximum_segment_bytes * 32 + MIB)
    if search_memory_bytes is None:
        search_memory_bytes = minimum_search_memory
    elif search_memory_bytes < minimum_search_memory:
        raise ValueError("Search memory must admit the maximum authored source segment.")
    limits, admission = _import_admission(directory, generation, profile,
        memory_bytes=memory_bytes, search_memory_bytes=search_memory_bytes,
        search_disk_bytes=search_disk_bytes, reserve_bytes=reserve_bytes,
        atomic_group=atomic_group, page_files=page_files, slice_items=slice_items, cancelled=cancelled)
    if admission["status"] == "NOT_RUN":
        return dict(schema=SCHEMA, status="NOT_RUN", stage="application admission", admission=admission)
    (directory / "benchmark").mkdir()
    (directory / "benchmark" / "events").mkdir()
    (directory / "benchmark" / "worker-peaks").mkdir()
    (directory / "benchmark" / "worker-invocations").mkdir()
    # Exclusive creation refuses adoption of any existing library.
    (directory / "library").mkdir()
    app = LibraryApp(directory / "library")
    ResourceBroker.for_app(app.root, limits=limits)
    workspace = app.create_workspace("Measured synthetic original corpus")
    collection = app.create_collection(workspace, "Explicit measured corpus")
    foreign = []
    for index in range(foreign_libraries):
        fixture._cancel(cancelled)
        identity = app.create_workspace(f"Excluded scope {index:02d}")
        result = app.add_text(identity, f"Private source {index:02d}",
                             f"commonrailway PRIVATE_UNSELECTED_MARKER_{index:02d}.\r\n")
        _require(result["state"] == "complete", "The genuine scope-control import did not complete.")
        foreign.append(identity)
    started = time.perf_counter()
    page = app.plan_import_batch_page(workspace, [directory / "sources"],
        collections=(collection,), source_profile=profile, file_budget=page_files,
        entry_budget=20000, timeout=60, cancelled=cancelled)
    state = dict(schema=SCHEMA, fixture=str(directory),
        library_identity=_identity(app.root), workspace=workspace, collection=collection,
        foreign_workspaces=foreign, manifest_sha256=generation["manifest_sha256"],
        generation_sha256=fixture.digest_file(directory / "generation.json")[0],
        implementation=implementation_identity(),
        books=generation["completed_books"], segments=generation["segments"],
        source_profile=profile.to_dict(), resource_limits=limits.to_dict(),
        atomic_group=None if atomic_group is None else atomic_group.to_dict(),
        worker_seconds=slice_seconds, page_files=page_files, slice_items=slice_items,
        first_batch=page["batch_id"], current_batch=page["batch_id"],
        scan_complete=False, import_complete=False, events=0,
        created_pid=os.getpid(), search_disk_bytes=search_disk_bytes,
        search_memory_bytes=search_memory_bytes, admission=admission)
    atomic_json(directory / "benchmark" / "state.json", state)
    with _locked(directory):
        _event(directory, state, "initialized", initial_scan_seconds=time.perf_counter()-started,
               initial_rows=len(page["rows"]), initial_scan_complete=page["scan"]["next_cursor"] is None,
               initial_scanned_entries=page["scan"]["scanned_entries"],
               source_books=state["books"], source_segments=state["segments"],
               source_profile=profile.to_dict(), worker_seconds=slice_seconds,
               atomic_group=state["atomic_group"],
               coordinator_memory=fixture.process_memory())
    _require(app.close_search(), "The initialized current reader did not close.")
    return state


# Only the instrumentation prefix is added; the real worker/bootstrap/runner,
# exact requests, isolated interpreter, deadlines and native owner are retained.
_PEAK_CODE = r'''
import atexit as _ca, json as _cj, os as _co, sys as _cs
def _carr_record_peak():
    if _co.name == "nt":
        import ctypes as c
        from ctypes import wintypes as w
        class P(c.Structure):
            _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, c.c_size_t) for n in ("peak","working","pqp","qp","pqnp","qnp","page","peakpage")]
        k=c.WinDLL("kernel32",use_last_error=True); p=c.WinDLL("psapi",use_last_error=True)
        k.GetCurrentProcess.argtypes=[]; k.GetCurrentProcess.restype=w.HANDLE
        p.GetProcessMemoryInfo.argtypes=[w.HANDLE,c.POINTER(P),w.DWORD]; p.GetProcessMemoryInfo.restype=w.BOOL
        v=P(); v.cb=c.sizeof(v)
        if not p.GetProcessMemoryInfo(k.GetCurrentProcess(),c.byref(v),v.cb): raise c.WinError(c.get_last_error())
        peak=int(v.peak); method="GetProcessMemoryInfo.PeakWorkingSetSize"
    else:
        import resource as r
        peak=int(r.getrusage(r.RUSAGE_SELF).ru_maxrss)*(1 if _cs.platform=="darwin" else 1024)
        method="resource.getrusage(RUSAGE_SELF).ru_maxrss"
    value={"pid":_co.getpid(),"peak_bytes":peak,"method":method,"executable":_cs.executable,"prefix":_cs.prefix}
    with open(_carr_peak_path,"x",encoding="utf-8",newline="\n") as f:
        f.write(_cj.dumps(value,sort_keys=True)+"\n"); f.flush(); _co.fsync(f.fileno())
_ca.register(_carr_record_peak)
'''


@contextmanager
def observe_import_workers(directory):
    """Forward the current supervisor unchanged; measure each exited worker only."""
    from carr_library.audio import capture_process
    from carr_library.ingest import worker
    from carr_library.ingest.publication_identity import request_identity
    from uuid import uuid4
    launch, invoke = capture_process.start_owned_process, worker._invoke
    records, launches = [], []
    bootstrap = ("import sys,runpy; sys.path[:0]=sys.argv[1:]; "
                 "runpy.run_module('carr_library.ingest.worker',run_name='__main__')")
    anchor = "runpy.run_module('carr_library.ingest.worker',run_name='__main__')"

    def observed_launch(args, **options):
        if not isinstance(args, (tuple, list)) or "-c" not in args:
            return launch(args, **options)
        offset = args.index("-c") + 1
        if offset >= len(args) or anchor not in args[offset]:
            return launch(args, **options)
        _require(args[offset] == bootstrap and list(args[:offset-1]) ==
                 [sys.executable, "-I", "-B", "-X", "utf8"],
                 "The measured worker must retain its exact isolated current bootstrap.")
        _require(set(options) == {"stdin_file", "stdout", "stderr", "env"},
                 "The current document worker launch contract changed.")
        path = directory / "benchmark" / "worker-peaks" / (uuid4().hex + ".json")
        code = "_carr_peak_path=" + repr(str(path)) + "\n" + _PEAK_CODE
        command = list(args)
        command[offset] = bootstrap.replace(anchor, "exec(" + repr(code) + "); " + anchor)
        actual = launch(command, **options)
        launches.append((actual, path))
        return actual

    def observed_invoke(message, **options):
        begin, started = len(launches), time.perf_counter()
        action = message.get("action", "import")
        if action == "import_group":
            members = json.loads(json.dumps(message["requests"], allow_nan=False))
            selected_group = group_policy_from_value(message["atomic_group"]).to_dict()
            group_id = message["group_id"]
        else:
            _require(action == "import", "The corpus observer received a non-import operation.")
            members = [{key: message[key] for key in ("request_id", "attempt_id", "request_sha256")}]
            selected_group, group_id = None, None
        _require(1 <= len(members) <= 1000, "The measured invocation has unbounded membership.")
        for member in members:
            initial = worker.load_request(message["data_dir"], member["request_id"])
            _require(initial.get("attempt") == member["attempt_id"]
                and sha256(request_identity(initial).encode("utf-8")).hexdigest() == member["request_sha256"],
                "The observed native message differs from its actual current launch identity.")
            # These two permitted progress hints enter request_identity and may
            # change during the actual worker. Preserve their real launch values.
            member["launch_asset_sha256"] = initial.get("asset_sha256")
            member["launch_job"] = initial.get("job")
        # The actual invoke owns its ExitStack, stop calls, streams and complete
        # native-family cleanup. Observation occurs only after it has returned.
        result = invoke(message, **options)
        elapsed = time.perf_counter() - started
        current = launches[begin:]
        _require(len(current) <= 1, "One current invocation launched multiple primary workers.")
        try:
            for actual, path in current:
                _require(actual.returncode is not None, "The measured primary worker has not exited.")
                try:
                    value = read_json(path, maximum=8192)
                except FileNotFoundError:
                    # A cancelled/killed native worker need not reach atexit.
                    # Preserve its real outcome; never invent an RSS value.
                    if result.get("state") == "complete":
                        raise
                    value = dict(pid=actual.pid, peak_bytes=None, method="NOT_REPORTED")
                else:
                    _require(type(value) is dict and value.get("pid") == actual.pid
                        and type(value.get("peak_bytes")) is int and value["peak_bytes"] > 0,
                        "The actual exited worker did not publish its own process peak.")
                measured = dict(value, elapsed_seconds=elapsed, returncode=actual.returncode,
                    result_sha256=sha256(json.dumps(result, sort_keys=True, ensure_ascii=False,
                                                    allow_nan=False).encode("utf-8")).hexdigest(),
                    action=action, group_id=group_id, atomic_group=selected_group,
                    requests=members, actual_result_state=result.get("state"),
                    actual_completed_reply=(result.get("completed") if action == "import_group" else None),
                    measurement_file=path.name,
                    timing_scope="actual current worker._invoke including owned-family cleanup")
                _require(len(json.dumps(measured, ensure_ascii=False, allow_nan=False).encode("utf-8"))
                         <= MAX_EVENT_BYTES, "The actual worker evidence exceeds its finite bound.")
                # Persist after genuine family cleanup, before the batch progress
                # callback can intentionally terminate this coordinator.
                atomic_json(directory / "benchmark" / "worker-invocations" / path.name, measured)
                records.append(measured)
        finally:
            del launches[begin:]
        return result

    capture_process.start_owned_process, worker._invoke = observed_launch, observed_invoke
    try:
        yield records
    finally:
        worker._invoke, capture_process.start_owned_process = invoke, launch

def run_import(directory, *, seconds=86400, cancelled=lambda: False,
               crash_after_first_commit=False, stop_after_slices=None):
    """Resume the saved queue; pause after actual durable row or group acknowledgement."""
    deadline = Deadline(seconds, cancelled)
    if type(crash_after_first_commit) is not bool:
        raise TypeError("The authored crash boundary must be explicit.")
    if stop_after_slices is not None and (type(stop_after_slices) is not int or stop_after_slices < 1):
        raise ValueError("Choose a positive finite slice stop.")
    with _locked(directory) as directory:
        state, generation = _state(directory)
        selected_group = state.get("atomic_group")
        if selected_group is not None:
            selected_group = group_policy_from_value(selected_group)
            selected_group = replace(selected_group, maximum_requests=(1 if crash_after_first_commit
                else min(selected_group.maximum_requests, state["slice_items"])))
        group_options = {} if selected_group is None else {"atomic_group": selected_group}
        app = LibraryApp(directory / "library")
        page = app.import_batch(state["workspace"], state["current_batch"])
        slices = 0
        try:
            with observe_import_workers(directory) as workers:
                while True:
                    deadline.check()
                    bad = [row for row in page["rows"] if row["state"] in
                           ("failed", "quarantined", "rejected", "duplicate", "excluded")]
                    if bad:
                        raise AssertionError("A generated unique TXT row was not imported: " +
                                             json.dumps(bad[0], ensure_ascii=False)[:3000])
                    pending = [row for row in page["rows"] if row["state"] != "complete"]
                    if pending:
                        before = [(r["request_id"], r["state"], r.get("result")) for r in page["rows"]]
                        completed_before = sum(r["state"] == "complete" for r in page["rows"])
                        pause_between_rows = False
                        def progress(record):
                            nonlocal pause_between_rows
                            completed = sum(r["state"] == "complete" for r in record["rows"])
                            if crash_after_first_commit and completed > completed_before:
                                atomic_json(directory / "benchmark" / "authored-crash.json",
                                    dict(schema=SCHEMA, pid=os.getpid(), batch_id=record["batch_id"],
                                         committed=completed, elapsed_seconds=time.perf_counter()-started,
                                         workers=workers[previous_workers:],
                                         boundary="durable batch save after actual owned worker return"))
                                os._exit(73)
                            # The callback is delivered after the original durable
                            # queue save. It never interrupts an active parser.
                            if completed - completed_before >= state["slice_items"]:
                                pause_between_rows = True
                        started = time.perf_counter()
                        previous_workers = len(workers)
                        page = app.run_import_batch(state["workspace"], page["batch_id"],
                            cancelled=lambda: deadline.stopped() or pause_between_rows,
                            timeout=min(state["worker_seconds"], deadline.remaining()),
                            progress=progress, **group_options)
                        elapsed = time.perf_counter() - started
                        slices += 1
                        _event(directory, state, "import_slice", batch_id=page["batch_id"],
                            elapsed_seconds=elapsed, counts=page["counts"],
                            completed_this_call=sum(r["state"] == "complete" for r in page["rows"])-completed_before,
                            workers=workers[previous_workers:], coordinator_memory=fixture.process_memory(),
                            atomic_group=None if selected_group is None else selected_group.to_dict(),
                            owner_scope=("one actual owned current worker per recorded atomic group"
                                if selected_group is not None else
                                "one current owned document worker per attempted source"))
                        workers.clear()
                        after = [(r["request_id"], r["state"], r.get("result")) for r in page["rows"]]
                        if before == after:
                            raise RuntimeError("The real saved import made no progress; no benchmark PASS is reported.")
                        if stop_after_slices is not None and slices >= stop_after_slices:
                            return dict(status="PAUSED_BETWEEN_REAL_SLICES", batch_id=page["batch_id"],
                                         slices=slices, counts=page["counts"])
                        continue
                    if page["scan"]["next_cursor"] is None:
                        state.update(scan_complete=True, import_complete=True)
                        _event(directory, state, "import_complete", final_batch=page["batch_id"],
                               slices_this_invocation=slices, coordinator_memory=fixture.process_memory())
                        return dict(status="IMPORT_COMPLETE", final_batch=page["batch_id"], slices=slices)
                    started = time.perf_counter()
                    following = app.continue_import_scan(state["workspace"], page["batch_id"],
                        file_budget=state["page_files"], entry_budget=20000,
                        timeout=min(60, deadline.remaining()), cancelled=deadline.stopped)
                    _require(following["batch_id"] != page["batch_id"], "A nonfinal scan did not advance.")
                    state["current_batch"] = following["batch_id"]
                    _event(directory, state, "scan_page", elapsed_seconds=time.perf_counter()-started,
                           batch_id=following["batch_id"], rows=len(following["rows"]),
                           page=following["scan"]["page"],
                           examined_files=following["scan"]["examined_files"],
                           scanned_entries=following["scan"]["scanned_entries"])
                    page = following
        finally:
            _require(app.close_search(), "The current import coordinator did not close its reader.")

def _edition_map(app, state, deadline):
    """At most 800 KiB for 50k identities; never materialize all row dictionaries."""
    editions = bytearray(state["books"] * 16)
    identity, previous, page_number, count = state["first_batch"], None, 1, 0
    while True:
        deadline.check()
        page = app.import_batch(state["workspace"], identity)
        scan = page["scan"]
        _require(scan["page"] == page_number and scan["previous_batch"] == previous
            and page["version"] == 3 and page["source_profile"] == state["source_profile"],
                 "The saved scan page chain changed.")
        for row in page["rows"]:
            deadline.check()
            name = Path(row["source"]).name
            match = _TITLE.fullmatch(Path(name).stem)
            _require(match is not None and name.endswith(".txt") and row["state"] == "complete",
                     "The saved queue contains an incomplete or unexpected source.")
            book = int(match[1])
            _require(0 <= book < state["books"] and _ID.fullmatch(row["edition_id"]),
                     "The saved edition identity changed.")
            start = book * 16
            _require(not any(editions[start:start+16]), "The saved scan duplicated a source.")
            editions[start:start+16] = bytes.fromhex(row["edition_id"])
            _require(row["result"].get("state") == "complete" and row["result"].get("isolated") is True,
                     "The saved row lacks its actual isolated completion.")
            count += 1
        if scan["next_cursor"] is None:
            break
        _require(scan["next_batch"] is not None and page_number < state["books"] + 1000,
                 "The saved scan chain has no bounded continuation.")
        previous, identity, page_number = identity, scan["next_batch"], page_number + 1
    _require(count == state["books"], "The durable batch population differs from the original manifest.")
    return editions, page_number



def worker_publications(directory, app, state, deadline):
    """Bind every completed original to its actual observed native attempt.

    One group is one process with explicit ordered membership. Retried or
    uncommitted attempts remain measured separately; process count never stands
    in for a source count. This oracle reads receipts/state and never writes them.
    """
    from carr_library.ingest.worker import load_request
    from carr_library.ingest.publication_identity import request_identity
    selected = state.get("atomic_group")
    selected = None if selected is None else group_policy_from_value(selected)
    observed, peak_files, group_ids = {}, set(), set()
    invocations = grouped = ordinary = replies = 0
    minimum_members, maximum_members = 1001, 0
    with os.scandir(directory / "benchmark" / "worker-invocations") as entries:
        for entry in entries:
            deadline.check()
            invocations += 1
            if invocations > MAX_EVENTS or not _ID.fullmatch(Path(entry.name).stem) or not entry.name.endswith(".json"):
                raise ValueError("The actual invocation inventory exceeds its finite identity bound.")
            value = read_json(Path(entry.path), maximum=MAX_EVENT_BYTES)
            if (type(value) is not dict or value.get("measurement_file") != entry.name
                    or type(value.get("pid")) is not int or value["pid"] <= 0
                    or type(value.get("returncode")) is not int
                    or type(value.get("elapsed_seconds")) not in (int, float)
                    or not math.isfinite(value["elapsed_seconds"]) or value["elapsed_seconds"] <= 0
                    or re.fullmatch("[0-9a-f]{64}", str(value.get("result_sha256", ""))) is None):
                raise ValueError("An actual worker invocation measurement changed.")
            members = value.get("requests")
            if (type(members) is not list or not 1 <= len(members) <= 1000
                    or len(observed) + len(members) > MAX_EVENTS):
                raise ValueError("The actual measured member-attempt inventory exceeds its bound.")
            if value.get("action") == "import_group":
                if selected is None or not _ID.fullmatch(str(value.get("group_id", ""))):
                    raise ValueError("An unselected or unbound atomic group was measured.")
                actual_policy = group_policy_from_value(value.get("atomic_group"))
                expected = replace(selected, maximum_requests=actual_policy.maximum_requests)
                if (actual_policy != expected
                        or not 1 <= actual_policy.maximum_requests <= min(selected.maximum_requests, state["slice_items"])
                        or len(members) > actual_policy.maximum_requests
                        or value["group_id"] in group_ids):
                    raise ValueError("Actual group policy or membership changed.")
                group_ids.add(value["group_id"])
                grouped += 1
                if value.get("actual_result_state") == "complete":
                    if (type(value.get("actual_completed_reply")) is not int
                            or value["actual_completed_reply"] != len(members)
                            or value["returncode"] != 0):
                        raise ValueError("The real complete group reply differs from its measured membership.")
                    replies += value["actual_completed_reply"]
            elif value.get("action") == "import":
                if selected is not None or len(members) != 1 or value.get("atomic_group") is not None:
                    raise ValueError("The benchmark silently changed its selected import mode.")
                ordinary += 1
            else:
                raise ValueError("A non-import worker appeared in the corpus evidence.")
            minimum_members = min(minimum_members, len(members))
            maximum_members = max(maximum_members, len(members))
            peak = value.get("peak_bytes")
            if peak is not None:
                if type(peak) is not int or peak <= 0:
                    raise ValueError("The real worker peak is invalid.")
                measured = read_json(directory / "benchmark" / "worker-peaks" / entry.name, maximum=8192)
                if any(measured.get(key) != value.get(key) for key in ("pid", "peak_bytes", "method")):
                    raise ValueError("The member attempt is detached from its actual exited-worker peak.")
                peak_files.add(entry.name)
            elif value.get("method") != "NOT_REPORTED":
                raise ValueError("A missing actual worker peak acquired an invented method.")
            for member in members:
                if (type(member) is not dict
                        or set(member) != {"request_id", "attempt_id", "request_sha256",
                                           "launch_asset_sha256", "launch_job"}
                        or not _ID.fullmatch(str(member["request_id"]))
                        or not _ID.fullmatch(str(member["attempt_id"]))
                        or re.fullmatch("[0-9a-f]{64}", str(member["request_sha256"])) is None):
                    raise ValueError("The actual native member identity is invalid.")
                if any(member[name] is not None and re.fullmatch("[0-9a-f]{64}", str(member[name])) is None
                       for name in ("launch_asset_sha256", "launch_job")):
                    raise ValueError("The actual launch progress hints changed.")
                key = (member["request_id"], member["attempt_id"])
                if key in observed:
                    raise ValueError("The measured native attempt was counted twice.")
                observed[key] = (member["request_sha256"], peak is not None,
                                 member["launch_asset_sha256"], member["launch_job"])
    _require(invocations > 0, "No actual native import invocation evidence exists.")
    _require(len(peak_files) == worker_peaks(directory, deadline)["measured_worker_exits"],
             "An actual worker peak lacks its recorded invocation identity.")
    complete, seen = 0, set()
    batch, previous, page_number = state["first_batch"], None, 1
    with app.read(state["workspace"], budget=deadline) as db:
        while True:
            deadline.check()
            page = app.import_batch(state["workspace"], batch)
            _require(page["scan"]["previous_batch"] == previous and page["scan"]["page"] == page_number,
                     "The measured completion scan chain changed.")
            for row in page["rows"]:
                deadline.check()
                _require(row["state"] == "complete" and row["request_id"] not in seen,
                         "The real completion population is incomplete or repeated.")
                record = load_request(app.root, row["request_id"])
                _require(record.get("state") == "complete" and record.get("workspace") == state["workspace"]
                    and record["metadata"]["edition_id"] == row["edition_id"]
                    and record.get("expected_manifest") == row["manifest"]
                    and record["source"] == row["source"],
                    "The completed current request differs from its actual planned source.")
                key = (row["request_id"], record.get("attempt"))
                measured = observed.get(key)
                _require(measured is not None and measured[1] is True,
                         "A completed source lacks its exact actual native attempt and measured peak.")
                launch_record = dict(record, asset_sha256=measured[2], job=measured[3])
                fingerprint = sha256(request_identity(launch_record).encode("utf-8")).hexdigest()
                _require(measured[0] == fingerprint, "The actual frozen launch fingerprint changed.")
                candidate, result = record.get("publication_candidate"), record.get("result")
                _require(isinstance(candidate, dict) and isinstance(result, dict)
                    and result == row["result"] and result.get("state") == "complete"
                    and candidate.get("revision") == record.get("job") == result.get("id")
                    and candidate.get("attempt") == record.get("attempt")
                    and candidate.get("manifest") == row["manifest"]
                    and record.get("asset_sha256") == result.get("asset") == row["manifest"]["sha256"]
                    and candidate.get("completed") == result.get("completed"),
                    "The final progress hints and result do not describe the same completed source.")
                receipt = db.execute(
                    "SELECT p.request_id,p.attempt,p.sha256,a.revision,e.asset "
                    "FROM import_publication p JOIN active a ON a.revision=p.revision "
                    "JOIN catalog_edition e ON e.workspace=a.workspace AND e.id=a.edition "
                    "WHERE p.revision=? AND a.workspace=? AND a.edition=?",
                    (candidate["revision"], state["workspace"], row["edition_id"])).fetchone()
                _require(receipt is not None and tuple(receipt) == (
                    row["request_id"], record["attempt"], candidate["sha256"],
                    record["job"], row["manifest"]["sha256"]),
                    "The actual canonical publication receipt is not this measured native attempt.")
                seen.add(row["request_id"])
                complete += 1
            if page["scan"]["next_cursor"] is None:
                break
            _require(page["scan"]["next_batch"] is not None and page_number <= state["books"],
                     "The measured completion scan has no finite continuation.")
            previous, batch, page_number = batch, page["scan"]["next_batch"], page_number + 1
    _require(complete == state["books"], "Actual native membership does not cover the original corpus.")
    return dict(status="VERIFIED_ACTUAL_MEMBERSHIP",
        selected_atomic_group=None if selected is None else selected.to_dict(),
        actual_native_invocations=invocations, atomic_group_invocations=grouped,
        ordinary_invocations=ordinary, measured_native_peaks=len(peak_files),
        minimum_members_per_invocation=minimum_members, maximum_members_per_invocation=maximum_members,
        observed_member_attempts=len(observed), prior_attempts_not_terminal=len(observed)-complete,
        actual_complete_group_reply_members=replies,
        completed_requests_with_actual_worker_peak=complete,
        all_completed_requests_bound=True, canonical_receipts_verified=complete,
        note=("Every completed request is matched by request ID, actual attempt and exact stable "
              "fingerprint to an observed owned process after family cleanup and its genuine peak, "
              "and to the actual canonical receipt/current active revision. "
              "Prior attempts remain separate; simultaneous family peak is not measured."))


def operation_measurements(directory, deadline):
    scans, imports = array("d"), array("d")
    count = 0
    with os.scandir(directory / "benchmark" / "events") as entries:
        for entry in entries:
            deadline.check()
            count += 1
            if count > MAX_EVENTS:
                raise ValueError("The actual operation-event inventory exceeds its bound.")
            value = read_json(Path(entry.path), maximum=MAX_EVENT_BYTES)
            if value.get("kind") == "import_slice":
                imports.append(value["elapsed_seconds"])
            elif value.get("kind") == "scan_page":
                scans.append(value["elapsed_seconds"])
            elif value.get("kind") == "initialized":
                scans.append(value["initial_scan_seconds"])
    crash = directory / "benchmark" / "authored-crash.json"
    crash_record = None
    if crash.exists():
        crash_record = read_json(crash, maximum=MAX_STATE)
        if crash_record.get("boundary") != "durable batch save after actual owned worker return":
            raise ValueError("The authored restart boundary changed.")
        imports.append(crash_record["elapsed_seconds"])
    return dict(
        scan=fixture.distribution(scans) if scans else None,
        import_slices=fixture.distribution(imports) if imports else None,
        measured_scan_seconds=sum(scans), measured_import_seconds=sum(imports),
        authored_postcommit_crash=crash_record,
        note="Measured API calls, including actual worker cleanup; coordinator downtime is excluded.")

def _disk(directory, state, deadline):
    result = {}
    for label, path in (
        ("external_originals", directory / "sources"),
        ("retained_originals", directory / "library" / "originals"),
        ("application_profile", directory / "library"),
        ("benchmark_evidence", directory / "benchmark"),
    ):
        result[label] = fixture.tree_bytes(path, maximum_entries=20_000_000,
                                          cancelled=deadline.stopped)
    for name in ("library.sqlite", "imports.sqlite"):
        result[name] = {suffix or "main": regular(directory / "library" / (name + suffix)).st_size
                       for suffix in ("", "-wal", "-shm", "-journal")
                       if (directory / "library" / (name + suffix)).exists()}
    result["note"] = "application_profile includes retained originals and SQLite files; categories overlap."
    return result


def verify_catalog(directory, *, seconds=86400, cancelled=lambda: False):
    """Reopen the real catalog and compare every original raw segment."""
    deadline = Deadline(seconds, cancelled)
    with _locked(directory) as directory:
        state, generation = _state(directory)
        _require(state["import_complete"], "Complete the durable public import before verification.")
        started = time.perf_counter()
        app = LibraryApp(directory / "library")
        startup = time.perf_counter() - started
        editions, scan_pages = _edition_map(app, state, deadline)
        verified, characters, raw_bytes = 0, 0, 0
        with app.read(state["workspace"], budget=deadline) as db:
            count = db.execute("SELECT count(*) FROM catalog_edition WHERE workspace=?",
                               (state["workspace"],)).fetchone()[0]
            _require(count == state["books"], "The actual catalog book count differs.")
            for source in fixture.source_records(directory, state["manifest_sha256"],
                                                  cancelled=deadline.stopped):
                deadline.check()
                book = source["book"]
                edition = bytes(editions[book*16:book*16+16]).hex()
                selected = db.execute(
                    "SELECT e.asset,w.title,a.mime,a.size FROM catalog_edition e "
                    "JOIN catalog_work w ON w.workspace=e.workspace AND w.id=e.work "
                    "JOIN catalog_asset a ON a.digest=e.asset WHERE e.workspace=? AND e.id=?",
                    (state["workspace"], edition)).fetchone()
                _require(selected is not None and tuple(selected) ==
                    (source["source_sha256"], Path(source["file"]).stem, "text/plain", source["size_bytes"]),
                    "The actual catalog source binding differs from the generated original.")
                rows = db.execute("SELECT ordinal,raw,digest FROM active_page "
                                  "WHERE workspace=? AND edition=? ORDER BY ordinal",
                                  (state["workspace"], edition))
                observed = 0
                for observed, row in enumerate(rows, 1):
                    deadline.check()
                    _require(observed <= len(source["segments"]), "The catalog has an extra raw segment.")
                    oracle = source["segments"][observed-1]
                    encoded = row["raw"].encode("utf-8")
                    _require(row["ordinal"] == oracle["ordinal"]
                        and sha256(encoded).hexdigest() == row["digest"] == oracle["sha256"]
                        and len(encoded) == oracle["size_bytes"]
                        and len(row["raw"]) == oracle["characters"]
                        and oracle["anchor"] in row["raw"],
                        "Original Unicode, CRLF, form-feed order or raw digest changed.")
                    verified += 1
                    raw_bytes += len(encoded)
                    characters += len(row["raw"])
                _require(observed == len(source["segments"]), "The last original segment is missing.")
                retained = app.assets.resolve(source["source_sha256"], profile=state["source_profile"],
                                              cancelled=deadline.stopped)
                _require(fixture.digest_file(retained, cancelled=deadline.stopped) ==
                         (source["source_sha256"], source["size_bytes"]), "Retained original bytes changed.")
            actual = db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                                (state["workspace"],)).fetchone()[0]
            _require(actual == verified == state["segments"], "The genuine catalog segment total differs.")
        originals = fixture.verify_originals(directory, generation, cancelled=deadline.stopped)
        result = dict(schema=SCHEMA, status="CATALOG_VERIFIED", pid=os.getpid(),
            created_pid=state["created_pid"], separate_process=os.getpid() != state["created_pid"],
            startup_seconds=startup, elapsed_seconds=time.perf_counter()-started,
            source_books=state["books"], source_segments=verified, raw_utf8_bytes=raw_bytes,
            raw_characters=characters, durable_scan_pages=scan_pages, originals=originals,
            disk=_disk(directory, state, deadline), memory=fixture.process_memory(),
            worker_peaks=worker_peaks(directory, deadline),
            worker_publications=worker_publications(directory, app, state, deadline),
            operations=operation_measurements(directory, deadline),
            implementation_unchanged=_implementation_bytes(implementation_identity()) == _implementation_bytes(state["implementation"]),
            actual_implementation=implementation_identity(),
            library_benchmark="SEARCH_NOT_RUN")
        result["elapsed_seconds"] = time.perf_counter() - started
        _require(result["worker_peaks"]["measured_worker_exits"] > 0,
                 "No actual primary import worker memory measurement exists.")
        _require(result["implementation_unchanged"], "Measured implementation changed during verification.")
        atomic_json(directory / "benchmark" / "catalog-verification.json", result, replace=True)
        _event(directory, state, "catalog_verified", source_books=state["books"],
               source_segments=verified, separate_process=result["separate_process"])
        return result


def _segment(generation, book, ordinal):
    spec = generation["spec"]
    if spec["kind"] == "corpus":
        count, size = spec["segments_per_book"], spec["segment_bytes"]
    else:
        count = spec["segments"]
        small, extra = divmod(spec["source_bytes"] - count - 2, count)
        size = small + (ordinal <= extra)
    _require(0 <= book < generation["completed_books"] and 1 <= ordinal <= count,
             "A search result is outside the generated source population.")
    return b"".join(fixture.segment_parts(book, ordinal, size)).decode("utf-8"), count


def _checked_hit(app, state, generation, editions, hit, *, copy=False, cancelled=lambda: False):
    title, location = _TITLE.fullmatch(hit.title), _PAGE.fullmatch(hit.page)
    _require(hit.workspace == state["workspace"] and hit.verified
             and title is not None and location is not None and hit.quote
             and "PRIVATE_UNSELECTED_MARKER" not in hit.quote,
             "Search crossed scope or lost independent original-source verification.")
    book, ordinal = int(title[1]), int(location[1])
    _require(0 <= book < state["books"] and hit.edition_id ==
             bytes(editions[book*16:book*16+16]).hex(),
             "Search retargeted a different saved catalog edition.")
    for found in _ANCHOR.finditer(hit.quote):
        _require((int(found[1]), int(found[2])) == (book, ordinal),
                 "A quoted source anchor differs from its public locator.")
    original, count = _segment(generation, book, ordinal)
    _require(hit.quote in original, "Search returned text absent from the exact original segment.")
    if copy:
        _require(app.copy(state["workspace"], hit.ref, hit.revision, "quote", cancelled=cancelled)
                 == hit.quote, "Public quotation copy changed the selected original.")
        try:
            app.copy(state["foreign_workspaces"][0], hit.ref, hit.revision, "quote", cancelled=cancelled)
        except ValueError:
            pass
        else:
            raise AssertionError("A foreign workspace adopted the selected quotation.")
    return book * count + ordinal - 1


def search_catalog(directory, *, seconds=86400, query_seconds=600,
                   query_samples=20, cancelled=lambda: False):
    """Traverse genuine current cursors, exact quotations and complete ranking."""
    from carr_library.search.ranking import SearchResources
    if type(query_samples) is not int or not 2 <= query_samples <= 100:
        raise ValueError("Choose 2 through 100 measured query samples.")
    deadline = Deadline(seconds, cancelled)
    with _locked(directory) as directory:
        state, generation = _state(directory)
        prior = read_json(directory / "benchmark" / "catalog-verification.json", maximum=MAX_STATE)
        _require(prior["status"] == "CATALOG_VERIFIED" and prior["source_segments"] == state["segments"],
                 "Verify the complete real catalog before measuring retrieval.")
        started = time.perf_counter()
        app = LibraryApp(directory / "library")
        startup = time.perf_counter() - started
        editions, _ = _edition_map(app, state, deadline)
        resources = SearchResources(timeout=query_seconds, memory_bytes=state["search_memory_bytes"],
                                    disk_bytes=state["search_disk_bytes"])
        window_options = dict(limit=100, page_budget=100,
                              character_budget=resources.source_characters, resources=resources,
                              cancelled=deadline.stopped)
        visited = bytearray((state["segments"]+7)//8)
        timings = array("d")
        cursor, total, source_windows, inspected_segments = None, 0, 0, 0
        sampled = {0, state["segments"]-1}
        try:
            while True:
                deadline.check()
                began = time.perf_counter()
                page = app.search_page(state["workspace"], "commonrailway", mode="phrase",
                    collection=state["collection"], cursor=cursor, **window_options)
                timings.append(time.perf_counter()-began)
                source_windows += 1
                inspected_segments += page.scanned_segments
                _require(page.scope_editions == state["books"]
                    and source_windows <= state["segments"]*2+1,
                    "Source scope changed or continuation exceeded bounded progress.")
                for hit in page.results:
                    index = _checked_hit(app, state, generation, editions, hit, cancelled=deadline.stopped)
                    _require(0 <= index < state["segments"], "Search returned an unexpected segment.")
                    bit = 1 << (index % 8)
                    _require(not visited[index//8] & bit, "A source result repeated across continuations.")
                    visited[index//8] |= bit
                    total += 1
                    if index in sampled:
                        _checked_hit(app, state, generation, editions, hit, copy=True, cancelled=deadline.stopped)
                if page.next_cursor is None:
                    break
                _require(type(page.next_cursor) is str and page.next_cursor != cursor,
                         "The actual source cursor made no progress.")
                cursor = page.next_cursor
            _require(total == state["segments"], "Full literal traversal omitted original source segments.")
            _require(app.close_search(), "The actual source search owner did not close.")
            small = []
            for index in range(query_samples):
                deadline.check()
                book = (index * (state["books"]-1)) // (query_samples-1)
                began = time.perf_counter()
                result = app.search_page(state["workspace"], fixture.anchor(book, 1),
                    mode="phrase", title=f"book-{book:05d}", collection=state["collection"],
                    **window_options)
                small.append(time.perf_counter()-began)
                _require(len(result.results) == 1, "The exact scoped anchor query was not unique.")
                _checked_hit(app, state, generation, editions, result.results[0], copy=True, cancelled=deadline.stopped)
                _require(app.close_search(), "The actual scoped query owner did not close.")
            unicode_quotes = []
            for book in dict.fromkeys((0, state["books"]-1)):
                count = (generation["spec"]["segments_per_book"]
                         if generation["spec"]["kind"] == "corpus" else generation["spec"]["segments"])
                query = (fixture.anchor(book, count) + " commonrailway archive.\r\n"
                         "Київ — Žilina; cafe\u0301; літо")
                cursor, matches, windows = None, 0, 0
                while True:
                    deadline.check()
                    page = app.search_page(state["workspace"], query, mode="phrase",
                        title=f"book-{book:05d}", collection=state["collection"],
                        cursor=cursor, **window_options)
                    windows += 1
                    _require(windows <= count*2+1, "The Unicode source cursor made no bounded progress.")
                    for hit in page.results:
                        matches += 1
                        _require(matches == 1 and hit.quote == query,
                                 "The exact Unicode/combining/CRLF quotation changed.")
                        _checked_hit(app, state, generation, editions, hit,
                                     copy=True, cancelled=deadline.stopped)
                    if page.next_cursor is None:
                        break
                    _require(type(page.next_cursor) is str and page.next_cursor != cursor,
                             "The Unicode source cursor did not advance.")
                    cursor = page.next_cursor
                _require(matches == 1, "The exact Unicode/combining/CRLF quotation is missing.")
                unicode_quotes.append(dict(book=book, last_segment=count, source_windows=windows,
                    quote_sha256=sha256(query.encode("utf-8")).hexdigest()))
                _require(app.close_search(), "The actual Unicode quote owner did not close.")
            from carr_library.search.federated import FederatedSearch
            federation = FederatedSearch(app)
            library_pages, libraries, federation_cursor = 0, [], None
            try:
                while True:
                    selected_page = federation.search_page(state["foreign_workspaces"], "commonrailway",
                        mode="phrase", cursor=federation_cursor, library_budget=20,
                        limit_per_library=100, page_budget=100,
                        timeout=min(query_seconds, deadline.remaining(), 3600),
                        cancelled=deadline.stopped)
                    session = selected_page.session
                    _require(selected_page.selected_libraries == len(state["foreign_workspaces"])
                             and len(session.groups) <= 20,
                             "The explicit library selection was truncated or expanded.")
                    for group in session.groups:
                        _require(group.workspace != state["workspace"] and len(group.hits) == 1,
                                 "A selected auxiliary library was lost or repeated.")
                        hit = group.hits[0]
                        _require(hit.result.verified and
                                 federation.copy(hit, "quote", cancelled=deadline.stopped) == hit.result.quote,
                                 "The actual federated handle failed its own source verification.")
                        libraries.append(group.workspace)
                    library_pages += 1
                    if selected_page.next_cursor is None:
                        break
                    _require(selected_page.next_cursor != federation_cursor and library_pages <= 2,
                             "The finite explicit library window did not advance.")
                    federation_cursor = selected_page.next_cursor
                _require(libraries == state["foreign_workspaces"],
                         "The complete explicit library selection was not traversed.")
            finally:
                federation.clear()
                federation_cleanup = federation.current is None and app.close_search() is True
                _require(federation_cleanup,
                         "The actual federated session or retained rank owner did not close.")
            ranked = []
            for label in ("first_complete_scope_call", "same_source_cache_reopen"):
                deadline.check()
                began = time.perf_counter()
                page = app.search_page(state["workspace"], "commonrailway", mode="thematic",
                    ranking_scope="all", collection=state["collection"], limit=100,
                    resources=resources, cancelled=deadline.stopped)
                elapsed = time.perf_counter()-began
                _require(page.ranking_scope == "all"
                    and page.scanned_segments == page.total_results == state["segments"]
                    and page.scope_editions == state["books"],
                    "Complete scoped ranking omitted part of the actual corpus.")
                if label == "same_source_cache_reopen":
                    _require(page.updated_index_rows == 0, "An unchanged scoped index rewrote original rows.")
                measurement = dict(label=label, first_page_seconds=elapsed,
                    source_pages=page.scanned_segments, source_editions=page.scope_editions,
                    total_results=page.total_results, index_bytes=page.index_bytes,
                    updated_index_rows=page.updated_index_rows)
                rank_seen = bytearray((state["segments"]+7)//8)
                rank_count, rank_pages, rank_cursor = 0, 0, None
                while True:
                    deadline.check()
                    rank_pages += 1
                    _require(rank_pages <= (state["segments"]+99)//100,
                             "The genuine complete-rank cursor repeated a page.")
                    _require(page.ranking_scope == "all" and page.total_results == state["segments"]
                        and page.scanned_segments == state["segments"] and page.scope_editions == state["books"],
                        "The retained complete order changed its source population.")
                    for hit in page.results:
                        index = _checked_hit(app, state, generation, editions, hit, cancelled=deadline.stopped)
                        bit = 1 << (index % 8)
                        _require(not rank_seen[index//8] & bit,
                                 "A source result repeated within the complete ranked order.")
                        rank_seen[index//8] |= bit
                        rank_count += 1
                    if page.next_cursor is None:
                        _require(page.results and rank_count == state["segments"],
                                 "The final complete-ranked source page is unavailable.")
                        _checked_hit(app, state, generation, editions, page.results[-1],
                                     copy=True, cancelled=deadline.stopped)
                        break
                    _require(page.next_cursor is not rank_cursor and page.results,
                             "The issued complete-rank cursor made no progress.")
                    rank_cursor = page.next_cursor
                    page = app.search_page(state["workspace"], "commonrailway", mode="thematic",
                        ranking_scope="all", collection=state["collection"], limit=100,
                        cursor=rank_cursor, resources=resources, cancelled=deadline.stopped)
                measurement.update(traversed_result_pages=rank_pages, traversed_results=rank_count,
                                   full_traversal_seconds=time.perf_counter()-began,
                                   navigation="actual public opaque next_cursor only")
                ranked.append(measurement)
                _require(app.close_search(), "The completed ranker's exact cleanup owner did not close.")
            originals = fixture.verify_originals(directory, generation, cancelled=deadline.stopped)
            result = dict(schema=SCHEMA, status="MEASURED_SYNTHETIC_CORPUS", pid=os.getpid(),
                created_pid=state["created_pid"], separate_process=os.getpid()!=state["created_pid"],
                startup_seconds=startup, elapsed_seconds=time.perf_counter()-started,
                source_books=state["books"], source_segments=total, source_windows=source_windows,
                source_segments_inspected_with_continuation_overlap=inspected_segments,
                search_memory_allowance_bytes=resources.memory_bytes,
                search_disk_allowance_bytes=resources.disk_bytes,
                source_page_budget=100, source_character_budget=resources.source_characters,
                literal_page_latency=fixture.distribution(timings),
                bounded_title_anchor_latency=fixture.distribution(small),
                complete_scope_ranking=ranked, originals=originals,
                unicode_quotations=unicode_quotes,
                explicit_library_navigation=dict(selected=len(libraries), pages=library_pages),
                federated_cleanup_confirmed=federation_cleanup,
                disk=_disk(directory, state, deadline), memory=fixture.process_memory(),
                worker_peaks=worker_peaks(directory, deadline),
                worker_publications=worker_publications(directory, app, state, deadline),
                operations=operation_measurements(directory, deadline),
                implementation_unchanged=_implementation_bytes(implementation_identity()) == _implementation_bytes(state["implementation"]),
                actual_implementation=implementation_identity(),
                semantic_model="NOT_RUN", simultaneous_family_peak="NOT_MEASURED",
                physical_or_human_quality="NOT_ASSESSED",
                cold_definition=("fresh process and LibraryApp; OS and persistent search caches are not cleared"
                    if os.getpid() != state["created_pid"] else
                    "fresh LibraryApp in the same process; not a process restart; OS and persistent search caches are not cleared"))
            result["elapsed_seconds"] = time.perf_counter() - started
            _require(result["worker_publications"]["completed_requests_with_actual_worker_peak"] == state["books"],
                     "Not every complete source has its exact actual native attempt and peak measurement.")
            _require(result["implementation_unchanged"], "Measured implementation changed during retrieval.")
            atomic_json(directory / "benchmark" / "search-measurements.json", result, replace=True)
            _event(directory, state, "search_measured", source_books=state["books"],
                   source_segments=total, source_windows=source_windows)
            return result
        finally:
            if not app.close_search():
                raise RuntimeError("The benchmark retains an unconfirmed actual search cleanup owner.")

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "import", "verify", "search"))
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--seconds", type=float, default=86400)
    parser.add_argument("--slice-seconds", type=float, default=600)
    parser.add_argument("--page-files", type=int, default=1000)
    parser.add_argument("--slice-items", type=int, default=1000)
    parser.add_argument("--memory-mib", type=int, default=3072)
    parser.add_argument("--search-disk-mib", type=int, default=2048)
    parser.add_argument("--search-memory-mib", type=int, default=None,
                        help="Explicit existing search working-memory allowance; default admits one authored segment.")
    parser.add_argument("--reserve-mib", type=int, default=1024)
    parser.add_argument("--foreign-libraries", type=int, default=21)
    parser.add_argument("--atomic-groups", action="store_true",
                        help="Explicitly group authored corpus TXT; large-text tiers keep ordinary import.")
    parser.add_argument("--crash-after-first-commit", action="store_true")
    parser.add_argument("--stop-after-slices", type=int)
    parser.add_argument("--query-seconds", type=float, default=600)
    parser.add_argument("--query-samples", type=int, default=20)
    args = parser.parse_args(argv)
    if args.atomic_groups and args.command != "init":
        parser.error("--atomic-groups selects the saved policy only during init.")
    if args.command == "init":
        result = initialize(args.fixture, page_files=args.page_files, slice_items=args.slice_items,
            slice_seconds=args.slice_seconds, memory_bytes=args.memory_mib*MIB,
            search_disk_bytes=args.search_disk_mib*MIB, reserve_bytes=args.reserve_mib*MIB,
            search_memory_bytes=(None if args.search_memory_mib is None else args.search_memory_mib*MIB),
            foreign_libraries=args.foreign_libraries,
            atomic_group=AtomicImportGroup() if args.atomic_groups else None)
    elif args.command == "import":
        result = run_import(args.fixture, seconds=args.seconds,
            crash_after_first_commit=args.crash_after_first_commit,
            stop_after_slices=args.stop_after_slices)
    elif args.command == "verify":
        result = verify_catalog(args.fixture, seconds=args.seconds)
    else:
        result = search_catalog(args.fixture, seconds=args.seconds,
            query_seconds=args.query_seconds, query_samples=args.query_samples)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 3 if result.get("status") == "NOT_RUN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
