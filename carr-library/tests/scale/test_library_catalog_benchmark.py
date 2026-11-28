"""Actual small-corpus contracts for the public scale measurement adapter.

The small authored corpus validates measurement and restart correctness. These
tests do not qualify 1k/10k/50k books or any multi-gigabyte input.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.capture_process import run_process
from carr_library.audio.jobs import read_json as current_read_json


def read_json(path, *, maximum=65536):
    return current_read_json(path, limit=maximum)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_library_catalog.py"


@pytest.fixture(scope="module")
def adapter():
    spec = importlib.util.spec_from_file_location("_actual_catalog_benchmark", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def generated(adapter, tmp_path, *, books=3, segments=3, segment_bytes=256):
    directory = tmp_path / "actual-corpus"
    result = adapter.fixture.generate_fixture(directory,
        adapter.fixture.CorpusSpec(books=books, segments_per_book=segments,
                                   segment_bytes=segment_bytes),
        search_spool_budget_bytes=4*adapter.MIB, free_reserve_bytes=0,
        memory_headroom_bytes=128*adapter.MIB)
    assert result["status"] == "FIXTURE_GENERATED_NOT_BENCHMARKED", result
    return directory, result


def initialize(adapter, directory):
    state = adapter.initialize(directory, page_files=2, slice_items=1,
        slice_seconds=60, memory_bytes=3*adapter.GIB,
        search_disk_bytes=32*adapter.MIB, reserve_bytes=0, foreign_libraries=2)
    assert state.get("schema") == adapter.SCHEMA and "workspace" in state, state
    return state


def invoke(directory, command, *options):
    executable = sys.executable
    environment = dict(os.environ)
    if (os.name == "nt" and sys.prefix != sys.base_prefix
            and getattr(sys, "_base_executable", None)
            and os.path.normcase(sys._base_executable) != os.path.normcase(executable)):
        environment.pop("PYTHONEXECUTABLE", None)
        environment["__PYVENV_LAUNCHER__"] = executable
        executable = sys._base_executable
    # Isolated ordinary installed import; the saved benchmark compares exact
    # product/script bytes and reports the actual selected paths, not source aliases.
    return run_process([str(Path(executable).resolve()), "-I", "-B", str(SCRIPT),
                        command, str(directory), *options],
        env=environment, owned_tree=True, allow_failure=True,
        budget=AudioBudget(timeout=180, max_log_bytes=8*1024**2,
                           max_output_bytes=32*1024**2, reserve_disk_bytes=0))


def test_real_public_pages_pause_between_sources_and_preserve_complete_catalog_search(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path)
    state = initialize(adapter, directory)
    app = LibraryApp(directory / "library")
    first = app.import_batch(state["workspace"], state["first_batch"])
    identities = [(r["row_id"], r["request_id"], r["edition_id"]) for r in first["rows"]]
    before = {p.name: sha256(p.read_bytes()).hexdigest()
              for p in (directory / "sources").iterdir()}
    partial = adapter.run_import(directory, seconds=180, stop_after_slices=1)
    assert partial["status"] == "PAUSED_BETWEEN_REAL_SLICES"
    saved = LibraryApp(app.root).import_batch(state["workspace"], state["first_batch"])
    assert saved["rows"][0]["state"] == "complete"
    assert saved["rows"][0]["result"]["state"] == "complete"
    assert saved["rows"][0]["result"]["completed"] == 3
    assert saved["rows"][1]["state"] == "queued" and saved["rows"][1]["result"] is None
    # The current public worker completes one original. The caller pauses only
    # at the next durable row boundary; partial-source recovery has its own
    # genuine current profiled-batch and streamed-original contract suites.
    with app.read(state["workspace"]) as db:
        assert db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                          (state["workspace"],)).fetchone()[0] == 3
    assert [(r["row_id"], r["request_id"], r["edition_id"]) for r in saved["rows"]] == identities
    complete = adapter.run_import(directory, seconds=180)
    assert complete["status"] == "IMPORT_COMPLETE"
    proof = adapter.verify_catalog(directory, seconds=180)
    assert proof["source_books"] == 3 and proof["source_segments"] == 9
    assert proof["durable_scan_pages"] == 2 and proof["implementation_unchanged"]
    assert proof["worker_peaks"]["measured_worker_exits"] == 3
    events = [read_json(path, maximum=adapter.MAX_EVENT_BYTES)
              for path in sorted((directory / "benchmark" / "events").glob("*.json"))]
    workers = [worker for event in events if event["kind"] == "import_slice"
               for worker in event["workers"]]
    assert len(workers) == 3
    assert all(worker["pid"] != os.getpid() and worker["returncode"] == 0
               and worker["peak_bytes"] > 0 and worker["elapsed_seconds"] > 0
               and len(worker["result_sha256"]) == 64 for worker in workers)
    peaks = [read_json(path) for path in (directory / "benchmark" / "worker-peaks").glob("*.json")]
    assert sorted((worker["pid"], worker["peak_bytes"]) for worker in workers) == sorted(
        (peak["pid"], peak["peak_bytes"]) for peak in peaks)
    assert sum(event.get("completed_this_call", 0) for event in events) == 3
    assert state["resource_limits"]["memory_bytes"] == 3*adapter.GIB
    assert state["admission"]["worker_request"]["memory_bytes"] == 3*adapter.GIB
    assert state["admission"]["worker_request"]["additional_disks"][0][1] == 512*adapter.MIB
    assert state["source_profile"]["maximum_segments"] == 3
    assert proof["worker_peaks"]["maximum_worker_own_peak_bytes"] > 0
    assert proof["worker_peaks"]["simultaneous_family_peak_bytes"] is None
    assert proof["operations"]["measured_import_seconds"] > 0
    measured = adapter.search_catalog(directory, seconds=180, query_seconds=60, query_samples=2)
    assert measured["status"] == "MEASURED_SYNTHETIC_CORPUS"
    assert measured["source_books"] == 3 and measured["source_segments"] == 9
    assert measured["literal_page_latency"]["samples"] >= 1
    assert measured["bounded_title_anchor_latency"]["samples"] == 2
    assert measured["complete_scope_ranking"][0]["total_results"] == 9
    assert measured["complete_scope_ranking"][1]["updated_index_rows"] == 0
    assert len(measured["unicode_quotations"]) == 2
    assert measured["explicit_library_navigation"] == {"selected": 2, "pages": 1}
    assert measured["federated_cleanup_confirmed"] is True
    assert measured["semantic_model"] == "NOT_RUN"
    assert measured["simultaneous_family_peak"] == "NOT_MEASURED"
    assert measured["separate_process"] is False
    assert "same process" in measured["cold_definition"]
    assert before == {p.name: sha256(p.read_bytes()).hexdigest()
                      for p in (directory / "sources").iterdir()}
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 3


def test_actual_postcommit_process_death_resumes_same_queue_without_duplicate_revision(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path, books=3, segments=1)
    state = initialize(adapter, directory)
    app = LibraryApp(directory / "library")
    first = app.import_batch(state["workspace"], state["first_batch"])
    identities = [(r["row_id"], r["request_id"], r["edition_id"]) for r in first["rows"]]
    crashed = invoke(directory, "import", "--seconds", "120", "--crash-after-first-commit")
    assert crashed.returncode == 73, (crashed.returncode, crashed.stdout, crashed.stderr)
    marker = read_json(directory / "benchmark" / "authored-crash.json", maximum=65536)
    assert marker["pid"] != os.getpid() and marker["committed"] == 1
    assert marker["boundary"] == "durable batch save after actual owned worker return"
    assert marker["workers"] and marker["workers"][0]["peak_bytes"] > 0
    saved = LibraryApp(app.root).import_batch(state["workspace"], state["first_batch"])
    assert saved["counts"]["complete"] == 1 and saved["counts"]["queued"] == 1
    assert [(r["row_id"], r["request_id"], r["edition_id"]) for r in saved["rows"]] == identities
    continued = invoke(directory, "import", "--seconds", "120")
    assert continued.returncode == 0, (continued.stdout, continued.stderr)
    verified = invoke(directory, "verify", "--seconds", "120")
    assert verified.returncode == 0, (verified.stdout, verified.stderr)
    report = read_json(directory / "benchmark" / "catalog-verification.json", maximum=65536)
    assert report["separate_process"] is True and report["pid"] != state["created_pid"]
    assert report["source_books"] == report["source_segments"] == 3
    assert report["operations"]["authored_postcommit_crash"]["pid"] == marker["pid"]
    assert report["implementation_unchanged"]
    with app.read(state["workspace"]) as db:
        assert db.execute("SELECT count(*) FROM revision WHERE workspace=?",
                          (state["workspace"],)).fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                          (state["workspace"],)).fetchone()[0] == 3
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 3


def test_real_resource_preflight_cannot_turn_impossible_admission_into_a_benchmark(
        adapter, tmp_path, monkeypatch):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    actual_memory = adapter.fixture.available_memory
    observations = []

    def constrained_observation():
        observed = actual_memory()
        observations.append(observed)
        # Only lower the actual measured available RAM; no filesystem or
        # successful admission result is substituted.
        return {**observed, "available_bytes": min(observed["available_bytes"], 3*adapter.GIB-1),
                "method": "controlled lower allowance after actual memory observation"}

    monkeypatch.setattr(adapter.fixture, "available_memory", constrained_observation)
    result = adapter.initialize(directory, memory_bytes=3*adapter.GIB, reserve_bytes=0,
                                foreign_libraries=1)
    assert observations and result["status"] == "NOT_RUN"
    assert result["admission"]["memory"]["required_headroom_bytes"] == 3*adapter.GIB+256*adapter.MIB
    assert result["admission"]["memory"]["available_bytes"] < 3*adapter.GIB
    assert not (directory / "library").exists() and not (directory / "benchmark").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_existing_profile_is_refused_before_any_catalog_write(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    library = directory / "library"
    library.mkdir()
    marker = library / "authored-existing-profile"
    marker.write_bytes(b"must remain untouched")
    with pytest.raises(FileExistsError):
        initialize(adapter, directory)
    assert marker.read_bytes() == b"must remain untouched"
    assert not (library / "library.sqlite").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_cancelled_measurement_never_emits_a_search_or_import_success(adapter, tmp_path):
    directory, _ = generated(adapter, tmp_path, books=1, segments=1)
    state = initialize(adapter, directory)
    with pytest.raises(InterruptedError):
        adapter.run_import(directory, seconds=120, cancelled=lambda: True)
    assert not (directory / "benchmark" / "search-measurements.json").exists()
    current = read_json(directory / "benchmark" / "state.json", maximum=65536)
    assert current["import_complete"] is False
    app = LibraryApp(directory / "library")
    assert app.browse(state["workspace"]) == ()


def test_external_original_mutation_fails_final_independent_verification(adapter, tmp_path):
    directory, _ = generated(adapter, tmp_path, books=1, segments=1)
    state = initialize(adapter, directory)
    assert adapter.run_import(directory, seconds=120)["status"] == "IMPORT_COMPLETE"
    original = directory / "sources" / "book-00000.txt"
    raw = original.read_bytes()
    original.write_bytes(raw[:-1] + b"X")
    with pytest.raises(ValueError, match="source hash or length"):
        adapter.verify_catalog(directory, seconds=120)
    assert not (directory / "benchmark" / "catalog-verification.json").exists()
    app = LibraryApp(directory / "library")
    with app.read(state["workspace"]) as db:
        asset, = db.execute("SELECT asset FROM catalog_edition WHERE workspace=?",
                            (state["workspace"],)).fetchone()
    assert app.assets.resolve(asset).read_bytes() == raw


def test_real_multi_mib_segment_uses_the_explicit_search_window_memory_allowance(adapter, tmp_path):
    directory, _ = generated(adapter, tmp_path, books=1, segments=1,
                             segment_bytes=3*adapter.MIB)
    state = adapter.initialize(directory, page_files=2, slice_items=2,
        slice_seconds=60, memory_bytes=3*adapter.GIB,
        search_disk_bytes=128*adapter.MIB, reserve_bytes=0, foreign_libraries=1)
    assert state["search_memory_bytes"] == 97*adapter.MIB + 3*32
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    assert adapter.verify_catalog(directory, seconds=180)["raw_utf8_bytes"] == 3*adapter.MIB
    result = adapter.search_catalog(directory, seconds=180, query_seconds=120, query_samples=2)
    assert result["status"] == "MEASURED_SYNTHETIC_CORPUS"
    assert result["source_books"] == result["source_segments"] == 1
    assert result["search_memory_allowance_bytes"] == state["search_memory_bytes"]
    assert result["complete_scope_ranking"][0]["total_results"] == 1
    assert result["complete_scope_ranking"][1]["updated_index_rows"] == 0
    assert result["unicode_quotations"][0]["last_segment"] == 1
    assert result["federated_cleanup_confirmed"] is True


@pytest.mark.parametrize("kind", ["corpus", "large_text"])
def test_authored_bom_is_counted_in_the_original_byte_allowance(adapter, tmp_path, kind):
    from dataclasses import replace
    from carr_library.ingest.streamed_text import fragments, inspect_text

    directory = tmp_path / "actual-bom-profile"
    spec = (adapter.fixture.CorpusSpec(1, 1, 256) if kind == "corpus"
            else adapter.fixture.LargeTextSpec(259, 1))
    generation = adapter.fixture.generate_fixture(directory, spec,
        search_spool_budget_bytes=4*adapter.MIB, free_reserve_bytes=0,
        memory_headroom_bytes=128*adapter.MIB)
    assert generation["status"] == "FIXTURE_GENERATED_NOT_BENCHMARKED"
    source = directory / "sources" / "book-00000.txt"
    original = source.read_bytes()
    assert len(original) == 259 and original[:3] == b"\xef\xbb\xbf"
    profile = adapter._profile(generation)
    assert profile.maximum_bytes == len(original)
    assert profile.maximum_segment_bytes == len(original)
    with pytest.raises(ValueError, match="selected byte limit"):
        inspect_text(source, replace(profile, maximum_bytes=len(original)-1))
    with pytest.raises(ValueError, match="segment exceeds its selected byte limit"):
        inspect_text(source, replace(profile, maximum_segment_bytes=len(original[3:])-1))
    snapshot = inspect_text(source, profile)
    segments = tuple(fragments(source, profile, expected_digest=snapshot.digest,
                              expected_size=snapshot.size, expected_identity=snapshot.identity))
    assert snapshot.digest == sha256(original).hexdigest() and snapshot.size == len(original)
    assert len(segments) == 1 and segments[0].text.encode("utf-8") == original[3:]
    assert segments[0].field == 1 and segments[0].offset == 0
    assert source.read_bytes() == original


def test_actual_last_unicode_quote_is_beyond_the_first_large_source_window(adapter, tmp_path):
    from carr_library.search.ranking import SearchResources

    directory, generation = generated(adapter, tmp_path, books=1, segments=3,
                                      segment_bytes=3*adapter.MIB)
    state = adapter.initialize(directory, page_files=2, slice_items=2,
        slice_seconds=60, memory_bytes=3*adapter.GIB,
        search_disk_bytes=128*adapter.MIB, reserve_bytes=0, foreign_libraries=1)
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    assert adapter.verify_catalog(directory, seconds=180)["raw_utf8_bytes"] == 9*adapter.MIB
    original = directory / "sources" / "book-00000.txt"
    original_digest = adapter.fixture.digest_file(original)
    query = (adapter.fixture.anchor(0, 3) + " commonrailway archive.\r\n"
             "Київ — Žilina; cafe\u0301; літо")
    app = LibraryApp(directory / "library")
    try:
        first = app.search_page(state["workspace"], query, mode="phrase", title="book-00000",
            collection=state["collection"], limit=100, page_budget=100,
            character_budget=state["search_memory_bytes"]//32,
            resources=SearchResources(timeout=120, memory_bytes=state["search_memory_bytes"],
                                      disk_bytes=state["search_disk_bytes"]))
        assert first.results == ()
        assert type(first.next_cursor) is str and first.scanned_segments == 1
        assert first.scope_editions == 1 and first.ordering == "Source edition, segment and raw offset."
    finally:
        assert app.close_search()
    measured = adapter.search_catalog(directory, seconds=180, query_seconds=120, query_samples=2)
    assert measured["status"] == "MEASURED_SYNTHETIC_CORPUS"
    assert measured["source_books"] == 1 and measured["source_segments"] == 3
    assert measured["unicode_quotations"] == [{
        "book": 0, "last_segment": 3, "source_windows": 3,
        "quote_sha256": sha256(query.encode("utf-8")).hexdigest()}]
    assert measured["complete_scope_ranking"][0]["total_results"] == 3
    assert measured["complete_scope_ranking"][1]["updated_index_rows"] == 0
    assert measured["federated_cleanup_confirmed"] is True
    assert adapter.fixture.digest_file(original) == original_digest
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


@pytest.mark.parametrize("selected", [True, 0, -1, 1.5, "1024", float("inf"), 16*1024**3+1])
def test_explicit_search_memory_rejects_invalid_policy_before_profile_creation(adapter, tmp_path, selected):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    with pytest.raises(ValueError, match="Invalid explicit benchmark profile"):
        adapter.initialize(directory, search_memory_bytes=selected, reserve_bytes=0,
                           foreign_libraries=1)
    assert not (directory / "library").exists() and not (directory / "benchmark").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_explicit_search_memory_cannot_understate_the_actual_authored_record(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1,
                                      segment_bytes=3*adapter.MIB)
    with pytest.raises(ValueError, match="maximum authored source segment"):
        adapter.initialize(directory, search_memory_bytes=64*adapter.MIB,
                           reserve_bytes=0, foreign_libraries=1)
    assert not (directory / "library").exists() and not (directory / "benchmark").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_explicit_search_memory_uses_the_same_prewrite_measured_admission(adapter, tmp_path, monkeypatch):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    actual_memory = adapter.fixture.available_memory
    observations = []

    def constrained_observation():
        # A disclosed lower available-RAM observation drives the real admission
        # function. Disk checks and all filesystem operations remain actual.
        observed = actual_memory()
        observations.append(observed)
        return {**observed, "available_bytes": min(observed["available_bytes"], 4*adapter.GIB+256*adapter.MIB-1),
                "method": "controlled lower allowance after actual memory observation"}

    monkeypatch.setattr(adapter.fixture, "available_memory", constrained_observation)
    result = adapter.initialize(directory, memory_bytes=3*adapter.GIB,
        search_memory_bytes=4*adapter.GIB, search_disk_bytes=32*adapter.MIB,
        reserve_bytes=0, foreign_libraries=1)
    assert observations
    assert result["status"] == "NOT_RUN" and result["stage"] == "application admission"
    assert result["admission"]["memory"]["required_headroom_bytes"] == 4*adapter.GIB+256*adapter.MIB
    assert result["admission"]["memory"]["available_bytes"] <= 4*adapter.GIB+256*adapter.MIB-1
    assert result["admission"]["disk"]["free_bytes"] > 0
    assert not (directory / "library").exists() and not (directory / "benchmark").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_actual_isolated_cli_persists_the_exact_explicit_search_memory(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    process = invoke(directory, "init", "--search-memory-mib", "128",
        "--memory-mib", "3072", "--search-disk-mib", "32", "--reserve-mib", "0",
        "--foreign-libraries", "1", "--page-files", "2", "--slice-items", "2",
        "--slice-seconds", "60")
    assert process.returncode == 0, process.stderr
    replies = [json.loads(line) for line in process.stdout.decode("utf-8").splitlines() if line]
    state = read_json(directory / "benchmark" / "state.json")
    assert replies[-1]["search_memory_bytes"] == state["search_memory_bytes"] == 128*adapter.MIB
    assert state["resource_limits"]["memory_bytes"] == 3*adapter.GIB
    assert state["admission"]["memory"]["required_headroom_bytes"] == 3*adapter.GIB+256*adapter.MIB
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_actual_explicit_larger_memory_groups_source_rows_without_losing_any_oracle(adapter, tmp_path):
    from carr_library.search.ranking import SearchResources

    directory, generation = generated(adapter, tmp_path, books=1, segments=3,
                                      segment_bytes=3*adapter.MIB)
    state = adapter.initialize(directory, page_files=2, slice_items=2,
        slice_seconds=60, memory_bytes=3*adapter.GIB,
        search_memory_bytes=384*adapter.MIB, search_disk_bytes=128*adapter.MIB,
        reserve_bytes=0, foreign_libraries=1)
    assert state["search_memory_bytes"] == 384*adapter.MIB
    saved = read_json(directory / "benchmark" / "state.json")
    assert saved["search_memory_bytes"] == state["search_memory_bytes"]
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    assert adapter.verify_catalog(directory, seconds=180)["raw_utf8_bytes"] == 9*adapter.MIB
    original = directory / "sources" / "book-00000.txt"
    original_digest = adapter.fixture.digest_file(original)
    query = (adapter.fixture.anchor(0, 3) + " commonrailway archive.\r\n"
             "Київ — Žilina; cafe\u0301; літо")
    app = LibraryApp(directory / "library")
    try:
        first = app.search_page(state["workspace"], query, mode="phrase", title="book-00000",
            collection=state["collection"], limit=100, page_budget=100,
            character_budget=state["search_memory_bytes"]//32,
            resources=SearchResources(timeout=120, memory_bytes=state["search_memory_bytes"],
                                      disk_bytes=state["search_disk_bytes"]))
        assert len(first.results) == 1 and first.next_cursor is None
        assert first.scanned_segments == 3 and first.scope_editions == 1
        hit = first.results[0]
        assert app.copy(state["workspace"], hit.ref, hit.revision, "quote") == query
    finally:
        assert app.close_search()
    measured = adapter.search_catalog(directory, seconds=180, query_seconds=120, query_samples=2)
    assert measured["status"] == "MEASURED_SYNTHETIC_CORPUS"
    assert measured["source_books"] == 1 and measured["source_segments"] == 3
    assert measured["source_windows"] == 1
    assert measured["search_memory_allowance_bytes"] == 384*adapter.MIB
    assert measured["unicode_quotations"] == [{
        "book": 0, "last_segment": 3, "source_windows": 1,
        "quote_sha256": sha256(query.encode("utf-8")).hexdigest()}]
    assert measured["complete_scope_ranking"][0]["total_results"] == 3
    assert measured["complete_scope_ranking"][1]["updated_index_rows"] == 0
    assert measured["federated_cleanup_confirmed"] is True
    assert adapter.fixture.digest_file(original) == original_digest
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1

@pytest.mark.parametrize("memory", [True, 0, 3*1024**3-1, 16*1024**3+1, 2**62])
def test_worker_policy_cannot_understate_current_admission_or_escape_the_finite_profile(
        adapter, tmp_path, memory):
    directory, generation = generated(adapter, tmp_path, books=1, segments=1)
    with pytest.raises(ValueError, match="Invalid explicit benchmark profile"):
        adapter.initialize(directory, memory_bytes=memory, reserve_bytes=0,
                           foreign_libraries=1)
    assert not (directory / "library").exists() and not (directory / "benchmark").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1


def test_actual_complete_rank_pages_use_current_opaque_cursors_and_all_results(adapter, tmp_path):
    directory, generation = generated(adapter, tmp_path, books=1, segments=205)
    state = initialize(adapter, directory)
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    assert adapter.verify_catalog(directory, seconds=180)["source_segments"] == 205
    measured = adapter.search_catalog(directory, seconds=180, query_seconds=60, query_samples=2)
    assert measured["source_segments"] == 205
    assert measured["source_windows"] >= 3
    assert measured["source_segments_inspected_with_continuation_overlap"] >= 205
    for ranking in measured["complete_scope_ranking"]:
        assert ranking["source_pages"] == ranking["total_results"] == ranking["traversed_results"] == 205
        assert ranking["traversed_result_pages"] == 3
        assert ranking["full_traversal_seconds"] >= ranking["first_page_seconds"] > 0
        assert ranking["navigation"] == "actual public opaque next_cursor only"
    assert measured["complete_scope_ranking"][1]["updated_index_rows"] == 0
    assert measured["unicode_quotations"][0]["last_segment"] == 205
    assert measured["federated_cleanup_confirmed"] is True
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1
    app = LibraryApp(directory / "library")
    try:
        with app.read(state["workspace"]) as db:
            assert db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                              (state["workspace"],)).fetchone()[0] == 205
    finally:
        assert app.close_search()


def test_explicit_group_pauses_after_real_atomic_ack_and_binds_every_native_member(adapter, tmp_path):
    from carr_library.ingest.group_policy import AtomicImportGroup

    directory, generation = generated(adapter, tmp_path, books=4, segments=2)
    policy = AtomicImportGroup(maximum_requests=2)
    state = adapter.initialize(directory, page_files=4, slice_items=2, slice_seconds=60,
        memory_bytes=3*adapter.GIB, search_disk_bytes=32*adapter.MIB,
        reserve_bytes=0, foreign_libraries=1, atomic_group=policy)
    app = LibraryApp(directory / "library")
    try:
        planned = app.import_batch(state["workspace"], state["first_batch"])
        identities = [(row["row_id"], row["request_id"], row["edition_id"]) for row in planned["rows"]]
        original = adapter.fixture.verify_originals(directory, generation)
        paused = adapter.run_import(directory, seconds=180, stop_after_slices=1)
        assert paused["status"] == "PAUSED_BETWEEN_REAL_SLICES"
        saved = app.import_batch(state["workspace"], state["first_batch"])
        assert saved["counts"]["complete"] == saved["counts"]["queued"] == 2
        assert [(row["row_id"], row["request_id"], row["edition_id"]) for row in saved["rows"]] == identities
        with app.read(state["workspace"]) as db:
            assert db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                              (state["workspace"],)).fetchone()[0] == 4
        assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
        catalog = adapter.verify_catalog(directory, seconds=180)
        evidence = catalog["worker_publications"]
        assert evidence["status"] == "VERIFIED_ACTUAL_MEMBERSHIP"
        assert evidence["actual_native_invocations"] == evidence["atomic_group_invocations"] == 2
        assert evidence["ordinary_invocations"] == evidence["prior_attempts_not_terminal"] == 0
        assert evidence["completed_requests_with_actual_worker_peak"] == evidence["observed_member_attempts"] == 4
        assert evidence["minimum_members_per_invocation"] == evidence["maximum_members_per_invocation"] == 2
        assert evidence["actual_complete_group_reply_members"] == evidence["canonical_receipts_verified"] == 4
        assert evidence["measured_native_peaks"] == catalog["worker_peaks"]["measured_worker_exits"] == 2
        reports = [read_json(path, maximum=adapter.MAX_EVENT_BYTES)
                   for path in (directory / "benchmark" / "worker-invocations").glob("*.json")]
        assert {member["request_id"] for report in reports for member in report["requests"]} == {
            row["request_id"] for row in planned["rows"]}
        assert all(member["launch_asset_sha256"] is None and member["launch_job"] is None
                   for report in reports for member in report["requests"])
        assert all(report["returncode"] == 0 and report["pid"] != os.getpid()
                   and report["peak_bytes"] > 0 and len(report["requests"]) == 2 for report in reports)
        admitted = state["admission"]["atomic_group"]
        assert admitted["policy"] == policy.to_dict() == state["atomic_group"]
        assert admitted["selected_catalog_allowance_bytes"] == max(
            admitted["complete_catalog_estimate_bytes"], 64*adapter.MIB)
        assert admitted["primary_disk_allowance_bytes"] == state["admission"]["worker_request"]["disk_bytes"]
        assert state["resource_limits"]["memory_bytes"] == 3*adapter.GIB
        assert state["admission"]["worker_request"]["additional_disks"][0][1] == 512*adapter.MIB
        current_needed = (app.database.stat().st_size
            + 10*sum(row["manifest"]["size"] for row in planned["rows"][:2])
            + 2*policy.maximum_checkpoint_bytes + 128*adapter.MIB + 512*adapter.MIB)
        assert state["resource_limits"]["disk_bytes"] >= current_needed
        measured = adapter.search_catalog(directory, seconds=180, query_seconds=60, query_samples=2)
        assert measured["worker_publications"] == evidence
        assert measured["source_books"] == 4 and measured["source_segments"] == 8
        assert measured["complete_scope_ranking"][1]["updated_index_rows"] == 0
        assert all(row["traversed_results"] == row["total_results"] == 8
                   for row in measured["complete_scope_ranking"])
        assert measured["federated_cleanup_confirmed"]
        assert adapter.fixture.verify_originals(directory, generation) == original
    finally:
        assert app.close_search()


def test_explicit_group_actual_exit73_keeps_one_commit_then_resumes_same_members(adapter, tmp_path):
    from carr_library.ingest.group_policy import AtomicImportGroup

    directory, generation = generated(adapter, tmp_path, books=3, segments=2)
    initialized = invoke(directory, "init", "--atomic-groups", "--page-files", "3",
        "--slice-items", "3", "--slice-seconds", "60", "--foreign-libraries", "1",
        "--memory-mib", "3072", "--search-disk-mib", "32", "--reserve-mib", "0")
    assert initialized.returncode == 0, (initialized.stdout, initialized.stderr)
    state = read_json(directory / "benchmark" / "state.json")
    assert state["atomic_group"] == AtomicImportGroup().to_dict()
    app = LibraryApp(directory / "library")
    try:
        planned = app.import_batch(state["workspace"], state["first_batch"])
        ids = [(row["row_id"], row["request_id"], row["edition_id"]) for row in planned["rows"]]
        crashed = invoke(directory, "import", "--seconds", "120", "--crash-after-first-commit")
        assert crashed.returncode == 73, (crashed.returncode, crashed.stdout, crashed.stderr)
        marker = read_json(directory / "benchmark" / "authored-crash.json")
        assert marker["committed"] == 1 and marker["pid"] != os.getpid()
        assert marker["boundary"] == "durable batch save after actual owned worker return"
        assert len(marker["workers"]) == 1
        first = marker["workers"][0]
        assert first["action"] == "import_group" and first["atomic_group"]["maximum_requests"] == 1
        assert len(first["requests"]) == first["actual_completed_reply"] == 1
        assert first["peak_bytes"] > 0 and first["returncode"] == 0
        persisted = read_json(directory / "benchmark" / "worker-invocations" / first["measurement_file"],
                              maximum=adapter.MAX_EVENT_BYTES)
        assert persisted == first
        saved = app.import_batch(state["workspace"], state["first_batch"])
        assert saved["counts"]["complete"] == 1 and saved["counts"]["queued"] == 2
        assert [(row["row_id"], row["request_id"], row["edition_id"]) for row in saved["rows"]] == ids
        resumed = invoke(directory, "import", "--seconds", "120")
        assert resumed.returncode == 0, (resumed.stdout, resumed.stderr)
        verified = invoke(directory, "verify", "--seconds", "120")
        assert verified.returncode == 0, (verified.stdout, verified.stderr)
        report = read_json(directory / "benchmark" / "catalog-verification.json")
        linked = report["worker_publications"]
        assert report["separate_process"] is True
        assert linked["completed_requests_with_actual_worker_peak"] == 3
        assert linked["actual_native_invocations"] == linked["atomic_group_invocations"] == 2
        assert linked["minimum_members_per_invocation"] == 1
        assert linked["maximum_members_per_invocation"] == 2
        assert linked["observed_member_attempts"] == linked["actual_complete_group_reply_members"] == 3
        assert linked["prior_attempts_not_terminal"] == 0
        with app.read(state["workspace"]) as db:
            assert db.execute("SELECT count(*) FROM revision WHERE workspace=?",
                              (state["workspace"],)).fetchone()[0] == 3
            assert db.execute("SELECT count(*) FROM active_page WHERE workspace=?",
                              (state["workspace"],)).fetchone()[0] == 6
        assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 3
    finally:
        assert app.close_search()


def test_actual_group_evidence_cannot_swap_omit_or_duplicate_an_admitted_member(adapter, tmp_path):
    from carr_library.ingest.group_policy import AtomicImportGroup

    directory, generation = generated(adapter, tmp_path, books=2, segments=1)
    state = adapter.initialize(directory, page_files=2, slice_items=2, slice_seconds=60,
        memory_bytes=3*adapter.GIB, search_disk_bytes=32*adapter.MIB,
        reserve_bytes=0, foreign_libraries=1, atomic_group=AtomicImportGroup(maximum_requests=2))
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    clean = adapter.verify_catalog(directory, seconds=180)["worker_publications"]
    paths = list((directory / "benchmark" / "worker-invocations").glob("*.json"))
    assert len(paths) == 1
    path, original = paths[0], paths[0].read_bytes()
    app = LibraryApp(directory / "library")
    try:
        for change in ("fingerprint", "omission", "peak_identity", "duplicate"):
            altered = json.loads(original)
            if change == "fingerprint":
                altered["requests"][0]["request_sha256"] = "0"*64
            elif change == "omission":
                altered["requests"].pop()
            elif change == "peak_identity":
                altered["pid"] += 1
            else:
                altered["requests"][1] = dict(altered["requests"][0])
            path.write_text(json.dumps(altered), encoding="utf-8")
            try:
                with pytest.raises((ValueError, AssertionError)):
                    adapter.worker_publications(directory, app, state, adapter.Deadline(60))
            finally:
                path.write_bytes(original)
            assert adapter.worker_publications(directory, app, state, adapter.Deadline(60)) == clean
        from carr_library.ingest import worker
        member = json.loads(original)["requests"][0]
        request_path = worker._path(app.root, member["request_id"])
        request_bytes = request_path.read_bytes()
        changed = json.loads(request_bytes)
        changed["publication_candidate"]["sha256"] = "0"*64
        request_path.write_text(json.dumps(changed), encoding="utf-8")
        try:
            with pytest.raises(AssertionError, match="canonical publication receipt"):
                adapter.worker_publications(directory, app, state, adapter.Deadline(60))
        finally:
            request_path.write_bytes(request_bytes)
        assert adapter.worker_publications(directory, app, state, adapter.Deadline(60)) == clean
        assert adapter.verify_catalog(directory, seconds=180)["source_segments"] == 2
        assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 2
    finally:
        assert app.close_search()


def test_group_source_allowance_is_refused_before_a_benchmark_profile_exists(adapter, tmp_path):
    from carr_library.ingest.group_policy import AtomicImportGroup

    directory, generation = generated(adapter, tmp_path, books=2, segments=2)
    with pytest.raises(ValueError, match="exceeds its selected allowance"):
        adapter.initialize(directory, reserve_bytes=0, foreign_libraries=1,
            atomic_group=AtomicImportGroup(maximum_source_bytes=256))
    assert not (directory / "benchmark").exists() and not (directory / "library").exists()
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 2


def test_explicit_large_text_remains_an_ordinary_actual_worker(adapter, tmp_path):
    from carr_library.ingest.group_policy import AtomicImportGroup

    directory = tmp_path / "single-large-profile"
    generation = adapter.fixture.generate_fixture(directory, adapter.fixture.LargeTextSpec(4096, 3),
        search_spool_budget_bytes=4*adapter.MIB, free_reserve_bytes=0,
        memory_headroom_bytes=128*adapter.MIB)
    assert generation["status"] == "FIXTURE_GENERATED_NOT_BENCHMARKED"
    with pytest.raises(ValueError, match="explicit corpus"):
        adapter.initialize(directory, reserve_bytes=0, foreign_libraries=1,
                           atomic_group=AtomicImportGroup())
    assert not (directory / "benchmark").exists() and not (directory / "library").exists()
    state = adapter.initialize(directory, page_files=1, slice_items=1, slice_seconds=60,
        memory_bytes=3*adapter.GIB, search_disk_bytes=32*adapter.MIB,
        reserve_bytes=0, foreign_libraries=1)
    assert state["atomic_group"] is None and state["admission"]["atomic_group"] is None
    assert adapter.run_import(directory, seconds=180)["status"] == "IMPORT_COMPLETE"
    proof = adapter.verify_catalog(directory, seconds=180)
    assert proof["source_books"] == 1 and proof["source_segments"] == 3
    assert proof["worker_publications"]["ordinary_invocations"] == 1
    assert proof["worker_publications"]["atomic_group_invocations"] == 0
    assert proof["worker_publications"]["completed_requests_with_actual_worker_peak"] == 1
    assert adapter.fixture.verify_originals(directory, generation)["verified_sources"] == 1
