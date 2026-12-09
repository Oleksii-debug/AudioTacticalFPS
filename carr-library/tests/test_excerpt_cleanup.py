"""Preserve the primary failure when the native excerpt index also fails to close."""
import sqlite3

import pytest

from carr_library.search import presentation


@pytest.fixture
def excerpt_index(monkeypatch):
    connect = sqlite3.connect
    state = {'connections': [], 'inside_progress': False, 'inserted': False,
             'close_error': None}

    class FaultIndex(sqlite3.Connection):
        def set_progress_handler(self, handler, steps):
            def observed():
                state['inside_progress'] = True
                try:
                    return handler()
                finally:
                    state['inside_progress'] = False
            return super().set_progress_handler(observed, steps)

        def execute(self, sql, parameters=()):
            if state.get('sql_failure') and sql.startswith('INSERT INTO source'):
                try:
                    super().execute('SELECT * FROM nonexistent_excerpt_table')
                except sqlite3.DatabaseError as exc:
                    state['sql_error'] = exc
                    raise
            result = super().execute(sql, parameters)
            if sql.startswith('INSERT INTO source'):
                state['inserted'] = True
            return result

        def close(self):
            state['closed'] = state.get('closed', 0) + 1
            super().close()
            if state['close_error'] is not None:
                raise state['close_error']

    def open_index(path):
        assert path == ':memory:'
        index = connect(path, factory=FaultIndex)
        state['connections'].append(index)
        return index

    monkeypatch.setattr(presentation.sqlite3, 'connect', open_index)
    return state


def focus(check):
    raw = 'Unrelated context. ' * 200 + 'railway archive.'
    return raw, presentation._lexical_focus(raw, 0, len(raw), 'railway', 360, check)


@pytest.mark.parametrize('kind', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('stage', ['native-progress', 'direct-check'])
def test_excerpt_preserves_primary_failure(excerpt_index, kind, stage):
    primary = kind('original failure')
    excerpt_index['close_error'] = OSError('secondary close failure')

    def check():
        if (stage == 'native-progress' and excerpt_index['inside_progress'] or
                stage == 'direct-check' and excerpt_index['inserted']
                and not excerpt_index['inside_progress']):
            raise primary

    with pytest.raises(kind) as failure:
        focus(check)
    assert failure.value is primary
    assert excerpt_index['closed'] == 1
    assert any('excerpt' in note for note in primary.__notes__)
    if stage == 'native-progress':
        assert isinstance(primary.__cause__, sqlite3.DatabaseError)
    excerpt_index['close_error'] = None
    raw, (a, b) = focus(lambda: None)
    assert raw[a:b] == 'railway'
    assert excerpt_index['closed'] == 2


def test_excerpt_propagates_standalone_cleanup_failure(excerpt_index):
    close_error = OSError('standalone close failure')
    excerpt_index['close_error'] = close_error
    with pytest.raises(OSError) as failure:
        focus(lambda: None)
    assert failure.value is close_error
    assert excerpt_index['closed'] == 1


def test_excerpt_normal_close_preserves_original_offsets(excerpt_index):
    raw, (a, b) = focus(lambda: None)
    assert a == raw.index('railway') and raw[a:b] == 'railway'
    assert excerpt_index['closed'] == 1
    with pytest.raises(sqlite3.ProgrammingError):
        excerpt_index['connections'][0].execute('SELECT 1')


def test_excerpt_preserves_unrelated_native_sql_error(excerpt_index):
    excerpt_index['sql_failure'] = True
    excerpt_index['close_error'] = OSError('secondary close failure')
    with pytest.raises(sqlite3.OperationalError) as failure:
        focus(lambda: None)
    assert failure.value is excerpt_index['sql_error']
    assert any('excerpt' in note for note in failure.value.__notes__)
    assert excerpt_index['closed'] == 1


@pytest.mark.parametrize('fail_close', [False, True])
def test_excerpt_no_match_still_closes_index(excerpt_index, fail_close):
    raw = 'Unrelated botanical context.'
    close_error = OSError('no-match close failure')
    if fail_close:
        excerpt_index['close_error'] = close_error
        with pytest.raises(OSError) as failure:
            presentation._lexical_focus(raw, 0, len(raw), 'railway', 360, lambda: None)
        assert failure.value is close_error
    else:
        assert presentation._lexical_focus(raw, 0, len(raw), 'railway', 360, lambda: None) is None
    assert excerpt_index['closed'] == 1
