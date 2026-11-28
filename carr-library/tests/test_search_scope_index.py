"""Actual current-library controls for resumable selected-scope indexing.

Originals, catalogs, SQLite transactions, revisions and Copy are real. The
small tokenizer/engine below supplies declared synthetic vectors only; it
does not qualify MiniLM, a language, or a native vector implementation.
"""
from contextlib import closing
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.membership import Catalog
from carr_library.catalog.registration import Registration, register_batch
from carr_library.citations.text_attestation import CONFIG
from carr_library.search import scope_index
from carr_library.semantic import OfflineSemanticRanker
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION, Page, Storage


def seed(app, workspace, texts, *, collection=None, title="Synthetic indexed source"):
    """Publish retained originals through the current real catalog/storage APIs."""
    editions = []
    with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
        with storage.transaction():
            for number, raw in enumerate(texts):
                data = raw.encode("utf-8")
                digest = sha256(data).hexdigest()
                app.assets.retain(data, "text/plain", digest)
                edition = str(number).zfill(8) + "-" + uuid4().hex
                revision, work = uuid4().hex, uuid4().hex
                label = title + " " + str(number)
                register_batch(Catalog(storage.db, workspace), (Registration(
                    work, edition, dict(sha256=digest, size=len(data), mime="text/plain"),
                    title=label, authors=("Synthetic index author",), language="uk",
                    collections=(collection,) if collection else ()),))
                storage.stage_revision(workspace, edition, revision, digest, CONFIG,
                                       (Page(part) for part in raw.split("\f")))
                storage.db.execute(
                    "INSERT INTO source_metadata "
                    "(workspace,edition,revision,author,title,volume,edition_label) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (workspace, edition, revision, "Synthetic index author", label, None, None))
                editions.append((edition, revision, digest))
    return tuple(editions)


def finish(app, workspace, **options):
    statuses = []
    for _ in range(2000):
        status = app.index_search_scope(workspace, **options)
        if statuses:
            assert status.generation == statuses[-1].generation
            assert status.indexed_pages >= statuses[-1].indexed_pages
            assert status.indexed_windows >= statuses[-1].indexed_windows
        statuses.append(status)
        if status.complete:
            return status, tuple(statuses)
    raise AssertionError("Index preparation made no bounded durable progress.")


def collect(app, workspace, query, **options):
    results, pages, cursor = [], [], None
    for _ in range(2000):
        page = app.search_indexed_page(workspace, query, cursor=cursor, **options)
        results.extend(page.results)
        pages.append(page)
        cursor = page.next_cursor
        if cursor is None:
            return tuple(results), tuple(pages)
    raise AssertionError("Indexed retrieval did not finish its declared domain.")


def index_path(app, status):
    return app.root / "search-index" / status.generation / "index.sqlite3"


class CoverageTokenizer:
    truncation = None
    padding = None

    def encode(self, text, add_special_tokens=True):
        spans = [match.span() for match in re.finditer(r"\S+", text)]
        ids = [1, *range(3, len(spans) + 3), 2]
        return SimpleNamespace(ids=ids, overflowing=[], attention_mask=[1] * len(ids),
                               offsets=[(0, 0), *spans, (0, 0)],
                               special_tokens_mask=[1, *([0] * len(spans)), 1])


def synthetic_vector(text):
    raw = sha256(text.encode("utf-8")).digest()
    vector = tuple(float(raw[index % len(raw)] + 1) for index in range(384))
    norm = math.hypot(*vector)
    return tuple(value / norm for value in vector)


class SyntheticEngine:
    def __init__(self):
        self.model = SimpleNamespace(tokenizer=CoverageTokenizer())
        self.calls = []

    def embed(self, texts, batch_size):
        assert batch_size == 16
        self.calls.append(tuple(texts))
        yield from (synthetic_vector(text) for text in texts)


def synthetic_ranker(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    ranker = object.__new__(OfflineSemanticRanker)
    ranker.directory = root
    ranker.tokenizer = CoverageTokenizer()
    ranker.engine = SyntheticEngine()
    ranker.minimum_similarity = 0.0
    ranker.cache_statistics = {}
    ranker.bind_cache(root)
    return ranker


@pytest.fixture
def app(tmp_path):
    return LibraryApp(tmp_path / "library")


def test_committed_progress_failure_resumes_in_new_app_without_replaying_sources(app):
    workspace = app.create_workspace("Durable indexing")
    raw_pages = tuple("Railway original segment " + str(i) for i in range(7))
    seed(app, workspace, ("\f".join(raw_pages),))
    observed = []
    failure = RuntimeError("Synthetic delivery failure after durable commit")

    def progress(status):
        observed.append(status)
        raise failure

    with pytest.raises(RuntimeError) as caught:
        app.index_search_scope(workspace, page_budget=2, on_progress=progress)
    assert caught.value is failure and len(observed) == 1
    committed = observed[0]
    assert committed.indexed_pages == 2 and not committed.complete
    reopened = LibraryApp(app.root)
    continued = reopened.index_search_scope(workspace, page_budget=2)
    assert continued.generation == committed.generation
    assert continued.indexed_pages == 4 and not continued.complete
    final, _ = finish(reopened, workspace, page_budget=2)
    assert final.indexed_pages == 7 and final.complete
    rows, pages = collect(reopened, workspace, "Railway", mode="thematic", limit=2)
    assert len(rows) == 7 and {row.quote for row in rows} == set(raw_pages)
    assert all(page.exhaustion == "matching_sources" and page.candidate_limit is None
               for page in pages)
    for row in (rows[0], rows[-1]):
        assert row.verified
        assert reopened.copy(workspace, row.ref, row.revision, "quote") == row.quote


def test_2097_matching_sources_have_global_rank_and_full_continuation(app):
    workspace = app.create_workspace("More than the semantic candidate ceiling")
    originals = tuple("needle " + "background " * 16 + str(i) for i in range(2096))
    strongest = "needle needle needle needle"
    originals += (strongest,)
    seed(app, workspace, tuple("\f".join(originals[start:start + 699])
                               for start in range(0, len(originals), 699)))
    first = app.index_search_scope(workspace, page_budget=421)
    assert first.indexed_pages == 421 and not first.complete
    previous = dict(app._selections)
    with pytest.raises(ValueError, match="incomplete|completed integrity seal"):
        app.search_indexed_page(workspace, "needle", mode="thematic", limit=1)
    assert app._selections == previous
    completed, statuses = finish(app, workspace, page_budget=421)
    assert completed.indexed_pages == 2097 and len(statuses) > 1
    ranked = app.search_indexed_page(workspace, "needle", mode="thematic",
                                     limit=100, candidate_limit=1)
    assert ranked.results[0].quote == strongest and ranked.results[0].verified
    assert app.copy(workspace, ranked.results[0].ref,
                    ranked.results[0].revision, "quote") == strongest
    assert ranked.next_cursor and ranked.exhaustion == "matching_sources"
    assert ranked.candidate_limit is None
    reopened = LibraryApp(app.root)
    rows, cursor, count = list(ranked.results), ranked.next_cursor, 1
    while cursor is not None:
        assert count < 30
        page = reopened.search_indexed_page(workspace, "needle", mode="thematic",
                                            limit=100, candidate_limit=1, cursor=cursor)
        assert page.exhaustion == "matching_sources" and page.candidate_limit is None
        rows.extend(page.results)
        cursor, count = page.next_cursor, count + 1
    assert count == 21 and len(rows) == len({row.quote for row in rows}) == 2097
    assert {row.quote for row in rows} == set(originals)
    assert all(row.verified for row in rows)


@pytest.mark.parametrize("raw,query", [
    ("Unchanged e\u0301cole source.", "\u00e9cole"),
    ("\u0423\u043a\u0440\u0430\u0456\u043d\u0430: \u0442\u043e\u0447\u043d\u0438\u0439 \u0442\u0435\u043a\u0441\u0442.", "\u0423\u043a\u0440\u0430\u0456\u043d\u0430"),
    ("Original \u0915\u093c\u093f\u0932\u093e source.", "\u0915\u093c\u093f\u0932\u093e"),
])
def test_index_normalization_preserves_exact_quote_context_and_copy(app, raw, query):
    workspace = app.create_workspace("Unicode lexical index")
    seed(app, workspace, (raw,))
    completed, _ = finish(app, workspace)
    assert completed.indexed_pages == 1
    result = app.search_indexed_page(workspace, query, mode="thematic", limit=1)
    assert len(result.results) == 1
    row = result.results[0]
    assert row.quote == raw and row.verified
    assert app.copy(workspace, row.ref, row.revision, "quote") == raw
    assert app.context(workspace, row.ref, row.revision).pages[0].anchor.quote == raw


@pytest.mark.parametrize("elsewhere", ["foreign_workspace", "excluded_collection"])
def test_bm25_statistics_and_completed_generation_exclude_other_scopes(app, monkeypatch, elsewhere):
    workspace = app.create_workspace("Selected originals")
    selected = app.create_collection(workspace, "Selected collection")
    seed(app, workspace, ("needle needle\fneedle broad context\fother evidence",),
         collection=selected)
    complete, _ = finish(app, workspace, collection=selected)
    path = index_path(app, complete)
    before_bytes, before_stat = path.read_bytes(), path.stat()
    calls = []
    original = scope_index._lexical

    def observe(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append(result)
        return result

    monkeypatch.setattr(scope_index, "_lexical", observe)
    first = app.search_indexed_page(workspace, "needle", collection=selected)
    other = (app.create_workspace("Excluded workspace") if elsewhere == "foreign_workspace"
             else workspace)
    excluded = app.create_collection(other, "Excluded collection")
    seed(app, other, ("\f".join("needle " * (i + 2) for i in range(30)),),
         collection=excluded)
    again = app.index_search_scope(workspace, collection=selected)
    second = app.search_indexed_page(workspace, "needle", collection=selected)
    assert again == complete
    assert calls[0] == calls[1] and len(calls) == 2
    assert [row.quote for row in first] == [row.quote for row in second]
    assert first.scope_editions == second.scope_editions == 1
    assert path.read_bytes() == before_bytes
    after_stat = path.stat()
    assert (after_stat.st_ino, after_stat.st_size, after_stat.st_mtime_ns) == (
        before_stat.st_ino, before_stat.st_size, before_stat.st_mtime_ns)


@pytest.mark.parametrize("change", ["revision", "catalog"])
def test_fresh_revision_or_catalog_selects_new_generation_and_refuses_old_cursor(app, change):
    workspace = app.create_workspace("Generation binding")
    raw = "Railway first original\fRailway second original\fRailway third original"
    edition, revision, digest = seed(app, workspace, (raw,))[0]
    old, _ = finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway", limit=1)
    assert first.next_cursor
    previous = dict(app._selections)
    old_bytes = index_path(app, old).read_bytes()
    if change == "revision":
        new_revision = uuid4().hex
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
            with storage.transaction():
                storage.stage_revision(workspace, edition, new_revision, digest, CONFIG,
                                       (Page(part) for part in raw.split("\f")))
                storage.db.execute(
                    "INSERT INTO source_metadata "
                    "(workspace,edition,revision,author,title,volume,edition_label) "
                    "SELECT workspace,edition,?,author,title,volume,edition_label "
                    "FROM source_metadata WHERE workspace=? AND edition=? AND revision=?",
                    (new_revision, workspace, edition, revision))
    else:
        with app.write(workspace) as db:
            db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                       ("Changed current catalog title", workspace))
    with pytest.raises(ValueError):
        app.search_indexed_page(workspace, "Railway", limit=1, cursor=first.next_cursor)
    with pytest.raises(ValueError):
        app.search_indexed_page(workspace, "Railway", limit=1)
    assert app._selections == previous
    fresh, _ = finish(app, workspace, page_budget=2)
    assert fresh.generation != old.generation and fresh.snapshot != old.snapshot
    assert fresh.complete and fresh.indexed_pages == 3
    assert index_path(app, old).read_bytes() == old_bytes
    rows, _ = collect(app, workspace, "Railway", limit=2)
    assert len(rows) == 3 and {row.quote for row in rows} == set(raw.split("\f"))


@pytest.mark.parametrize("change", ["query", "workspace", "collection", "presentation", "limit"])
def test_continuation_cannot_rebind_query_scope_or_ranking_contract(app, change):
    workspace = app.create_workspace("Cursor source")
    other = app.create_workspace("Other cursor scope")
    collection = app.create_collection(workspace, "One selected collection")
    seed(app, workspace, ("Railway one\fRailway two\fRailway three",), collection=collection)
    finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway", limit=1)
    before = dict(app._selections)
    chosen, query = workspace, "Railway"
    options = dict(limit=1, cursor=first.next_cursor)
    if change == "query":
        query = "one"
    elif change == "workspace":
        chosen = other
    elif change == "collection":
        options["collection"] = collection
    elif change == "presentation":
        options["result_mode"] = "short"
    else:
        options["limit"] = 2
    with pytest.raises(ValueError):
        app.search_indexed_page(chosen, query, **options)
    assert app._selections == before


@pytest.mark.parametrize("kind", ["boolean", "original_exception"])
def test_cancel_before_checkpoint_commit_rolls_back_real_rows_and_releases_writer(app, monkeypatch, kind):
    workspace = app.create_workspace("Cancelled checkpoint")
    seed(app, workspace, ("Railway one\fRailway two\fRailway three",))
    armed = [False]
    original_stop = RuntimeError("Original stop identity")
    validate = scope_index._validate_items

    def validate_then_stop(*args, **kwargs):
        result = validate(*args, **kwargs)
        armed[0] = True
        return result

    def cancelled():
        if not armed[0]:
            return False
        if kind == "original_exception":
            raise original_stop
        return True

    monkeypatch.setattr(scope_index, "_validate_items", validate_then_stop)
    expected = TimeoutError if kind == "boolean" else RuntimeError
    with pytest.raises(expected) as caught:
        app.index_search_scope(workspace, page_budget=2, cancelled=cancelled)
    if kind == "original_exception":
        assert caught.value is original_stop
    paths = tuple((app.root / "search-index").glob("*/index.sqlite3"))
    assert len(paths) == 1
    with closing(sqlite3.connect(paths[0], timeout=0)) as db:
        assert db.execute("SELECT count(*) FROM source").fetchone()[0] == 0
        assert db.execute("SELECT pages,windows,complete FROM index_state").fetchone() == (0, 0, 0)
        db.execute("BEGIN IMMEDIATE")
        db.rollback()
    monkeypatch.setattr(scope_index, "_validate_items", validate)
    resumed, _ = finish(LibraryApp(app.root), workspace, page_budget=2)
    assert resumed.complete and resumed.indexed_pages == 3


def test_stop_after_durable_progress_preserves_committed_cursor_for_retry(app):
    workspace = app.create_workspace("Stopped delivery")
    seed(app, workspace, ("Railway one\fRailway two\fRailway three",))
    observed, stopped = [], [False]

    def progress(status):
        observed.append(status)
        stopped[0] = True

    with pytest.raises(TimeoutError):
        app.index_search_scope(workspace, page_budget=2, cancelled=lambda: stopped[0],
                               on_progress=progress)
    assert len(observed) == 1 and observed[0].indexed_pages == 2
    status, _ = finish(LibraryApp(app.root), workspace, page_budget=2)
    assert status.generation == observed[0].generation
    assert status.indexed_pages == 3 and status.complete


@pytest.mark.parametrize("change", ["catalog", "original"])
def test_status_callback_mutation_cannot_publish_stale_results(app, change):
    workspace = app.create_workspace("Late status mutation")
    seed(app, workspace, ("Railway retained original.",))
    finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway")
    before = dict(app._selections)
    calls = []

    def status(_):
        calls.append(True)
        if change == "catalog":
            with app.write(workspace) as db:
                db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                           ("Changed from actual callback", workspace))
        else:
            path = next(app.assets_dir.glob("*.txt"))
            path.write_bytes(path.read_bytes().replace(b"Railway", b"Changed"))

    with pytest.raises(ValueError):
        app.search_indexed_page(workspace, "Railway", on_status=status)
    assert calls == [True] and app._selections == before
    if change == "original":
        with pytest.raises(ValueError):
            app.copy(workspace, first[0].ref, first[0].revision, "quote")


def test_original_callback_exception_preserves_prior_selection_and_retry(app):
    workspace = app.create_workspace("Failed result delivery")
    seed(app, workspace, ("Railway one\fRailway two",))
    finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway", limit=1)
    before = dict(app._selections)
    failure = RuntimeError("Original status error")

    def status(_):
        raise failure

    with pytest.raises(RuntimeError) as caught:
        app.search_indexed_page(workspace, "Railway", limit=1,
                                cursor=first.next_cursor, on_status=status)
    assert caught.value is failure and app._selections == before
    resumed = app.search_indexed_page(workspace, "Railway", limit=1,
                                      cursor=first.next_cursor)
    assert len(resumed) == 1 and resumed.complete


def test_character_budget_retains_partial_progress_then_explicitly_refuses_oversized_page(app):
    workspace = app.create_workspace("Character checkpoint")
    raw = "Railway one\fRailway " + "long source " * 12
    seed(app, workspace, (raw,))
    partial = app.index_search_scope(workspace, character_budget=20)
    assert partial.indexed_pages == 1 and not partial.complete
    before = index_path(app, partial).read_bytes()
    with pytest.raises(ValueError, match="character budget"):
        app.index_search_scope(workspace, character_budget=20)
    assert index_path(app, partial).read_bytes() == before
    with pytest.raises(ValueError, match="incomplete|completed integrity seal"):
        app.search_indexed_page(workspace, "Railway")
    complete, _ = finish(app, workspace, character_budget=1000)
    assert complete.generation == partial.generation and complete.indexed_pages == 2
    assert complete.complete


@pytest.mark.parametrize("bound", ["scope_pages", "single_source", "generations"])
def test_explicit_index_bounds_refuse_without_false_completion(app, bound):
    workspace = app.create_workspace("Bounded preparation")
    raw = ("Railway " + "x" * 200_001 if bound == "single_source"
           else "Railway one\fRailway two\fRailway three")
    seed(app, workspace, (raw,))
    if bound == "scope_pages":
        limits = scope_index.IndexLimits(max_pages=2)
        with pytest.raises(ValueError):
            app.index_search_scope(workspace, limits=limits)
        assert not (app.root / "search-index").exists()
    elif bound == "single_source":
        with pytest.raises(ValueError, match="per-page"):
            app.index_search_scope(workspace)
        with pytest.raises(ValueError, match="incomplete|completed integrity seal"):
            app.search_indexed_page(workspace, "Railway")
    else:
        limits = scope_index.IndexLimits(max_generations=1)
        first, _ = finish(app, workspace, limits=limits)
        before = index_path(app, first).read_bytes()
        with app.write(workspace) as db:
            db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                       ("Another generation", workspace))
        with pytest.raises(ValueError, match="generation budget"):
            app.index_search_scope(workspace, limits=limits)
        assert index_path(app, first).read_bytes() == before
        with pytest.raises(ValueError):
            app.search_indexed_page(workspace, "Railway", limits=limits)


