"""Explicit hosted-CI-only test of real WFP app-scoped network denial.

Uses synthetic local TCP/UDP endpoints. No external network destinations.
No claim about production policy, BFE restart, different executables, or preexisting flows.
"""
import contextlib
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

GUARD = os.environ.get("CARR_RES14_WFP_GUARD", "")
ADMITTED = (sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("CARR_RES14_WFP_TEST") == "1" and GUARD)


def require_hosted():
    if not ADMITTED:
        raise RuntimeError("Refusing native network policy test outside opted-in hosted Windows CI")


@contextlib.contextmanager
def guard(*, crash=False):
    require_hosted()
    p = subprocess.Popen([GUARD, sys.executable], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    q = queue.Queue()
    threading.Thread(target=lambda: q.put(p.stdout.readline()), daemon=True).start()
    try:
        try:
            ready = q.get(timeout=20)
        except queue.Empty as exc:
            raise AssertionError("WFP guard did not become ready") from exc
        if ready.strip() != "READY":
            p.wait(timeout=5)
            raise AssertionError(f"WFP guard failed: {p.stderr.read()}")
        yield
        if p.poll() is not None:
            raise AssertionError("WFP guard exited before protected work finished")
    finally:
        if p.poll() is None:
            if crash:
                p.kill()
            else:
                p.stdin.close()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=10)
                raise AssertionError("WFP guard cleanup timed out")
            finally:
                p.stdout.close()
                p.stderr.close()
                if not p.stdin.closed:
                    p.stdin.close()
            if not crash and p.returncode != 0:
                raise AssertionError(f"WFP guard exit code {p.returncode}")
        else:
            p.stdin.close()
            p.stdout.close()
            p.stderr.close()


@contextlib.contextmanager
def endpoint(family, kind):
    with socket.socket(family, kind) as server:
        host = "127.0.0.1" if family == socket.AF_INET else "::1"
        server.bind((host, 0))
        server.settimeout(1)
        if kind == socket.SOCK_STREAM:
            server.listen(4)
        yield server


def send(server, kind):
    with socket.socket(server.family, kind) as client:
        client.settimeout(2)
        if kind == socket.SOCK_STREAM:
            client.connect(server.getsockname())
            client.sendall(b"res14")
            peer, _ = server.accept()
            with peer:
                peer.settimeout(1)
                assert peer.recv(64) == b"res14"
        else:
            client.sendto(b"res14", server.getsockname())
            assert server.recvfrom(64)[0] == b"res14"


def deny(server, kind):
    with socket.socket(server.family, kind) as client:
        client.settimeout(2)
        if kind == socket.SOCK_STREAM:
            try:
                client.connect(server.getsockname())
            except OSError as exc:
                if exc.winerror != 10013:
                    raise AssertionError(f"Expected native WSAEACCES, got {exc!r}") from exc
            else:
                raise AssertionError("Blocked TCP connected")
            with unittest.TestCase().assertRaises(socket.timeout):
                server.accept()
        else:
            try:
                client.sendto(b"blocked", server.getsockname())
            except OSError as exc:
                if exc.winerror != 10013:
                    raise
            with unittest.TestCase().assertRaises(socket.timeout):
                server.recvfrom(64)


def restored(server, kind):
    deadline = time.monotonic() + 10
    while True:
        try:
            send(server, kind)
            return
        except OSError as exc:
            if time.monotonic() >= deadline or getattr(exc, "winerror", None) != 10013:
                raise
            time.sleep(.1)


@unittest.skipUnless(ADMITTED, "explicit hosted Windows WFP gate only")
class NativeEgress(unittest.TestCase):
    def roundtrip(self, family, kind, crash=False):
        with endpoint(family, kind) as server:
            send(server, kind)
            with guard(crash=crash):
                deny(server, kind)
            restored(server, kind)

    def test_tcp4(self):
        self.roundtrip(socket.AF_INET, socket.SOCK_STREAM)

    def test_tcp6(self):
        self.roundtrip(socket.AF_INET6, socket.SOCK_STREAM)

    def test_udp4(self):
        self.roundtrip(socket.AF_INET, socket.SOCK_DGRAM)

    def test_udp6(self):
        self.roundtrip(socket.AF_INET6, socket.SOCK_DGRAM)

    def test_crash_cleanup4(self):
        self.roundtrip(socket.AF_INET, socket.SOCK_STREAM, crash=True)

    def test_crash_cleanup6(self):
        self.roundtrip(socket.AF_INET6, socket.SOCK_STREAM, crash=True)

    def test_child_python(self):
        with endpoint(socket.AF_INET, socket.SOCK_STREAM) as server, guard():
            code = "import socket,sys; s=socket.socket(); print(s.connect_ex(('127.0.0.1',int(sys.argv[1]))))"
            result = subprocess.run([sys.executable, "-I", "-c", code, str(server.getsockname()[1])],
                                    check=True, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.stdout.strip(), "10013")
            with self.assertRaises(socket.timeout):
                server.accept()

    def test_unrelated_executable(self):
        with endpoint(socket.AF_INET, socket.SOCK_STREAM) as server, guard():
            ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            code = ("$c=New-Object Net.Sockets.TcpClient; try {"
                    f"$c.Connect('127.0.0.1',{server.getsockname()[1]});"
                    "$s=$c.GetStream();$b=[byte[]](42);$s.Write($b,0,1)}finally{$c.Dispose()}")
            subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", code],
                           check=True, capture_output=True, timeout=15)
            peer, _ = server.accept()
            with peer:
                peer.settimeout(1)
                self.assertEqual(peer.recv(1), b"*")

    def test_local_files(self):
        with guard(), tempfile.TemporaryDirectory() as d:
            target = Path(d) / "synthetic.txt"
            target.write_bytes(b"res14")
            self.assertEqual(target.read_bytes(), b"res14")

    def test_source_under_guard(self):
        root = Path(__file__).resolve().parents[1]
        with endpoint(socket.AF_INET, socket.SOCK_STREAM) as server, guard():
            deny(server, socket.SOCK_STREAM)
            result = subprocess.run([sys.executable, "-m", "pytest", "-q",
                "tests/e2e/test_offline_startup.py",
                "tests/packaging/test_offline_runtime_policy.py",
                "tests/security/test_res14_populated_update_recovery.py"],
                cwd=root, timeout=180, check=True, capture_output=True, text=True)
            print(result.stdout, flush=True)
            self.assertIn("17 passed", result.stdout)
            self.assertNotIn(" skipped", result.stdout)
            deny(server, socket.SOCK_STREAM)

    def test_reject_without_optin(self):
        env = dict(os.environ)
        env.pop("CARR_RES14_WFP_TEST", None)
        p = subprocess.run([GUARD, sys.executable], env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 2)
        self.assertIn("REFUSED", p.stderr)

    def test_reject_other_executable(self):
        p = subprocess.run([GUARD, str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")],
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 2)
        self.assertIn("REFUSED", p.stderr)


if __name__ == "__main__":
    require_hosted()
    unittest.main(verbosity=2)
