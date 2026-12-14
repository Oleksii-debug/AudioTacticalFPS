"""Read-side TopicTree admission; independent of PR #300 write-side checks."""
import sqlite3
from pathlib import Path

import pytest

from carr_library.research.topic_tree import Topic, TopicTree


@pytest.fixture
def db():
    with sqlite3.connect(':memory:', isolation_level=None) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('CREATE TABLE workspace(id TEXT PRIMARY KEY)')
        conn.executemany('INSERT INTO workspace VALUES(?)', [('a',), ('b',)])
        conn.executescript(Path(__file__).with_name('topic_tree_candidate.sql').read_text())
        conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.rollback()
    conn.close()


@pytest.mark.parametrize('bad_name', ['', ' \t', 'a\x00b', 'x'*513, b'not text'])
@pytest.mark.parametrize('include_archived', [False, True])
def test_invalid_stored_name(db, bad_name, include_archived):
    tree = TopicTree(db, 'a')
    tree.create('r', 'original')
    db.execute('UPDATE research_topic SET name=? WHERE workspace=?', (bad_name, 'a'))
    with pytest.raises(ValueError, match='invalid topic name'):
        tree.list_topics(include_archived=include_archived)
    assert db.in_transaction
    assert db.execute('SELECT name FROM research_topic').fetchone()[0] == bad_name


@pytest.mark.parametrize('bad_id', ['', ' \t', 'x\x00y', 'x'*257, b'blob'])
def test_invalid_stored_identity(db, bad_id):
    db.execute('INSERT INTO research_topic VALUES(?,?,?,?,?,?)', ('a', bad_id, None, 'name', 0, 0))
    with pytest.raises(ValueError, match='invalid topic or workspace identity'):
        TopicTree(db, 'a').list_topics()


@pytest.mark.parametrize('field,value,message', [
    ('position', -1, 'invalid topic order'),
    ('position', 2**31, 'invalid topic order'),
    ('position', 1.5, 'invalid topic order'),
    ('position', 'broken', 'invalid topic order'),
    ('archived', 2, 'invalid topic archive state'),
    ('archived', 'broken', 'invalid topic archive state'),
])
def test_corrupt_numeric_metadata_not_coerced(db, field, value, message):
    tree = TopicTree(db, 'a')
    tree.create('r', 'original')
    # Simulate damaged/out-of-contract persisted records, not an ordinary write.
    db.execute('PRAGMA ignore_check_constraints=ON')
    db.execute(f'UPDATE research_topic SET {field}=? WHERE workspace=?', (value, 'a'))
    with pytest.raises(ValueError, match=message):
        tree.list_topics(include_archived=True)
    assert db.in_transaction


@pytest.mark.parametrize('field,maximum', [('name', 512), ('id', 256)])
@pytest.mark.parametrize('include_archived', [False, True])
def test_large_text_not_decoded_in_python(db, field, maximum, include_archived):
    tree = TopicTree(db, 'a')
    tree.create('r', 'original')
    db.execute(f'UPDATE research_topic SET {field}=? WHERE workspace=?', ('Ж'*200_000, 'a'))
    decoded_sizes = []

    def decode(raw):
        decoded_sizes.append(len(raw))
        return raw.decode('utf-8')

    db.text_factory = decode
    with pytest.raises(ValueError):
        tree.list_topics(include_archived=include_archived)
    assert all(size <= maximum*4 for size in decoded_sizes)
    assert db.in_transaction


def test_archive_parent_identity_and_exact_unicode_isolation(db):
    a, b = TopicTree(db, 'a'), TopicTree(db, 'b')
    original = 'и\u0306 Ž 漢字 🎼 '
    a.create('根', original)
    a.create('child', '🙂'*512, parent='根', position=2**31-1)
    a.create('archive', 'Archived', parent='根')
    a.archive('archive')
    b.create('根', 'Other workspace')
    db.execute('UPDATE research_topic SET name=? WHERE workspace=?', ('bad\x00', 'b'))
    assert a.list_topics() == (Topic('根', None, original, 0, False),
                               Topic('child', '根', '🙂'*512, 2**31-1, False))
    assert a.list_topics(include_archived=True)[1] == Topic('archive', '根', 'Archived', 0, True)
    with pytest.raises(ValueError):
        b.list_topics()
    assert db.execute('SELECT name FROM research_topic WHERE workspace=? AND id=?', ('a', '根')).fetchone()[0] == original


@pytest.mark.parametrize('bad_parent', ['', ' ', 'x\x00y', 'x'*257, b'blob', 'Ж'*200_000],
                         ids=[None, None, None, None, None, 'oversize-unicode-parent'])
def test_parent_malformed_even_in_archive_inventory(db, bad_parent):
    tree = TopicTree(db, 'a')
    tree.create('child', 'child')
    # Model a broken stored reference without disabling the service's FK guard.
    db.execute('PRAGMA defer_foreign_keys=ON')
    db.execute('UPDATE research_topic SET parent=? WHERE id=? AND workspace=?', (bad_parent, 'child', 'a'))
    sizes = []
    def decode(raw):
        sizes.append(len(raw))
        return raw.decode('utf-8')
    db.text_factory = decode
    with pytest.raises(ValueError, match='invalid topic or workspace identity'):
        tree.list_topics(include_archived=True)
    assert all(size <= 1024 for size in sizes)


