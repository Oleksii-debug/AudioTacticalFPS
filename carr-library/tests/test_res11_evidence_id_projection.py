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

        def restore(*args):
            restored.append(args[:3])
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
