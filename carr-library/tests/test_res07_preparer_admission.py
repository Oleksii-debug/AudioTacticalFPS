"""Private preparer source admission; only synthetic local files are used."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def preparer():
    path = Path(__file__).resolve().parents[1] / 'scripts' / 'prepare_supplied_asr.py'
    spec = importlib.util.spec_from_file_location('res07_preparer_admission', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('size', [0, 1, 37973, 37974, 37975, 100000])
def test_exact_bounded_source_read(preparer, tmp_path, size):
    path = tmp_path / 'приватний-воркер.py'
    raw = b'x' * size
    path.write_bytes(raw)
    assert preparer._read_source(path) == raw[:preparer.SOURCE_BYTES + 1]
    assert path.read_bytes() == raw


@pytest.mark.parametrize('kind', ['symlink', 'hardlink', 'directory', 'missing'])
def test_nonordinary_source_refused_before_read(preparer, tmp_path, kind):
    original = tmp_path / 'original.py'
    original.write_bytes(b'synthetic')
    path = tmp_path / 'selected.py'
    if kind == 'directory':
        path.mkdir()
    elif kind == 'hardlink':
        os.link(original, path)
    elif kind == 'symlink':
        try:
            path.symlink_to(original)
        except OSError:
            pytest.skip('Symbolic link creation is not permitted on this platform.')
    with pytest.raises(ValueError, match='ordinary'):
        preparer._read_source(path)
    assert original.read_bytes() == b'synthetic'


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='POSIX FIFO test')
def test_fifo_source_does_not_block_waiting_for_writer(preparer, tmp_path):
    path = tmp_path / 'worker.py'
    os.mkfifo(path)
    code = ('import runpy, sys\n'
            'read = runpy.run_path(sys.argv[1])["_read_source"]\n'
            'try: read(sys.argv[2])\n'
            'except ValueError: sys.exit(0)\n'
            'sys.exit(2)\n')
    process = subprocess.run([sys.executable, '-c', code, preparer.__file__, str(path)],
                             timeout=2, capture_output=True)
    assert process.returncode == 0, process.stderr.decode(errors='replace')


@pytest.mark.parametrize('same_bytes', [True, False])
def test_path_replaced_between_admission_and_open(preparer, monkeypatch, tmp_path, same_bytes):
    path = tmp_path / 'source.py'
    replacement = tmp_path / 'replacement.py'
    path.write_bytes(b'AAAA')
    replacement.write_bytes(b'AAAA' if same_bytes else b'BBBB')
    real_open, real_path_open = os.open, Path.open
    changed = False

    def replace_once():
        nonlocal changed
        if not changed:
            os.replace(replacement, path)
            changed = True

    def open_fd(name, *args, **kwargs):
        if Path(name) == path:
            replace_once()
        return real_open(name, *args, **kwargs)

    def open_path(self, *args, **kwargs):
        if self == path:
            replace_once()
        return real_path_open(self, *args, **kwargs)

    monkeypatch.setattr(os, 'open', open_fd)
    monkeypatch.setattr(Path, 'open', open_path)
    with pytest.raises(ValueError, match='changed before reading'):
        preparer._read_source(path)
    assert changed
    assert path.read_bytes() == (b'AAAA' if same_bytes else b'BBBB')


@pytest.mark.parametrize('change', ['replace', 'modify', 'grow', 'truncate'])
def test_mutation_after_admitted_read_is_rejected(preparer, monkeypatch, tmp_path, change):
    path = tmp_path / 'source.py'
    path.write_bytes(b'AAAA')
    replacement = tmp_path / 'replacement.py'
    replacement.write_bytes(b'AAAA')
    real_fdopen, real_path_open = os.fdopen, Path.open
    changed = False

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *exc):
            return self.stream.__exit__(*exc)

        def read(self, size):
            nonlocal changed
            value = self.stream.read(size)
            if not changed:
                changed = True
                if change == 'replace':
                    # Windows may refuse replacement while a reader is open;
                    # this deterministic race test is for the POSIX handle path.
                    os.replace(replacement, path)
                else:
                    with real_path_open(path, 'r+b') as out:
                        if change == 'modify':
                            out.write(b'BBBB')
                        elif change == 'grow':
                            out.seek(0, 2)
                            out.write(b'B')
                        else:
                            out.truncate(1)
            return value

    def fdopen(*args, **kwargs):
        return Reader(real_fdopen(*args, **kwargs))

    def path_open(self, *args, **kwargs):
        stream = real_path_open(self, *args, **kwargs)
        return Reader(stream) if self == path and args == ('rb',) else stream

    if os.name == 'nt':
        pytest.skip('POSIX mutation-during-open fixture; native Windows is separate.')
    monkeypatch.setattr(os, 'fdopen', fdopen)
    monkeypatch.setattr(Path, 'open', path_open)
    with pytest.raises(ValueError, match='changed during reading'):
        preparer._read_source(path)
    assert changed


def test_different_api_ctime_is_not_itself_a_source_mutation(preparer, monkeypatch, tmp_path):
    from types import SimpleNamespace

    path = tmp_path / 'source.py'
    path.write_bytes(b'AAAA')
    original_fstat = os.fstat
    identity = path.stat()

    def fstat(descriptor):
        info = original_fstat(descriptor)
        if (info.st_dev, info.st_ino) != (identity.st_dev, identity.st_ino):
            return info
        result = {key: getattr(info, key) for key in (
            'st_mode', 'st_nlink', 'st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
        result['st_ctime_ns'] += 1000000
        result['st_file_attributes'] = getattr(info, 'st_file_attributes', 0)
        return SimpleNamespace(**result)

    monkeypatch.setattr(os, 'fstat', fstat)
    assert preparer._read_source(path) == b'AAAA'
