"""Retain primary reader-state write failures through owned stage cleanup."""
from pathlib import Path

import pytest

from carr_library.reader import reading_state as rs


def location(index):
    return rs.ReadingLocation('w', 'book', 'r1', 'logical_segment',
                              index, 'a' * 64, 'b' * 64)


class FailingOutput:
    def __init__(self, stream, write_error, close_error, close_calls):
        self.stream = stream
        self.write_error = write_error
        self.close_error = close_error
        self.close_calls = close_calls

    @property
    def name(self):
        return self.stream.name

    def write(self, raw):
        if self.write_error is not None:
            raise self.write_error
        return self.stream.write(raw)

    def flush(self):
        return self.stream.flush()

    def fileno(self):
        return self.stream.fileno()

    def close(self):
        self.close_calls.append(1)
        self.stream.close()
        if self.close_error is not None:
            raise self.close_error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@pytest.mark.parametrize('action', ['remember', 'bookmark'])
@pytest.mark.parametrize('write_type,close_failure,unlink_failure,stop', [
    (None, False, False, False),
    (OSError, False, False, False),
    (None, True, False, False),
    (None, False, False, True),
    (OSError, True, False, False),
    (KeyboardInterrupt, True, False, False),
    (SystemExit, True, False, False),
    (OSError, False, True, False),
    (OSError, True, True, False),
    (None, False, True, True),
    (None, True, True, False),
])
def test_primary_write_settlement(tmp_path, monkeypatch, action, write_type,
                                  close_failure, unlink_failure, stop):
    root = tmp_path / 'Книжка'
    root.mkdir()
    state = rs.ReadingState(root)
    state.remember(location(1))
    old_bookmark = state.add_bookmark(location(1), 'Попередня')
    original = state.path.read_bytes()
    write_error = write_type('primary write') if write_type else None
    close_error = OSError('secondary close') if close_failure else None
    close_calls = []
    unlink_calls = []
    real_factory = rs.NamedTemporaryFile
    real_unlink = Path.unlink

    def factory(*args, **kwargs):
        return FailingOutput(real_factory(*args, **kwargs), write_error,
                             close_error, close_calls)

    def unlink(path, *args, **kwargs):
        if path.name.startswith('.reading-state-'):
            unlink_calls.append(path)
            if unlink_failure:
                raise OSError('secondary removal')
        return real_unlink(path, *args, **kwargs)

    def cancelled():
        return stop and any(root.glob('.reading-state-*.tmp'))

    def save(guard):
        if action == 'remember':
            state.remember(location(2), cancelled=guard)
        else:
            state.add_bookmark(location(2), 'Нова', cancelled=guard)

    with monkeypatch.context() as patch:
        patch.setattr(rs, 'NamedTemporaryFile', factory)
        patch.setattr(Path, 'unlink', unlink)
        if write_error is not None or close_error is not None or stop:
            expected = type(write_error) if write_error is not None else (
                OSError if close_error is not None else InterruptedError)
            with pytest.raises(expected) as caught:
                save(cancelled)
            if write_error is not None:
                assert caught.value is write_error
            elif close_error is not None:
                assert caught.value is close_error
            notes = getattr(caught.value, '__notes__', ())
            if write_error is not None and close_error is not None:
                assert any('stage close also failed' in note for note in notes)
            if unlink_failure:
                assert any('stage removal also failed' in note for note in notes)
            assert state.path.read_bytes() == original
            assert len(unlink_calls) == 1
        else:
            save(cancelled)
            assert not unlink_calls
        assert close_calls == [1]

    if write_error is not None or close_error is not None or stop:
        stages = list(root.glob('.reading-state-*.tmp'))
        assert len(stages) == int(unlink_failure)
        # Remove only the fixture's known temporary file after the injected
        # removal error has been resolved; an explicit retry must succeed.
        for stage in stages:
            stage.unlink()
        save(lambda: False)

    reopened = rs.ReadingState(root)
    assert old_bookmark in reopened.bookmarks('w', 'book')
    if action == 'remember':
        assert reopened.resume('w', 'book') == location(2)
        assert len(reopened.bookmarks('w', 'book')) == 1
    else:
        assert reopened.resume('w', 'book') == location(1)
        assert {(item.label, item.location.index) for item in reopened.bookmarks('w', 'book')} == {
            ('Попередня', 1), ('Нова', 2)}
    assert not list(root.glob('.reading-state-*.tmp'))


@pytest.mark.parametrize('action', ['remember', 'bookmark'])
@pytest.mark.parametrize('boundary', ['close', 'unlink'])
@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_process_control_during_write_cleanup(tmp_path, monkeypatch, action,
                                              boundary, signal_type):
    root = tmp_path / 'Книжка'
    root.mkdir()
    state = rs.ReadingState(root)
    state.remember(location(1))
    old_bookmark = state.add_bookmark(location(1), 'Попередня')
    original = state.path.read_bytes()
    primary = OSError('primary write')
    signal = signal_type('process control during cleanup')
    closes, removals = [], []
    real_factory = rs.NamedTemporaryFile
    real_unlink = Path.unlink

    def factory(*args, **kwargs):
        return FailingOutput(real_factory(*args, **kwargs), primary,
                             signal if boundary == 'close' else None, closes)

    def unlink(path, *args, **kwargs):
        if path.name.startswith('.reading-state-'):
            removals.append(path)
            result = real_unlink(path, *args, **kwargs)
            if boundary == 'unlink':
                raise signal
            return result
        return real_unlink(path, *args, **kwargs)

    def save():
        if action == 'remember':
            state.remember(location(2))
        else:
            state.add_bookmark(location(2), 'Нова')

    with monkeypatch.context() as patch:
        patch.setattr(rs, 'NamedTemporaryFile', factory)
        patch.setattr(Path, 'unlink', unlink)
        with pytest.raises(signal_type) as caught:
            save()
        assert caught.value is signal
        assert closes == [1]
        assert len(removals) == 1
        assert state.path.read_bytes() == original
        assert not list(root.glob('.reading-state-*.tmp'))

    save()
    reopened = rs.ReadingState(root)
    assert old_bookmark in reopened.bookmarks('w', 'book')
    if action == 'remember':
        assert reopened.resume('w', 'book') == location(2)
        assert len(reopened.bookmarks('w', 'book')) == 1
    else:
        assert reopened.resume('w', 'book') == location(1)
        assert {(item.label, item.location.index) for item in reopened.bookmarks('w', 'book')} == {
            ('Попередня', 1), ('Нова', 2)}
    assert not list(root.glob('.reading-state-*.tmp'))