def test_replaced_current_database_cannot_resume_an_index_from_old_identity(app, tmp_path):
    workspace = app.create_workspace("Fresh database identity")
    seed(app, workspace, ("Railway one\fRailway two",))
    old, _ = finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway", limit=1)
    before = dict(app._selections)
    original_identity = app.database.stat().st_ino
    replacement = tmp_path / "replacement.sqlite3"
    shutil.copyfile(app.database, replacement)
    os.replace(replacement, app.database)
    assert app.database.stat().st_ino != original_identity
    with pytest.raises(ValueError):
        app.search_indexed_page(workspace, "Railway", limit=1, cursor=first.next_cursor)
    assert app._selections == before
    current, _ = finish(LibraryApp(app.root), workspace)
    assert current.generation != old.generation and current.complete


def test_completed_index_is_read_only_and_real_library_writers_are_released(app):
    workspace = app.create_workspace("Completed immutable generation")
    seed(app, workspace, ("Railway one\fRailway two",))
    status, _ = finish(app, workspace)
    path = index_path(app, status)
    content, info = path.read_bytes(), path.stat()
    assert app.index_search_scope(workspace) == status
    rows, _ = collect(app, workspace, "Railway", limit=1)
    assert len(rows) == 2
    assert path.read_bytes() == content and path.stat().st_mtime_ns == info.st_mtime_ns
    # Immediate actual writer acquisition detects leaked transactions/cursors.
    with closing(sqlite3.connect(app.database, timeout=0)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE workspace_meta SET description=? WHERE workspace=?",
                   ("Actual writer after indexed reads", workspace))
        db.commit()
    reopened = LibraryApp(app.root)
    assert reopened.workspaces()[0].description == "Actual writer after indexed reads"


