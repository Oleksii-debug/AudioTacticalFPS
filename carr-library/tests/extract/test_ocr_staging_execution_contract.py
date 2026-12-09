"""Exercise the two reconciled OCR boundaries together without a model pack."""
from hashlib import sha256
import subprocess
import sys

import pytest
from carr_library.extract import ocr_process


@pytest.mark.parametrize('library', ['Бібліотека А', 'Knižnica B'])
@pytest.mark.parametrize('size', [0, 1, 1048577])
def test_staged_bytes_reach_native_child(tmp_path, library, size):
    root = tmp_path / library
    root.mkdir()
    original = root / 'оригінал.png'
    stage = root / 'input.png'
    data = (b'abc' * (size // 3 + 1))[:size]
    original.write_bytes(data)
    expected = sha256(data).hexdigest()
    assert ocr_process._copy(original, stage, size, lambda: 10, expected) == size
    command = [sys.executable, '-B', '-c',
               'from hashlib import sha256; from pathlib import Path; '
               'print(sha256(Path("input.png").read_bytes()).hexdigest())']
    result = ocr_process._execute(command, root, lambda: 10)
    assert result.stdout.decode().strip() == expected
    assert original.read_bytes() == stage.read_bytes() == data


@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
def test_cancellation_between_staging_and_execution(tmp_path, monkeypatch, signal):
    original = tmp_path / 'оригінал.png'
    stage = tmp_path / 'input.png'
    original.write_bytes(b'original')
    ocr_process._copy(original, stage, 8, lambda: 10)
    stop = signal('cancel between boundaries')

    def remaining():
        raise stop

    def never_launch(*args, **kwargs):
        pytest.fail('cancelled staged job started a native child')

    monkeypatch.setattr(subprocess, 'Popen', never_launch)
    with pytest.raises(signal) as caught:
        ocr_process._execute([sys.executable, '-B', '-c', 'pass'], tmp_path, remaining)
    assert caught.value is stop
    assert original.read_bytes() == stage.read_bytes() == b'original'
