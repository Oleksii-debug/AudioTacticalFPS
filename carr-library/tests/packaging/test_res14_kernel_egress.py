"""Independent native Linux egress probes for the existing source-only runner.

Every active network probe executes in a fresh filtered interpreter. The outer
test creates only anonymous local IPC for the inherited-descriptor case.
This is not a Windows firewall or proof of actual model inference.
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import textwrap

import pytest

RUNNER = Path(__file__).resolve().parents[2] / 'scripts' / 'verify_offline.py'
PRELUDE = """
import ctypes
import ctypes.util
import errno
import os
import runpy
import socket
import subprocess
import sys
import threading
deny = runpy.run_path(sys.argv[1])['deny_network']
"""

def run_probe(code, *, filtered=True, pass_fds=()):
    assert sys.platform == 'linux', 'Native kernel gate requires Linux.'
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', PRELUDE
         + ('\ndeny()\n' if filtered else '\n')
         + textwrap.dedent(code), str(RUNNER)],
        pass_fds=pass_fds, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize('family,kind', [
    (socket.AF_INET, socket.SOCK_STREAM),
    (socket.AF_INET, socket.SOCK_DGRAM),
    (socket.AF_INET6, socket.SOCK_STREAM),
    (socket.AF_INET6, socket.SOCK_DGRAM),
    (socket.AF_UNIX, socket.SOCK_STREAM),
    (socket.AF_UNIX, socket.SOCK_DGRAM),
])
def test_socket_creation_is_denied_by_native_kernel(family, kind):
    run_probe(f"""
        libc = ctypes.CDLL(None, use_errno=True)
        ctypes.set_errno(0)
        fd = libc.socket({int(family)}, {int(kind)}, 0)
        if fd >= 0:
            os.close(fd)
            raise AssertionError('Native socket creation was not denied')
        assert ctypes.get_errno() == errno.EPERM
    """)


@pytest.mark.parametrize('name', [
    'connect', 'bind', 'listen', 'accept', 'accept4',
    'sendto', 'sendmsg', 'sendmmsg',
    'io_uring_setup', 'io_uring_enter', 'io_uring_register',
])
def test_direct_syscall_is_denied_before_descriptor_or_argument_use(name):
    run_probe(f"""
        lib = ctypes.CDLL(ctypes.util.find_library('seccomp'))
        lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
        lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
        number = lib.seccomp_syscall_resolve_name({name.encode('ascii')!r})
        assert number >= 0
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        ctypes.set_errno(0)
        # Invalid arguments would normally yield EBADF, EFAULT or EINVAL;
        # EPERM demonstrates admission was denied before argument handling.
        result = libc.syscall(ctypes.c_long(number), *([ctypes.c_long(-1)] * 6))
        assert result == -1 and ctypes.get_errno() == errno.EPERM
    """)


@pytest.mark.parametrize('family', [socket.AF_INET, socket.AF_INET6])
def test_nonlocal_socketpair_is_denied(family):
    run_probe(f"""
        libc = ctypes.CDLL(None, use_errno=True)
        fds = (ctypes.c_int * 2)()
        ctypes.set_errno(0)
        result = libc.socketpair({int(family)}, 1, 0, fds)
        if result == 0:
            os.close(fds[0])
            os.close(fds[1])
            raise AssertionError('Nonlocal socketpair was admitted')
        assert ctypes.get_errno() == errno.EPERM
    """)


def test_anonymous_local_ipc_and_ordinary_file_io_remain_available():
    run_probe("""
        import tempfile
        a, b = socket.socketpair()
        try:
            os.write(a.fileno(), b'local only')
            assert os.read(b.fileno(), 10) == b'local only'
        finally:
            a.close()
            b.close()
        with tempfile.TemporaryFile() as output:
            output.write(b'offline data')
            output.seek(0)
            assert output.read() == b'offline data'
    """)


def test_new_thread_inherits_native_filter():
    run_probe("""
        errors = []
        def check():
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            except OSError as exc:
                errors.append(exc.errno)
            else:
                s.close()
                errors.append(None)
        worker = threading.Thread(target=check)
        worker.start()
        worker.join(timeout=5)
        assert not worker.is_alive() and errors == [errno.EPERM]
    """)


def test_fresh_child_process_inherits_filter():
    run_probe("""
        code = ('import ctypes, errno; libc = ctypes.CDLL(None, use_errno=True); '
                'assert libc.socket(2, 1, 0) == -1; '
                'assert ctypes.get_errno() == errno.EPERM')
        result = subprocess.run([sys.executable, '-I', '-S', '-c', code],
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, result.stdout + result.stderr
    """)


def test_inherited_socket_refused_before_test_execution():
    assert sys.platform == 'linux'
    a, b = socket.socketpair()
    try:
        run_probe("""
            try:
                deny()
            except RuntimeError as exc:
                assert 'Inherited socket descriptor' in str(exc)
            else:
                raise AssertionError('Inherited socket was admitted')
        """, filtered=False, pass_fds=(a.fileno(),))
    finally:
        a.close()
        b.close()