@pytest.mark.parametrize('field', ['position', 'archived'])
def test_oversized_corrupt_numeric_field_not_transferred(db, field):
    tree = TopicTree(db, 'a')
    tree.create('child', 'child')
    db.execute('PRAGMA ignore_check_constraints=ON')
    db.execute(f'UPDATE research_topic SET {field}=? WHERE workspace=?', ('Ж'*200_000, 'a'))
    sizes = []
    def decode(raw):
        sizes.append(len(raw))
        return raw.decode('utf-8')
    db.text_factory = decode
    with pytest.raises(ValueError):
        tree.list_topics(include_archived=True)
    assert all(size <= 2048 for size in sizes)


class _TopicCloseFaultCursor(sqlite3.Cursor):
    def close(self):
        self.connection.topic_close_count += 1
        super().close()
        raise sqlite3.OperationalError('injected topic cursor close fault')


class _TopicCloseFaultConnection(sqlite3.Connection):
    topic_close_fault = False
    topic_restore_fault = False
    topic_close_count = 0

    def execute(self, sql, parameters=(), /):
        if ((self.topic_close_fault and 'ORDER BY parent IS NOT NULL,parent,position,id' in sql)
                or (self.topic_restore_fault and sql.startswith('SELECT ')
                    and ' FROM research_topic WHERE workspace=? AND id=?' in sql)):
            return self.cursor(factory=_TopicCloseFaultCursor).execute(sql, parameters)
        return super().execute(sql, parameters)


@pytest.mark.parametrize('include_archived', [False, True])
@pytest.mark.parametrize('bad_row', [False, True])
def test_topic_inventory_close_settles_before_return(tmp_path, include_archived, bad_row):
    path = tmp_path / 'Теми Ž.sqlite'
    db = sqlite3.connect(path, isolation_level=None, factory=_TopicCloseFaultConnection)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TABLE workspace(id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO workspace VALUES(?)', [('a',), ('b',)])
        db.executescript(Path(__file__).with_name('topic_tree_candidate.sql').read_text())
        db.execute('BEGIN IMMEDIATE')
        a, b = TopicTree(db, 'a'), TopicTree(db, 'b')
        a.create('root', 'Історія')
        a.create('later', 'Інша тема')
        b.create('root', 'Інша бібліотека')
        if bad_row:
            db.execute('UPDATE research_topic SET name=? WHERE workspace=? AND id=?', (' ', 'a', 'later'))
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        db.topic_close_fault = True
        if bad_row:
            with pytest.raises(ValueError, match='invalid topic name') as caught:
                a.list_topics(include_archived=include_archived)
            assert 'Topic inventory cursor cleanup also failed.' in caught.value.__notes__
        else:
            with pytest.raises(sqlite3.OperationalError, match='injected topic cursor close fault'):
                a.list_topics(include_archived=include_archived)
        assert db.topic_close_count == 1
        assert db.in_transaction
        db.rollback()
        db.topic_close_fault = False
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE research_topic SET name=? WHERE workspace=? AND id=?', ('Відновлено', 'a', 'later'))
        db.commit()
        db.execute('BEGIN')
        assert a.list_topics(include_archived=include_archived) == (
            Topic('later', None, 'Відновлено', 0, False),
            Topic('root', None, 'Історія', 0, False))
        assert b.list_topics(include_archived=include_archived) == (Topic('root', None, 'Інша бібліотека', 0, False),)
        db.rollback()
    finally:
        db.close()


@pytest.mark.parametrize('bad_row', [False, True])
def test_topic_restore_requires_settled_read_before_mutating(tmp_path, bad_row):
    path = tmp_path / 'Архів Ž.sqlite'
    db = sqlite3.connect(path, isolation_level=None, factory=_TopicCloseFaultConnection)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TABLE workspace(id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO workspace VALUES(?)', [('a',), ('b',)])
        db.executescript(Path(__file__).with_name('topic_tree_candidate.sql').read_text())
        db.execute('BEGIN IMMEDIATE')
        a, b = TopicTree(db, 'a'), TopicTree(db, 'b')
        for tree in (a, b):
            tree.create('root', 'Тема ' + tree.workspace)
            tree.archive('root')
        selected = a.list_topics(include_archived=True)[0]
        if bad_row:
            db.execute('UPDATE research_topic SET name=? WHERE workspace=? AND id=?', (' ', 'a', 'root'))
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        db.topic_restore_fault = True
        if bad_row:
            with pytest.raises(ValueError, match='invalid topic name') as caught:
                a.restore('root', expected=selected)
            assert 'Topic restore cursor cleanup also failed.' in caught.value.__notes__
        else:
            with pytest.raises(sqlite3.OperationalError, match='injected topic cursor close fault'):
                a.restore('root', expected=selected)
        assert db.topic_close_count == 1
        assert db.execute('SELECT archived FROM research_topic ORDER BY workspace').fetchall() == [(1,), (1,)]
        db.rollback()
        db.topic_restore_fault = False
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE research_topic SET name=? WHERE workspace=? AND id=?', (selected.name, 'a', 'root'))
        a.restore('root', expected=selected)
        db.commit()
        db.execute('BEGIN')
        assert a.list_topics() == (Topic('root', None, selected.name, 0, False),)
        assert b.list_topics(include_archived=True)[0].archived
        db.rollback()
    finally:
        db.close()
