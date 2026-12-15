"""Late Stop probes cannot approve stale Studio snapshot metadata."""
import hashlib
import os

import pytest

from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled


RAW = b'{"revision": 1}'
CHANGED = b'{"revision": 2}'


@pytest.mark.parametrize('probe', [6, 7])
@pytest.mark.parametrize('mutation', ['replace', 'delete', 'rewrite', 'hardlink'])
def test_late_metadata_mutation(tmp_path, probe, mutation):
    path = tmp_path / 'project.json'
    path.write_bytes(RAW)
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        if calls == probe:
            if mutation == 'replace':
                replacement = tmp_path / 'replacement.json'
                replacement.write_bytes(CHANGED)
                replacement.replace(path)
            elif mutation == 'delete':
                path.unlink()
            elif mutation == 'rewrite':
                before = path.stat()
                path.write_bytes(CHANGED)
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            else:
                os.link(path, tmp_path / 'alias.json')
        return False

    with pytest.raises((ValueError, RuntimeError, FileNotFoundError, PermissionError)):
        backup._read_admitted_json(path, expected_sha256=hashlib.sha256(RAW).hexdigest(),
                                   cancelled=cancelled)
    assert calls == probe or calls == probe + 1


@pytest.mark.parametrize('probe', [5, 6, 7])
def test_late_metadata_stop(tmp_path, probe):
    path = tmp_path / 'project.json'
    path.write_bytes(RAW)
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls == probe

    with pytest.raises(RenderCancelled):
        backup._read_admitted_json(path, cancelled=cancelled)
    assert calls == probe
    assert path.read_bytes() == RAW


def test_unchanged_metadata(tmp_path):
    path = tmp_path / 'project.json'
    path.write_bytes(RAW)
    expected = hashlib.sha256(RAW).hexdigest()
    assert backup._read_admitted_json(path, expected_sha256=expected) == ({'revision': 1}, expected)


def test_wrong_metadata_digest(tmp_path):
    path = tmp_path / 'project.json'
    path.write_bytes(RAW)
    with pytest.raises(ValueError, match='manifest checksum'):
        backup._read_admitted_json(path, expected_sha256='0' * 64)
