"""Real saved research note and recovery file, headless native-control consumer."""
import errno
import os

import pytest

from carr_library import evidence_drafts as drafts
from tests.ui.test_evidence_draft_recovery import recovery


@pytest.mark.parametrize('point', ['fdopen', 'read', 'close_only'])
def test_recovery_read_settlement_keeps_primary_and_allows_explicit_retry(
        recovery, monkeypatch, point):
    panel, app, chooser, _, _ = recovery
    panel.frame.ui_language = 'en'
    row = panel.displayed
    store = panel._recovery_store
    draft = store.checkpoint(row, 'Retained earlier note — українською 🚂')
    before = store.path.read_bytes()
    target = store.path.stat()
    real_fdopen, real_close = os.fdopen, os.close
    primary = OSError(errno.EIO, 'controlled primary recovery read failure')
    cleanup = OSError(errno.ENOSPC, 'controlled secondary recovery close failure')
    owned = set()
    closed = []

    def record_closed(fd):
        with pytest.raises(OSError) as exc:
            os.fstat(fd)
        assert exc.value.errno == errno.EBADF
        closed.append(fd)

    def close_descriptor(fd):
        if fd not in owned:
            return real_close(fd)
        owned.remove(fd)
        real_close(fd)
        record_closed(fd)
        raise cleanup

    class Reader:
        def __init__(self, stream, fd):
            self.stream, self.fd = stream, fd
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()
        def fileno(self):
            return self.stream.fileno()
        def read(self, size):
            if point == 'read':
                raise primary
            return self.stream.read(size)
        def close(self):
            self.stream.close()
            record_closed(self.fd)
            raise cleanup

    def open_stream(fd, *args, **kwargs):
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) != (target.st_dev, target.st_ino):
            return real_fdopen(fd, *args, **kwargs)
        if point == 'fdopen':
            owned.add(fd)
            raise primary
        return Reader(real_fdopen(fd, *args, **kwargs), fd)

    expected = cleanup if point == 'close_only' else primary
    with monkeypatch.context() as patch:
        patch.setattr(drafts.os, 'fdopen', open_stream)
        if point == 'fdopen':
            patch.setattr(drafts.os, 'close', close_descriptor)
        with pytest.raises(OSError) as exc:
            store.get(*draft.key)
        assert exc.value is expected
        if point != 'close_only':
            assert any('close also failed (errno=28)' in note
                       for note in exc.value.__notes__)
        assert len(closed) == 1 and not owned

        # The actual recovery action must report the primary operation error,
        # not open a modal or adopt an unverified draft. No note is committed.
        panel.recover_draft()
        assert panel.status.GetValue().startswith('Recovery unavailable;')
        assert str(expected) in panel.status.GetValue()
        if point != 'close_only':
            assert str(cleanup) not in panel.status.GetValue()
        assert panel.status.focused and panel.note.GetValue() == row.note
        assert panel._recovery_owned is None
        chooser.ShowModal.assert_not_called()
        assert len(closed) == 2 and not owned

    assert store.path.read_bytes() == before
    assert store.get(*draft.key) == draft
    assert app.evidence(panel.workspace, panel.topic)[0] == row
    panel.recover_draft()
    chooser.ShowModal.assert_called_once_with()
    assert panel.note.GetValue() == draft.text and panel._recovery_owned == draft
    assert panel.note.focused
    assert app.evidence(panel.workspace, panel.topic)[0] == row
    assert store.path.read_bytes() == before
