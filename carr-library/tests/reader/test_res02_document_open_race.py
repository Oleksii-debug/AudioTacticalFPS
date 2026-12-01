"""Synthetic local documents: pathname substitution must not block or admit bytes."""
import os
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.reader import narration_text as reader


@pytest.mark.parametrize('content', [b'', b'plain', 'За́мок\r\nNew York 42'.encode(), bytes(range(256))])
@pytest.mark.parametrize('extra', [0, 1, 4096])
def test_exact_regular_document(tmp_path, content, extra):
    p = tmp_path / 'document.txt'
    p.write_bytes(content)
    assert reader.read_document(p, byte_budget=max(1, len(content) + extra)) == content


@pytest.mark.parametrize('budget', [0, -1, True, False, None, 1.5, '8'])
def test_invalid_budget(tmp_path, budget):
    with pytest.raises(ValueError):
        reader.read_document(tmp_path / 'missing', byte_budget=budget)


@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'replacement', 'fifo'])
def test_swap_after_lstat(tmp_path, kind):
    if os.name != 'posix' or (kind == 'fifo' and not hasattr(os, 'mkfifo')):
        pytest.skip('POSIX pathname-race fixture')
    # Use a child with a watchdog so even the unfixed FIFO route cannot hang pytest.
    script = r'''
import os, sys
from pathlib import Path
from carr_library.reader import narration_text as reader
root, kind = Path(sys.argv[1]), sys.argv[2]
p = root / 'selected'; other = root / 'other'; held = root / 'held'
p.write_bytes(b'original'); other.write_bytes(b'forged!!')
real = Path.lstat
swapped = False
def lstat(self):
    global swapped
    info = real(self)
    if self == p and not swapped:
        swapped = True
        p.rename(held)
        if kind == 'symlink': p.symlink_to(other)
        elif kind == 'hardlink': os.link(other, p)
        elif kind == 'replacement': p.write_bytes(b'forged!!')
        elif kind == 'fifo': os.mkfifo(p)
    return info
Path.lstat = lstat
try:
    reader.read_document(p)
except (ValueError, OSError):
    assert swapped
    assert held.read_bytes() == b'original'
    assert other.read_bytes() == b'forged!!'
    sys.exit(0)
sys.exit(9)
'''
    proc = subprocess.run([sys.executable, '-c', script, str(tmp_path), kind],
                          capture_output=True, timeout=3)
    assert proc.returncode == 0, proc.stderr.decode(errors='replace')


@pytest.mark.parametrize('content', [b'a', b'abc', 'За́мок'.encode()])
def test_oversized_document(tmp_path, content):
    p = tmp_path / 'selected'
    p.write_bytes(content * 2)
    with pytest.raises(ValueError, match='budget'):
        reader.read_document(p, byte_budget=len(content))


def test_failed_stream_wrap_closes_descriptor(tmp_path, monkeypatch):
    p = tmp_path / 'selected'
    p.write_bytes(b'original')
    descriptors = []
    def fail(descriptor, *args, **kwargs):
        descriptors.append(descriptor)
        raise MemoryError('synthetic stream allocation failure')
    monkeypatch.setattr(reader.os, 'fdopen', fail)
    with pytest.raises(MemoryError):
        reader.read_document(p)
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
