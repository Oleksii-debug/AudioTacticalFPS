from pathlib import Path
from hashlib import sha256
import os
import pytest
from carr_library.audio import book_store as m
from carr_library.audio.book_audio import BookAudioService
from carr_library.application import LibraryApp, open_existing_library
from carr_library.audio.book_plan import capture_plan, SplitOptions
from carr_library.audio.models import Role
from carr_library.library_backup import create_backup, verify_backup, restore_backup

@pytest.mark.parametrize('scan_kind', ['root', 'plans'])
@pytest.mark.parametrize('failure', ['stop', 'read', 'close_only'])
def test_backup_book_scan_preserves_primary_and_retries(tmp_path, monkeypatch, scan_kind, failure):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Books')
    item = app.add_text(workspace, 'Книжка ü', 'First. Second!\n\nОстанній абзац.', authors=('Автор',), language='uk')
    plan = capture_plan(app, workspace, item['edition'], options=SplitOptions(),
                        role=Role('Narrator', voice='fixture:uk', language='uk'), sample_rate=8000)
    service = BookAudioService(app, workspace)
    service.save(plan)
    retained = service.store.path(plan.id, 'plans')
    old = retained.read_bytes()
    archive = tmp_path / 'old-backup'
    manifest = create_backup(app, archive)
    verify_backup(archive, manifest)
    before = {p.relative_to(archive): sha256(p.read_bytes()).hexdigest()
              for p in archive.rglob('*') if p.is_file()}
    target = service.store.root if scan_kind == 'root' else retained.parent
    original_scandir = os.scandir
    primary = OSError(5, 'Primary retained book scan read failure')
    cleanup = OSError(13, 'Secondary scan close failure')
    closed, stopped = [], []

    class Scan:
        def __init__(self, path):
            self.reader = original_scandir(path)
        def __iter__(self):
            return self
        def __next__(self):
            if failure == 'read':
                raise primary
            entry = next(self.reader)
            if failure == 'stop':
                stopped.append(True)
            return entry
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.close()
        def close(self):
            self.reader.close()
            closed.append(True)
            raise cleanup

    def scandir(path):
        if isinstance(path, (str, Path)) and Path(path) == target:
            return Scan(path)
        return original_scandir(path)

    with monkeypatch.context() as faults:
        faults.setattr(m.os, 'scandir', scandir)
        expected = InterruptedError if failure == 'stop' else OSError
        with pytest.raises(expected) as caught:
            create_backup(app, tmp_path / 'interrupted', cancelled=lambda: bool(stopped))
        if failure == 'read':
            assert caught.value is primary
        elif failure == 'close_only':
            assert caught.value is cleanup
        else:
            assert type(caught.value) is InterruptedError
        if failure != 'close_only':
            assert any('close also failed (errno=13)' in note for note in getattr(caught.value, '__notes__', []))
    assert closed == [True]
    assert retained.read_bytes() == old
    assert not (tmp_path / 'interrupted').exists()
    assert {p.relative_to(archive): sha256(p.read_bytes()).hexdigest()
            for p in archive.rglob('*') if p.is_file()} == before
    retry = tmp_path / 'retry'
    receipt = create_backup(app, retry)
    verify_backup(retry, receipt)
    restored = restore_backup(retry, tmp_path / 'restored', receipt)
    current = BookAudioService(open_existing_library(restored), workspace)
    assert current.load(plan.id).fingerprint == plan.fingerprint
    assert current.store.path(plan.id, 'plans').read_bytes() == old
