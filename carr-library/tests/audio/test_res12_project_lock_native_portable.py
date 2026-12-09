"""Native lock contention must not modify the existing marker before admission."""
import os

import pytest

from carr_library.audio import jobs


@pytest.mark.parametrize('marker', [b'', b'preserve'])
def test_native_contender_cannot_modify_marker(tmp_path, marker):
    lock = tmp_path / '.render.lock'
    lock.write_bytes(marker)
    with lock.open('r+b') as owner:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with pytest.raises(RuntimeError, match='Another render'):
                with jobs.project_lock(tmp_path):
                    pytest.fail('A competing descriptor acquired the project.')
            assert lock.stat().st_size == len(marker)
        finally:
            if os.name == 'nt':
                owner.seek(0)
                msvcrt.locking(owner.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(owner.fileno(), fcntl.LOCK_UN)
    assert lock.read_bytes() == marker
    with jobs.project_lock(tmp_path):
        pass
    assert lock.read_bytes() == (marker or b'0')


@pytest.mark.parametrize('name', ['.render.lock', '.snapshot.lock'])
def test_native_lock_reusable_with_checked_name(tmp_path, name):
    with jobs.project_lock(tmp_path, lock_name=name) as admitted:
        assert admitted == tmp_path.resolve()
    assert (tmp_path / name).read_bytes() == b'0'
    with jobs.project_lock(tmp_path, lock_name=name):
        pass
    assert (tmp_path / name).read_bytes() == b'0'
