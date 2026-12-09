"""Integration regression: retain write-side Unicode guards and bound read-side projection."""
import sqlite3
from pathlib import Path

import pytest
from carr_library.research.topic_tree import Topic, TopicTree


@pytest.fixture(params=['UTF-8', 'UTF-16le', 'UTF-16be'])
def db(request, tmp_path):
    with sqlite3.connect(tmp_path / 'Бібліотека.db', isolation_level=None) as conn:
        conn.execute(f"PRAGMA encoding='{request.param}'")
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('CREATE TABLE workspace(id TEXT PRIMARY KEY)')
        conn.executemany('INSERT INTO workspace VALUES(?)', [('a',), ('b',)])
        conn.executescript(Path(__file__).with_name('topic_tree_candidate.sql').read_text())
        conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.rollback()
    conn.close()


@pytest.mark.parametrize('archived', [False, True])
@pytest.mark.parametrize('char', ['a', 'ї', '漢', '🎼'])
def test_exact_maximum_unicode_projection(db, archived, char):
    tree = TopicTree(db, 'a')
    root = char * 256
    name = char * 512
    tree.create(root, name)
    tree.create('child', 'Українська / English', parent=root, position=2**31-1)
    TopicTree(db, 'b').create(root, 'Other scope')
    if archived:
        tree.archive(root)
    assert tree.list_topics(include_archived=True) == (
        Topic(root, None, name, 0, archived),
        Topic('child', root, 'Українська / English', 2**31-1, False),
    )
    assert len(tree.list_topics()) == (0 if archived else 2)
    assert db.in_transaction


@pytest.mark.parametrize('include_archived', [False, True])
@pytest.mark.parametrize('field,value', [
    ('id', '🎼' * 257), ('id', b'x' * 2049),
    ('name', '🎼' * 513), ('name', 'ї' * 60000),
    ('name', b'x' * 2050), ('name', '\x00'),
])
def test_corrupt_rows_rejected_without_large_python_projection(db, include_archived, field, value):
    tree = TopicTree(db, 'a')
    tree.create('r', 'Valid')
    db.execute(f'UPDATE research_topic SET {field}=? WHERE workspace=?', (value, 'a'))
    sizes = []
    def decode(raw):
        sizes.append(len(raw))
        return raw.decode('utf-8')
    db.text_factory = decode
    with pytest.raises(ValueError):
        tree.list_topics(include_archived=include_archived)
    assert all(n <= 2048 for n in sizes)
    assert db.in_transaction


@pytest.mark.parametrize('field,value', [
    ('position', -1), ('position', 2**31), ('position', 1.5),
    ('position', 'z'*60000), ('archived', -1), ('archived', 2),
    ('archived', 'z'*60000),
])
def test_invalid_numeric_projection(db, field, value):
    tree = TopicTree(db, 'a')
    tree.create('r', 'Valid')
    db.execute('PRAGMA ignore_check_constraints=ON')
    db.execute(f'UPDATE research_topic SET {field}=? WHERE workspace=?', (value, 'a'))
    with pytest.raises(ValueError):
        tree.list_topics(include_archived=True)
    assert db.in_transaction


@pytest.mark.parametrize('bad', ['x\ud800', '\udfff', 'x\x00y'])
def test_existing_unicode_write_guards_remain(db, bad):
    tree = TopicTree(db, 'a')
    with pytest.raises(ValueError):
        tree.create(bad, 'Valid')
    with pytest.raises(ValueError):
        tree.create('r', bad)
    assert tree.list_topics() == ()
