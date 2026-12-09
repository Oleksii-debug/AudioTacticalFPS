"""Synthetic private preparer publication tests; no owner source is used."""
import importlib.util
import os
from pathlib import Path
import stat

import pytest

SPEC = importlib.util.spec_from_file_location(
    "prepare_supplied_asr", Path(__file__).resolve().parents[1] / "scripts/prepare_supplied_asr.py")
PREPARER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PREPARER)
PAYLOAD = b"# authorized synthetic candidate\n"


def stage(root):
    return next(root.glob(".asr-prepared-*.part"))


@pytest.mark.parametrize("name", ["worker.py", "підготовлений голос.py", "worker space.py"])
@pytest.mark.parametrize("payload", [b"", PAYLOAD, bytes(range(256)) * 150],
                         ids=["empty", "small", "38400-bytes"])
def test_exact_exclusive_publication(tmp_path, name, payload):
    destination = tmp_path / name
    PREPARER._publish_private(payload, destination)
    assert destination.read_bytes() == payload
    assert destination.stat().st_nlink == 1
    assert not list(tmp_path.glob(".asr-prepared-*.part"))
    if os.name != "nt":
        assert stat.S_IMODE(destination.stat().st_mode) & 0o077 == 0


@pytest.mark.parametrize("kind", ["file", "empty", "directory", "symlink"])
def test_existing_destination_is_untouched(tmp_path, kind):
    dest = tmp_path / "worker.py"
    if kind == "directory":
        dest.mkdir()
    elif kind == "symlink":
        other = tmp_path / "other.py"
        other.write_bytes(b"other")
        try:
            dest.symlink_to(other)
        except OSError:
            pytest.skip("symlink creation unavailable")
    else:
        dest.write_bytes(b"old" if kind == "file" else b"")
    before = dest.lstat()
    with pytest.raises(OSError):
        PREPARER._publish_private(PAYLOAD, dest)
    after = dest.lstat()
    assert (before.st_dev, before.st_ino, before.st_mode) == (after.st_dev, after.st_ino, after.st_mode)
    if kind == "file":
        assert dest.read_bytes() == b"old"
    elif kind == "empty":
        assert dest.read_bytes() == b""
    elif kind == "symlink":
        assert other.read_bytes() == b"other"
    assert not list(tmp_path.glob(".asr-prepared-*.part"))


