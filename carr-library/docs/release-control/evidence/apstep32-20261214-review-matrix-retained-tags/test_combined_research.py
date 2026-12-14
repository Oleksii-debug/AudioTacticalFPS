"""Three received-scope overlays: ordinary research, cancelled export, backup and reopen."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import shutil
import sqlite3

import pytest
from carr_library.application import LibraryApp
from carr_library.research import notebook_search as nb, review_matrix as matrix, export_file as export
from carr_library.library_backup import verify_backup, restore_backup


class CursorFault:
    def __init__(self, real, primary, cleanup):
        self.real, self.primary, self.cleanup = real, primary, cleanup
        self.closes = 0

    def __iter__(self):
        for row in self.real:
            raise self.primary
            yield row

    def close(self):
        self.closes += 1
        self.real.close()
        raise self.cleanup


class ConnectionFault:
    def __init__(self, real, marker, primary, cleanup, cursors):
        self.real, self.marker, self.primary, self.cleanup, self.cursors = real, marker, primary, cleanup, cursors

    def __getattr__(self, name):
        return getattr(self.real, name)

    def execute(self, sql, params=()):
        cursor = self.real.execute(sql, params)
        if self.marker in sql:
            fault = CursorFault(cursor, self.primary, self.cleanup)
            self.cursors.append(fault)
            return fault
        return cursor


def integrity(app):
    with app.read() as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        return tuple(db.iterdump())


def original_hashes(app):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}


@pytest.mark.parametrize('fault_kind', [RuntimeError, sqlite3.OperationalError], ids=['read', 'sqlite'])
def test_three_fixes_same_library_backup_and_retry(tmp_path, monkeypatch, fault_kind):
    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Дослідницька бібліотека')
    foreign = app.create_workspace('Other workspace')
    parent = app.create_topic(workspace, 'Тема')
    topic = app.create_topic(workspace, 'Citácia', parent=parent)
    other = app.create_topic(foreign, 'Other scope')
    text = 'Exact shared phrase. Україна.\r\nSeparate second sentence.'
    local = app.add_text(workspace, 'Original edition', text, edition_id='edition', language='uk')
    assert local['state'] == 'complete'
    hit, = app.search(workspace, 'Exact shared phrase')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Reviewed local note')
    app.set_evidence_tags(workspace, topic, evidence, ('method', 'Їжак'))
    foreign_data = app.add_text(foreign, 'Foreign source', text, edition_id='edition')
    assert foreign_data['state'] == 'complete'
    foreign_hit, = app.search(foreign, 'Exact shared phrase')
    app.save_hit(foreign, other, foreign_hit.ref, foreign_hit.revision, 'Foreign private note')
    expected_hit = app.get_notebook_hit(workspace, topic, evidence)
    expected_csv = app.export_review_matrix(workspace)
    assert expected_hit.evidence.anchor.quote == 'Exact shared phrase'
    assert 'Reviewed local note' in expected_csv and 'Foreign private note' not in expected_csv
    dump = integrity(app)
    hashes = original_hashes(app)
    destination = tmp_path / 'Дослідження.csv'
    destination.write_bytes(b'previous approved export')
    observations = []

    for marker, invoke in (
        (' FROM research_evidence_tag e LEFT JOIN research_tag t ',
         lambda: app.get_notebook_hit(workspace, topic, evidence)),
        ('FROM research_evidence_tag e LEFT JOIN research_tag t',
         lambda: app.export_review_matrix(workspace)),
    ):
        original_read = app.read
        primary, cleanup = fault_kind('primary source read'), OSError('secondary cursor close')
        cursors = []

        @contextmanager
        def fault_read(*args, **kwargs):
            with original_read(*args, **kwargs) as conn:
                yield ConnectionFault(conn, marker, primary, cleanup, cursors)

        with monkeypatch.context() as patch:
            patch.setattr(app, 'read', fault_read)
            with pytest.raises(BaseException) as result:
                invoke()
        assert len(cursors) == 1 and cursors[0].closes == 1
        with pytest.raises(sqlite3.ProgrammingError):
            cursors[0].real.fetchone()
        observations.append(result.value is primary and bool(getattr(result.value, '__notes__', ())))
        assert integrity(app) == dump
        assert original_hashes(app) == hashes

    stopped = False
    observed = False
    real_fingerprint = export._content_fingerprint
    real_close = export.os.close
    inside = False

    def fingerprint(*args, **kwargs):
        nonlocal inside
        inside = True
        try:
            return real_fingerprint(*args, **kwargs)
        finally:
            inside = False

    def close(fd):
        nonlocal stopped, observed
        real_close(fd)
        if inside:
            stopped = observed = True

    with monkeypatch.context() as patch:
        patch.setattr(export, '_content_fingerprint', fingerprint)
        patch.setattr(export.os, 'close', close)
        try:
            export.capture_export_destination(destination, private_root=root, cancelled=lambda: stopped)
        except TimeoutError:
            observations.append(True)
        else:
            observations.append(False)
    assert observed and stopped
    assert destination.read_bytes() == b'previous approved export'
    assert not list(tmp_path.glob('.research-export-*'))

    # Fresh ordinary read, reviewed overwrite, independent backup/verification,
    # removal of the temporary source library, and separate-root restoration.
    assert app.get_notebook_hit(workspace, topic, evidence) == expected_hit
    approval = export.capture_export_destination(destination, private_root=root)
    receipt = export.write_export(destination, app.export_review_matrix(workspace), private_root=root, approval=approval)
    assert receipt.path == destination and destination.read_bytes() == expected_csv.encode('utf-8')
    saved_export = sha256(destination.read_bytes()).hexdigest()
    snapshot = tmp_path / 'backup'
    digest = app.backup(snapshot)
    verify_backup(snapshot, digest)
    assert integrity(app) == dump and original_hashes(app) == hashes
    shutil.rmtree(root)
    restored = tmp_path / 'restored'
    restore_backup(snapshot, restored, digest)
    reopened = LibraryApp(restored)
    assert reopened.get_notebook_hit(workspace, topic, evidence) == expected_hit
    assert reopened.export_review_matrix(workspace) == expected_csv
    assert original_hashes(reopened) == hashes
    integrity(reopened)
    assert sha256(destination.read_bytes()).hexdigest() == saved_export
    assert not list(tmp_path.glob('.research-export-*'))
    assert observations == [True, True, True], observations
