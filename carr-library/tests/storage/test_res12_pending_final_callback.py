"""A final Stop probe must not certify a stale pending journal or stage."""
from hashlib import sha256
import os

import pytest

from carr_library import pending_backup as backup


@pytest.mark.parametrize('operation', ['read', 'entry', 'verify_written'])
@pytest.mark.parametrize('fault', ['replace', 'delete', 'rewrite', 'stop', 'none'])
def test_last_callback_precedes_final_admission(tmp_path, operation, fault):
    path = tmp_path / 'record.json'
    original = b'original bytes\n'
    changed = b'modified bytes\n'
    assert len(original) == len(changed)
    path.write_bytes(original)
    expected = {'filename': path.name, 'size_bytes': len(original),
                'sha256': sha256(original).hexdigest()}

    def invoke(cancelled):
        if operation == 'read':
            return backup._read(path, 1024, cancelled=cancelled)
        if operation == 'entry':
            return backup._entry(path, path.name, cancelled)
        return backup._verify_written(path, expected, cancelled)

    calls = []
    def count():
        calls.append(True)
        return False

    result = invoke(count)
    assert result == {'read': original, 'entry': expected, 'verify_written': None}[operation]
    last = len(calls)
    assert last > 1
    calls.clear()
    attempted = []

    def callback():
        calls.append(True)
        if len(calls) != last:
            return False
        attempted.append(fault)
        if fault == 'replace':
            replacement = tmp_path / 'replacement.json'
            replacement.write_bytes(changed)
            replacement.replace(path)
        elif fault == 'delete':
            path.unlink()
        elif fault == 'rewrite':
            # Preserve mtime and size; the protected read must not certify old bytes.
            info = path.stat()
            path.write_bytes(changed)
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        return fault == 'stop'

    if fault == 'none':
        assert invoke(callback) == result
    elif fault == 'stop':
        with pytest.raises(InterruptedError, match='cancelled'):
            invoke(callback)
        assert path.read_bytes() == original
    else:
        with pytest.raises((ValueError, RuntimeError, FileNotFoundError, PermissionError)):
            invoke(callback)
        # Windows may refuse the mutation while the verified reader is held.
        if path.exists():
            assert path.read_bytes() in (original, changed)
        else:
            assert fault == 'delete'
    assert attempted == [fault]
