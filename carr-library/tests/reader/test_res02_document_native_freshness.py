"""Portable native-change-time contract; real Windows is separately qualified."""
import pytest
from carr_library.reader import narration_text as reader


@pytest.mark.parametrize('selected,opened,final', [(101, 102, 102), (101, 101, 102)])
def test_native_freshness_drift_is_rejected(tmp_path, monkeypatch, selected, opened, final):
    p = tmp_path / 'book.txt'
    p.write_bytes(b'original')
    monkeypatch.setattr(reader, 'path_change_time', lambda path: selected, raising=False)
    observed = iter((opened, final))
    monkeypatch.setattr(reader, 'stream_change_time', lambda stream: next(observed))
    with pytest.raises(ValueError, match='changed while'):
        reader.read_document(p)
    assert p.read_bytes() == b'original'


@pytest.mark.parametrize('stamp', [None, 101])
def test_stable_native_freshness_preserves_exact_bytes(tmp_path, monkeypatch, stamp):
    p = tmp_path / 'book.txt'
    original = 'За́мок\r\nChapter 12'.encode()
    p.write_bytes(original)
    monkeypatch.setattr(reader, 'path_change_time', lambda path: stamp, raising=False)
    monkeypatch.setattr(reader, 'stream_change_time', lambda stream: stamp)
    assert reader.read_document(p) == original


@pytest.mark.parametrize('transfer_fails', [False, True])
def test_windows_snapshot_handle_share_and_ownership(monkeypatch, transfer_fails):
    """Portable ABI contract, not an actual Windows handle test."""
    import os
    import sys
    from types import SimpleNamespace
    from carr_library import native_file_metadata as native
    calls = []

    def create(*args):
        calls.append(('create', args))
        return 42

    def close(handle):
        calls.append(('close', handle))
        return 1

    def transfer(handle, flags):
        calls.append(('transfer', handle, flags))
        if transfer_fails:
            raise OSError('synthetic CRT transfer failure')
        return 17

    monkeypatch.setattr(native, '_windows_file_api', lambda: (create, None, close))
    monkeypatch.setattr(os, 'O_BINARY', 0x8000, raising=False)
    monkeypatch.setattr(os, 'O_NOINHERIT', 0x80, raising=False)
    monkeypatch.setitem(sys.modules, 'msvcrt', SimpleNamespace(open_osfhandle=transfer))
    if transfer_fails:
        with pytest.raises(OSError, match='synthetic CRT transfer failure'):
            native._open_windows_snapshot_descriptor('book.txt')
    else:
        assert native._open_windows_snapshot_descriptor('book.txt') == 17
    expected = [('create', ('book.txt', 0x80000000, 1, None, 3, 0x00200000, None)),
                ('transfer', 42, os.O_RDONLY | 0x8000 | 0x80)]
    if transfer_fails:
        expected.append(('close', 42))
    assert calls == expected
