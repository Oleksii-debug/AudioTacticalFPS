"""Preserve original directory-sync and project-lock faults through fd release."""
import errno
import os

import pytest

from carr_library.audio import jobs
from carr_library import library_backup


def inject_descriptor_faults(monkeypatch, path, *, fail_sync=False, fail_close=False):
    """Use a real descriptor; inject errors only for its tracked lifetime."""
    real_open, real_close, real_sync = os.open, os.close, os.fsync
    owned, closed = [], []

    def open_path(candidate, *args, **kwargs):
        fd = real_open(candidate, *args, **kwargs)
        if os.fspath(candidate) == os.fspath(path):
            owned.append(fd)
        return fd

    def close_fd(fd):
        if fd in owned and fd not in closed:
            closed.append(fd)
            real_close(fd)
            if fail_close:
                raise OSError(errno.EIO, "injected secondary descriptor close")
            return
        return real_close(fd)

    def sync_fd(fd):
        if fd in owned and fd not in closed and fail_sync:
            raise OSError(errno.ENOSPC, "injected directory sync")
        return real_sync(fd)

    monkeypatch.setattr(os, "open", open_path)
    monkeypatch.setattr(os, "close", close_fd)
    monkeypatch.setattr(os, "fsync", sync_fd)
    return owned, closed


@pytest.mark.skipif(os.name != "posix", reason="real POSIX directory fsync")
@pytest.mark.parametrize("sync", [jobs._sync_directory, library_backup._sync_directory],
                         ids=["audio", "library"])
@pytest.mark.parametrize("mode", ["dual", "close-only", "success"])
def test_directory_sync_first_fault(tmp_path, monkeypatch, sync, mode):
    owned, closed = inject_descriptor_faults(
        monkeypatch, tmp_path, fail_sync=mode == "dual",
        fail_close=mode != "success")
    if mode == "success":
        sync(tmp_path)
    else:
        with pytest.raises(OSError) as caught:
            sync(tmp_path)
        assert caught.value.errno == (errno.ENOSPC if mode == "dual" else errno.EIO)
        if mode == "dual":
            assert any("close also failed" in note for note in caught.value.__notes__)
    assert len(owned) == 1
    assert closed == owned


@pytest.mark.parametrize("mode", ["disk-full", "stop", "close-only", "success"])
def test_project_lock_first_fault(tmp_path, monkeypatch, mode):
    with monkeypatch.context() as patch:
        owned, closed = inject_descriptor_faults(
            patch, tmp_path / ".render.lock", fail_close=mode != "success")

        def operation():
            with jobs.project_lock(tmp_path):
                if mode == "disk-full":
                    raise OSError(errno.ENOSPC, "injected render disk full")
                if mode == "stop":
                    raise InterruptedError("injected render cancellation")

        if mode == "success":
            operation()
        elif mode == "stop":
            with pytest.raises(InterruptedError, match="injected render cancellation") as caught:
                operation()
            assert any("close also failed" in note for note in caught.value.__notes__)
        else:
            with pytest.raises(OSError) as caught:
                operation()
            assert caught.value.errno == (errno.ENOSPC if mode == "disk-full" else errno.EIO)
            if mode == "disk-full":
                assert any("close also failed" in note for note in caught.value.__notes__)
        assert len(owned) == 1
        assert closed == owned
    # The actual OS descriptor was released; later work can obtain the lock.
    with jobs.project_lock(tmp_path):
        pass
