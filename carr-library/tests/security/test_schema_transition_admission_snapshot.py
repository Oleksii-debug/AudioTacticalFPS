"""The real maintenance gate remains held during the paired payload snapshot.

No lock backend or snapshot reader is replaced. Windows byte-range ownership
also covers byte zero of an empty file; this exact nested ResourceBroker mutex
must be observed without a byte read. Other empty paths remain payload.
"""
import os
from pathlib import Path
import time

from filelock import FileLock, Timeout
import pytest

from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.operations import ResourceBroker
from carr_library.security._files import TrustError
from carr_library.security.schema_transition_snapshot import payload_snapshot


def _tree(tmp_path):
    root = tmp_path / "genuine retained owners"
    root.mkdir()
    (root / "original.txt").write_bytes("Незмінне джерело — private synthetic text.".encode("utf-8"))
    broker = ResourceBroker.for_app(root)
    return root, broker


def _locked(path):
    """A separate real FileLock object cannot take the existing native owner."""
    challenger = FileLock(path)
    try:
        with pytest.raises(Timeout):
            challenger.acquire(timeout=0)
    finally:
        # Safe even on a failing negative test: release only this challenger.
        if challenger.is_locked:
            challenger.release()


def test_actual_maintenance_and_writer_owners_allow_complete_payload_observation(tmp_path):
    root, broker = _tree(tmp_path)
    expected = payload_snapshot(root, lambda: None)
    gate = root / "runtime/resources/.admission.lock"
    writer = root / ".carr-ingest-writer.lock"
    original = (root / "original.txt").read_bytes()
    with broker._maintenance_gate(time.monotonic() + 5, lambda: False):
        with exclusive_writer(root):
            assert gate.stat().st_size == 0
            assert writer.stat().st_size == 0
            _locked(gate)
            _locked(writer)
            actual = payload_snapshot(root, lambda: None)
            assert actual == expected
            assert (root / "original.txt").read_bytes() == original
            _locked(gate)
            _locked(writer)


def test_cancellation_does_not_release_actual_maintenance_or_writer_owner(tmp_path):
    root, broker = _tree(tmp_path)
    gate = root / "runtime/resources/.admission.lock"
    writer = root / ".carr-ingest-writer.lock"

    def cancelled():
        raise InterruptedError("cancel the owned synthetic observation")

    with broker._maintenance_gate(time.monotonic() + 5, lambda: False):
        with exclusive_writer(root):
            with pytest.raises(InterruptedError, match="owned synthetic observation"):
                payload_snapshot(root, cancelled)
            _locked(gate)
            _locked(writer)


def test_nonempty_exact_admission_name_is_full_payload(tmp_path):
    root, _ = _tree(tmp_path)
    before = payload_snapshot(root, lambda: None)
    path = root / "runtime/resources/.admission.lock"
    path.write_bytes(b"retained nonempty file; never excluded")
    observed = payload_snapshot(root, lambda: None)
    assert observed["files"] == before["files"] + 1
    assert observed["bytes"] == before["bytes"] + path.stat().st_size
    assert observed["sha256"] != before["sha256"]
    assert path.read_bytes() == b"retained nonempty file; never excluded"


@pytest.mark.parametrize("relative", (
    "runtime/resources/nested/.admission.lock",
    "runtime/other/.admission.lock",
    "runtime/resources/.admission.lock.extra",
    ".admission.lock",
))
def test_similar_empty_paths_remain_full_payload(tmp_path, relative):
    root, _ = _tree(tmp_path)
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    before = payload_snapshot(root, lambda: None)
    path.write_bytes(b"")
    observed = payload_snapshot(root, lambda: None)
    assert observed["files"] == before["files"] + 1
    assert observed["bytes"] == before["bytes"]
    assert observed["sha256"] != before["sha256"]


def test_exact_empty_admission_path_still_rejects_an_extra_hardlink(tmp_path):
    root, _ = _tree(tmp_path)
    path = root / "runtime/resources/.admission.lock"
    path.unlink(missing_ok=True)  # no native owner is held in this alias fixture
    original = tmp_path / "separate empty alias"
    original.write_bytes(b"")
    os.link(original, path)
    with pytest.raises(TrustError):
        payload_snapshot(root, lambda: None)
    assert original.stat().st_nlink == 2
    assert original.read_bytes() == b""
