"""Selected outline metadata is bounded before crossing SQLite into Python."""
import sqlite3

import pytest
from carr_library.research import outline_export as outline


@pytest.fixture
def db():
    # Deliberately relaxed schema to exercise corrupted stored metadata.
    connection = sqlite3.connect(':memory:')
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executescript('''
        CREATE TABLE research_topic(workspace,id,parent,name,position,archived);
        CREATE TABLE research_tag(workspace,id,name);
        CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
    ''')
    connection.execute('BEGIN')
    connection.executemany('INSERT INTO research_topic VALUES(?,?,?,?,?,?)', [
        ('w','root',None,'Дослідження',0,0),
        ('w','b','root','Železnica',1,0),
        ('w','a','root','Україна',1,0),
        ('w','archived','root','Archive',0,1),
        ('other','root',None,'Private',0,0),
    ])
    connection.executemany('INSERT INTO research_tag VALUES(?,?,?)', [
        ('w','t1','Україна'),('w','t2','Železnica'),('other','t1','Private')])
    connection.executemany('INSERT INTO research_evidence_tag VALUES(?,?,?,?)', [
        ('w','root','e','t1'),('w','root','e','t2'),('other','root','e','t1')])
    try:
        yield connection
    finally:
        connection.close()


def monitor(db):
    seen = []
    def factory(cursor, row):
        seen.extend(len(value) for value in row if isinstance(value, (str, bytes)))
        return row
    db.row_factory = factory
    return seen


# Keep oversized payloads out of Windows' bounded PYTEST_CURRENT_TEST value.
@pytest.mark.parametrize('column,identity,value', [
    ('name','root','я'*6000), ('name','a','я'*6000),
    ('name','a',b'x'*6000), ('id','a','x'*6000),
    ('position','a','x'*6000), ('position','a',b'x'*6000),
], ids=[
    'root-name-unicode-overflow', 'child-name-unicode-overflow',
    'child-name-bytes-overflow', 'child-id-text-overflow',
    'child-position-text-overflow', 'child-position-bytes-overflow',
])
def test_topic_fields_rejected_without_large_transfer(db, column, identity, value):
    db.execute(f'UPDATE research_topic SET {column}=? WHERE workspace=? AND id=?',
               (value,'w',identity))
    seen = monitor(db)
    with pytest.raises(ValueError):
        outline._branch(db,'w','root',lambda:None)
    assert max(seen, default=0) <= 512


@pytest.mark.parametrize('column,value', [
    ('name','я'*6000), ('name',b'x'*6000), ('id','x'*6000), ('id',b'x'*6000),
], ids=[
    'tag-name-unicode-overflow', 'tag-name-bytes-overflow',
    'tag-id-text-overflow', 'tag-id-bytes-overflow',
])
def test_tag_fields_rejected_without_large_transfer(db, column, value):
    db.execute(f'UPDATE research_tag SET {column}=? WHERE workspace=? AND id=?',
               (value,'w','t1'))
    if column == 'id':
        db.execute("UPDATE research_evidence_tag SET tag=? WHERE workspace='w' AND tag='t1'",(value,))
    seen = monitor(db)
    with pytest.raises(ValueError):
        outline._tags(db,'w','root','e')
    assert max(seen, default=0) <= 512


def test_selected_branch_ignores_archives_and_other_workspaces(db):
    db.execute("UPDATE research_topic SET name=? WHERE workspace='other' OR archived=1", ('x'*6000,))
    before = db.total_changes
    rows = outline._branch(db,'w','root',lambda:None)
    assert [(item.id,number) for item,number in rows] == [('root',(1,)),('a',(1,1)),('b',(1,2))]
    assert db.total_changes == before


def test_valid_unicode_tag_order_and_maximum(db):
    db.execute("UPDATE research_tag SET name=? WHERE workspace='w' AND id='t1'", ('😀'*512,))
    assert outline._tags(db,'w','root','e') == ['Železnica','😀'*512]


def test_missing_scoped_tag_fails(db):
    db.execute("DELETE FROM research_tag WHERE workspace='w' AND id='t1'")
    with pytest.raises(ValueError):
        outline._tags(db,'w','root','e')


def test_tag_cancellation_after_first_row(db):
    rows = []
    def factory(cursor,row):
        rows.append(row)
        return row
    db.row_factory = factory
    def check():
        if rows:
            raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError,match='cancelled'):
        outline._tags(db,'w','root','e',check=check)
    assert len(rows)==1


def test_duplicate_tag_names_rejected(db):
    db.execute("UPDATE research_tag SET name='Україна' WHERE workspace='w' AND id='t2'")
    with pytest.raises(ValueError,match='duplicate'):
        outline._tags(db,'w','root','e')


def test_tag_count_limit(db,monkeypatch):
    monkeypatch.setattr(outline,'MAX_TAGS',1)
    with pytest.raises(ValueError,match='tag limit'):
        outline._tags(db,'w','root','e')
