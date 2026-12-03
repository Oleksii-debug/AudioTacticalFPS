"""Actual files, offline wheel installation and owned harmless setup children.

Download transport is a bounded in-memory fixture. These cases do not execute a
Windows model or claim native companion qualification.
"""
import base64
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import os
from pathlib import Path
import sys
import time
from urllib.request import Request
from zipfile import ZipFile

import pytest

from carr_library import local_companion_install as install


class Response(BytesIO):
    status = 200
    def geturl(self):
        return "https://example.invalid/pinned-original"


def transport(monkeypatch, raw):
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append((request.full_url, timeout))
            return Response(raw)
    monkeypatch.setattr(install.urllib.request, "build_opener", lambda *a: Opener())
    return calls


def record(raw, *, exact=True):
    value = {"url": "https://example.invalid/pinned-original",
             "sha256": sha256(raw).hexdigest(), "maximum_bytes": len(raw) + 16}
    if exact:
        value["bytes"] = len(raw)
    return value


@pytest.mark.parametrize("exact", [False, True])
def test_actual_download_is_verified_before_the_final_name_is_visible(tmp_path, monkeypatch, exact):
    raw = b"original synthetic bytes\n" * 60000
    calls = transport(monkeypatch, raw)
    destination = tmp_path / "input.bin"
    events = []
    def progress(value):
        events.append(value)
        if value["phase"] == "download":
            assert not destination.exists()
    result = install.acquire_pinned(record(raw, exact=exact), destination, progress=progress)
    assert destination.read_bytes() == raw
    assert list(tmp_path.iterdir()) == [destination]
    assert len(calls) == 1 and calls[0][1] == 10
    assert result == {"path": destination, "bytes": len(raw),
                      "sha256": sha256(raw).hexdigest(), "source": "download"}
    assert events[0]["received_bytes"] == 0
    assert events[-1]["phase"] == "verified"
    assert events[-1]["received_bytes"] == len(raw)
    assert events[-1]["total_bytes"] == (len(raw) if exact else None)


def test_existing_exact_input_is_reused_without_another_request(tmp_path, monkeypatch):
    raw, destination = b"retained original", tmp_path / "input.bin"
    destination.write_bytes(raw)
    calls = transport(monkeypatch, b"must not be requested")
    result = install.acquire_pinned(record(raw), destination)
    assert result["source"] == "existing" and not calls
    assert destination.read_bytes() == raw


@pytest.mark.parametrize("changed", ["checksum", "short", "long", "maximum"])
def test_wrong_original_never_appears_at_the_final_name(tmp_path, monkeypatch, changed):
    raw = b"expected original"
    pin = record(raw)
    observed = raw
    if changed == "checksum":
        observed = b"unexpected bytes!"
    elif changed == "short":
        observed = raw[:-1]
    elif changed == "long":
        observed = raw + b"x"
    else:
        del pin["bytes"]
        pin["maximum_bytes"] = len(raw) - 1
    transport(monkeypatch, observed)
    with pytest.raises(ValueError):
        install.acquire_pinned(pin, tmp_path / "input.bin")
    assert list(tmp_path.iterdir()) == []


def test_cancel_during_streaming_removes_only_the_owned_partial(tmp_path, monkeypatch):
    raw = b"x" * (2 * 1024**2 + 3)
    transport(monkeypatch, raw)
    cancel = []
    def progress(value):
        if value["received_bytes"]:
            cancel.append(True)
    with pytest.raises(InterruptedError):
        install.acquire_pinned(record(raw), tmp_path / "input.bin",
                               cancelled=lambda: bool(cancel), progress=progress)
    assert cancel and list(tmp_path.iterdir()) == []