def test_no_query_embedding_uses_only_exact_source_cache_and_preserves_rank_parity(tmp_path):
    ranker = synthetic_ranker(tmp_path / "synthetic-model")
    candidates = ((("workspace", "edition-a", "revision", "window-a"), "Railway original."),
                  (("workspace", "edition-b", "revision", "window-b"), "Botanical original."))
    expected = tuple(synthetic_vector(text) for _, text in candidates)
    vectors = ranker.embed_current(candidates)
    assert len(vectors) == 2
    for actual, oracle in zip(vectors, expected, strict=True):
        assert actual == pytest.approx(oracle, abs=1e-14)
    assert ranker.engine.calls == [tuple(text for _, text in candidates)]
    assert ranker.cache_statistics["misses"] == 2
    reopened = synthetic_ranker(tmp_path / "synthetic-model")
    assert reopened.embed_current(candidates) == vectors
    assert reopened.engine.calls == [] and reopened.cache_statistics["hits"] == 2
    query = "Industrial transport"
    combined = reopened.embed_current(candidates, query=query)
    assert len(combined) == 3 and reopened.engine.calls == [(query,)]
    oracle_query = synthetic_vector(query)
    scored = [(key, math.fsum(a * b for a, b in zip(oracle_query, vector)))
              for (key, _), vector in zip(candidates, expected)]
    oracle_order = [key for key, score in sorted(scored, key=lambda row: (-row[1], row[0]))
                    if score >= reopened.minimum_similarity]
    assert reopened.rank(query, candidates) == oracle_order
    assert reopened.engine.calls == [(query,)]
    assert reopened.embed_current() == () and reopened.rank(None, ()) == []


