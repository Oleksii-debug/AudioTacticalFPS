"""One bounded diagnostic of the unchanged current public import path.

The corpus and its validation come from the existing adjacent benchmark scripts.
Only the coordinator is profiled. Actual document children retain the existing
owned-process path and its existing exit measurements; child internals are not
profiled. This is diagnostic evidence, not 50,000-book or release qualification.
"""
from __future__ import annotations

import argparse
import cProfile
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import pstats
import stat
import subprocess
import sys
import tempfile
import time
import traceback

BASE = "910bff9d5f8b5804056c3211605fa499cc510748"
HERE = Path(__file__).resolve(strict=True)
PROJECT = HERE.parent.parent
SCHEMA = "carr-current-import-profile/1"
ADDITIONS = {
    "carr-library/scripts/profile_current_import.py",
    ".github/workflows/carr-current-import-profile.yml",
}
MAX_JSON = 8 * 1024 * 1024
OUTER_SECONDS = 600
CHILD_SECONDS = 570
BOOKS, SEGMENTS = 500, 40


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                      allow_nan=False) + "\n").encode("utf-8")
    if len(raw) > MAX_JSON:
        raise AssertionError("The diagnostic JSON exceeded its fixed bound.")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def git(*arguments):
    value = subprocess.run(["git", *arguments], cwd=PROJECT.parent, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout
    if len(value) > 2 * 1024 * 1024:
        raise AssertionError("Git diagnostic identity exceeded its bound.")
    return value


def binding():
    head = git("rev-parse", "HEAD").decode("ascii").strip()
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").decode("ascii").split()
    changed = set(git("diff-tree", "--no-commit-id", "--name-only", "-r",
                      "HEAD").decode("utf-8").splitlines())
    if (head != os.environ["CARR_COMPONENT_HEAD"]
            or parents != [head, BASE] or changed != ADDITIONS):
        raise AssertionError("This diagnostic must add only two reviewed files to exact 910.")
    files = {}
    for relative in sorted(ADDITIONS):
        path = PROJECT.parent / relative
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & 0x400
                or not 0 <= info.st_size <= MAX_JSON):
            raise AssertionError("The diagnostic input is not an admitted regular file.")
        raw = path.read_bytes()
        if raw != git("cat-file", "blob", "HEAD:" + relative):
            raise AssertionError("Diagnostic bytes differ from the selected Git head.")
        files[relative] = sha256(raw).hexdigest()
    return dict(head=head, product_base=BASE, changed_paths=sorted(changed),
                input_sha256=files)


