import hashlib
import os
from pathlib import Path
import pytest
from carr_library.extract.ocr_process import _copy, OcrRuntimeError

@pytest.mark.parametrize('size', [0, 1, 1048576, 1048579, 3145730])
def test_exact(tmp_path, size):
    source = tmp_path / 'джерело.png'
    target = tmp_path / 'копія.png'
    data = (b'abc' * (size // 3 + 1))[:size]
    source.write_bytes(data)
    assert _copy(source, target, size, lambda: None, hashlib.sha256(data).hexdigest()) == size
    assert target.read_bytes() == source.read_bytes() == data

@pytest.mark.parametrize('size', [0, 1, 1048577])
def test_cancel_before_source_access(tmp_path, monkeypatch, size):
    source = tmp_path / 'source'; target = tmp_path / 'target'
    source.write_bytes(b'a' * size)
    def stop():
        raise InterruptedError('cancel')
    original = Path.open
    def no_open(self, *args, **kwargs):
        if self in (source, target):
            pytest.fail('cancelled operation opened a file')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', no_open)
    with pytest.raises(InterruptedError):
        _copy(source, target, size, stop)
    assert not target.exists()

@pytest.mark.parametrize('size', [1, 1048579])
def test_same_content_replacement(tmp_path, size):
    source = tmp_path / 'source'; target = tmp_path / 'target'
    source.write_bytes(b'x' * size)
    replacement = tmp_path / 'external'; replacement.write_bytes(source.read_bytes())
    replaced = False
    def checkpoint():
        nonlocal replaced
        if not replaced and target.exists() and target.stat().st_size == size:
            os.replace(replacement, target)
            replaced = True
    with pytest.raises(OcrRuntimeError):
        _copy(source, target, size, checkpoint)
    assert replaced and target.read_bytes() == source.read_bytes()

@pytest.mark.parametrize('size', [1, 1048577])
def test_growth_during_copy_verification(tmp_path, monkeypatch, size):
    source = tmp_path / 'source'; target = tmp_path / 'target'
    source.write_bytes(b'a' * size)
    original = Path.open
    observed = []
    class ReadProxy:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *exc): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, n):
            observed.append(n)
            if len(observed) == 1:
                with original(target, 'ab') as extra: extra.write(b'X' * 1024)
            return self.stream.read(n)
    def patched(self, mode='r', *a, **kw):
        stream = original(self, mode, *a, **kw)
        return ReadProxy(stream) if self == target and mode == 'rb' else stream
    monkeypatch.setattr(Path, 'open', patched)
    with pytest.raises(OcrRuntimeError):
        _copy(source, target, size, lambda: None)
    assert sum(observed) == size
    assert not target.exists()

@pytest.mark.parametrize('size', [1, 1048577])
def test_existing_target_preserved(tmp_path, size):
    source = tmp_path / 'source'; target = tmp_path / 'target'
    source.write_bytes(b'a' * size); target.write_bytes(b'original')
    with pytest.raises(FileExistsError): _copy(source, target, size, lambda: None)
    assert target.read_bytes() == b'original'

@pytest.mark.parametrize('size', [1, 1048577])
def test_digest_mismatch(tmp_path, size):
    source = tmp_path / 'source'; target = tmp_path / 'target'
    source.write_bytes(b'a' * size)
    with pytest.raises(OcrRuntimeError): _copy(source, target, size, lambda: None, '0'*64)
    assert not target.exists()
