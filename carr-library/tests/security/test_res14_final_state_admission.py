"""Exercise the shared state publication boundary, not a native Windows claim."""
import os

import pytest
from carr_library.security import _files as files


@pytest.mark.parametrize('mutation', ['rewrite', 'replace', 'remove'])
@pytest.mark.skipif(os.name != 'posix', reason='POSIX final-admission mutation fixture')
def test_stage_is_rechecked_after_destination_admission(tmp_path, monkeypatch, mutation):
    destination = tmp_path / 'state.json'
    destination.write_bytes(b'old')
    real = files._destination_stamp
    calls = 0
    def stamp(path):
        nonlocal calls
        result = real(path)
        calls += 1
        if calls == 2:
            stage, = tmp_path.glob('.trust-*')
            if mutation == 'rewrite':
                before = stage.stat()
                stage.write_bytes(b'bad')
                os.utime(stage, ns=(before.st_atime_ns, before.st_mtime_ns))
            elif mutation == 'replace':
                stage.rename(tmp_path / 'original-stage')
                stage.write_bytes(b'bad')
            else:
                stage.unlink()
        return result
    monkeypatch.setattr(files, '_destination_stamp', stamp)
    with pytest.raises((files.TrustError, FileNotFoundError)):
        files.atomic_write(destination, b'new')
    assert calls == 2
    assert destination.read_bytes() == b'old'
    if mutation == 'replace':
        stage, = tmp_path.glob('.trust-*')
        assert stage.read_bytes() == b'bad'
    else:
        assert not list(tmp_path.glob('.trust-*'))


def test_postcommit_cleanup_does_not_inspect_the_staging_name(tmp_path, monkeypatch):
    destination = tmp_path / 'state.json'
    destination.write_bytes(b'old')
    real = os.lstat
    committed = False
    def sync(path):
        nonlocal committed
        committed = True
        assert destination.read_bytes() == b'new'
    def lstat(path, *args, **kwargs):
        if committed and str(path).startswith(str(tmp_path / '.trust-')):
            raise PermissionError('synthetic postcommit staging access failure')
        return real(path, *args, **kwargs)
    monkeypatch.setattr(files, 'sync_directory', sync)
    monkeypatch.setattr(files.os, 'lstat', lstat)
    files.atomic_write(destination, b'new')
    assert committed and destination.read_bytes() == b'new'
