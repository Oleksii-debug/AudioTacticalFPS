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
