"""Real sqlite-vec and owned-child acceptance using synthetic 384-D vectors.

The selected optional 0.1.9 wheel is required; this suite never skips a missing
native dependency and never calls a model/network. Controlled model admission
is explicitly limited to the small end-to-end index fixture.
"""
from contextlib import closing
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import time

import pytest
import sqlite_vec

from carr_library.application import LibraryApp, _SearchBudget
from carr_library.audio import capture_process
from carr_library.audio.jobs import file_identity, regular_file
from carr_library.search import scope_index, vector_index
from carr_library import semantic
from tests.test_search_scope_index import seed, finish, collect, index_path, synthetic_ranker, synthetic_vector


def _float32(values):
    """Independent wire rounding, without the production packing helper."""
    return struct.unpack("<384f", struct.pack("<384f", *values))


def _cosine_distance(left, right):
    left, right = _float32(left), _float32(right)
    return 1.0 - math.fsum(a * b for a, b in zip(left, right)) / (
        math.sqrt(math.fsum(a * a for a in left)) *
        math.sqrt(math.fsum(b * b for b in right)))


def _axis(angle):
    return (math.cos(angle), math.sin(angle), *((0.0,) * 382))


def _database(root, vectors):
    root.mkdir()
    path = root / "index.sqlite3"
    generation = sha256(b"explicit synthetic native-generation").hexdigest()
    with closing(sqlite3.connect(path)) as db:
        native = vector_index.load_extension(db)
        db.execute("CREATE TABLE index_state(id INTEGER PRIMARY KEY,generation TEXT,"
                   "complete INTEGER,windows INTEGER,native TEXT)")
        db.execute("CREATE TABLE vector_window(id INTEGER PRIMARY KEY)")
        db.execute("CREATE VIRTUAL TABLE vectors USING vec0("
                   "embedding float[384] distance_metric=cosine)")
        for identity, vector in vectors:
            db.execute("INSERT INTO vector_window VALUES(?)", (identity,))
            db.execute("INSERT INTO vectors(rowid,embedding) VALUES(?,?)",
                       (identity, struct.pack("<384f", *vector)))
        db.execute("INSERT INTO index_state VALUES(1,?,1,?,?)",
                   (generation, len(vectors), vector_index.canonical(native).decode("ascii")))
        db.commit()
    return path, generation, native


def _query(path, generation, native, vector, limit, *, budget=None):
    return vector_index.query_native(path, generation=generation, native=native,
        vector=vector, limit=limit, budget=budget or _SearchBudget(60, lambda: False))


def _observe_owned(monkeypatch, *, replacement=None):
    actual = capture_process.start_owned_process
    observed = []

    def start(args, **kwargs):
        selected = list(args)
        assert selected[1:6] == ["-I", "-B", "-X", "utf8", "-c"]
        if replacement is not None:
            selected[6] = replacement
        child = actual(selected, **kwargs)
        observed.append((child, kwargs["stdin_file"], kwargs["stdout"], kwargs["stderr"]))
        return child

    monkeypatch.setattr(capture_process, "start_owned_process", start)
    return observed


def _settled(observed):
    assert observed
    for child, source, output, errors in observed:
        assert child.poll() is not None
        assert child._carr_family_quiescent is True
        assert source.closed and output.closed and errors.closed
        if os.name == "nt":
            assert child._job is None
            assert not child._process.hProcess and not child._process.hThread


@pytest.mark.parametrize("row_factory", [None, sqlite3.Row])
def test_real_extension_loads_with_both_sqlite_row_factories_then_disables_loading(row_factory):
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = row_factory
        identity = vector_index.load_extension(db)
        assert identity == vector_index.runtime_identity()
        assert tuple(db.execute("SELECT vec_version()").fetchone()) in (("0.1.9",), ("v0.1.9",))
        with pytest.raises(sqlite3.OperationalError, match="not authorized"):
            db.execute("SELECT load_extension(?)", (sqlite_vec.loadable_path(),)).fetchone()
        assert db.execute("SELECT 6 * 7").fetchone()[0] == 42