@pytest.mark.parametrize("change", ["source_text", "revision", "window", "token_coverage"])
def test_reused_embedding_cache_never_bypasses_current_locator_and_coverage(tmp_path, change):
    ranker = synthetic_ranker(tmp_path / "synthetic-model")
    key, text = ("workspace", "edition", "revision", "window"), "Railway original."
    ranker.embed_current(((key, text),))
    ranker.engine.calls.clear()
    if change == "token_coverage":
        ranker.tokenizer.truncation = {"max_length": 1}
        with pytest.raises(ValueError, match="Untruncated"):
            ranker.embed_current(((key, text),))
        assert ranker.engine.calls == []
        return
    if change == "source_text":
        text += " Changed."
    else:
        at = 2 if change == "revision" else 3
        key = tuple(value + "-new" if index == at else value for index, value in enumerate(key))
    assert len(ranker.embed_current(((key, text),))) == 1
    assert ranker.engine.calls == [(text,)]
    assert ranker.cache_statistics["hits"] == 0


@pytest.mark.parametrize("finished", [False, True], ids=["partial", "complete"])
@pytest.mark.parametrize("damage", ["fts", "text", "count", "chain", "extra_state", "schema"])
def test_actual_checkpoint_damage_never_becomes_complete_or_repairs_its_own_seal(app, finished, damage):
    workspace = app.create_workspace("Independent checkpoint integrity")
    seed(app, workspace, ("Railway alpha\fRailway bravo\fRailway charlie",))
    status = app.index_search_scope(workspace, page_budget=2)
    if finished:
        status, _ = finish(app, workspace, page_budget=2)
        app.search_indexed_page(workspace, "Railway")
    assert status.complete is finished
    path = index_path(app, status)
    seal = path.parent / "checkpoint.json"
    original_seal = seal.read_bytes()
    previous = dict(app._selections)
    with closing(sqlite3.connect(path)) as db:
        identity, text = db.execute("SELECT id,text FROM source ORDER BY id LIMIT 1").fetchone()
        if damage == "fts":
            # External content still reports the same source count. Only its
            # actual searchable posting is removed.
            db.execute("INSERT INTO search_fts(search_fts,rowid,text) VALUES('delete',?,?)",
                       (identity, text))
        elif damage == "text":
            db.execute("UPDATE source SET text=? WHERE id=?",
                       (text.replace("Railway", "Changed"), identity))
        elif damage == "count":
            db.execute("UPDATE index_state SET pages=pages-1")
        elif damage == "extra_state":
            # A real external writer can bypass CHECK constraints. Admission
            # must reject extra state rows before adopting any checkpoint.
            db.execute("PRAGMA ignore_check_constraints=ON")
            columns = [row[1] for row in db.execute("PRAGMA table_info(index_state)")]
            payload = ",".join(columns[1:])
            db.executemany("INSERT INTO index_state SELECT ?," + payload +
                           " FROM index_state WHERE id=1", ((i,) for i in range(2, 258)))
            assert db.execute("SELECT count(*) FROM index_state").fetchone()[0] == 257
        elif damage == "schema":
            # Unknown real schema objects must not be hidden by a bounded
            # metadata read or mistaken for the independently expected schema.
            for number in range(64):
                db.execute("CREATE TABLE foreign_" + str(number) + " (value TEXT)")
        else:
            db.execute("UPDATE index_state SET chain=?", ("f" * 64,))
        db.commit()
    damaged = path.read_bytes()
    assert damaged and seal.read_bytes() == original_seal
    if finished:
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            app.search_indexed_page(workspace, "Railway")
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        app.index_search_scope(workspace, page_budget=2)
    assert path.read_bytes() == damaged and seal.read_bytes() == original_seal
    assert app._selections == previous
    assert app._search_index_integrity == {}


@pytest.mark.parametrize("complete_commit", [False, True], ids=["partial_commit", "complete_commit"])
def test_real_commit_before_seal_failure_recovers_exactly_one_valid_successor(app, monkeypatch, complete_commit):
    workspace = app.create_workspace("Interrupted independent seal")
    raw = "Railway alpha\fRailway bravo\fRailway charlie"
    seed(app, workspace, (raw,))
    previous = app.index_search_scope(workspace, page_budget=1)
    path = index_path(app, previous)
    seal = path.parent / "checkpoint.json"
    old_seal = seal.read_bytes()
    publish = scope_index._write_checkpoint
    failure = OSError("Synthetic interruption after the real SQLite commit")
    observed = []

    def lose_publication(*args, **kwargs):
        row = args[4]
        if row["pages"] > previous.indexed_pages:
            observed.append((row["pages"], bool(row["complete"])))
            raise failure
        return publish(*args, **kwargs)

    monkeypatch.setattr(scope_index, "_write_checkpoint", lose_publication)
    with pytest.raises(OSError) as caught:
        app.index_search_scope(workspace, page_budget=2 if complete_commit else 1)
    assert caught.value is failure
    expected_pages = 3 if complete_commit else 2
    assert observed == [(expected_pages, complete_commit)] and seal.read_bytes() == old_seal
    with closing(sqlite3.connect(path, timeout=0)) as db:
        assert db.execute("SELECT pages,complete FROM index_state").fetchone() == (
            expected_pages, int(complete_commit))
        assert db.execute("SELECT count(*) FROM source").fetchone()[0] == expected_pages
    with pytest.raises(ValueError, match="completed integrity seal"):
        app.search_indexed_page(workspace, "Railway")
    monkeypatch.setattr(scope_index, "_write_checkpoint", publish)
    reopened = LibraryApp(app.root)
    recovered, _ = finish(reopened, workspace, page_budget=1,
                          expected_generation=previous.generation)
    assert recovered.complete and recovered.indexed_pages == 3
    assert recovered.generation == previous.generation and seal.read_bytes() != old_seal
    results, _ = collect(reopened, workspace, "Railway", limit=2)
    assert {row.quote for row in results} == set(raw.split("\f"))
    assert len(results) == 3 and all(row.verified for row in results)