def test_cancel_after_streaming_refuses_publication(tmp_path, monkeypatch):
    raw = b"small complete input"
    transport(monkeypatch, raw)
    original = install._digest_snapshot
    checked = []
    def digest(*args, **kwargs):
        result = original(*args, **kwargs)
        checked.append(True)
        return result
    monkeypatch.setattr(install, "_digest_snapshot", digest)
    with pytest.raises(InterruptedError):
        install.acquire_pinned(record(raw), tmp_path / "input.bin", cancelled=lambda: bool(checked))
    assert checked and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("source", [
    "http://example.invalid/input", "file:///tmp/input", "https://user:pass@example.invalid/input",
    "https://example.invalid:444/input", "https://example.invalid/input#fragment",
])
def test_non_https_or_credential_urls_never_open_transport(tmp_path, monkeypatch, source):
    calls = transport(monkeypatch, b"fixed")
    pin = record(b"fixed")
    pin["url"] = source
    with pytest.raises(ValueError):
        install.acquire_pinned(pin, tmp_path / "input.bin")
    assert not calls and list(tmp_path.iterdir()) == []


def test_a_redirect_cannot_downgrade_to_plain_http():
    handler = install._HTTPSRedirect()
    with pytest.raises(ValueError, match="HTTPS"):
        handler.redirect_request(Request("https://example.invalid/input"), None, 302, "redirect", {},
                                 "http://example.invalid/payload")


def test_existing_changed_or_hardlinked_input_is_never_replaced(tmp_path, monkeypatch):
    path = tmp_path / "input.bin"
    path.write_bytes(b"changed")
    calls = transport(monkeypatch, b"expected")
    with pytest.raises(ValueError):
        install.acquire_pinned(record(b"expected"), path)
    assert path.read_bytes() == b"changed" and not calls
    path.write_bytes(b"expected")
    os.link(path, tmp_path / "alias")
    with pytest.raises(ValueError):
        install.acquire_pinned(record(b"expected"), path)
    assert path.read_bytes() == (tmp_path / "alias").read_bytes() == b"expected"


def test_cleanup_does_not_delete_an_unrelated_replacement_at_the_stage_name(tmp_path, monkeypatch):
    raw = b"owned original"
    transport(monkeypatch, raw)
    changed = []
    def replaced(stage, destination, **kwargs):
        stage.rename(tmp_path / "retained-owned")
        stage.write_bytes(b"unrelated replacement")
        changed.append(stage)
        raise RuntimeError("publication paths changed")
    monkeypatch.setattr(install, "publish_noreplace", replaced)
    with pytest.raises(RuntimeError, match="paths changed"):
        install.acquire_pinned(record(raw), tmp_path / "input.bin")
    assert changed[0].read_bytes() == b"unrelated replacement"
    assert (tmp_path / "retained-owned").read_bytes() == raw
    assert not (tmp_path / "input.bin").exists()


