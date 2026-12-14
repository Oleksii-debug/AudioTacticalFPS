"""Local metadata source admission; no model, database or native UI needed."""
import os
from pathlib import Path

import pytest

from carr_library.research import bibliography_file as files
from carr_library.citations import bibliography_workbench as workbench
from carr_library.citations import csl


@pytest.mark.parametrize('name,payload', [
    ('Джерела.ris', 'TY  - BOOK\nTI  - Пам’ять\nER  - \n'.encode()),
    ('Výskum.json', '[{"title":"Історія"}]'.encode()),
    ('empty.bib', b''),
])
def test_exact_bytes(tmp_path, name, payload):
    path = tmp_path / name
    path.write_bytes(payload)
    assert files.read_bibliography_file(path) == payload
    assert path.read_bytes() == payload


def test_exact_budget(tmp_path):
    path = tmp_path / 'large.ris'
    data = b'x' * files.MAX_IMPORT_BYTES
    path.write_bytes(data)
    assert files.read_bibliography_file(path) == data


def test_oversize_rejected_before_open(tmp_path, monkeypatch):
    path = tmp_path / 'large.ris'
    with path.open('wb') as stream:
        stream.truncate(files.MAX_IMPORT_BYTES + 1)
    def forbidden(*args, **kwargs):
        pytest.fail('oversize file opened')
    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'open', forbidden)
        with pytest.raises(ValueError, match='8 MiB'):
            files.read_bibliography_file(path)


@pytest.mark.parametrize('raw', ['//server/share/test.ris', r'\\server\share\test.ris',
                                r'\\.\NUL', r'C:relative.ris', 'NUL.ris',
                                'file.ris:stream', 'bad\x00.ris', 'bad\ud800.ris'])
def test_windows_aliases_rejected_before_io(raw, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('unsafe path inspected')
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'lstat', forbidden)
        with pytest.raises(ValueError):
            files.read_bibliography_file(raw)


def test_directory_rejected_before_open(tmp_path, monkeypatch):
    path = tmp_path / 'folder.ris'
    path.mkdir()
    def forbidden(*args, **kwargs):
        pytest.fail('directory opened')
    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'open', forbidden)
        with pytest.raises(ValueError, match='regular local'):
            files.read_bibliography_file(path)


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='POSIX FIFO test')
def test_fifo_rejected_before_open(tmp_path, monkeypatch):
    path = tmp_path / 'pipe.ris'
    os.mkfifo(path)
    def forbidden(*args, **kwargs):
        pytest.fail('FIFO opened')
    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'open', forbidden)
        with pytest.raises(ValueError, match='regular local'):
            files.read_bibliography_file(path)


def test_links_rejected(tmp_path):
    target = tmp_path / 'target'
    target.mkdir()
    original = target / 'source.ris'
    original.write_bytes(b'original')
    alias = tmp_path / 'alias.ris'
    folder = tmp_path / 'alias-folder'
    try:
        alias.symlink_to(original)
        folder.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('symbolic link creation unavailable')
    with pytest.raises(ValueError, match='regular local'):
        files.read_bibliography_file(alias)
    with pytest.raises(ValueError, match='without links'):
        files.read_bibliography_file(folder / original.name)
    assert original.read_bytes() == b'original'


def test_replacement_before_descriptor_open(tmp_path, monkeypatch):
    path = tmp_path / 'source.ris'
    other = tmp_path / 'replacement.ris'
    path.write_bytes(b'first')
    other.write_bytes(b'other')
    actual_open = os.open
    def replace_before_open(requested, flags):
        other.replace(path)
        return actual_open(requested, flags)
    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'open', replace_before_open)
        with pytest.raises(ValueError, match='changed before reading'):
            files.read_bibliography_file(path)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX open-file mutation fixture')
@pytest.mark.parametrize('payload', [b'x', b'longer bytes', b'other'])
def test_mutation_after_admission(tmp_path, monkeypatch, payload):
    path = tmp_path / 'source.json'
    path.write_bytes(b'first')
    initial = files.stream_change_time
    called = False
    def mutate(stream):
        nonlocal called
        if not called:
            called = True
            path.write_bytes(payload)
        return initial(stream)
    monkeypatch.setattr(files, 'stream_change_time', mutate)
    with pytest.raises(ValueError, match='changed while reading'):
        files.read_bibliography_file(path)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX open-file replacement fixture')