@pytest.mark.parametrize("location", ["old_prefix", "new_tail"])
def test_resigned_unsealed_damage_cannot_bypass_old_prefix_or_current_original(app, monkeypatch, location):
    workspace = app.create_workspace("Unsealed successor is not authority")
    seed(app, workspace, ("Railway alpha\fRailway bravo\fRailway charlie",))
    previous = app.index_search_scope(workspace, page_budget=1)
    path = index_path(app, previous)
    seal = path.parent / "checkpoint.json"
    original_seal = seal.read_bytes()
    publish = scope_index._write_checkpoint
    interruption = OSError("Synthetic seal publication interruption")

    def interrupt(*args, **kwargs):
        if args[4]["pages"] > previous.indexed_pages:
            raise interruption
        return publish(*args, **kwargs)

    monkeypatch.setattr(scope_index, "_write_checkpoint", interrupt)
    with pytest.raises(OSError) as caught:
        app.index_search_scope(workspace, page_budget=1)
    assert caught.value is interruption
    monkeypatch.setattr(scope_index, "_write_checkpoint", publish)

    def digest(value):
        return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                 separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()

    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT id,metadata,text FROM source "
                          "ORDER BY edition COLLATE BINARY,ordinal,id").fetchall()
        assert len(rows) == 2
        selected = rows[0] if location == "old_prefix" else rows[-1]
        identity, _, original = selected
        changed = original.replace("Railway", "Changed")
        db.execute("INSERT INTO search_fts(search_fts,rowid,text) VALUES('delete',?,?)",
                   (identity, original))
        db.execute("UPDATE source SET text=? WHERE id=?", (changed, identity))
        db.execute("INSERT INTO search_fts(rowid,text) VALUES(?,?)", (identity, changed))
        # Re-sign the untrusted in-database chain while preserving the separate
        # previously committed checkpoint. FTS and row counts are coherent;
        # only the independent old prefix/current raw tail can reject this.
        chain = digest(["empty", previous.generation])
        for source, encoded, text in db.execute(
                "SELECT id,metadata,text FROM source ORDER BY edition COLLATE BINARY,ordinal,id"):
            chain = digest([chain, json.loads(encoded), sha256(text.encode("utf-8")).hexdigest(), []])
        db.execute("UPDATE index_state SET chain=?", (chain,))
        db.commit()
    damaged = path.read_bytes()
    with pytest.raises(ValueError):
        LibraryApp(app.root).index_search_scope(workspace, page_budget=1)
    assert path.read_bytes() == damaged and seal.read_bytes() == original_seal


def test_missing_nonempty_seal_is_refused_without_adopting_or_rewriting_the_database(app):
    workspace = app.create_workspace("Missing completion witness")
    seed(app, workspace, ("Railway alpha\fRailway bravo",))
    completed, _ = finish(app, workspace)
    app.search_indexed_page(workspace, "Railway")
    path = index_path(app, completed)
    original = path.read_bytes()
    seal = path.parent / "checkpoint.json"
    seal.unlink()
    with pytest.raises(ValueError, match="completed integrity seal"):
        app.search_indexed_page(workspace, "Railway")
    with pytest.raises(ValueError, match="lost its independent seal"):
        app.index_search_scope(workspace)
    assert path.read_bytes() == original and not seal.exists()
    assert app._search_index_integrity == {}


@pytest.mark.parametrize("change", ["same_bytes_replacement", "same_length_restored_mtime"])
def test_integrity_memo_rehashes_replaced_or_same_timestamp_changed_files(app, tmp_path, monkeypatch, change):
    workspace = app.create_workspace("Fresh held identity")
    seed(app, workspace, ("Railway alpha\fRailway bravo",))
    completed, _ = finish(app, workspace)
    first = app.search_indexed_page(workspace, "Railway", limit=1)
    path = index_path(app, completed)
    before_stat, original_bytes = path.stat(), path.read_bytes()
    prior = dict(app._selections)
    digests = []
    actual_hash = scope_index._file_hash

    def observed_hash(stream, expected_bytes, check):
        digests.append(expected_bytes)
        return actual_hash(stream, expected_bytes, check)

    monkeypatch.setattr(scope_index, "_file_hash", observed_hash)
    if change == "same_bytes_replacement":
        replacement = tmp_path / "same-bytes-index.sqlite3"
        replacement.write_bytes(original_bytes)
        os.replace(replacement, path)
        assert path.stat().st_ino != before_stat.st_ino
        current = app.search_indexed_page(workspace, "Railway", limit=1)
        assert current.results[0].quote == first.results[0].quote
        assert digests == [len(original_bytes)]
        with pytest.raises(ValueError):
            app.search_indexed_page(workspace, "Railway", limit=1, cursor=first.next_cursor)
    else:
        with closing(sqlite3.connect(path)) as db:
            identity, text = db.execute("SELECT id,text FROM source ORDER BY id LIMIT 1").fetchone()
            db.execute("UPDATE source SET text=? WHERE id=?",
                       (text.replace("Railway", "Changed"), identity))
            db.commit()
        assert path.stat().st_size == before_stat.st_size
        os.utime(path, ns=(before_stat.st_atime_ns, before_stat.st_mtime_ns))
        assert path.stat().st_mtime_ns == before_stat.st_mtime_ns
        with pytest.raises(ValueError, match="SHA256 seal"):
            app.search_indexed_page(workspace, "Railway", limit=1)
        assert digests == [len(original_bytes)]
        assert app._selections == prior and app._search_index_integrity == {}
    assert path.stat().st_nlink == 1


def test_hardlink_alias_invalidates_index_admission_and_releases_real_handles(app, tmp_path):
    workspace = app.create_workspace("Unlinked index ownership")
    seed(app, workspace, ("Railway original.",))
    complete, _ = finish(app, workspace)
    path = index_path(app, complete)
    alias = tmp_path / "index-alias.sqlite3"
    os.link(path, alias)
    try:
        with pytest.raises(ValueError):
            app.search_indexed_page(workspace, "Railway")
        assert app._search_index_integrity == {}
    finally:
        alias.unlink()
    rows = app.search_indexed_page(workspace, "Railway")
    assert rows.complete and rows[0].verified and path.stat().st_nlink == 1