def load_catalog():
    path = HERE.with_name("benchmark_library_catalog.py")
    spec = importlib.util.spec_from_file_location("_carr_profile_catalog", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("The existing catalog benchmark is unavailable.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def error_record(error):
    return dict(type=type(error).__name__, message=str(error)[:4096])


def profile_rows(profile):
    rows = []
    for (filename, line, function), (primitive, total, own, cumulative, callers) in pstats.Stats(profile).stats.items():
        if len(rows) >= 20000 or len(filename) > 4096 or len(function) > 4096:
            raise AssertionError("The actual cProfile function inventory exceeded its bound.")
        rows.append(dict(file=filename, line=line, function=function,
                         primitive_calls=primitive, total_calls=total,
                         self_seconds=own, cumulative_seconds=cumulative))
    rows.sort(key=lambda row: (row["file"], row["line"], row["function"]))
    from carr_library import application
    from carr_library.storage import revisions
    from carr_library.ingest import batches, streamed_ingest, worker
    wanted = (
        ("LibraryApp.__init__", application.LibraryApp.__init__),
        ("Storage.check", revisions.Storage.check),
        ("Storage._check", revisions.Storage._check),
        ("_CatalogPublisher.publish_revision", application._CatalogPublisher.publish_revision),
        ("StreamedTextIngest.run", streamed_ingest.StreamedTextIngest.run),
        ("StreamedTextIngest._published", streamed_ingest.StreamedTextIngest._published),
        ("StreamedTextIngest._pages", streamed_ingest.StreamedTextIngest._pages),
        ("worker._invoke", worker._invoke),
        ("worker._reconcile_publication", worker._reconcile_publication),
        ("ImportBatchStore._store", batches.ImportBatchStore._store),
    )
    selected = {}
    for label, function in wanted:
        code = function.__code__
        actual = [row for row in rows if (row["file"], row["line"], row["function"])
                  == (code.co_filename, code.co_firstlineno, code.co_name)]
        selected[label] = dict(status="OBSERVED" if actual else "NOT_OBSERVED_IN_PARENT_PROFILE",
                               definition=dict(file=code.co_filename, line=code.co_firstlineno,
                                               function=code.co_name),
                               functions=actual)
    return dict(scope="Only the actual parent coordinator during catalog.run_import.",
                cprofile_overhead="Enabled for this diagnostic; these are not unprofiled acceptance timings.",
                child_internals="NOT_PROFILED; child App, storage and publication checks are not inferred.",
                cumulative_note="Cumulative function times include descendants and overlap; do not sum them.",
                functions=rows, selected=selected,
                top_self=sorted(rows, key=lambda row: row["self_seconds"], reverse=True)[:80],
                top_cumulative=sorted(rows, key=lambda row: row["cumulative_seconds"], reverse=True)[:80])


def events(catalog, fixture, output):
    folder = fixture / "benchmark" / "events"
    if not folder.is_dir():
        return dict(status="NOT_REPORTED", records=[], workers=[])
    paths = sorted(folder.iterdir())
    if len(paths) > 64:
        raise AssertionError("The diagnostic event count exceeded its bound.")
    summaries, workers = [], []
    for path in paths:
        if len(path.name) != 11 or not path.name[:6].isdigit() or not path.name.endswith(".json"):
            raise AssertionError("Unexpected actual benchmark event name.")
        value = catalog.read_json(path, maximum=catalog.MAX_EVENT_BYTES)
        save(output / ("event-" + path.name), value)
        summaries.append({key: value[key] for key in
                          ("index", "kind", "elapsed_seconds", "counts", "completed_this_call")
                          if key in value})
        for index, item in enumerate(value.get("workers", [])):
            if (type(item.get("pid")) is not int or item["pid"] <= 0
                    or type(item.get("returncode")) is not int
                    or type(item.get("elapsed_seconds")) not in (int, float)
                    or item["elapsed_seconds"] < 0):
                raise AssertionError("An actual worker record is malformed.")
            workers.append(dict(event=value["index"], event_worker=index, **item))
            if len(workers) > 550:
                raise AssertionError("The diagnostic worker record bound was exceeded.")
    save(output / "actual-workers.json", workers)
    return dict(status="ACTUAL_SAVED_EVENTS", records=summaries,
                observed_invocations=len(workers),
                timing_scope="Original worker._invoke, including actual native-family cleanup.",
                internal_admission_breakdown="NOT_MEASURED",
                first_50=catalog.fixture.distribution([w["elapsed_seconds"] for w in workers[:50]]) if workers else None,
                last_50=catalog.fixture.distribution([w["elapsed_seconds"] for w in workers[-50:]]) if workers else None,
                workers_file="actual-workers.json")


def scenario(output, fixture):
    identity = binding()
    catalog = load_catalog()
    started = time.monotonic()
    end = started + CHILD_SECONDS
    stopped = lambda: time.monotonic() >= end
    report = dict(schema=SCHEMA, status="INCOMPLETE", identity=identity,
                  requested_books=BOOKS, requested_segments=BOOKS * SEGMENTS,
                  requested_source_bytes=BOOKS * (SEGMENTS * 256 + SEGMENTS - 1) + 3,
                  child_allowance_seconds=CHILD_SECONDS, import_result=None,
                  catalog_verification="NOT_RUN", search="NOT_RUN", backup="NOT_RUN",
                  acceptance_scope="DIAGNOSTIC_ONLY; no 50k or release qualification.",
                  worker_instrumentation="The exact existing benchmark exit-peak observer only.",
                  parent_profile="NOT_RUN", secondary_errors=[])
    generation = None
    profile = None
    failure = None
    try:
        begin = time.monotonic()
        generation = catalog.fixture.generate_fixture(
            fixture, catalog.fixture.CorpusSpec(BOOKS, SEGMENTS, 256),
            search_spool_budget_bytes=4 * catalog.GIB, free_reserve_bytes=catalog.GIB,
            memory_headroom_bytes=3328 * catalog.MIB, cancelled=stopped)
        report["generation"] = generation
        report["generation_wall_seconds"] = time.monotonic() - begin
        if generation["status"] == "NOT_RUN":
            raise RuntimeError("The unchanged real generator refused measured resource admission.")
        begin = time.monotonic()
        initial = catalog.initialize(
            fixture, page_files=1000, slice_items=1000, slice_seconds=600,
            memory_bytes=3 * catalog.GIB, search_disk_bytes=4 * catalog.GIB,
            reserve_bytes=catalog.GIB, foreign_libraries=21, cancelled=stopped)
        report["initialize_wall_seconds"] = time.monotonic() - begin
        if initial.get("status") == "NOT_RUN":
            report["initialize_admission"] = initial
            raise RuntimeError("The unchanged actual worker admission refused this corpus.")
        report["initialize_admission"] = initial["admission"]
        report["authored_scope_control_imports"] = 21
        remaining = end - time.monotonic() - 45
        if remaining <= .1:
            raise InterruptedError("No diagnostic time remains for actual import.")
        report["actual_import_allowance_seconds"] = remaining
        profile = cProfile.Profile()
        begin = time.monotonic()
        profile.enable()
        try:
            report["import_result"] = catalog.run_import(fixture, seconds=remaining)
        finally:
            profile.disable()
            report["profiled_import_wall_seconds"] = time.monotonic() - begin
        if report["import_result"]["status"] != "IMPORT_COMPLETE":
            raise AssertionError("The requested actual 500-book import did not complete.")
        remaining = end - time.monotonic() - 10
        if remaining <= .1:
            raise InterruptedError("No diagnostic time remains for complete catalog validation.")
        verified = catalog.verify_catalog(fixture, seconds=min(30, remaining))
        if (verified["status"] != "CATALOG_VERIFIED"
                or verified["source_books"] != BOOKS
                or verified["source_segments"] != BOOKS * SEGMENTS
                or verified["implementation_unchanged"] is not True):
            raise AssertionError("The unchanged complete original/catalog oracle failed.")
        report["catalog_verification"] = verified
        report["status"] = "DIAGNOSTIC_COMPLETE"
    except BaseException as error:
        failure = error
        report["failure"] = error_record(error)
        report["status"] = "BOUNDED_INCOMPLETE" if isinstance(error, InterruptedError) else "FAILED"
        traceback.print_exc()
    finally:
        if profile is not None:
            try:
                measured = profile_rows(profile)
                save(output / "parent-profile.json", measured)
                report["parent_profile"] = dict(
                    functions=len(measured["functions"]), selected=measured["selected"],
                    top_self=measured["top_self"][:30], top_cumulative=measured["top_cumulative"][:30],
                    scope=measured["scope"], cprofile_overhead=measured["cprofile_overhead"],
                    child_internals=measured["child_internals"])
            except BaseException as error:
                report["secondary_errors"].append(dict(stage="profile", **error_record(error)))
        try:
            report["operations"] = events(catalog, fixture, output)
            if generation and generation.get("completed_books") == BOOKS:
                report["external_originals_after"] = catalog.fixture.verify_originals(
                    fixture, generation, cancelled=stopped)
            report["identity_after"] = binding()
            if report["identity_after"] != identity:
                raise AssertionError("Diagnostic source identity changed.")
        except BaseException as error:
            report["secondary_errors"].append(dict(stage="final_evidence", **error_record(error)))
        if report["secondary_errors"]:
            report["status"] = "FAILED"
        report["scenario_wall_seconds"] = time.monotonic() - started
        save(output / "report.json", report)
        print("CARR_IMPORT_PROFILE " + json.dumps(report, sort_keys=True, ensure_ascii=False,
                                                 allow_nan=False), flush=True)
    return 0 if failure is None and not report["secondary_errors"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--fixture", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if os.name != "nt" or not sys.flags.isolated:
        raise RuntimeError("Run this fixed Windows diagnostic with the isolated installed interpreter.")
    if args.scenario:
        return scenario(args.output.resolve(strict=True), args.fixture.absolute())
    if args.fixture is not None:
        raise ValueError("Only the owned scenario chooses its fresh fixture.")
    args.output.mkdir(parents=False, exist_ok=False)
    output = args.output.resolve(strict=True)
    identity = binding()
    parent = Path(tempfile.mkdtemp(prefix="carr-import-profile-"))
    fixture = parent / "fixture"
    report = dict(schema=SCHEMA, identity=identity, fixture=str(fixture),
                  outer_allowance_seconds=OUTER_SECONDS, child_allowance_seconds=CHILD_SECONDS,
                  status="FAILED", owned_family_cleanup="NOT_CONFIRMED")
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    try:
        result = run_process(
            [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8",
             str(HERE), "--scenario", "--output", str(output), "--fixture", str(fixture)],
            budget=AudioBudget(timeout=OUTER_SECONDS, max_log_bytes=8 * 1024 * 1024),
            cwd=str(PROJECT), owned_tree=True, allow_failure=True)
        with (output / "scenario.stdout.txt").open("xb") as stream:
            stream.write(result.stdout)
        with (output / "scenario.stderr.txt").open("xb") as stream:
            stream.write(result.stderr)
        report.update(status="SCENARIO_RETURNED", returncode=result.returncode,
                      owned_family_cleanup="CONFIRMED_BY_EXISTING_OWNER",
                      elapsed_seconds=result.elapsed)
        sys.stdout.buffer.write(result.stdout)
        sys.stderr.buffer.write(result.stderr)
        return result.returncode
    except BaseException as error:
        report["failure"] = error_record(error)
        raise
    finally:
        report["identity_after"] = binding()
        if report["identity_after"] != identity:
            raise AssertionError("The parent diagnostic identity changed.")
        save(output / "owner.json", report)
        print("CARR_IMPORT_PROFILE_OWNER " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
