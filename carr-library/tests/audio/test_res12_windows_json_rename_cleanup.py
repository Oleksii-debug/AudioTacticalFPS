"""Native JSON rename must keep the original failure across both descriptor closes."""
import ctypes
import errno
import os
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs


class _Proxy:
    def __init__(self, base, **overrides):
        self.base = base
        self.__dict__.update(overrides)

    def __getattr__(self, name):
        return getattr(self.base, name)


@pytest.mark.parametrize('case', [
    'directory-changed', 'source-open', 'source-open-cancel', 'source-changed',
    'guard-io', 'guard-cancel', 'rename-error', 'fallback-cancel',
    'success-both', 'success-directory', 'success-source', 'success',
])
def test_native_json_rename_descriptor_cleanup(tmp_path, monkeypatch, case):
    source, destination = tmp_path / 'stage.json', tmp_path / 'checkpoint.json'
    source.write_bytes(b'{"new":true}')
    destination.write_bytes(b'{"old":true}')
    source_identity = jobs._replacement_identity(source.stat())
    directory_info = tmp_path.stat()
    directory_identity = (directory_info.st_dev, directory_info.st_ino)
    if case == 'directory-changed':
        directory_identity = (-1, -1)
    if case == 'source-changed':
        source_identity = ()
    primary = (KeyboardInterrupt('stop before publication') if case.endswith('cancel')
               else OSError(errno.ENOSPC, 'primary publication failure'))
    close_errors = {True: OSError(errno.EIO, 'directory close failed'),
                    False: OSError(errno.EBADF, 'source close failed')}
    fail_close = ({True, False} if case not in ('success', 'success-directory', 'success-source')
                  else {'success': set(), 'success-directory': {True}, 'success-source': {False}}[case])
    opened, closed, calls = {}, [], []
    original_descriptor = jobs._windows_descriptor

    def open_descriptor(path, access, *, directory=False, share=0x7):
        assert (access, share) == ((0xA0, 0x3) if directory else (0x80010000, 0x7))
        if not directory and case.startswith('source-open'):
            raise primary
        if os.name == 'nt':
            fd = original_descriptor(path, access, directory=directory, share=share)
        else:
            fd = os.open(path, os.O_RDONLY | (os.O_DIRECTORY if directory else 0))
        assert fd not in opened
        opened[fd] = directory
        return fd

    def close_descriptor(fd):
        assert fd in opened and fd not in closed
        closed.append(fd)
        os.close(fd)
        if opened[fd] in fail_close:
            raise close_errors[opened[fd]]

    def unchanged():
        calls.append('guard')
        if case in ('guard-io', 'guard-cancel') or (case == 'fallback-cancel' and calls.count('guard') == 2):
            raise primary

    def rename(handle, kind, request, size):
        calls.append('rename')
        assert kind == 22 and size > 0
        if case in ('rename-error', 'fallback-cancel'):
            return False
        os.replace(source, destination)
        return True

    # Simulate only the native rename result on POSIX and explicit negative
    # return codes on Windows. Ordinary Windows success uses the real Win32 API.
    if os.name != 'nt':
        monkeypatch.setitem(sys.modules, 'msvcrt', SimpleNamespace(get_osfhandle=lambda fd: fd))
    if os.name != 'nt' or case in ('rename-error', 'fallback-cancel'):
        monkeypatch.setattr(jobs, 'ctypes', _Proxy(
            ctypes, WinDLL=lambda *args, **kwargs: SimpleNamespace(SetFileInformationByHandle=rename),
            get_last_error=lambda: 50 if case == 'fallback-cancel' else 5,
            WinError=lambda error: primary))
    monkeypatch.setattr(jobs, '_windows_descriptor', open_descriptor)
    monkeypatch.setattr(jobs, 'os', _Proxy(os, close=close_descriptor))
    try:
        if case == 'success':
            jobs._replace_json_windows(source, destination, source_identity, directory_identity, unchanged)
        else:
            expected = (ValueError if case in ('directory-changed', 'source-changed')
                        else type(primary) if not case.startswith('success') else OSError)
            with pytest.raises(expected) as caught:
                jobs._replace_json_windows(source, destination, source_identity, directory_identity, unchanged)
            error = caught.value
            if case in ('directory-changed', 'source-changed'):
                assert 'changed while opening' in str(error)
            elif case.startswith('success'):
                assert error is close_errors[case == 'success-directory']
            else:
                assert error is primary
            expected_notes = sum(directory in fail_close for directory in opened.values())
            if case.startswith('success'):
                expected_notes -= 1
            notes = getattr(error, '__notes__', ())
            assert sum('close also failed' in note for note in notes) == expected_notes
        # Publication before a close failure is still a publication; do not
        # falsely assert that an already completed native rename rolled back.
        published = case.startswith('success')
        assert destination.read_bytes() == (b'{"new":true}' if published else b'{"old":true}')
        assert source.exists() is not published
        if not published:
            assert source.read_bytes() == b'{"new":true}'
        assert closed == list(reversed(opened))
        assert len(opened) == (1 if case == 'directory-changed' or case.startswith('source-open') else 2)
        for fd in opened:
            with pytest.raises(OSError) as exc:
                os.fstat(fd)
            assert exc.value.errno == errno.EBADF
    finally:
        for fd in opened:
            if fd not in closed:
                os.close(fd)