def test_explicit_resume_generation_cannot_silently_follow_a_changed_scope(app):
    workspace = app.create_workspace("Explicit selected resume")
    seed(app, workspace, ("Railway one\fRailway two\fRailway three",))
    previous = app.index_search_scope(workspace, page_budget=1)
    path = index_path(app, previous)
    before = path.read_bytes()
    with app.write(workspace) as db:
        db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                   ("Changed selected generation", workspace))
    with pytest.raises(ValueError, match="between checkpoints"):
        app.index_search_scope(workspace, page_budget=1, expected_generation=previous.generation)
    assert path.read_bytes() == before
    assert len(tuple((app.root / "search-index").glob("*/index.sqlite3"))) == 1
    current, _ = finish(app, workspace, page_budget=1)
    assert current.complete and current.generation != previous.generation


def test_returning_progress_callback_cannot_grant_authority_to_changed_original(app):
    workspace = app.create_workspace("Changed original after durable commit")
    seed(app, workspace, ("Railway one\fRailway two\fRailway three",))
    observed = []

    def progress(status):
        observed.append(status)
        original = next(app.assets_dir.glob("*.txt"))
        original.write_bytes(original.read_bytes().replace(b"Railway", b"Changed"))

    with pytest.raises(ValueError):
        app.index_search_scope(workspace, page_budget=2, on_progress=progress)
    assert len(observed) == 1 and observed[0].indexed_pages == 2
    with closing(sqlite3.connect(index_path(app, observed[0]), timeout=0)) as db:
        assert db.execute("SELECT pages,complete FROM index_state").fetchone() == (2, 0)
    assert app._search_index_integrity == {}
    with pytest.raises(ValueError):
        app.index_search_scope(workspace, page_budget=2)


def test_cancel_during_actual_full_digest_preserves_selections_and_allows_clean_retry(app, monkeypatch):
    workspace = app.create_workspace("Bounded independent digest")
    seed(app, workspace, ("Railway original.",))
    complete, _ = finish(app, workspace)
    reopened = LibraryApp(app.root)
    reopened.search_page(workspace, "Railway")
    previous = dict(reopened._selections)
    read_bytes, stopped = [], [False]
    actual_hash = scope_index._file_hash

    class ObservedReader:
        def __init__(self, stream):
            self.stream = stream

        def seek(self, *args):
            return self.stream.seek(*args)

        def read(self, *args):
            raw = self.stream.read(*args)
            read_bytes.append(len(raw))
            if raw:
                stopped[0] = True
            return raw

    def interrupt_hash(stream, expected_bytes, check):
        return actual_hash(ObservedReader(stream), expected_bytes, check)

    monkeypatch.setattr(scope_index, "_file_hash", interrupt_hash)
    with pytest.raises(TimeoutError):
        reopened.search_indexed_page(workspace, "Railway", cancelled=lambda: stopped[0])
    assert read_bytes and read_bytes[0] > 0
    assert reopened._selections == previous and reopened._search_index_integrity == {}
    monkeypatch.setattr(scope_index, "_file_hash", actual_hash)
    rows = reopened.search_indexed_page(workspace, "Railway")
    assert rows.complete and rows[0].verified and index_path(reopened, complete).exists()


@pytest.mark.parametrize('finished', [False, True], ids=['partial', 'complete'])
def test_full_backup_restores_sources_and_explicitly_rebuilds_derived_index(app, tmp_path, finished):
    from carr_library.library_backup import restore_backup, verify_backup

    workspace = app.create_workspace('Derived index restore boundary')
    raw_pages = ('Railway exact first source', 'Railway exact second source',
                 'Railway exact final source')
    seed(app, workspace, ('\f'.join(raw_pages),))
    status = app.index_search_scope(workspace, page_budget=1)
    if finished:
        status, _ = finish(app, workspace, page_budget=1)
    assert status.complete is finished
    private_index = index_path(app, status)
    before = sha256(private_index.read_bytes()).hexdigest()
    backup = tmp_path / 'complete-library-snapshot'
    digest = app.backup(backup)
    verify_backup(backup, digest)
    assert sha256(private_index.read_bytes()).hexdigest() == before
    assert not (backup / 'search-index').exists()
    assert not (backup / 'sidecars' / 'search-index').exists()

    restored_root = restore_backup(backup, tmp_path / 'restored-library', digest)
    restored = LibraryApp(restored_root)
    assert not (restored.root / 'search-index').exists()
    original_results = restored.search_page(workspace, 'Railway', mode='thematic', limit=10).results
    assert {row.quote for row in original_results} == set(raw_pages)
    for row in original_results:
        assert row.verified
        assert restored.copy(workspace, row.ref, row.revision, 'quote') == row.quote
    with pytest.raises(ValueError, match='Prepare'):
        restored.search_indexed_page(workspace, 'Railway')

    rebuilt, _ = finish(restored, workspace, page_budget=1)
    assert rebuilt.complete and rebuilt.indexed_pages == len(raw_pages)
    assert rebuilt.generation != status.generation
    results, pages = collect(restored, workspace, 'Railway', limit=2)
    assert {row.quote for row in results} == set(raw_pages)
    assert pages[-1].complete
    assert all(page.exhaustion == 'matching_sources' for page in pages)
    for row in results:
        assert restored.copy(workspace, row.ref, row.revision, 'quote') == row.quote


def test_explicit_reset_removes_only_derived_generations_and_preserves_source_copy(app, tmp_path):
    workspace = app.create_workspace("Completed index reset")
    other = app.create_workspace("Partial index reset")
    seed(app, workspace, ("Railway alpha\fRailway bravo",))
    seed(app, other, ("Railway charlie\fRailway delta",))
    complete, _ = finish(app, workspace)
    partial = app.index_search_scope(other, page_budget=1)
    assert complete.complete and not partial.complete
    hit = app.search_indexed_page(workspace, "Railway", limit=1)[0]
    selected = dict(app._selections)
    ranker = synthetic_ranker(tmp_path / "model-for-real-cache")
    ranker.bind_cache(app.root)
    ranker.embed_current(((("workspace", "edition", "revision", "window"), "Railway cache"),))
    cache = {path.relative_to(app.root).as_posix(): path.read_bytes()
             for path in (app.root / "semantic-cache").rglob("*") if path.is_file()}
    assert cache
    original = {path.name: path.read_bytes() for path in app.assets_dir.iterdir() if path.is_file()}
    database = app.database.read_bytes()
    namespace = app.root / "search-index"
    targets = [path for status in (complete, partial)
               for path in index_path(app, status).parent.iterdir() if path.is_file()]
    expected_bytes = sum(path.stat().st_size for path in targets)
    info = app.root.stat()
    result = app.reset_search_indexes(expected_root=(str(app.root), info.st_dev, info.st_ino))
    assert result.complete and result.status == "complete"
    assert (result.deleted_generations, result.deleted_files, result.deleted_bytes) == (
        2, len(targets), expected_bytes)
    remaining = {path.name for path in namespace.iterdir()}
    assert remaining <= {".carr-ingest-writer.lock"}
    if remaining:
        assert (namespace / ".carr-ingest-writer.lock").stat().st_size == 0
    assert app.database.read_bytes() == database
    assert {path.name: path.read_bytes() for path in app.assets_dir.iterdir() if path.is_file()} == original
    assert {path.relative_to(app.root).as_posix(): path.read_bytes()
            for path in (app.root / "semantic-cache").rglob("*") if path.is_file()} == cache
    assert app._selections == selected and app._search_index_integrity == {}
    assert app.copy(workspace, hit.ref, hit.revision, "quote") == hit.quote
    with pytest.raises(ValueError, match="Prepare"):
        app.search_indexed_page(workspace, "Railway")
    rebuilt, _ = finish(app, workspace, page_budget=1)
    assert rebuilt.complete
    assert {row.quote for row in collect(app, workspace, "Railway")[0]} == {
        "Railway alpha", "Railway bravo"}


