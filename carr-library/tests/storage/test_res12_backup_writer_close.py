"""Fault injection on actual library/pending writers with real temporary files."""
import errno
from hashlib import sha256
from pathlib import Path

import pytest

from carr_library import library_backup as library, pending_backup as pending


@pytest.mark.parametrize("operation,mode", [
    (operation, mode)
    for operation in ("manifest", "sidecar", "pending-record", "pending-copy")
    for mode in ("dual", "close-only", "success")
] + [("sidecar", "stop"), ("pending-copy", "stop")])
def test_backup_writer_preserves_first_failure(tmp_path, monkeypatch, operation, mode):
    raw = b"synthetic backup content"
    root = tmp_path / "source"
    root.mkdir()
    relative = library.READING_STATE
    source = root / relative
    source.write_bytes(raw)
    stage = tmp_path / "private-stage"
    stage.mkdir()
    target = stage / "output"
    real_open = Path.open
    events = []

    class FaultyWriter:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

        def write(self, data):
            events.append("write")
            if mode == "dual":
                raise OSError(errno.ENOSPC, "injected primary write failure")
            return self.stream.write(data)

        def close(self):
            events.append("close")
            self.stream.close()
            if mode != "success":
                raise OSError(errno.EIO, "injected secondary close failure")

    def open_path(path, mode="r", *args, **kwargs):
        stream = real_open(path, mode, *args, **kwargs)
        if path == target and mode == "xb":
            return FaultyWriter(stream)
        return stream

    monkeypatch.setattr(Path, "open", open_path)

    def cancelled():
        return mode == "stop" and "write" in events

    def execute():
        if operation == "manifest":
            return library._sync_file(target, raw)
        if operation == "pending-record":
            return pending._write(target, raw)
        if operation == "pending-copy":
            return pending._copy(source, target, {
                "size_bytes": len(raw), "sha256": sha256(raw).hexdigest(),
            }, cancelled)
        return library._copy_sidecar(root, relative, target,
                                     library._identity(library._sidecar_info(root, relative)),
                                     cancelled)

    if mode == "success":
        execute()
        assert target.read_bytes() == raw
    elif mode == "stop":
        with pytest.raises(InterruptedError) as caught:
            execute()
        assert any("close also failed" in note for note in caught.value.__notes__)
    else:
        with pytest.raises(OSError) as caught:
            execute()
        assert caught.value.errno == (errno.ENOSPC if mode == "dual" else errno.EIO)
        if mode == "dual":
            assert any("close also failed" in note for note in caught.value.__notes__)

    assert events.count("close") == 1
    assert "write" in events
    assert source.read_bytes() == raw
