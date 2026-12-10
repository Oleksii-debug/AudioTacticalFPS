"""Reject damaged evidence before transferring oversized SQLite text to Python."""
import sqlite3
from unittest.mock import Mock

import pytest

from carr_library.research import saved_evidence as module


@pytest.fixture
def db():
    connection = sqlite3.connect(':memory:')
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executescript("""
        CREATE TABLE research_topic(workspace TEXT,id TEXT);
        CREATE TABLE research_evidence(workspace TEXT,topic TEXT,id TEXT,
            payload TEXT,checksum TEXT,note TEXT);
        INSERT INTO research_topic VALUES('w','t');
        INSERT INTO research_topic VALUES('other','t');
    """)
    connection.execute('BEGIN')
    yield connection
    connection.close()


@pytest.mark.parametrize('payload,checksum,note', [
    ('x' * (module.MAX_PAYLOAD + 1), 'a' * 64, ''),
    ('я' * (module.MAX_PAYLOAD // 2 + 1), 'a' * 64, ''),
    ('valid', 'a' * 64, 'я' * 200001),
    ('valid', 'a' * 64 + '\x00suffix', ''),
    (b'valid', 'a' * 64, ''),
    ('valid', b'a' * 64, ''),
    ('valid', 'a' * 64, b'note'),
], ids=[
    'oversized_ascii_payload', 'oversized_utf8_payload', 'oversized_note',
    'nul_checksum', 'blob_payload', 'blob_checksum', 'blob_note',
])
def test_both_read_paths_reject_invalid_rows_before_restoration(db, monkeypatch, payload, checksum, note):
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('w','t','bad',payload,checksum,note))
    raw = db.execute('SELECT ' + module._READ_COLUMNS + ' FROM research_evidence').fetchone()
    assert raw == (None, None, None)
    restore = Mock(side_effect=AssertionError('invalid row reached source restoration'))
    monkeypatch.setattr(module, 'restore_evidence_snapshot', restore)
    store = module.SavedEvidenceStore(db, 'w', Mock(), Mock())
    with pytest.raises(ValueError, match='invalid evidence snapshot size'):
        store.get_saved('t', 'bad')
    with pytest.raises(ValueError, match='invalid evidence snapshot size'):
        store.list_saved('t')
    restore.assert_not_called()


def test_scoped_valid_projection_and_unknown_record(db, monkeypatch):
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('w','t','good','Українська цитата','a'*64,'Нотатка'))
    db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
               ('other','t','bad','x'*(module.MAX_PAYLOAD+1),'a'*64,''))
    anchor = object()
    restore = Mock(return_value=((anchor,), ()))
    monkeypatch.setattr(module, 'restore_evidence_snapshot', restore)
    store = module.SavedEvidenceStore(db, 'w', Mock(), Mock())
    row = store.get_saved('t', 'good')
    assert row.anchor is anchor and row.note == 'Нотатка' and row.references == ()
    assert store.list_saved('t') == (row,)
    with pytest.raises(ValueError, match='unknown evidence'):
        store.get_saved('t', 'bad')
    assert restore.call_count == 2
