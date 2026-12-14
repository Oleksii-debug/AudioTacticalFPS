"""Actual persisted notebook service: preserve primary read fault and retry."""
from contextlib import contextmanager
from hashlib import sha256
import sqlite3

import pytest
from carr_library.application import LibraryApp
from carr_library.research import notebook_search as nb


class FaultCursor:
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


class FaultConnection:
    def __init__(self, conn, phase, primary, cleanup, probes):
        self.conn, self.phase = conn, phase
        self.primary, self.cleanup, self.probes = primary, cleanup, probes

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def execute(self, sql, args=()):
        cursor = self.conn.execute(sql, args)
        target = ('SELECT ' + nb._STORED_TOPIC_FIELDS + ' FROM research_topic WHERE workspace=? AND id=?'
                  if self.phase == 'topic' else ' FROM research_evidence_tag e LEFT JOIN research_tag t ')
        if target in sql:
            wrapped = FaultCursor(cursor, self.primary, self.cleanup)
            self.probes.append(wrapped)
            return wrapped
        return cursor


def dump(app):
    with app.read() as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return tuple(db.iterdump())


def make_library(root):
    app = LibraryApp(root)
    workspace = app.create_workspace('Local research')
    foreign = app.create_workspace('Foreign research')
    topic = app.create_topic(workspace, 'Дослідження 📚')
    child = app.create_topic(workspace, 'Citácia', parent=topic)
    other = app.create_topic(foreign, 'Other scope')
    for scope, notebook, title in ((workspace, child, 'Local source'), (foreign, other, 'Foreign source')):
        app.add_text(scope, title, 'exact source phrase', language='en')
        hits = app.search(scope, 'exact source')
        assert len(hits) == 1 and hits[0].verified
        hit = hits[0]
        ident = app.save_hit(scope, notebook, hit.ref, hit.revision, 'Private note')
        app.set_evidence_tags(scope, notebook, ident, ['valid', 'Їжак'])
        if scope == workspace:
            evidence = ident
    return app, workspace, child, evidence


def invoke(app, workspace, topic, evidence, route):
    if route == 'fresh':
        return app.get_notebook_hit(workspace, topic, evidence)
    if route == 'search':
        return app.search_notebook(workspace, 'exact source', include_archived=True)
    if route == 'visible':
        return app.search_notebook(workspace, 'exact source')
    if route == 'tag-only':
        return app.search_notebook(workspace, '', tag='valid')
    raise AssertionError(route)


def check_hit(result, evidence, route):
    if route == 'fresh':
        hit = result
    else:
        assert result.total_matches == result.evidence_scanned == result.topics_scanned == 1
        assert not result.truncated and len(result.hits) == 1
        hit = result.hits[0]
    assert hit.evidence.evidence_id == evidence
    assert hit.evidence.anchor.quote == 'exact source'
    assert hit.evidence.note == 'Private note'
    assert hit.topic_path == ('Дослідження 📚', 'Citácia')
    assert hit.tags == tuple(sorted(('valid', 'Їжак')))
    assert not hit.archived
    return hit


@pytest.mark.parametrize('route', ['fresh', 'search', 'visible', 'tag-only'])
@pytest.mark.parametrize('phase', ['topic', 'tags'])
@pytest.mark.parametrize('failure', [RuntimeError, sqlite3.OperationalError, None],
                         ids=['read-error', 'sqlite-error', 'cleanup-only'])
def test_actual_notebook_read_fault_retry_reopen(tmp_path, monkeypatch, route, phase, failure):
    root = tmp_path / 'library'
    app, workspace, topic, evidence = make_library(root)
    expected = check_hit(invoke(app, workspace, topic, evidence, route), evidence, route)
    before = dump(app)
    original_read = app.read
    primary = failure('primary notebook read') if failure else None
    cleanup = OSError('secondary cursor close')
    probes = []

    @contextmanager
    def fault_read(*args, **kwargs):
        with original_read(*args, **kwargs) as conn:
            yield FaultConnection(conn, phase, primary, cleanup, probes)

    with monkeypatch.context() as mp:
        mp.setattr(app, 'read', fault_read)
        with pytest.raises(BaseException) as caught:
            invoke(app, workspace, topic, evidence, route)
    assert len(probes) == 1 and probes[0].closed == 1
    assert caught.value is (primary if primary is not None else cleanup)
    if primary is not None:
        assert any('Additional topic search cleanup failure' in n for n in caught.value.__notes__)
    assert check_hit(invoke(app, workspace, topic, evidence, route), evidence, route) == expected
    assert dump(app) == before
    reopened = LibraryApp(root)
    assert check_hit(invoke(reopened, workspace, topic, evidence, route), evidence, route) == expected
    assert dump(reopened) == before
