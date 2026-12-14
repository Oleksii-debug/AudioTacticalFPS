"""Synthetic on-disk recovery across the four scoped research/reader changes."""
from hashlib import sha256
from pathlib import Path
import pytest
from carr_library.application import LibraryApp, open_existing_library
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.reader import reading_state as rs
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.research import topic_literature_matrix as matrix, outline_export
from carr_library.audio.book_landmarks import available_bookmarks


def hashes(root):
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def snapshot(app):
    with app.read() as db:
        assert tuple(db.execute('PRAGMA integrity_check').fetchone()) == ('ok',)
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        return tuple(db.iterdump())


@pytest.mark.parametrize('fault', ['none', 'read-close', 'fdopen-close'])
def test_library_backup_recovery_preserves_research_and_reader(tmp_path, monkeypatch, fault):
    root = tmp_path / 'Бібліотека'
    app = LibraryApp(root)
    workspace = app.create_workspace('Україна')
    foreign = app.create_workspace('Окрема бібліотека')
    topic = app.create_topic(workspace, 'Транспорт')
    child = app.create_topic(workspace, 'Čítanie', parent=topic)
    other = app.create_topic(foreign, 'Окремі дані')
    positions, bookmarks, paths = [], [], []
    state = rs.ReadingState(root)
    for i, (scope, selected) in enumerate(((workspace, topic), (workspace, child), (foreign, other))):
        path = tmp_path / f'Джерело {i}.txt'
        path.write_text(f'Український транспорт — synthetic sample {i}.', encoding='utf-8')
        paths.append(path)
        imported = app.import_file(scope, path, title=f'Назва {i}', language='uk')
        hits = app.search(scope, 'транспорт', mode='word', title=f'Назва {i}')
        assert len(hits) == 1 and hits[0].verified
        item = app.save_hit(scope, selected, hits[0].ref, hits[0].revision, note=f'Нотатка {i}')
        app.set_evidence_tags(scope, selected, item, ['Україна', 'transport'])
        page = ReadingDesk(app, scope, imported['edition']).page(1)
        assert page.verified
        positions.append(page.location)
        state.remember(page.location)
        bookmarks.append(state.add_bookmark(page.location, f'Закладка {i}'))
    def outputs(instance):
        reports = (instance.export_outline(workspace, topic),
                   matrix.export_matrix(instance, workspace, topic, format='csv'),
                   outline_export.export_topic_outline(instance, workspace, topic),
                   instance.export_review_matrix(workspace))
        assert all('Нотатка 0' in s and 'Нотатка 1' in s and 'Нотатка 2' not in s for s in reports)
        return reports, instance.evidence(workspace, topic), instance.evidence(workspace, child), instance.evidence(foreign, other)
    expected = outputs(app)
    db_before = snapshot(app)
    state_before = state.snapshot_bytes()
    originals_before = hashes(root/'originals')
    input_before = {p:sha256(p.read_bytes()).hexdigest() for p in paths}
    target = state.path.stat()
    target = (target.st_dev,target.st_ino)
    opened, closed = [], []
    primary = OSError('injected reading state read failure') if fault=='read-close' else ValueError('injected fdopen failure')
    secondary = OSError('injected cleanup failure')
    real_fdopen, real_close = rs.os.fdopen, rs.os.close
    class Stream:
        def __init__(self, real, fd): self.real, self.fd = real, fd
        def __enter__(self): return self
        def __exit__(self, *args): self.close()
        def fileno(self): return self.real.fileno()
        def read(self, size):
            self.real.read(size)
            raise primary
        def close(self):
            closed.append(self.fd)
            self.real.close()
            raise secondary
    def fdopen(fd, *args, **kwargs):
        info=rs.os.fstat(fd)
        if (info.st_dev, info.st_ino) != target or opened:
            return real_fdopen(fd,*args,**kwargs)
        opened.append(fd)
        if fault == 'fdopen-close': raise primary
        return Stream(real_fdopen(fd,*args,**kwargs),fd)
    def close(fd):
        match=fault=='fdopen-close' and opened==[fd] and not closed
        real_close(fd)
        if match:
            closed.append(fd)
            raise secondary
    if fault != 'none':
        failed=tmp_path/'failed-backup'
        with monkeypatch.context() as mp:
            mp.setattr(rs.os,'fdopen',fdopen)
            mp.setattr(rs.os,'close',close)
            with pytest.raises(type(primary)) as exc:
                app.backup(failed)
            assert exc.value is primary
            assert 'cleanup failure: OSError' in ' '.join(exc.value.__notes__)
            assert len(opened)==1 and closed==opened
            with pytest.raises(OSError): rs.os.fstat(opened[0])
        assert not (failed/'manifest.json').exists()
        assert snapshot(app)==db_before and state.snapshot_bytes()==state_before
        assert hashes(root/'originals')==originals_before
        assert not list(tmp_path.glob('.carr-library-backup-*'))
    backup=tmp_path/'backup'
    checksum=app.backup(backup)
    manifest=verify_backup(backup,checksum)
    assert manifest and len(checksum)==64
    backup_before=hashes(backup)
    restored=tmp_path/'Відновлено'
    restore_backup(backup,restored,expected_manifest_sha256=checksum)
    recovered=open_existing_library(restored)
    recovered_state=rs.ReadingState(restored)
    assert recovered_state.snapshot_bytes()==state_before
    assert outputs(recovered)==expected
    assert snapshot(recovered)==db_before
    for pos,mark in zip(positions,bookmarks):
        assert recovered_state.resume(pos.workspace,pos.edition)==pos
        assert recovered_state.bookmarks(pos.workspace,pos.edition)==(mark,)
        assert available_bookmarks(recovered,pos.workspace,pos.edition)==({'bookmark':mark,'current_revision':True},)
        assert ReadingDesk(recovered,pos.workspace,pos.edition).page(1).location==pos
    assert hashes(restored/'originals')==originals_before
    assert hashes(backup)==backup_before
    assert snapshot(app)==db_before and state.snapshot_bytes()==state_before
    assert {p:sha256(p.read_bytes()).hexdigest() for p in paths}==input_before
    assert not (restored/'.restore-incomplete').exists()
