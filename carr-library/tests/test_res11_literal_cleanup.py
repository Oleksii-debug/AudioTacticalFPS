"""Literal search must preserve primary failures across both owned SQLite connections."""
from hashlib import sha256
import sqlite3

import pytest

from carr_library.search import literal


@pytest.fixture
def scope(tmp_path, monkeypatch):
    connect = sqlite3.connect
    path = tmp_path / 'джерело.sqlite'
    raw = 'Передмова. Straße\t archive. Архів.'
    writer = connect(path)
    writer.execute('CREATE TABLE active_page (id,workspace,edition,revision,asset,ordinal,'
                   'physical,printed,verified,raw,digest)')
    digest = sha256(raw.encode()).hexdigest()
    writer.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', [
        ('p1','w','e1','r1','asset',1,None,'unknown',0,raw,digest),
        ('p2','foreign','e2','r2','other',1,5,'5',1,raw,digest),
    ])
    writer.commit()
    state = dict(opened={}, closed=[], active=None, close_errors={})

    class FaultConnection(sqlite3.Connection):
        def set_progress_handler(self, handler, steps):
            def observed():
                state['active'] = self.label
                try:
                    return handler()
                finally:
                    state['active'] = None
            # Exercise the actual SQLite callback deterministically on tiny fixtures.
            return super().set_progress_handler(observed, 1)

        def close(self):
            state['closed'].append(self.label)
            super().close()
            if self.label in state['close_errors']:
                raise state['close_errors'][self.label]

    def open_connection(database, *args, **kwargs):
        label = 'index' if database == ':memory:' else 'source'
        connection = connect(database, *args, factory=FaultConnection, **kwargs)
        connection.label = label
        state['opened'][label] = connection
        return connection

    monkeypatch.setattr(literal.sqlite3, 'connect', open_connection)
    try:
        yield path, writer, raw, state
    finally:
        writer.close()


@pytest.mark.parametrize('kind', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('label,stage', [('index','native'), ('index','direct'),
                                         ('source','native'), ('source','direct')])
def test_primary_callback_identity(scope, kind, label, stage):
    path, writer, _, state = scope
    primary = kind('original callback failure')
    state['close_errors'][label] = OSError('secondary close failure')
    calls = []

    def cancelled():
        if (stage == 'native' and state['active'] == label or
                stage == 'direct' and label in state['opened'] and state['active'] is None):
            calls.append(label)
            raise primary
        return False

    with pytest.raises(kind) as failure:
        if label == 'index':
            literal.search(writer, 'w', 'archive', cancelled=cancelled)
        else:
            literal.search_file(path, 'w', 'archive', cancelled=cancelled)
    assert failure.value is primary
    assert calls == [label]
    assert state['closed'] == [label]
    assert primary.__notes__
    if stage == 'native':
        assert isinstance(primary.__cause__, sqlite3.OperationalError)
    # Caller-owned connection is never closed by literal.search.
    assert writer.execute('SELECT count(*) FROM active_page').fetchone() == (2,)


def test_nested_cancellation_preserves_original_and_both_cleanup_notes(scope):
    path, _, _, state = scope
    state['close_errors'] = {label: OSError(label) for label in ('source','index')}
    primary = RuntimeError('nested native callback')

    def cancelled():
        if state['active'] == 'index':
            raise primary
        return False

    with pytest.raises(RuntimeError) as failure:
        literal.search_file(path, 'w', 'archive', cancelled=cancelled)
    assert failure.value is primary
    assert isinstance(primary.__cause__, sqlite3.OperationalError)
    assert state['closed'] == ['index','source']
    assert len(primary.__notes__) == 2


@pytest.mark.parametrize('label', ['index','source'])
def test_boolean_cancellation_is_not_replaced_by_close_error(scope, label):
    path, writer, _, state = scope
    state['close_errors'][label] = OSError('close')
    with pytest.raises(TimeoutError, match='literal search cancelled or timed out'):
        if label == 'index':
            literal.search(writer, 'w', 'archive', cancelled=lambda: state['active'] == label)
        else:
            literal.search_file(path, 'w', 'archive', cancelled=lambda: state['active'] == label)
    assert state['closed'] == [label]


@pytest.mark.parametrize('label', ['index','source'])
def test_standalone_cleanup_failure_remains_visible(scope, label):
    path, _, _, state = scope
    error = OSError('standalone close')
    state['close_errors'][label] = error
    with pytest.raises(OSError) as failure:
        literal.search_file(path, 'w', 'archive')
    assert failure.value is error
    assert state['closed'] == ['index','source']


def test_unrelated_native_sql_error_survives_nested_cleanup(scope):
    path, writer, _, state = scope
    writer.execute('DROP TABLE active_page')
    writer.commit()
    state['close_errors'] = {label: OSError(label) for label in ('source','index')}
    with pytest.raises(sqlite3.OperationalError, match='no such table: active_page') as failure:
        literal.search_file(path, 'w', 'archive')
    assert state['closed'] == ['index','source']
    assert len(failure.value.__notes__) == 2


@pytest.mark.parametrize('query,expected', [('STRASSE archive','Straße\t archive'),
                                             ('архів','Архів'), ('absent',None)])
def test_normal_readonly_close_preserves_exact_source_and_scope(scope, query, expected):
    path, _, raw, state = scope
    original = path.read_bytes()
    results = literal.search_file(path, 'w', query)
    assert state['closed'] == ['index','source']
    assert path.read_bytes() == original
    if expected is None:
        assert results == []
    else:
        assert len(results) == 1
        hit = results[0]
        assert hit['raw_quote'] == raw[hit['start']:hit['end']] == expected
        assert (hit['workspace_id'], hit['edition_id'], hit['revision_id']) == ('w','e1','r1')
        assert hit['printed_label'] is None and hit['locator_kind'] == 'logical_segment'
    for connection in state['opened'].values():
        with pytest.raises(sqlite3.ProgrammingError):
            connection.execute('SELECT 1')