@pytest.mark.parametrize("limit", [1, 17, 129])
def test_actual_native_cosine_matches_independent_float32_oracle_and_reopens(tmp_path, monkeypatch, limit):
    vectors = tuple((i + 1, _axis((i + 1) * math.pi / 131)) for i in range(129))
    path, generation, native = _database(tmp_path / "native", tuple(reversed(vectors)))
    query = _axis(0)
    expected = sorted(((identity, _cosine_distance(vector, query))
                       for identity, vector in vectors), key=lambda row: (row[1], row[0]))[:limit]
    observed = _observe_owned(monkeypatch)
    before = path.read_bytes()
    rows, digest = _query(path, generation, native, query, limit)
    assert [row[0] for row in rows] == [row[0] for row in expected]
    assert [row[1] for row in rows] == pytest.approx([row[1] for row in expected], abs=2e-6)
    assert sha256(vector_index.canonical(rows)).hexdigest() == digest
    assert _query(path, generation, native, query, limit) == (rows, digest)
    assert path.read_bytes() == before and len(observed) == 2
    _settled(observed)
    with closing(sqlite3.connect(path, timeout=0)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.rollback()


def test_cutoff_tie_across_native_chunks_uses_global_ascending_id(tmp_path, monkeypatch):
    vector = _axis(0)
    vectors = tuple((i, vector) for i in range(2201, 0, -1))
    path, generation, native = _database(tmp_path / "native", vectors)
    observed = _observe_owned(monkeypatch)
    rows, digest = _query(path, generation, native, vector, 37)
    assert rows == tuple((identity, 0.0) for identity in range(1, 38))
    assert _query(path, generation, native, vector, 37) == (rows, digest)
    _settled(observed)


@pytest.mark.parametrize("damage", ["missing_vector", "missing_metadata", "incomplete",
                                    "foreign_generation", "foreign_runtime"])
def test_native_coverage_and_identity_failures_never_return_shorter_success(tmp_path, monkeypatch, damage):
    vector = _axis(0)
    path, generation, native = _database(tmp_path / "native",
                                         tuple((i, vector) for i in range(1, 5)))
    with closing(sqlite3.connect(path)) as db:
        vector_index.load_extension(db, expected=native)
        if damage == "missing_vector":
            db.execute("DELETE FROM vectors WHERE rowid=4")
        elif damage == "missing_metadata":
            db.execute("DELETE FROM vector_window WHERE id=4")
        elif damage == "incomplete":
            db.execute("UPDATE index_state SET complete=0")
        elif damage == "foreign_generation":
            db.execute("UPDATE index_state SET generation=?", ("f" * 64,))
        else:
            db.execute("UPDATE index_state SET native=?", ("{}",))
        db.commit()
    observed = _observe_owned(monkeypatch)
    with pytest.raises(RuntimeError, match="no fallback"):
        _query(path, generation, native, vector, 4)
    assert len(observed) == 1
    _settled(observed)


def test_hardlinked_index_is_refused_before_creating_any_native_child(tmp_path, monkeypatch):
    path, generation, native = _database(tmp_path / "native", ((1, _axis(0)),))
    alias = tmp_path / "linked-index.sqlite3"
    os.link(path, alias)
    observed = _observe_owned(monkeypatch)
    try:
        with pytest.raises(ValueError):
            _query(path, generation, native, _axis(0), 1)
        assert observed == []
    finally:
        alias.unlink()
    assert path.stat().st_nlink == 1
    rows, _ = _query(path, generation, native, _axis(0), 1)
    assert rows == ((1, 0.0),)
    _settled(observed)


@pytest.mark.parametrize("stop", ["cancel", "original_exception", "deadline"])
def test_actual_owned_child_stop_retains_original_failure_and_releases_all_resources(tmp_path, monkeypatch, stop):
    path, generation, native = _database(tmp_path / "native", ((1, _axis(0)),))
    # Replace only the child's final work for this negative lifecycle control.
    # The production parent, argument flags, request stream, actual OS process/
    # Job, held index and all owner cleanup remain real.
    wait_code = ("import sys,time; sys.stdin.buffer.read(); "
                 "sys.stdout.buffer.write(b'READY\\n'); sys.stdout.buffer.flush(); time.sleep(30)")
    observed = _observe_owned(monkeypatch, replacement=wait_code)
    failure = RuntimeError("Original native cancellation object")
    ready = []

    def cancelled():
        if observed and os.fstat(observed[0][2].fileno()).st_size:
            if not ready:
                ready.append(True)
            if stop == "original_exception":
                raise failure
            return stop == "cancel"
        return False

    budget = _SearchBudget(2.0 if stop == "deadline" else 60.0, cancelled)
    expected = RuntimeError if stop == "original_exception" else TimeoutError
    with pytest.raises(expected) as caught:
        _query(path, generation, native, _axis(0), 1, budget=budget)
    if stop == "original_exception":
        assert caught.value is failure
    if stop != "deadline":
        assert ready == [True]
    assert len(observed) == 1
    _settled(observed)
    assert path.exists() and path.stat().st_nlink == 1
    # All leases/streams are settled before the same current API is retried.
    monkeypatch.undo()
    assert _query(path, generation, native, _axis(0), 1)[0] == ((1, 0.0),)


def test_resumed_semantic_index_uses_real_native_pool_and_declares_bounded_exhaustion(tmp_path, monkeypatch):
    model = tmp_path / "synthetic-model"
    ranker = synthetic_ranker(model)
    admitted = []

    def explicitly_synthetic_model(directory, manifest=None):
        assert Path(directory) == model
        admitted.append(Path(directory))
        return model

    monkeypatch.setattr(semantic, "verify_model_bundle", explicitly_synthetic_model)
    app = LibraryApp(tmp_path / "library", semantic_ranker=ranker)
    workspace = app.create_workspace("Synthetic vectors, actual native index")
    raw_pages = tuple("Retained Railway source " + str(i) for i in range(5))
    seed(app, workspace, ("\f".join(raw_pages),))
    first = app.index_search_scope(workspace, semantic=True, page_budget=2)
    assert first.indexed_pages == first.indexed_windows == 2 and not first.complete
    assert [text for call in ranker.engine.calls for text in call] == list(raw_pages[:2])
    next_ranker = synthetic_ranker(model)
    reopened = LibraryApp(app.root, semantic_ranker=next_ranker)
    complete, _ = finish(reopened, workspace, semantic=True, page_budget=2)
    assert complete.generation == first.generation
    assert complete.indexed_pages == complete.indexed_windows == 5 and complete.complete
    assert [text for call in next_ranker.engine.calls for text in call] == list(raw_pages[2:])
    before = index_path(reopened, complete).read_bytes()
    calls_before = list(next_ranker.engine.calls)
    assert reopened.index_search_scope(workspace, semantic=True) == complete
    assert next_ranker.engine.calls == calls_before
    query = "Unmatched industrial query"
    expected = sorted(enumerate(raw_pages, 1),
        key=lambda row: (_cosine_distance(synthetic_vector(row[1]), synthetic_vector(query)),
                         row[0]))[:2]
    rows, pages = collect(reopened, workspace, query, mode="semantic", limit=1, candidate_limit=2)
    assert [row.quote for row in rows] == [row[1] for row in expected]
    assert len(rows) == 2 and len(pages) == 2 and pages[-1].complete
    assert all(page.exhaustion == "candidate_pool" and page.candidate_limit == 2 for page in pages)
    assert all(row.verified and "not semantic verification" in row.reason for row in rows)
    assert index_path(reopened, complete).read_bytes() == before and admitted
    for row in rows:
        assert reopened.copy(workspace, row.ref, row.revision, "quote") == row.quote
    # Real cache reuse cannot bypass fresh original verification on a new page.
    original = next(reopened.assets_dir.glob("*.txt"))
    original.write_bytes(original.read_bytes().replace(b"Railway", b"Changed"))
    with pytest.raises(ValueError):
        reopened.search_indexed_page(workspace, query, mode="semantic", limit=1, candidate_limit=2)


@pytest.mark.parametrize("change", ["model_identity", "native_identity"])
def test_semantic_generation_binds_current_approved_model_and_native_runtime(tmp_path, monkeypatch, change):
    model = tmp_path / "synthetic-model"
    ranker = synthetic_ranker(model)
    monkeypatch.setattr(semantic, "verify_model_bundle", lambda directory, manifest=None: model)
    app = LibraryApp(tmp_path / "library", semantic_ranker=ranker)
    workspace = app.create_workspace("Bound semantic context")
    seed(app, workspace, ("Retained source one\fRetained source two",))
    complete, _ = finish(app, workspace, semantic=True)
    first = app.search_indexed_page(workspace, "Unmatched query", mode="semantic",
                                    limit=1, candidate_limit=2)
    assert first.next_cursor
    previous = dict(app._selections)
    if change == "model_identity":
        selected = dict(semantic.APPROVED_MANIFEST, revision="f" * 40)
        monkeypatch.setattr(semantic, "APPROVED_MANIFEST", selected)
    else:
        current = vector_index.runtime_identity

        def changed(*, check=lambda: None):
            return dict(current(check=check), binary_sha256="0" * 64)

        monkeypatch.setattr(vector_index, "runtime_identity", changed)
    with pytest.raises(ValueError):
        app.search_indexed_page(workspace, "Unmatched query", mode="semantic",
                                limit=1, candidate_limit=2, cursor=first.next_cursor)
    assert app._selections == previous and index_path(app, complete).exists()


def test_native_vector_admission_rejects_nonfinite_nonunit_and_wrong_dimensions():
    vector = _axis(0)
    values = (vector[:-1], vector + (0.0,), (float("nan"),) + vector[1:],
              (float("inf"),) + vector[1:], (0.0,) * 384, (2.0,) + vector[1:],
              (True,) + vector[1:])
    for invalid in values:
        with pytest.raises(ValueError):
            vector_index.pack_vector(invalid)
    packed = vector_index.pack_vector(vector)
    assert len(packed) == 1536 and _float32(vector) == struct.unpack("<384f", packed)