def test_path_replaced_after_admission(tmp_path, monkeypatch):
    path = tmp_path / 'source.ris'
    other = tmp_path / 'replacement.ris'
    path.write_bytes(b'first')
    other.write_bytes(b'other')
    initial = files.stream_change_time
    called = False
    def replace(stream):
        nonlocal called
        if not called:
            called = True
            other.replace(path)
        return initial(stream)
    monkeypatch.setattr(files, 'stream_change_time', replace)
    with pytest.raises(ValueError, match='changed while reading'):
        files.read_bibliography_file(path)


def test_native_change_time_contract(tmp_path, monkeypatch):
    path = tmp_path / 'source.ris'
    path.write_bytes(b'first')
    changes = iter((1, 2))
    monkeypatch.setattr(files, 'stream_change_time', lambda stream: next(changes))
    with pytest.raises(ValueError, match='changed while reading'):
        files.read_bibliography_file(path)


def test_custom_style_uses_same_admission(tmp_path, monkeypatch):
    path = tmp_path / 'Стиль.csl'
    data = b'<style/>'
    path.write_bytes(data)
    monkeypatch.setattr(csl, 'load_custom_style', lambda raw: raw)
    assert workbench.load_style_file(path) == data
    with path.open('wb') as stream:
        stream.truncate(csl.MAX_CUSTOM_STYLE_BYTES + 1)
    with pytest.raises(ValueError, match='512 KiB'):
        workbench.load_style_file(path)


@pytest.mark.parametrize('kind', ['stop', 'read', 'keyboard', 'close', 'normal'])
def test_metadata_stream_cleanup_preserves_primary_and_retry(tmp_path, monkeypatch, kind):
    path = tmp_path / 'Джерела Ž.ris'
    raw = 'TY  - BOOK\nTI  - Джерело\nER  - \n'.encode()
    path.write_bytes(raw)
    error = {'stop': InterruptedError('stop'), 'read': OSError('read'),
             'keyboard': KeyboardInterrupt(), 'close': OSError('close'),
             'normal': None}[kind]
    cleanup = error if kind == 'close' else OSError('close')
    state = {'reading': False, 'closes': 0, 'descriptor_closes': 0, 'fd': None}
    real_fdopen, real_close = os.fdopen, os.close

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            state['reading'] = True
            if kind in ('read', 'keyboard'):
                raise error
            return self.stream.read(size)

        def close(self):
            state['closes'] += 1
            self.stream.close()
            if kind != 'normal':
                raise cleanup

    def fdopen(fd, *args, **kwargs):
        state['fd'] = fd
        return Stream(real_fdopen(fd, *args, **kwargs))

    def close(fd):
        if fd == state['fd']:
            state['descriptor_closes'] += 1
        real_close(fd)

    def check():
        if kind == 'stop' and state['reading']:
            raise error

    def run():
        return files.read_local_metadata_file(
            path, max_bytes=1000, label='bibliography', size_message='size',
            check_cancelled=check)

    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'fdopen', fdopen)
        patch.setattr(files.os, 'close', close)
        if error is None:
            assert run() == raw
        else:
            with pytest.raises(type(error)) as got:
                run()
            assert got.value is error
            if kind in ('stop', 'read', 'keyboard'):
                assert any('stream cleanup also failed' in note
                           for note in getattr(error, '__notes__', ()))
        assert state['closes'] == state['descriptor_closes'] == 1

    assert path.read_bytes() == raw
    assert files.read_bibliography_file(path) == raw


@pytest.mark.parametrize('cleanup_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_metadata_descriptor_cleanup_records_secondary_control_failure(tmp_path, monkeypatch,
                                                                 cleanup_type):
    path = tmp_path / 'descriptor-cleanup.ris'
    path.write_bytes(b'first')
    primary = OSError('injected metadata read failure')
    interrupt = cleanup_type('user interrupted descriptor cleanup')
    state = {'fd': None, 'closes': 0}
    real_open, real_close = os.open, os.close

    def open_file(*args, **kwargs):
        state['fd'] = real_open(*args, **kwargs)
        return state['fd']

    def close_file(fd):
        if fd == state['fd']:
            state['closes'] += 1
            real_close(fd)
            raise interrupt
        return real_close(fd)

    def fail_change_time(stream):
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'open', open_file)
        patch.setattr(files.os, 'close', close_file)
        patch.setattr(files, 'stream_change_time', fail_change_time)
        with pytest.raises(OSError) as got:
            files.read_local_metadata_file(
                path, max_bytes=1000, label='bibliography', size_message='size')
        assert got.value is primary
        assert any('descriptor cleanup also failed' in note
                   and cleanup_type.__name__ in note
                   for note in getattr(primary, '__notes__', ()))
        assert state['closes'] == 1
        with pytest.raises(OSError):
            os.fstat(state['fd'])
    assert path.read_bytes() == b'first'
    assert files.read_bibliography_file(path) == b'first'