@pytest.mark.parametrize("present", [False, True], ids=["absent_namespace", "empty_namespace"])
def test_empty_reset_has_no_source_effect_and_does_not_create_an_absent_namespace(app, present):
    workspace = app.create_workspace("Empty derived namespace")
    seed(app, workspace, ("Railway original.",))
    namespace = app.root / "search-index"
    if present:
        namespace.mkdir()
    before = app.database.read_bytes()
    result = app.reset_search_indexes()
    assert result.complete and (result.deleted_generations, result.deleted_files,
                                result.deleted_bytes) == (0, 0, 0)
    assert namespace.exists() is present
    assert app.database.read_bytes() == before
    hit = app.search_page(workspace, "Railway", mode="thematic")[0]
    assert app.copy(workspace, hit.ref, hit.revision, "quote") == "Railway original."


@pytest.mark.parametrize("unsafe", [
    "unknown_generation_name", "unknown_generation_file", "hardlinked_database",
    "symlinked_generation", "symlinked_namespace", "dangling_namespace",
    "directory_at_known_file",
])
def test_reset_preflights_every_generation_before_any_real_unlink(app, tmp_path, monkeypatch, unsafe):
    workspace = app.create_workspace("Strict reset preflight")
    seed(app, workspace, ("Railway one\fRailway two",))
    complete, _ = finish(app, workspace)
    with app.write(workspace) as db:
        db.execute("UPDATE catalog_work SET title=? WHERE workspace=?",
                   ("Second real index generation", workspace))
    current, _ = finish(app, workspace)
    namespace = app.root / "search-index"
    path = index_path(app, current)
    known = {index_path(app, status): index_path(app, status).read_bytes()
             for status in (complete, current)}
    outside = tmp_path / "retained-outside"
    if unsafe == "unknown_generation_name":
        (namespace / "keep-user-content").write_bytes(b"untouched foreign content")
    elif unsafe == "unknown_generation_file":
        (path.parent / "keep-user-content").write_bytes(b"untouched foreign content")
    elif unsafe == "hardlinked_database":
        os.link(path, outside)
    elif unsafe == "symlinked_generation":
        path.parent.rename(outside)
        path.parent.symlink_to(outside, target_is_directory=True)
    elif unsafe == "symlinked_namespace":
        namespace.rename(outside)
        namespace.symlink_to(outside, target_is_directory=True)
    elif unsafe == "dangling_namespace":
        namespace.rename(outside)
        namespace.symlink_to(tmp_path / "absent-target", target_is_directory=True)
    else:
        (path.parent / "checkpoint.json").unlink()
        (path.parent / "checkpoint.json").mkdir()
    database = app.database.read_bytes()
    actual_unlink = Path.unlink
    observed = []

    def observe_unlink(self, *args, **kwargs):
        if self.parent.name in (complete.generation, current.generation):
            observed.append(self)
        return actual_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", observe_unlink)
    with pytest.raises((ValueError, FileNotFoundError)):
        app.reset_search_indexes()
    assert observed == []
    assert app.database.read_bytes() == database and app._search_index_integrity == {}
    for original_path, raw in known.items():
        if unsafe == "dangling_namespace":
            candidate = outside / original_path.relative_to(namespace)
        elif unsafe == "symlinked_namespace":
            candidate = outside / original_path.relative_to(namespace)
        elif unsafe == "symlinked_generation" and original_path == path:
            candidate = outside / "index.sqlite3"
        else:
            candidate = original_path
        assert candidate.read_bytes() == raw


def test_reset_requires_the_actual_namespace_writer_and_releases_it_after_refusal(app):
    from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer

    workspace = app.create_workspace("Actual reset owner")
    seed(app, workspace, ("Railway original.",))
    completed, _ = finish(app, workspace)
    path = index_path(app, completed)
    before = path.read_bytes()
    with exclusive_writer(path.parent.parent):
        with pytest.raises(WriterBusy):
            app.reset_search_indexes()
        assert path.read_bytes() == before
    result = app.reset_search_indexes()
    assert result.complete and result.deleted_generations == 1


@pytest.mark.parametrize("stop", ["true", "original_exception"])
def test_reset_interruption_reports_actual_partial_removal_and_allows_explicit_retry(app, monkeypatch, stop):
    workspace = app.create_workspace("Interrupted reset")
    seed(app, workspace, ("Railway original.",))
    completed, _ = finish(app, workspace)
    directory = index_path(app, completed).parent
    database = app.database.read_bytes()
    original_unlink = Path.unlink
    removed = []
    marker = RuntimeError("Original reset observer failure")

    def observe_unlink(self, *args, **kwargs):
        result = original_unlink(self, *args, **kwargs)
        if self.parent == directory:
            removed.append(self.name)
        return result

    def cancelled():
        if removed and stop == "original_exception":
            raise marker
        return bool(removed)

    monkeypatch.setattr(Path, "unlink", observe_unlink)
    with pytest.raises(RuntimeError if stop == "original_exception" else TimeoutError) as caught:
        app.reset_search_indexes(cancelled=cancelled)
    if stop == "original_exception":
        assert caught.value is marker
    assert removed == ["checkpoint.json"]
    assert any("0 generations and 1 known files" in note
               for note in getattr(caught.value, "__notes__", ()))
    assert (directory / "index.sqlite3").is_file() and not (directory / "checkpoint.json").exists()
    assert app.database.read_bytes() == database and app._search_index_integrity == {}
    monkeypatch.setattr(Path, "unlink", original_unlink)
    retry = app.reset_search_indexes()
    assert retry.complete and retry.deleted_generations == retry.deleted_files == 1
    assert not directory.exists()
    rows = app.search_page(workspace, "Railway", mode="thematic")
    assert rows[0].verified and app.copy(workspace, rows[0].ref, rows[0].revision, "quote") == rows[0].quote