@pytest.mark.parametrize("mutation", ["same-size", "truncate", "append"])
def test_changed_stage_bytes_are_not_published(tmp_path, monkeypatch, mutation):
    real_fsync = os.fsync
    def corrupt(fd):
        real_fsync(fd)
        target = stage(tmp_path)
        if mutation == "same-size":
            target.write_bytes(b"!" * len(PAYLOAD))
        elif mutation == "truncate":
            target.write_bytes(b"!")
        else:
            with target.open("ab") as stream:
                stream.write(b"!")
    monkeypatch.setattr(PREPARER.os, "fsync", corrupt)
    dest = tmp_path / "worker.py"
    with pytest.raises(ValueError):
        PREPARER._publish_private(PAYLOAD, dest)
    assert not dest.exists()
    assert not list(tmp_path.glob(".asr-prepared-*.part"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX open-file rename semantics")
@pytest.mark.parametrize("kind", ["file", "symlink", "hardlink"])
def test_foreign_replacement_stage_is_not_published_or_deleted(tmp_path, monkeypatch, kind):
    real_fsync = os.fsync
    moved, foreign = tmp_path / "owned-moved", tmp_path / "foreign"
    foreign.write_bytes(b"foreign data")
    def replace_stage(fd):
        real_fsync(fd)
        target = stage(tmp_path)
        target.rename(moved)
        if kind == "file":
            target.write_bytes(b"foreign data")
        elif kind == "symlink":
            target.symlink_to(foreign)
        else:
            os.link(foreign, target)
    monkeypatch.setattr(PREPARER.os, "fsync", replace_stage)
    dest = tmp_path / "worker.py"
    with pytest.raises(ValueError):
        PREPARER._publish_private(PAYLOAD, dest)
    assert not dest.exists()
    assert stage(tmp_path).read_bytes() == b"foreign data"
    assert moved.read_bytes() == PAYLOAD
    assert foreign.read_bytes() == b"foreign data"


@pytest.mark.skipif(os.name == "nt", reason="POSIX open-file rename semantics")
def test_parent_replacement_is_not_used_for_publication_or_cleanup(tmp_path, monkeypatch):
    parent = tmp_path / "selected"
    parent.mkdir()
    moved = tmp_path / "moved"
    real_fsync = os.fsync
    def replace_parent(fd):
        real_fsync(fd)
        name = stage(parent).name
        parent.rename(moved)
        parent.mkdir()
        (parent / name).write_bytes(b"foreign")
    monkeypatch.setattr(PREPARER.os, "fsync", replace_parent)
    with pytest.raises(ValueError):
        PREPARER._publish_private(PAYLOAD, parent / "worker.py")
    assert not (parent / "worker.py").exists()
    assert stage(parent).read_bytes() == b"foreign"
    assert stage(moved).read_bytes() == PAYLOAD


@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link publication path")
def test_foreign_stage_after_successful_link_survives_cleanup(tmp_path, monkeypatch):
    real_link = os.link
    def link_then_replace(src, dest):
        real_link(src, dest)
        Path(src).unlink()
        Path(src).write_bytes(b"foreign")
    monkeypatch.setattr(PREPARER.os, "link", link_then_replace)
    dest = tmp_path / "worker.py"
    PREPARER._publish_private(PAYLOAD, dest)
    assert dest.read_bytes() == PAYLOAD
    assert stage(tmp_path).read_bytes() == b"foreign"


def test_sync_failure_preserves_destination_and_cleans_owned_stage(tmp_path, monkeypatch):
    def fail(fd):
        raise OSError("synthetic fsync failure")
    monkeypatch.setattr(PREPARER.os, "fsync", fail)
    dest = tmp_path / "worker.py"
    with pytest.raises(OSError, match="fsync failure"):
        PREPARER._publish_private(PAYLOAD, dest)
    assert not dest.exists()
    assert not list(tmp_path.glob(".asr-prepared-*.part"))


@pytest.mark.parametrize("stale_metadata", [False, True], ids=["native-stat", "stale-stat"])
def test_mutation_after_readback_before_final_snapshot_is_rejected(tmp_path, monkeypatch, stale_metadata):
    real_fstat = os.fstat
    calls = 0
    before = None
    def corrupt_after_read(fd):
        nonlocal calls, before
        calls += 1
        # First fstat records identity, second observes pre-read metadata. The
        # third invocation occurs immediately after the descriptor read-back.
        if calls == 2:
            before = real_fstat(fd)
        if calls == 3:
            target = stage(tmp_path)
            target.write_bytes(b"!" * len(PAYLOAD))
            if stale_metadata:
                # Simulate an unchanged timestamp observation while bytes change.
                os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
                return before
        return real_fstat(fd)
    monkeypatch.setattr(PREPARER.os, "fstat", corrupt_after_read)
    dest = tmp_path / "worker.py"
    with pytest.raises(ValueError):
        PREPARER._publish_private(PAYLOAD, dest)
    assert not dest.exists()
    assert not list(tmp_path.glob(".asr-prepared-*.part"))


@pytest.mark.parametrize("mode", ["output", "verify", "both"])
def test_cli_rejects_unexpected_prepared_bytes_before_import_or_publication(tmp_path, monkeypatch, mode, capsys):
    import sys
    source = tmp_path / "original.py"
    source.write_bytes(b"synthetic original")
    destination = tmp_path / "prepared.py"
    argv = ["prepare_supplied_asr.py", str(source)]
    if mode in ("verify", "both"):
        argv.append("--verify")
    if mode in ("output", "both"):
        argv.extend(["--output", str(destination)])
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(PREPARER, "prepare", lambda raw: b"unexpected transformed bytes")
    executed = []
    monkeypatch.setattr(PREPARER, "checks", lambda path: executed.append(path) or {"synthetic": True})
    with pytest.raises(ValueError, match="prepared.*SHA-256|Prepared.*SHA-256"):
        PREPARER.main()
    assert executed == []
    assert not destination.exists()
    assert "candidate_sha256=" not in capsys.readouterr().out


def test_cli_publishes_only_explicit_expected_bytes(tmp_path, monkeypatch, capsys):
    import hashlib
    import sys
    source, destination = tmp_path / "original.py", tmp_path / "prepared.py"
    source.write_bytes(b"synthetic original")
    monkeypatch.setattr(sys, "argv", ["prepare_supplied_asr.py", str(source), "--output", str(destination)])
    monkeypatch.setattr(PREPARER, "prepare", lambda raw: PAYLOAD)
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    monkeypatch.setattr(PREPARER, "PREPARED_SHA256", digest, raising=False)
    PREPARER.main()
    assert destination.read_bytes() == PAYLOAD
    assert "candidate_sha256=" + digest in capsys.readouterr().out
