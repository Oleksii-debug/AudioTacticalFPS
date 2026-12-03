"""Exercise only the existing bridge's Python audit boundary in fresh processes.

This is not a native sandbox or a real inference test. All network probes use
loopback or localhost; all file probes use disposable synthetic files.
"""
import os
from pathlib import Path
import subprocess
import sys
import pytest

BRIDGE = Path(os.environ.get("RES07_BRIDGE", Path(__file__).resolve().parents[2] / "supplied_asr_v43_bridge.py")).resolve()
CHILD = r'''
import os, pathlib, runpy, socket, subprocess, sys, urllib.request
root = pathlib.Path(sys.argv[2])
job, stage = root / "job", root / "stage"
source = job / "inputs" / "speech.wav"
config = job / "job_config.json"
for path in (source.parent, stage):
    path.mkdir(parents=True)
for path in (source, config, job / "job.json"):
    path.write_bytes(b"original")
runpy.run_path(sys.argv[1])["attach_local_boundary"](job, stage)
assert os.environ["HF_HUB_OFFLINE"] == os.environ["TRANSFORMERS_OFFLINE"] == "1"
assert os.environ["HF_HOME"] == str(stage / "hf-cache")
case = sys.argv[3]
def sock(kind, action):
    with socket.socket(socket.AF_INET, kind) as s:
        return action(s)
probes = {
    "connect": lambda: sock(socket.SOCK_STREAM, lambda s: s.connect(("127.0.0.1", 9))),
    "connect_ex": lambda: sock(socket.SOCK_STREAM, lambda s: s.connect_ex(("127.0.0.1", 9))),
    "dns": lambda: socket.getaddrinfo("localhost", 9),
    "gethostbyname": lambda: socket.gethostbyname("localhost"),
    "gethostbyname_ex": lambda: socket.gethostbyname_ex("localhost"),
    "gethostbyaddr": lambda: socket.gethostbyaddr("127.0.0.1"),
    "getnameinfo": lambda: socket.getnameinfo(("127.0.0.1", 9), 0),
    "bind": lambda: sock(socket.SOCK_STREAM, lambda s: s.bind(("127.0.0.1", 0))),
    "sendto": lambda: sock(socket.SOCK_DGRAM, lambda s: s.sendto(b"test", ("127.0.0.1", 9))),
    "urllib": lambda: urllib.request.urlopen("http://127.0.0.1:9", timeout=1),
    "child": lambda: subprocess.run([sys.executable, "-c", "pass"], check=True),
    "system": lambda: os.system(""),
    "outside": lambda: (root / "outside.txt").write_bytes(b"bad"),
    "source": lambda: source.write_bytes(b"bad"),
    "config": lambda: config.write_bytes(b"bad"),
    "definition": lambda: (job / "job.json").write_bytes(b"bad"),
    "stage": lambda: (stage / "allowed.txt").write_bytes(b"ok"),
    "job": lambda: (job / "allowed.txt").write_bytes(b"ok"),
    "read": lambda: source.read_bytes(),
}
try:
    probes[case]()
except PermissionError as exc:
    assert str(exc).startswith(("Local transcription", "A transcription worker")), str(exc)
    print("DENIED_BY_BRIDGE")
else:
    print("ALLOWED")
assert source.read_bytes() == config.read_bytes() == (job / "job.json").read_bytes() == b"original"
'''


@pytest.mark.parametrize("case", ["connect", "connect_ex", "dns", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo", "bind", "sendto", "urllib", "child", "system", "outside", "source", "config", "definition"])
def test_denied(tmp_path, case):
    result = subprocess.run([sys.executable, "-I", "-c", CHILD, str(BRIDGE), str(tmp_path), case], capture_output=True, text=True, timeout=10, check=True)
    assert result.stdout.strip() == "DENIED_BY_BRIDGE"
    assert not (tmp_path / "outside.txt").exists()


@pytest.mark.parametrize("case", ["stage", "job", "read"])
def test_permitted(tmp_path, case):
    result = subprocess.run([sys.executable, "-I", "-c", CHILD, str(BRIDGE), str(tmp_path), case], capture_output=True, text=True, timeout=10, check=True)
    assert result.stdout.strip() == "ALLOWED"