def test_reset_confirmation_cannot_move_to_a_same_byte_replaced_library(app, tmp_path):
    workspace = app.create_workspace("Confirmed actual library")
    seed(app, workspace, ("Railway original.",))
    completed, _ = finish(app, workspace)
    info = app.root.stat()
    confirmed = (str(app.root), info.st_dev, info.st_ino)
    copy = tmp_path / "replacement-library"
    old = tmp_path / "previous-library"
    shutil.copytree(app.root, copy)
    app.root.rename(old)
    copy.rename(app.root)
    assert app.root.stat().st_ino != confirmed[2]
    path = index_path(app, completed)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="after index-reset confirmation"):
        app.reset_search_indexes(expected_root=confirmed)
    assert path.read_bytes() == before
    assert (old / path.relative_to(app.root)).read_bytes() == before
    assert app._search_index_integrity == {}


@pytest.mark.parametrize("initial", ["absent", "retired"])
def test_returning_reset_callback_cannot_declare_new_namespace_content_cleared(app, monkeypatch, initial):
    workspace = app.create_workspace("Returning reset observer")
    seed(app, workspace, ("Railway original.",))
    namespace = app.root / "search-index"
    removed, injected = [], []
    if initial == "retired":
        completed, _ = finish(app, workspace)
        directory = index_path(app, completed).parent
        original_rmdir = Path.rmdir

        def observe_rmdir(self, *args, **kwargs):
            result = original_rmdir(self, *args, **kwargs)
            if self == directory:
                removed.append(self)
            return result

        monkeypatch.setattr(Path, "rmdir", observe_rmdir)
    calls = []

    def cancelled():
        calls.append(True)
        ready = (initial == "absent" and len(calls) == 2) or bool(removed)
        if ready and not injected:
            namespace.mkdir(exist_ok=True)
            foreign = namespace / "new-foreign-content"
            foreign.write_bytes(b"Never authorized for removal")
            injected.append(foreign)
        return False

    with pytest.raises(ValueError):
        app.reset_search_indexes(cancelled=cancelled)
    assert len(injected) == 1
    assert injected[0].read_bytes() == b"Never authorized for removal"
    assert app._search_index_integrity == {}
    row = app.search_page(workspace, "Railway", mode="thematic")[0]
    assert row.verified and app.copy(workspace, row.ref, row.revision, "quote") == row.quote


@pytest.mark.parametrize("phase", ["before_final_guard", "after_final_guard"])
def test_reset_callback_cannot_delete_a_replaced_known_file(app, tmp_path, monkeypatch, phase):
    from contextlib import contextmanager

    workspace = app.create_workspace("Reset callback file replacement")
    seed(app, workspace, ("Railway original.",))
    completed, _ = finish(app, workspace)
    checkpoint = index_path(app, completed).parent / "checkpoint.json"
    original = checkpoint.read_bytes()
    replacement = tmp_path / "caller-replacement.json"
    changed = b'{"caller":"new content without reset consent"}\n'
    replacement.write_bytes(changed)
    actual_held = scope_index._held_index
    observed, replaced = [], []
    threshold = 2 if phase == "before_final_guard" else 3

    @contextmanager
    def observe_held(path, **kwargs):
        # Retain the real descriptor, identity/change-time checks and closure.
        # Count only completed observations of this one real selected file.
        with actual_held(path, **kwargs) as value:
            yield value
        if Path(path) == checkpoint:
            observed.append(True)

    def cancelled():
        if len(observed) >= threshold and checkpoint.exists() and not replaced:
            os.replace(replacement, checkpoint)
            replaced.append(True)
        return False

    monkeypatch.setattr(scope_index, "_held_index", observe_held)
    failure = None
    result = None
    try:
        result = app.reset_search_indexes(cancelled=cancelled)
    except ValueError as error:
        failure = error
    assert len(observed) >= threshold
    if replaced:
        assert failure is not None and result is None
        assert checkpoint.read_bytes() == changed and changed != original
        assert (checkpoint.parent / "index.sqlite3").is_file()
    else:
        # After the final observation the fixed operation has no intervening
        # caller callback. Any later callback sees that exact file retired.
        assert phase == "after_final_guard"
        assert failure is None and result.complete
        assert not checkpoint.parent.exists() and replacement.read_bytes() == changed
    assert app._search_index_integrity == {}
    row = app.search_page(workspace, "Railway", mode="thematic")[0]
    assert app.copy(workspace, row.ref, row.revision, "quote") == row.quote


@pytest.mark.parametrize("change", ["membership_revoked", "original_replaced"])
def test_final_returning_observer_keeps_only_passive_snapshot_rows_and_fresh_actions(app, tmp_path, monkeypatch, change):
    workspace = app.create_workspace("Passive snapshot final observer")
    collection = app.create_collection(workspace, "Selected")
    records = seed(app, workspace, ("Railway exact original.",), collection=collection)
    finish(app, workspace, collection=collection)
    actual_search = scope_index.search
    materialized = []

    def observe_completed_search(*args, **kwargs):
        # The complete real index/read/materialization contexts have returned.
        # No invocation count or replacement ranking/result is used.
        result = actual_search(*args, **kwargs)
        materialized.append(result)
        return result

    monkeypatch.setattr(scope_index, "search", observe_completed_search)
    previous = dict(app._selections)
    original_error = RuntimeError("Original final observer failure")
    for action in ("true", "exception"):
        materialized.clear()

        def stopped():
            if not materialized:
                return False
            if action == "exception":
                raise original_error
            return True

        with pytest.raises(RuntimeError if action == "exception" else TimeoutError) as caught:
            app.search_indexed_page(workspace, "Railway", collection=collection, cancelled=stopped)
        if action == "exception":
            assert caught.value is original_error
        assert len(materialized) == 1 and app._selections == previous

    materialized.clear()
    changed = []

    def returning_observer():
        if materialized and not changed:
            if change == "membership_revoked":
                with app.catalog_transaction(workspace) as catalog:
                    assert catalog.remove(collection, records[0][0])
            else:
                original = next(app.assets_dir.glob("*.txt"))
                replacement = tmp_path / "changed-original.txt"
                replacement.write_bytes(b"Changed exact original.")
                os.replace(replacement, original)
            changed.append(True)
        return False

    page = app.search_indexed_page(workspace, "Railway", collection=collection,
                                   cancelled=returning_observer)
    assert changed == [True] and len(materialized) == 1
    assert len(page.results) == 1 and page[0].quote == "Railway exact original."
    # Verification describes the completed read snapshot. It never authorizes
    # a later action against revoked membership or changed retained bytes.
    assert page[0].verified
    with pytest.raises(ValueError):
        app.copy(workspace, page[0].ref, page[0].revision, "quote")
    with pytest.raises(ValueError):
        app.context(workspace, page[0].ref, page[0].revision)
