"""POSIX topology/fork controls for the current native import barrier."""
import os
from pathlib import Path
import select
import signal

import pytest

from carr_library.ingest.snapshot_guard import import_admission
from carr_library.operations.models import ResourceStateError


@pytest.mark.parametrize('change', ['replace-root', 'replace-leaf', 'link-root'])
def test_real_held_barrier_topology_change_cannot_authorize_snapshot(tmp_path, change):
    root = tmp_path / 'library'
    root.mkdir()
    moved = tmp_path / 'retained-original-directory'
    foreign = tmp_path / 'foreign-directory'
    foreign.mkdir()
    foreign_marker = foreign / 'do-not-touch'
    foreign_marker.write_bytes(b'foreign bytes')
    altered = False
    try:
        with pytest.raises((ValueError, ResourceStateError, FileNotFoundError)):
            with import_admission(root) as check:
                leaf = root / '.import-admission.lock'
                if change == 'replace-root':
                    root.rename(moved)
                    root.mkdir()
                    altered = True
                elif change == 'link-root':
                    root.rename(moved)
                    root.symlink_to(foreign, target_is_directory=True)
                    altered = True
                else:
                    original = leaf.lstat()
                    leaf.rename(root / 'retained-original-lock')
                    leaf.write_bytes(b'')
                    assert leaf.lstat().st_ino != original.st_ino
                check()
                pytest.fail('A real substituted native barrier passed its final identity check.')
        assert foreign_marker.read_bytes() == b'foreign bytes'
    finally:
        if altered:
            if root.is_symlink():
                root.unlink()
            else:
                root.rmdir()
            moved.rename(root)
    with import_admission(root) as check:
        check()


def test_actual_fork_cannot_use_or_release_parent_barrier(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    read_fd, write_fd = os.pipe()
    child = None
    try:
        with import_admission(root) as check:
            child = os.fork()
            if child == 0:
                os.close(read_fd)
                try:
                    with pytest.raises(ValueError, match='owner'):
                        check()
                    with pytest.raises(ValueError, match='already running'):
                        with import_admission(root):
                            raise AssertionError('The child released its parent native barrier.')
                    os.write(write_fd, b'PASS')
                    os._exit(0)
                except BaseException:
                    os.write(write_fd, b'FAIL')
                    os._exit(1)
            os.close(write_fd)
            write_fd = None
            ready, _, _ = select.select([read_fd], [], [], 10)
            assert ready, 'The bounded fork control did not finish.'
            assert os.read(read_fd, 4) == b'PASS'
            pid, status = os.waitpid(child, 0)
            assert pid == child and os.waitstatus_to_exitcode(status) == 0
            child = None
            check()
            with pytest.raises(ValueError, match='already running'):
                with import_admission(root):
                    pytest.fail('A child unlock leaked into the live parent.')
        with import_admission(root):
            pass
    finally:
        os.close(read_fd)
        if write_fd is not None:
            os.close(write_fd)
        if child is not None:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(child, 0)


def test_ancestor_alias_after_admission_refuses_same_root_leaf_and_descriptor(tmp_path):
    ancestor = tmp_path / 'original-parent'
    ancestor.mkdir()
    root = ancestor / 'library'
    root.mkdir()
    moved = tmp_path / 'moved-parent'
    changed = False
    try:
        with pytest.raises((ValueError, ResourceStateError)):
            with import_admission(root) as check:
                root_identity = root.stat().st_dev, root.stat().st_ino
                leaf = root / '.import-admission.lock'
                leaf_identity = leaf.stat().st_dev, leaf.stat().st_ino
                ancestor.rename(moved)
                ancestor.symlink_to(moved, target_is_directory=True)
                changed = True
                assert (root.stat().st_dev, root.stat().st_ino) == root_identity
                assert (leaf.stat().st_dev, leaf.stat().st_ino) == leaf_identity
                check()
                pytest.fail('A new ancestor alias retained old inode authority.')
    finally:
        if changed:
            ancestor.unlink()
            moved.rename(ancestor)
    with import_admission(root) as check:
        check()
