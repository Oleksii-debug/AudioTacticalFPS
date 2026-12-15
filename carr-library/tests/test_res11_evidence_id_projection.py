"""Bound corrupted saved-evidence IDs before SQLite returns them to Python."""
import sqlite3

import pytest

from carr_library.research import saved_evidence


@pytest.fixture
def evidence_db(monkeypatch):
    db = sqlite3.connect(':memory:')
    try:
        db.execute('PRAGMA foreign_keys=ON')
        # Minimal schema deliberately permits corrupt legacy values.
        db.execute('CREATE TABLE research_topic(workspace, id)')
        db.execute('CREATE TABLE research_evidence(workspace, topic, id, payload, checksum, note)')
        db.execute('INSERT INTO research_topic VALUES (?,?)', ('library', 'topic'))
        projected = []
        restored = []
        anchor = object()

        def observe(cursor, row):
            if len(row) == 4:
                projected.append(row[0])
            return row

        def restore(workspace, payload, checksum, load_page, attest_metadata,
                    *, attest_reference=None):
            assert callable(load_page) and callable(attest_metadata)
            assert callable(attest_reference)
            restored.append((workspace, payload, checksum))
            return (anchor,), ()

        db.row_factory = observe
        monkeypatch.setattr(saved_evidence, 'restore_evidence_snapshot', restore)
        store = saved_evidence.SavedEvidenceStore(db, 'library', lambda *_: None,
                                                  lambda *_: True)
        yield db, store, projected, restored, anchor
    finally:
        db.close()


@pytest.mark.parametrize('bad', [
    'a' * 257, 'a' * 1000000, 'ї' * 257, '\U0001f600' * 257,
    b'id', b'x' * 1000000, '', 'id\x00tail',
], ids=['ascii-limit', 'ascii-megabyte', 'cyrillic-limit', 'astral-limit',
        'blob', 'blob-megabyte', 'empty', 'nul'])
def test_invalid_identity_is_not_transferred(evidence_db, bad):
    db, store, projected, restored, _ = evidence_db
    db.execute('INSERT INTO research_evidence VALUES (?,?,?,?,?,?)',
               ('library', 'topic', bad, '{}', 'a' * 64, 'note'))
    before = db.total_changes
    with pytest.raises(ValueError, match='invalid topic or workspace identity'):
        store.list_saved('topic')
    assert projected == [None]
    assert restored == []
    assert db.total_changes == before
    assert db.execute('SELECT id FROM research_evidence').fetchone()[0] == bad


@pytest.mark.parametrize('good', [
    'a', 'a' * 256, 'ї' * 256, '\U0001f600' * 256,
    'Київ', 'výskum', 'e\u0301', ' id ',
], ids=['short', 'ascii-limit', 'cyrillic-limit', 'astral-limit',
        'ukrainian', 'slovak', 'combining', 'spaces'])
def test_valid_identity_round_trips_without_rewriting(evidence_db, good):
    db, store, projected, restored, anchor = evidence_db
    db.execute('INSERT INTO research_evidence VALUES (?,?,?,?,?,?)',
               ('library', 'topic', good, '{}', 'a' * 64, 'note'))
    db.execute('INSERT INTO research_evidence VALUES (?,?,?,?,?,?)',
               ('foreign', 'topic', 'x' * 1000000, '{}', 'a' * 64, 'foreign'))
    before = db.total_changes
    rows = store.list_saved('topic')
    assert projected == [good]
    assert restored == [('library', '{}', 'a' * 64)]
    assert len(rows) == 1 and rows[0].evidence_id == good
    assert rows[0].anchor is anchor and rows[0].note == 'note'
    assert rows[0].references == ()
    assert db.total_changes == before


def test_projection_preserves_persistent_database_on_reopen_and_cancel(tmp_path, monkeypatch):
    from hashlib import sha256

    path = tmp_path / 'evidence.sqlite'
    db = sqlite3.connect(path)
    try:
        db.execute('CREATE TABLE research_topic(workspace, id)')
        db.execute('CREATE TABLE research_evidence(workspace, topic, id, payload, checksum, note)')
        db.execute('INSERT INTO research_topic VALUES (?,?)', ('library', 'topic'))
        db.executemany('INSERT INTO research_evidence VALUES (?,?,?,?,?,?)', [
            ('library', 'topic', 'A-valid', '{}', 'a' * 64, 'original note'),
            ('library', 'topic', 'z' * 1000000, '{}', 'b' * 64, 'corrupt identity'),
            ('foreign', 'topic', 'x' * 1000000, '{}', 'c' * 64, 'foreign'),
        ])
        db.commit()
    finally:
        db.close()
    original = sha256(path.read_bytes()).digest()
    anchor = object()
    restored = []

    def restore(workspace, payload, checksum, load_page, attest_metadata,
                *, attest_reference=None):
        assert callable(attest_reference)
        restored.append((workspace, payload, checksum))
        return (anchor,), ()

    monkeypatch.setattr(saved_evidence, 'restore_evidence_snapshot', restore)
    for cancel_after_first in (False, False, True):
        restored.clear()
        projected = []
        db = sqlite3.connect(path)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN')
            def observe(cursor, row):
                if len(row) == 4:
                    projected.append(row[0])
                return row
            db.row_factory = observe
            store = saved_evidence.SavedEvidenceStore(db, 'library', lambda *_: None,
                                                      lambda *_: True)
            stopped = False
            rows = store.iter_saved('topic', cancelled=lambda: stopped)
            first = next(rows)
            assert (first.evidence_id, first.note, first.checksum) == (
                'A-valid', 'original note', 'a' * 64)
            assert first.anchor is anchor
            if cancel_after_first:
                stopped = True
                with pytest.raises(TimeoutError, match='cancelled or timed out'):
                    next(rows)
            else:
                with pytest.raises(ValueError, match='invalid topic or workspace identity'):
                    next(rows)
            assert projected == ['A-valid', None]
            assert restored == [('library', '{}', 'a' * 64)]
            assert db.total_changes == 0
        finally:
            db.rollback()
            db.close()
        assert sha256(path.read_bytes()).digest() == original
