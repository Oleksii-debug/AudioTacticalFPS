"""Current canonical SQLite parity, genuine publication and rollback controls.

Adapted from the separately qualified index-validation/publication regression
oracles. Canonical full-check frequency and its current publisher remain in use;
this suite introduces no incremental-publication owner.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3

import pytest

from carr_library.application import LibraryApp, _CatalogPublisher
from carr_library.catalog.registration import Registration
from carr_library.storage.revisions import CURRENT_SCHEMA, Page, Storage


ASSET = "a" * 64
RAW = "Needle — точний Cafe\u0301\r\nsource."


def _old_full_difference(db):
    expected = "SELECT id,raw FROM active_page"
    actual = "SELECT id,raw FROM indexed"
    return bool(db.execute(expected + " EXCEPT " + actual).fetchone()
                or db.execute(actual + " EXCEPT " + expected).fetchone())


def _capture_membership_queries(db, validate):
    observed = []
    db.set_trace_callback(observed.append)
    try:
        validate()
    finally:
        db.set_trace_callback(None)
    queries = []
    for sql in observed:
        normalized = " ".join(sql.upper().split())
        if (normalized.startswith("SELECT ") and "INDEXED" in normalized
                and "RAW" in normalized
                and ("NOT EXISTS" in normalized or " EXCEPT " in normalized)):
            queries.append(sql)
    assert queries, "The genuine checker did not execute its index-content validation."
    return queries


def _read_only_parity(db, path, queries, old_difference):
    """Execute actual traced product SELECTs under native query_only."""
    assert not db.in_transaction
    before = sha256(path.read_bytes()).hexdigest()
    changes = db.total_changes
    db.execute("PRAGMA query_only=ON")
    try:
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1
        expected = old_difference()
        actual = any(db.execute(sql).fetchone() is not None for sql in queries)
        assert actual == expected
    finally:
        db.execute("PRAGMA query_only=OFF")
    assert db.total_changes == changes
    assert sha256(path.read_bytes()).hexdigest() == before
    return expected


def _id(db, revision, ordinal=1):
    row = db.execute("SELECT id FROM page WHERE revision=? AND ordinal=?",
                     (revision, ordinal)).fetchone()
    assert row is not None
    return row[0]


def _replace_index(db, identity, raw):
    db.execute("DELETE FROM indexed WHERE id=?", (identity,))
    db.execute("INSERT INTO indexed(id,raw) VALUES(?,?)", (identity, raw))


@contextmanager
def _full_library(path, raw=RAW):
    with closing(Storage(path)) as storage:
        # Same visible edition ID in two workspaces; equal text has distinct IDs.
        storage.publish_revision("alpha", "shared", "old", ASSET, "fixture",
                                 [Page(raw)])
        storage.publish_revision("alpha", "shared", "current", ASSET, "fixture",
                                 [Page(raw), Page("different second page"), Page(raw)])
        storage.publish_revision("beta", "shared", "foreign", ASSET, "fixture",
                                 [Page(raw)])
        queries = _capture_membership_queries(storage.db, storage.check)
        yield storage, queries


@pytest.mark.parametrize("damage", (
    "none", "missing_first", "missing_last", "changed", "swapped",
    "stale_same_text", "foreign_missing", "same_count_historical_substitution",
))
def test_full_index_matches_old_symmetric_difference_with_real_scope_rows(tmp_path, damage):
    path = tmp_path / "full.sqlite"
    with _full_library(path) as (storage, queries):
        db = storage.db
        first, second, last = (_id(db, "current", value) for value in (1, 2, 3))
        old, foreign = _id(db, "old"), _id(db, "foreign")
        with storage.transaction():
            if damage == "missing_first":
                db.execute("DELETE FROM indexed WHERE id=?", (first,))
            elif damage == "missing_last":
                db.execute("DELETE FROM indexed WHERE id=?", (last,))
            elif damage == "changed":
                _replace_index(db, first, RAW + " changed")
            elif damage == "swapped":
                _replace_index(db, first, "different second page")
                _replace_index(db, second, RAW)
            elif damage == "stale_same_text":
                db.execute("INSERT INTO indexed(id,raw) VALUES(?,?)", (old, RAW))
            elif damage == "foreign_missing":
                db.execute("DELETE FROM indexed WHERE id=?", (foreign,))
            elif damage == "same_count_historical_substitution":
                db.execute("DELETE FROM indexed WHERE id=?", (first,))
                db.execute("INSERT INTO indexed(id,raw) VALUES(?,?)", (old, RAW))
        different = _read_only_parity(
            db, path, queries, lambda: _old_full_difference(db))
        assert different is (damage != "none")
        if different:
            with pytest.raises(ValueError, match="^active index content mismatch$"):
                storage.check()
        else:
            storage.check()


@pytest.mark.parametrize("original,replacement", (
    ("Needle", "needle"),
    ("ending", "ending "),
    ("Cafe\u0301", "Café"),
    ("first\r\nsecond", "first\nsecond"),
    ("prefix", "prefix\x00tail"),
    ("123", "123.0"),
    ("Blob text", sqlite3.Binary(b"Blob text")),
))
def test_raw_equality_preserves_exact_bytes_and_storage_class(
        tmp_path, original, replacement):
    path = tmp_path / "raw.sqlite"
    with _full_library(path, original) as (storage, queries):
        identity = _id(storage.db, "current")
        with storage.transaction():
            _replace_index(storage.db, identity, replacement)
        assert _read_only_parity(
            storage.db, path, queries, lambda: _old_full_difference(storage.db))
        with pytest.raises(ValueError, match="^active index content mismatch$"):
            storage.check()


@pytest.mark.parametrize("damage", ("schema", "foreign_key", "raw_digest", "fts"))
def test_full_checker_preserves_earlier_and_later_independent_guards(tmp_path, damage):
    path = tmp_path / "guards.sqlite"
    with _full_library(path) as (storage, _):
        db = storage.db
        if damage == "schema":
            db.execute("DROP TRIGGER indexed_au")
            expected, message = ValueError, "revision storage schema mismatch"
        elif damage == "foreign_key":
            db.execute("PRAGMA foreign_keys=OFF")
            try:
                db.execute("INSERT INTO indexed(id,raw) VALUES(?,?)", (1000000, RAW))
            finally:
                db.execute("PRAGMA foreign_keys=ON")
            expected, message = ValueError, "database integrity failure"
        elif damage == "raw_digest":
            original = db.execute(
                "SELECT sql FROM sqlite_master WHERE name='page_bu'").fetchone()[0]
            with storage.transaction():
                db.execute("DROP TRIGGER page_bu")
                db.execute("UPDATE page SET raw=? WHERE id=?",
                           ("changed authoritative bytes", _id(db, "current")))
                db.execute(original)
            expected, message = ValueError, "raw digest mismatch"
        else:
            db.execute("INSERT INTO page_fts(page_fts) VALUES('delete-all')")
            assert not _old_full_difference(db)
            expected, message = sqlite3.DatabaseError, None
        with pytest.raises(expected) as failure:
            storage.check()
        if message is not None:
            assert str(failure.value) == message


def _native_read_only_plans(db, path, queries, old_sql, old_parameters=()):
    before = sha256(path.read_bytes()).hexdigest()
    changes = db.total_changes
    records = []
    db.execute("PRAGMA query_only=ON")
    try:
        for sql in queries:
            assert db.execute(sql).fetchone() is None
            plan = [tuple(row) for row in db.execute("EXPLAIN QUERY PLAN " + sql)]
            opcodes = [row[1] for row in db.execute("EXPLAIN " + sql)]
            assert not set(opcodes) & {
                "OpenEphemeral", "OpenAutoindex", "SorterOpen", "SorterInsert",
            }, (sql, plan, opcodes)
            records.append(dict(sql_sha256=sha256(sql.encode()).hexdigest(),
                                plan=plan, opcode_count=len(opcodes)))
        old_opcodes = [row[1] for row in db.execute(
            "EXPLAIN " + old_sql, old_parameters)]
        assert "OpenEphemeral" in old_opcodes, old_opcodes
    finally:
        db.execute("PRAGMA query_only=OFF")
    assert db.total_changes == changes
    assert sha256(path.read_bytes()).hexdigest() == before
    return records


def test_native_full_validation_has_no_raw_text_materialization(tmp_path, capsys):
    path = tmp_path / "large.sqlite"
    raw = "A" * (2 * 1024**2) + " — точний Cafe\u0301\r\n"
    with _full_library(path, raw) as (storage, queries):
        assert not _read_only_parity(
            storage.db, path, queries, lambda: _old_full_difference(storage.db))
        records = _native_read_only_plans(
            storage.db, path, queries,
            "SELECT id,raw FROM active_page EXCEPT SELECT id,raw FROM indexed")
    report = json.dumps(dict(schema="carr-canonical-index-parity/1",
        sqlite=sqlite3.sqlite_version, queries=records,
        scope="Actual complete-checker parity and native opcodes; no capacity claim."),
        sort_keys=True)
    assert len(report.encode("utf-8")) <= 16384
    with capsys.disabled():
        print("CARR_CANONICAL_INDEX_PARITY " + report, flush=True)


INSERT = "INSERT INTO indexed(id,raw) VALUES(?,(SELECT raw FROM page WHERE id=?))"
SELECT_REVISION = "SELECT id FROM page WHERE revision=?"
SELECT_ACTIVE = "SELECT id FROM active_page"
TEMP_OPS = {"OpenEphemeral", "OpenAutoindex", "SorterOpen", "SorterInsert"}
SOURCE = (
    "oldtoken — точний Cafe\u0301\r\nfirst.",
    "oldtoken second source.",
    "oldtoken third source.",
    "oldtoken fourth source.",
)


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / "library")
    workspace = app.create_workspace("Actual index publication")
    try:
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA)) as storage:
            yield app, workspace, storage
    finally:
        close_search = getattr(app, "close_search", None)
        if close_search is not None:
            assert close_search()


def _publish(library, identity, *, edition="one", source=SOURCE, extracted=None):
    app, workspace, storage = library
    data = "\f".join(source).encode("utf-8")
    digest = sha256(data).hexdigest()
    app.assets.retain(data, "text/plain", digest)
    record = Registration(
        "work-" + edition, edition,
        dict(sha256=digest, mime="text/plain", size=len(data)),
        "Actual source " + edition, ("Fixture Author",),
    )
    publisher = _CatalogPublisher(storage, record)
    revision = "revision-" + identity
    publisher.publish_revision(
        workspace, edition, revision, digest, "fixture",
        (Page(raw) for raw in (source if extracted is None else extracted)),
    )
    return revision


def _seed(library):
    old = _publish(library, "old")
    foreign = _publish(
        library, "foreign", edition="foreign",
        source=("foreigntoken — retained exact scope.",),
    )
    return old, foreign


def _snapshot(db):
    # Include the genuine FTS shadow tables, catalog metadata and receipts.
    names = [row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    assert names and all(name.replace("_", "").isalnum() for name in names)
    return {
        name: tuple(sorted(
            (tuple(row) for row in db.execute('SELECT * FROM "' + name + '"')),
            key=repr))
        for name in names
    }


def _hits(db, token):
    return tuple(row[0] for row in db.execute(
        "SELECT rowid FROM page_fts WHERE page_fts MATCH ? ORDER BY rowid",
        (token,),
    ))


class _ObservedCursor:
    def __init__(self, actual, after_fetch):
        self.actual = actual
        self.after_fetch = after_fetch
        self.count = 0

    def __iter__(self):
        return self

    def __next__(self):
        row = next(self.actual)
        self.count += 1
        self.after_fetch(self.count)
        return row

    def close(self):
        self.actual.close()


class _ObservedConnection:
    """Forward every actual native call; observe only the two new ID cursors."""
    def __init__(self, actual, *, after_insert=None, after_fetch=None):
        self.actual = actual
        self.after_insert = after_insert
        self.after_fetch = after_fetch
        self.inserts = 0
        self.selected = []

    def __getattr__(self, name):
        return getattr(self.actual, name)

    def execute(self, sql, parameters=()):
        cursor = self.actual.execute(sql, parameters)
        if sql in (SELECT_REVISION, SELECT_ACTIVE):
            self.selected.append(cursor)
            if self.after_fetch is not None:
                return _ObservedCursor(cursor, self.after_fetch)
        if sql == INSERT:
            self.inserts += 1
            if self.after_insert is not None:
                self.after_insert(self.inserts)
        return cursor


def _assert_source_cursors_closed(observed):
    assert observed.selected
    for cursor in observed.selected:
        with pytest.raises(sqlite3.ProgrammingError, match="closed cursor"):
            cursor.fetchone()


def test_more_than_1024_pages_keep_history_scope_fts_and_every_full_check(
        library, monkeypatch):
    _, workspace, storage = library
    source = tuple("oldtoken %d — Cafe\u0301\r\nточні дані." % n for n in range(1027))
    revised = tuple("newtoken %d — exact replacement." % n for n in range(1027))
    calls = []
    real_check = storage._check

    def full_check():
        calls.append(storage.db.total_changes)
        return real_check()

    monkeypatch.setattr(storage, "_check", full_check)
    old = _publish(library, "many-old", source=source)
    foreign = _publish(library, "many-foreign", edition="foreign",
                       source=("foreigntoken — unchanged scope.",))
    current = _publish(library, "many-current", source=source, extracted=revised)
    assert len(calls) == 3
    assert len(_hits(storage.db, "newtoken")) == 1027
    assert not _hits(storage.db, "oldtoken")
    assert len(_hits(storage.db, "foreigntoken")) == 1
    assert storage.get_page(workspace, old, 1027)["raw"] == source[-1]
    assert storage.get_page(workspace, current, 1027)["raw"] == revised[-1]
    assert storage.get_page(workspace, foreign, 1)["raw"].startswith("foreigntoken")
    expected = tuple(tuple(row) for row in storage.db.execute(
        "SELECT id,raw FROM indexed ORDER BY id"))
    storage.rebuild()
    assert len(calls) == 4
    assert tuple(tuple(row) for row in storage.db.execute(
        "SELECT id,raw FROM indexed ORDER BY id")) == expected
    assert len(_hits(storage.db, "newtoken")) == 1027
    assert len(_hits(storage.db, "foreigntoken")) == 1
    assert not _hits(storage.db, "oldtoken")
    storage.check()


@pytest.mark.parametrize("failure", (RuntimeError, KeyboardInterrupt, SystemExit))
def test_third_real_stage_insert_failure_restores_savepoint_and_closes_cursor(
        library, monkeypatch, failure):
    app, workspace, storage = library
    _seed(library)
    native = storage.db
    before = _snapshot(native)

    def fail_after_third(count):
        if count == 3:
            assert native.execute(
                "SELECT count(*) FROM indexed i JOIN page p ON p.id=i.id "
                "WHERE p.revision='stage-rejected'").fetchone()[0] == 3
            with closing(sqlite3.connect(app.database)) as reader:
                assert _snapshot(reader) == before
            raise failure("after third actual index insertion")

    observed = _ObservedConnection(native, after_insert=fail_after_third)
    digest = sha256("\f".join(SOURCE).encode("utf-8")).hexdigest()
    with monkeypatch.context() as change:
        change.setattr(storage, "db", observed)
        with storage.transaction():
            with pytest.raises(failure, match="third actual"):
                storage.stage_revision(
                    workspace, "one", "stage-rejected", digest, "fixture",
                    [Page("newtoken %d" % n) for n in range(5)])
            assert native.in_transaction
            assert observed.inserts == 3
            _assert_source_cursors_closed(observed)
            assert _snapshot(native) == before
            assert _hits(native, "oldtoken") and _hits(native, "foreigntoken")
            assert not _hits(native, "newtoken")
    assert not native.in_transaction
    storage.check()
    assert _publish(library, "after-stage-failure", edition="accepted")


@pytest.mark.parametrize("failure", (RuntimeError, KeyboardInterrupt, SystemExit))
def test_third_real_rebuild_insert_failure_restores_fts_and_closes_cursor(
        library, monkeypatch, failure):
    _, _, storage = library
    _seed(library)
    native = storage.db
    before = _snapshot(native)

    def fail_after_third(count):
        if count == 3:
            assert native.execute("SELECT count(*) FROM indexed").fetchone()[0] == 3
            raise failure("after third actual rebuild insertion")

    observed = _ObservedConnection(native, after_insert=fail_after_third)
    with monkeypatch.context() as change:
        change.setattr(storage, "db", observed)
        with pytest.raises(failure, match="third actual"):
            storage.rebuild()
        assert observed.inserts == 3
        _assert_source_cursors_closed(observed)
        assert not native.in_transaction
        assert _snapshot(native) == before
    storage.check()
    storage.rebuild()
    assert len(_hits(native, "oldtoken")) == len(SOURCE)
    assert len(_hits(native, "foreigntoken")) == 1
    storage.check()


def test_actual_publication_and_rebuild_statement_has_bounded_native_insert_plan(
        library, capsys):
    app, _, storage = library
    actual = set()

    def trace(sql):
        # The authored source is small. New INSERT parameters are IDs only.
        if sql.startswith("INSERT INTO indexed(id,raw) VALUES("):
            actual.add(sql)

    storage.db.set_trace_callback(trace)
    try:
        _publish(library, "plan", source=SOURCE[:3])
        storage.rebuild()
    finally:
        storage.db.set_trace_callback(None)
    assert len(actual) == 3
    before = sha256(app.database.read_bytes()).hexdigest()
    changes = storage.db.total_changes
    rows = tuple(tuple(row) for row in storage.db.execute(
        "SELECT id,raw FROM indexed ORDER BY id"))
    reports = []
    storage.db.execute("PRAGMA query_only=ON")
    try:
        for sql in sorted(actual):
            opcodes = [tuple(row) for row in storage.db.execute("EXPLAIN " + sql)]
            assert 1 <= len(opcodes) <= 1024
            assert not any(row[1] in TEMP_OPS for row in opcodes)
            plan = [tuple(row) for row in storage.db.execute("EXPLAIN QUERY PLAN " + sql)]
            assert len(plan) <= 128
            reports.append(dict(
                sql_sha256=sha256(sql.encode("utf-8")).hexdigest(),
                opcode_count=len(opcodes), query_plan=plan))
        old = [tuple(row) for row in storage.db.execute(
            "EXPLAIN INSERT INTO indexed SELECT id,raw FROM page WHERE revision=?",
            ("revision-plan",))]
        assert any(row[1] == "OpenEphemeral" for row in old)
        assert storage.db.total_changes == changes
        assert tuple(tuple(row) for row in storage.db.execute(
            "SELECT id,raw FROM indexed ORDER BY id")) == rows
        assert sha256(app.database.read_bytes()).hexdigest() == before
    finally:
        storage.db.execute("PRAGMA query_only=OFF")
    assert storage.db.total_changes == changes
    assert sha256(app.database.read_bytes()).hexdigest() == before
    output = json.dumps(dict(
        schema="carr-indexed-streaming-native-plan/1",
        sqlite=sqlite3.sqlite_version,
        statements=reports,
        old_select_has_ephemeral=True,
        scope="Actual finite native plan and live row/rollback tests; no Windows scratch-file attribution or large-capacity claim.",
    ), sort_keys=True)
    assert len(output.encode("utf-8")) <= 16384
    with capsys.disabled():
        print("CARR_INDEXED_STREAMING_PLAN " + output, flush=True)
