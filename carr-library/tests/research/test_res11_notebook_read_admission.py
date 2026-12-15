"""Bounded SQLite research metadata reads; only synthetic sources and tags."""
import sqlite3

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, resolve_span
from carr_library.research.anchored_export import SavedEvidence
from carr_library.research import notebook_search as nb
from carr_library.research.topic_tree import TopicTree


class Store:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''PRAGMA foreign_keys=ON;
          CREATE TABLE research_topic(workspace,id,parent,name,position,archived,PRIMARY KEY(workspace,id));
          CREATE TABLE research_evidence(workspace,topic,id,payload,note,PRIMARY KEY(workspace,topic,id));
          CREATE TABLE research_tag(workspace,id,name,PRIMARY KEY(workspace,id));
          CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
          BEGIN IMMEDIATE;''')
        self.workspace = 'a'
        self.tree = TopicTree(self.db, 'a')
        self.rows, self.pages, self.reads = {}, {}, []
        for workspace in ('a', 'b'):
            tree = TopicTree(self.db, workspace)
            tree.create('root', 'Дослідження 📚')
            tree.create('child', 'Citácia', parent='root')
        self.add('root', 'item')
        self.add('child', 'child-item')
        self.add('root', 'item', workspace='b')
        self.tag('root', 'item', 'ok', 'valid')

    def add(self, topic, evidence, *, workspace='a', raw='exact source', note='note exact'):
        ident = Identity(workspace, evidence, 'a' * 64, 'old')
        loc = Locator('physical_page', 1)
        self.pages[ident, loc] = raw
        anchor = make_anchor(ident, loc, raw, 0, len(raw), Metadata('Author', 'Title'), text_verified=True)
        self.rows[workspace, topic, evidence] = SavedEvidence(topic, evidence, anchor, note)
        self.db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?)', (workspace, topic, evidence, 'payload', note))

    def tag(self, topic, evidence, identity, name, *, workspace='a'):
        self.db.execute('INSERT INTO research_tag VALUES(?,?,?)', (workspace, identity, name))
        self.db.execute('INSERT INTO research_evidence_tag VALUES(?,?,?,?)', (workspace, topic, evidence, identity))

    def get_saved(self, topic, evidence, *, cancelled):
        self.reads.append((topic, evidence))
        if cancelled():
            raise TimeoutError('cancelled')
        row = self.rows[self.workspace, topic, evidence]
        resolve_span(row.anchors, lambda ident, loc: (ident, loc, self.pages[ident, loc], True))
        return row

    def guard(self, invalid):
        # Fail before a Python validator sees the rejected SQLite value.
        def bounded(cursor, row):
            if cursor.description[0][0] == 'count(*)':
                return row
            if any(type(x) is type(invalid) and x == invalid for x in row):
                raise AssertionError('inadmissible SQLite value crossed Python boundary')
            return row
        self.db.row_factory = bounded


@pytest.fixture
def store():
    s = Store()
    try:
        yield s
    finally:
        s.db.close()


def corruptions(n):
    return [pytest.param('x' * (n + 1), id='char-over'),
            pytest.param('ї' * (n + 1), id='cyrillic-over'),
            pytest.param('🙂' * (n + 1), id='utf8-over'),
            pytest.param('x' * 1_000_000, id='megabyte-text'),
            pytest.param(b'x' * 1_000_000, id='megabyte-blob'),
            pytest.param(b'bytes', id='blob'), pytest.param(123456789, id='integer'),
            pytest.param(1.25, id='real'), pytest.param('x\x00y', id='nul')]


def invoke(s, route, topic='root', evidence='item'):
    if route == 'fresh':
        return nb.get_notebook_hit(s, 'a', topic, evidence, include_archived=True)
    if route == 'search':
        return nb.search_notebook(s, 'a', 'exact', include_archived=True)
    if route == 'visible':
        return nb.search_notebook(s, 'a', 'exact')
    if route == 'tag-only':
        return nb.search_notebook(s, 'a', '', tag='valid', include_archived=True)
    if route == 'tag-phrase':
        return nb.search_notebook(s, 'a', 'exact', tag='valid', include_archived=True)
    if route == 'list-all':
        return s.tree.list_topics(include_archived=True)
    if route == 'list-visible':
        return s.tree.list_topics()
    raise AssertionError(route)


@pytest.mark.parametrize('bad', corruptions(512))
@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only', 'tag-phrase', 'list-all', 'list-visible'])
def test_topic_name_rejected_before_transfer(store, bad, route):
    store.db.execute("UPDATE research_topic SET name=? WHERE workspace='a' AND id='root'", (bad,))
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('bad', corruptions(256))
@pytest.mark.parametrize('route', ['fresh', 'search', 'tag-only', 'tag-phrase', 'list-all'])
def test_invalid_nonnull_parent_never_becomes_root(store, bad, route):
    store.db.execute("UPDATE research_topic SET parent=? WHERE workspace='a' AND id='root'", (bad,))
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('bad', corruptions(512))
@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only', 'tag-phrase'])
def test_tag_name_rejected_before_transfer(store, bad, route):
    store.tag('root', 'item', 'damaged', bad)
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('bad', corruptions(256))
@pytest.mark.parametrize('field', ['id', 'topic'])
def test_search_identity_rejected_before_store_read(store, bad, field):
    store.db.execute(f"UPDATE research_evidence SET {field}=? WHERE workspace='a' AND id='item'", (bad,))
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, 'search')
    assert all(type(v) is str and 0 < len(v) <= 256 and '\x00' not in v for pair in store.reads for v in pair)


@pytest.mark.parametrize('bad', [pytest.param('x' * 1_000_000, id='megabyte-text'),
    pytest.param(b'x' * 1_000_000, id='megabyte-blob'), pytest.param(1.25, id='real'),
    pytest.param(-1, id='negative'), pytest.param(2**31, id='integer-over')])
@pytest.mark.parametrize('route', ['fresh', 'search', 'list-all', 'list-visible'])
def test_invalid_topic_position_rejected_before_transfer(store, bad, route):
    store.db.execute("UPDATE research_topic SET position=? WHERE workspace='a' AND id='root'", (bad,))
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('bad', [pytest.param('x' * 1_000_000, id='megabyte-text'),
    pytest.param(b'x' * 1_000_000, id='megabyte-blob'), pytest.param(1.25, id='real'),
    pytest.param(-1, id='negative'), pytest.param(2, id='integer-over')])
@pytest.mark.parametrize('route', ['fresh', 'search', 'list-all'])
def test_invalid_topic_archive_rejected_before_transfer(store, bad, route):
    store.db.execute("UPDATE research_topic SET archived=? WHERE workspace='a' AND id='root'", (bad,))
    store.guard(bad)
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only', 'tag-phrase'])
@pytest.mark.parametrize('foreign_only', [False, True])
def test_dangling_or_foreign_tag_not_silently_omitted(store, route, foreign_only):
    store.db.execute("INSERT INTO research_evidence_tag VALUES('a','root','item','missing')")
    if foreign_only:
        store.db.execute("INSERT INTO research_tag VALUES('b','missing','secret')")
    with pytest.raises(ValueError):
        invoke(store, route)


@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only', 'tag-phrase'])
@pytest.mark.parametrize('text', ['a' * 512, 'ї' * 512, '🙂' * 512], ids=['ascii', 'cyrillic', 'emoji'])
def test_valid_multibyte_name_and_tags_preserve_content(store, route, text):
    store.db.execute("UPDATE research_topic SET name=? WHERE workspace='a' AND id='root'", (text,))
    store.tag('root', 'item', 'limit', text)
    store.tag('root', 'item', 'z', 'z')
    store.tag('root', 'item', 'uk', 'Їжак')
    store.tag('root', 'item', 'foreign', 'secret', workspace='b')
    # Invalid names outside the selected workspace must not block the valid one.
    store.db.execute("UPDATE research_topic SET name=zeroblob(1000000) WHERE workspace='b'")
    result = invoke(store, route)
    hit = result if route == 'fresh' else next(h for h in result.hits if h.evidence.evidence_id == 'item')
    assert hit.topic_path == (text,)
    assert hit.tags == tuple(sorted(('valid', text, 'z', 'Їжак')))
    assert hit.evidence.anchor.quote == 'exact source'
    assert hit.evidence.anchor.identity.revision == 'old'
    assert not hit.archived


@pytest.mark.parametrize('text', ['a' * 256, 'ї' * 256, '🙂' * 256], ids=['ascii', 'cyrillic', 'emoji'])
def test_valid_multibyte_ids_and_order(store, text):
    store.tree.create(text, 'Large id')
    store.tree.create('leaf', 'Child', parent=text, position=2**31 - 1)
    store.add('leaf', text)
    topics = store.tree.list_topics()
    assert next(t for t in topics if t.id == 'leaf').parent == text
    assert next(t for t in topics if t.id == 'leaf').position == 2**31 - 1
    hit = nb.get_notebook_hit(store, 'a', 'leaf', text)
    assert hit.topic_path == ('Large id', 'Child')
    assert hit.evidence.evidence_id == text


@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only', 'tag-phrase'])
@pytest.mark.parametrize('total', [100, 101])
def test_tag_count_boundary(store, route, total):
    for i in range(total - 1):
        store.tag('root', 'item', f't{i}', f'Tag {i}')
    if total > 100:
        with pytest.raises(ValueError, match='budget'):
            invoke(store, route)
    else:
        result = invoke(store, route)
        hit = result if route == 'fresh' else next(h for h in result.hits if h.evidence.evidence_id == 'item')
        assert len(hit.tags) == total and hit.tags == tuple(sorted(hit.tags))


def test_over_budget_preflight_does_not_scan_unbounded_rows(store, monkeypatch):
    monkeypatch.setattr(nb, 'MAX_ROWS', 3)
    store.db.executemany("INSERT INTO research_evidence VALUES('a','root',?,'p','n')",
                        [(f'bulk-{i}',) for i in range(10000)])
    steps = 0
    def interrupt():
        nonlocal steps
        steps += 10
        return steps > 2000
    store.db.set_progress_handler(interrupt, 10)
    try:
        with pytest.raises(ValueError, match='budget'):
            invoke(store, 'search')
    finally:
        store.db.set_progress_handler(None, 0)
    assert steps < 2000 and not store.reads


def test_exact_counts_fields_and_archived_scope(store):
    store.tree.archive('child')
    result = nb.search_notebook(store, 'a', 'exact', limit=1, include_archived=True)
    assert (result.total_matches, result.evidence_scanned, result.topics_scanned, result.truncated) == (2, 2, 2, True)
    result = nb.search_notebook(store, 'a', 'exact', field='note')
    assert (result.total_matches, result.evidence_scanned, result.topics_scanned, result.truncated) == (1, 1, 1, False)
    assert result.hits[0].matched_fields == ('note',)
    assert result.hits[0].evidence.anchor.quote == 'exact source'
    result = nb.search_notebook(store, 'a', 'exact source note', include_archived=True)
    assert not result.hits


def test_cancelled_ready_stops_before_query(store, monkeypatch):
    ready = store.tree._ready
    stopped = [False]
    queries = []
    store.db.set_trace_callback(queries.append)
    def stop_after_ready():
        ready()
        stopped[0] = True
    monkeypatch.setattr(store.tree, '_ready', stop_after_ready)
    with pytest.raises(TimeoutError):
        nb.search_notebook(store, 'a', 'exact', cancelled=lambda: stopped[0])
    assert not any('research_evidence' in q for q in queries) and not store.reads


class CursorProbe:
    def __init__(self, cursor):
        self.cursor = cursor
        self.closed = False
    def __getattr__(self, key):
        return getattr(self.cursor, key)
    def __iter__(self):
        return iter(self.cursor)
    def close(self):
        self.closed = True
        self.cursor.close()


class ConnectionProbe:
    def __init__(self, conn):
        self.conn = conn
        self.source = None
    def __getattr__(self, key):
        return getattr(self.conn, key)
    def execute(self, sql, args=()):
        cursor = self.conn.execute(sql, args)
        if 'FROM research_evidence e' in sql and 'ORDER BY e.topic,e.id' in sql:
            self.source = CursorProbe(cursor)
            return self.source
        return cursor


def test_index_open_failure_closes_source_cursor(store, monkeypatch):
    store.db = ConnectionProbe(store.db)
    def fail(*args, **kwargs):
        raise OSError('synthetic index open failure')
    monkeypatch.setattr(nb.sqlite3, 'connect', fail)
    with pytest.raises(OSError, match='index open'):
        nb.search_notebook(store, 'a', 'exact')
    assert store.db.source is not None and store.db.source.closed


class InnerReadFaultCursor:
    """Close the real cursor exactly once, then simulate a secondary fault."""
    def __init__(self, cursor, primary, cleanup):
        self.cursor, self.primary, self.cleanup = cursor, primary, cleanup
        self.closed = 0

    def fetchone(self):
        row = self.cursor.fetchone()
        if self.primary is not None:
            raise self.primary
        return row

    def __iter__(self):
        rows = iter(self.cursor)
        if self.primary is not None:
            next(rows, None)
            raise self.primary
        yield from rows

    def close(self):
        self.closed += 1
        self.cursor.close()
        if self.cleanup is not None:
            raise self.cleanup


class InnerReadFaultConnection:
    def __init__(self, conn, phase, primary, cleanup):
        self.conn, self.phase = conn, phase
        self.primary, self.cleanup = primary, cleanup
        self.probes = []

    def __getattr__(self, key):
        return getattr(self.conn, key)

    def execute(self, sql, args=()):
        cursor = self.conn.execute(sql, args)
        target = ('FROM research_topic WHERE workspace=? AND id=?'
                  if self.phase == 'topic' else
                  'FROM research_evidence_tag e LEFT JOIN research_tag t')
        if target in sql:
            probe = InnerReadFaultCursor(cursor, self.primary, self.cleanup)
            self.probes.append(probe)
            return probe
        return cursor


@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only'])
@pytest.mark.parametrize('phase', ['topic', 'tags'])
@pytest.mark.parametrize('failure', [None, RuntimeError, KeyboardInterrupt,
                                     sqlite3.OperationalError, TimeoutError],
                         ids=['cleanup-only', 'read-error', 'interrupt',
                              'native-sql-error', 'timeout'])
def test_inner_cursor_preserves_primary_failure_and_retry(store, route, phase, failure):
    original = store.db
    before = tuple(original.iterdump())
    changes = original.total_changes
    primary = failure('primary notebook read') if failure is not None else None
    cleanup = OSError('secondary cursor close')
    wrapped = InnerReadFaultConnection(original, phase, primary, cleanup)
    store.db = wrapped
    with pytest.raises(BaseException) as caught:
        invoke(store, route)
    assert len(wrapped.probes) == 1 and wrapped.probes[0].closed == 1
    assert caught.value is (primary if primary is not None else cleanup)
    if primary is not None:
        assert len(caught.value.__notes__) == 1
    # Successful retry through the same ordinary service; no stale result,
    # persisted change, or duplicate close from the rejected attempt.
    wrapped.primary = wrapped.cleanup = None
    result = invoke(store, route)
    hit = (result if route == 'fresh' else
           next(h for h in result.hits if h.evidence.evidence_id == 'item'))
    assert hit.evidence.anchor.quote == 'exact source'
    assert hit.topic_path == ('Дослідження 📚',)
    assert hit.tags == ('valid',)
    assert all(probe.closed == 1 for probe in wrapped.probes)
    assert original.total_changes == changes
    assert tuple(original.iterdump()) == before
