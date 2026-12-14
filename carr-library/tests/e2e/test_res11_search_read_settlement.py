"""Ordinary application reads must settle Stop after the actual SQLite close."""
from contextlib import contextmanager
import sqlite3
from threading import Event

import pytest

import carr_library.application as application
from carr_library.application import LibraryApp


@pytest.mark.parametrize('route', ['search', 'page', 'saved', 'catalog'])
@pytest.mark.parametrize('fault', ['none', 'stop', 'deadline', 'callback'])
def test_public_read_settlement_preserves_completed_state(tmp_path, monkeypatch, route, fault):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Read settlement')
    app.add_text(workspace, 'Source', 'Railway history and archives.')
    hit, = app.search(workspace, 'history')
    topic = app.create_topic(workspace, 'Sources')
    app.save_hit(workspace, topic, hit.ref, hit.revision)
    query = app.save_query(workspace, topic, 'History search', 'history')
    previous, = app.search(workspace, 'archives')

    def execute(library, cancelled=lambda: False):
        if route == 'search':
            return tuple(row.quote for row in library.search(
                workspace, 'history', cancelled=cancelled))
        if route == 'page':
            page = library.search_page(workspace, 'history', cancelled=cancelled)
            return tuple(row.quote for row in page.results)
        if route == 'saved':
            return tuple(row.evidence.anchor.quote for row in library.run_query(
                workspace, topic, query, cancelled=cancelled))
        return library.export_catalog(workspace, cancelled=cancelled)

    expected = execute(app)
    assert expected
    if route != 'catalog':
        assert expected == ('history',)
    before = dict(app._selections)
    state = {'now': 100.0, 'closed': 0}
    stopped = Event()
    failure = RuntimeError('observer settlement failure')
    original = app.read

    @contextmanager
    def read(scope=None, *, budget=None):
        with original(scope, budget=budget) as db:
            yield db
        if budget is not None:
            # Inject the signal only after the actual product read released
            # its real SQLite connection, not during query evaluation.
            with pytest.raises(sqlite3.ProgrammingError, match='closed'):
                db.execute('SELECT 1')
            state['closed'] += 1
            if fault == 'stop':
                stopped.set()
            elif fault == 'deadline':
                state['now'] = 10000.0

    def cancelled():
        if state['closed'] and fault == 'callback':
            raise failure
        return stopped.is_set()

    with monkeypatch.context() as patch:
        patch.setattr(application, 'monotonic', lambda: state['now'])
        patch.setattr(app, 'read', read)
        if fault == 'none':
            assert execute(app, cancelled) == expected
        elif fault == 'callback':
            with pytest.raises(RuntimeError, match='observer settlement failure') as error:
                execute(app, cancelled)
            assert error.value is failure
        else:
            with pytest.raises(TimeoutError, match='cancelled or timed out'):
                execute(app, cancelled)
        assert state['closed'] == 1
        if fault != 'none':
            assert app._selections == before

    # A previous completed selection remains usable. Explicitly reopen the
    # actual persisted library, verify retained evidence and rerun the route.
    assert app.copy(workspace, previous.ref, previous.revision, 'quote') == 'archives'
    assert execute(app) == expected
    reopened = LibraryApp(app.root)
    assert execute(reopened) == expected
    assert reopened.run_query(workspace, topic, query)[0].evidence.anchor.quote == 'history'


def test_primary_read_failure_is_not_replaced_by_success_settlement(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Primary failure')
    primary = ValueError('primary query failure')
    with pytest.raises(ValueError, match='primary query failure') as error:
        with app._search_read(workspace, 60.0, lambda: False) as (db, _):
            assert db.in_transaction
            raise primary
    assert error.value is primary
    with pytest.raises(sqlite3.ProgrammingError, match='closed'):
        db.execute('SELECT 1')
    assert app.workspaces()[0].id == workspace