def wheel(tmp_path):
    path = tmp_path / "companion_probe-1.0-py3-none-any.whl"
    prefix = "companion_probe-1.0.dist-info/"
    files = {
        "companion_probe/__init__.py": b"raise AssertionError('setup tools must not import this fixture')\n",
        prefix + "METADATA": b"Metadata-Version: 2.1\nName: companion-probe\nVersion: 1.0\n",
        prefix + "WHEEL": b"Wheel-Version: 1.0\nGenerator: bounded-contract-fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    rows = []
    for name, raw in files.items():
        digest = base64.urlsafe_b64encode(sha256(raw).digest()).rstrip(b"=").decode("ascii")
        rows.append((name, "sha256=" + digest, str(len(raw))))
    rows.append((prefix + "RECORD", "", ""))
    stream = StringIO(newline="")
    csv.writer(stream).writerows(rows)
    files[prefix + "RECORD"] = stream.getvalue().encode("utf-8")
    with ZipFile(path, "x") as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    raw = path.read_bytes()
    return path, {"path": path, "sha256": sha256(raw).hexdigest(),
                  "bytes": len(raw), "maximum_bytes": len(raw)}, files


def test_actual_offline_pip_target_preserves_the_pinned_wheel_without_importing_it(tmp_path):
    path, pin, originals = wheel(tmp_path)
    before = path.read_bytes()
    target = tmp_path / "temporary-tools"
    report = install.install_setup_wheels(sys.executable, [pin], target)
    assert report["target"] == target
    assert report["wheels"] == [{"filename": path.name, "sha256": pin["sha256"], "bytes": len(before)}]
    for name, raw in originals.items():
        if not name.endswith("/RECORD"):
            assert (target / name).read_bytes() == raw
    assert "companion_probe" not in sys.modules
    assert path.read_bytes() == before
    assert not any(target.rglob("*.pyc"))


def test_wrong_wheel_pin_never_starts_pip_or_creates_target(tmp_path, monkeypatch):
    _path, pin, _files = wheel(tmp_path)
    pin["sha256"] = "0" * 64
    calls = []
    monkeypatch.setattr(install, "run_setup", lambda *a, **k: calls.append((a, k)))
    with pytest.raises(ValueError, match="approved"):
        install.install_setup_wheels(sys.executable, [pin], tmp_path / "tools")
    assert not calls and not (tmp_path / "tools").exists()


def test_an_existing_temporary_target_is_never_overwritten(tmp_path):
    _path, pin, _files = wheel(tmp_path)
    target = tmp_path / "tools"
    target.mkdir()
    original = target / "owned-by-someone-else"
    original.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        install.install_setup_wheels(sys.executable, [pin], target)
    assert original.read_bytes() == b"keep"


@pytest.mark.parametrize("filename", ["sitecustomize.py", ".no-manifest"])
def test_unlisted_setup_target_code_is_rejected_after_actual_pip(tmp_path, monkeypatch, filename):
    _path, pin, _files = wheel(tmp_path)
    target = tmp_path / "tools"
    original = install.run_setup
    def changed(*args, **kwargs):
        result = original(*args, **kwargs)
        (target / filename).write_text("raise AssertionError('unlisted')", encoding="utf-8")
        return result
    monkeypatch.setattr(install, "run_setup", changed)
    with pytest.raises(ValueError, match="unlisted"):
        install.install_setup_wheels(sys.executable, [pin], target)


def test_owned_setup_success_returns_real_bounded_utf8_output(tmp_path):
    notices = []
    result = install.run_setup([sys.executable, "-I", "-B", "-X", "utf8", "-c",
        "print('Перевірено Ω')"], cwd=tmp_path, env=dict(os.environ), timeout=10,
        max_output_bytes=1024**2, on_status=notices.append)
    assert result.returncode == 0 and result.stdout.decode("utf-8").strip() == "Перевірено Ω"
    assert notices == ["setup_started", "setup_finished"]


def test_owned_setup_failure_retains_diagnostics_without_success_status(tmp_path):
    notices = []
    with pytest.raises(RuntimeError, match="exit 7") as failure:
        install.run_setup([sys.executable, "-I", "-B", "-X", "utf8", "-c",
            "import sys; print('synthetic failure'); sys.exit(7)"],
            cwd=tmp_path, env=dict(os.environ), timeout=10, max_output_bytes=1024**2,
            on_status=notices.append)
    assert b"synthetic failure" in failure.value.diagnostics["stdout"]
    assert notices == ["setup_started"]


def test_actual_setup_cancellation_waits_for_the_owned_child_to_stop(tmp_path):
    marker = tmp_path / "child-entered"
    child = "from pathlib import Path; import sys,time; Path(sys.argv[1]).write_text('entered'); time.sleep(60)"
    started = time.monotonic()
    with pytest.raises(InterruptedError, match="cleanup"):
        install.run_setup([sys.executable, "-I", "-B", "-X", "utf8", "-c", child, str(marker)],
            cwd=tmp_path, env=dict(os.environ), timeout=10, max_output_bytes=1024**2,
            cancelled=lambda: marker.exists())
    assert marker.read_text() == "entered"
    assert time.monotonic() - started < 10
