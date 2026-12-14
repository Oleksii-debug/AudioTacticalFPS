"""A transient observer failure must survive native SQLite interruption."""
from contextlib import closing
from hashlib import sha256
import sqlite3

import pytest
from carr_library import application
from carr_library.application import LibraryApp, _SearchBudget
from carr_library.research.query_manager import QueryManager


def _assets(app):
    return {p.relative_to(app.root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in app.assets_dir.rglob('*') if p.is_file()}


@pytest.mark.parametrize('route', ['search', 'page', 'saved', 'catalog'])
@pytest.mark.parametrize('journal', ['DELETE', 'WAL'])
def test_transient_observer_failure_is_not_reported_as_stop(tmp_path, monkeypatch, route, journal):
    root = tmp_path / 'library'
    old = LibraryApp(root)
    workspace = old.create_workspace('Research')
    topic = old.create_topic(workspace, 'Topic')
    old.add_text(workspace, 'Source', 'Railway history and archives.')
    hit, = old.search(workspace, 'history')
    old.save_hit(workspace, topic, hit.ref, hit.revision, 'Retained note')
    query = QueryManager(old, workspace, topic).create('Saved search', 'history')
    evidence = old.evidence(workspace, topic)
    assets = _assets(old)
    app = LibraryApp(root)
    manager = QueryManager(app, workspace, topic)
    with closing(sqlite3.connect(app.database, isolation_level=None)) as db:
        assert db.execute('PRAGMA journal_mode=' + journal).fetchone()[0] == journal.lower()
    previous, = app.search(workspace, 'archives')

    def run(cancelled=lambda: False):
        if route == 'search':
            return tuple(x.quote for x in app.search(workspace, 'history', cancelled=cancelled))
        if route == 'page':
            return tuple(x.quote for x in app.search_page(workspace, 'history', cancelled=cancelled).results)
        if route == 'saved':
            return tuple(x.evidence.anchor.quote for x in manager.run(query, cancelled=cancelled))
        return app.export_catalog(workspace, cancelled=cancelled)

    expected = run()
    assert expected
    previous_selections = dict(app._selections)
    primary = RuntimeError('transient observer failure')
    inside = False
    raised = False
    completed = False
    captured = []
    real = application._schema_signature

    def schema(db):
        nonlocal inside, completed
        captured.append(db)
        inside = True
        try:
            db.execute('WITH RECURSIVE n(v) AS '
                       '(SELECT 1 UNION ALL SELECT v+1 FROM n WHERE v<20000) '
                       'SELECT sum(v) FROM n').fetchone()
            completed = True
        finally:
            inside = False
        return real(db)

    def observer():
        nonlocal raised
        if inside and not raised:
            raised = True
            raise primary
        return False

    with monkeypatch.context() as patch:
        patch.setattr(application, '_schema_signature', schema)
        with pytest.raises(RuntimeError, match='transient observer failure') as error:
            run(observer)
        assert error.value is primary
    assert raised and not completed
    assert len(captured) == 1
    with pytest.raises(sqlite3.ProgrammingError, match='closed'):
        captured[0].execute('SELECT 1')
    assert app._selections == previous_selections
    assert app.copy(workspace, previous.ref, previous.revision, 'quote') == 'archives'
    assert run() == expected
    reopened = LibraryApp(root)
    assert QueryManager(reopened, workspace, topic).get(query.id) == query
    assert reopened.evidence(workspace, topic) == evidence
    assert _assets(reopened) == assets
    with closing(sqlite3.connect(reopened.database)) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_budget_preserves_first_observer_failure_without_reinvocation():
    primary = RuntimeError('transient observer failure')
    calls = []

    def observer():
        calls.append(True)
        if len(calls) == 1:
            raise primary
        return False

    budget = _SearchBudget(60, observer)
    for check in (budget.stopped, budget.check, budget.remaining):
        with pytest.raises(RuntimeError, match='transient observer failure') as error:
            check()
        assert error.value is primary
    assert calls == [True]
