"""Actual native writer ownership, with no thread/process transfer shortcut."""
from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import pickle
import subprocess
import sys

import pytest

from carr_library.ingest.writer_guard import (
    WriterBusy, WriterGuardError, _HeldWriter, exclusive_writer, writer_lease)


CHILD = '''
import sys
from carr_library.ingest.writer_guard import exclusive_writer, WriterBusy
try:
    with exclusive_writer(sys.argv[1]):
        pass
except WriterBusy:
    sys.exit(7)
'''


def other_process(root):
    return subprocess.run([sys.executable, '-B', '-c', CHILD, str(root)],
                          capture_output=True, text=True, timeout=10)


def test_borrow_keeps_actual_lock_and_existing_path_contract(tmp_path):
    root = tmp_path / 'Бібліотека with spaces'
    root.mkdir()
    with writer_lease(root) as owner:
        assert owner.root == root.resolve()
        with exclusive_writer(root, owner=owner) as borrowed:
            assert type(borrowed) is type(Path()) and borrowed == root.resolve()
            with exclusive_writer(root, owner=owner) as nested:
                assert nested == borrowed
            with pytest.raises(WriterBusy):
                with exclusive_writer(root):
                    pytest.fail('an independent writer entered the owned lease')
            process = other_process(root)
            assert process.returncode == 7, process.stderr
        owner.check(root)
        assert other_process(root).returncode == 7
    assert other_process(root).returncode == 0
    with exclusive_writer(root) as ordinary:
        assert ordinary == root.resolve()


def test_expired_and_forged_borrows_never_open_a_guard(tmp_path):
    with writer_lease(tmp_path) as expired:
        pass
    for owner in (expired, _HeldWriter(), object(), True):
        with pytest.raises(WriterGuardError):
            with exclusive_writer(tmp_path, owner=owner):
                pytest.fail('invalid writer ownership was accepted')
    with exclusive_writer(tmp_path):
        pass


def test_borrow_is_bound_to_the_exact_library_root(tmp_path):
    first, other = tmp_path / 'first', tmp_path / 'other'
    first.mkdir()
    other.mkdir()
    with writer_lease(first) as owner:
        with pytest.raises(WriterGuardError, match='another library root'):
            with exclusive_writer(other, owner=owner):
                pytest.fail('ownership was retargeted')
        assert not (other / '.carr-ingest-writer.lock').exists()
        owner.check(first)


def test_borrow_cannot_cross_threads_or_be_serialized(tmp_path):
    def foreign_thread(owner):
        with exclusive_writer(tmp_path, owner=owner):
            pytest.fail('another thread borrowed the native owner')

    with writer_lease(tmp_path) as owner:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(foreign_thread, owner)
            with pytest.raises(WriterGuardError, match='process and thread'):
                future.result(timeout=5)
        for encode in (pickle.dumps, copy.copy, copy.deepcopy):
            with pytest.raises(TypeError, match='cannot be serialized or copied'):
                encode(owner)
        owner.check(tmp_path)


def test_exception_in_borrow_does_not_release_outer_owner(tmp_path):
    with writer_lease(tmp_path) as owner:
        with pytest.raises(RuntimeError, match='synthetic'):
            with exclusive_writer(tmp_path, owner=owner):
                raise RuntimeError('synthetic caller failure')
        owner.check(tmp_path)
        assert other_process(tmp_path).returncode == 7
    assert other_process(tmp_path).returncode == 0


@pytest.mark.parametrize('timeout', (True, -1, 31, float('nan'), 10**400))
def test_borrow_preserves_timeout_validation(tmp_path, timeout):
    with writer_lease(tmp_path) as owner:
        with pytest.raises(WriterGuardError, match='timeout'):
            with exclusive_writer(tmp_path, timeout=timeout, owner=owner):
                pytest.fail('invalid timeout was hidden by the borrow')
        owner.check(tmp_path)
