"""Real SQLite projection and CSV boundaries; controlled historical attestations."""
import csv
import io
import json
import sqlite3
from types import SimpleNamespace as NS

import pytest
from carr_library.research import review_matrix as matrix


@pytest.fixture
def scenario(monkeypatch):
    db = sqlite3.connect(':memory:')
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript('''
        CREATE TABLE research_topic(workspace,id,parent,name,position,archived);
        CREATE TABLE research_tag(workspace,id,name);
        CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
        CREATE TABLE catalog_membership(workspace,collection,edition);
    ''')
    db.execute('BEGIN')
    db.executemany('INSERT INTO research_topic VALUES(?,?,?,?,?,?)', [
        ('w','root',None,'Методи / Methods',0,0),
        ('w','child','root','Дослідження',0,0),
        ('w','hidden','root','Archived',1,1),
        ('other','child',None,'Outside',0,0),
    ])
    db.execute('INSERT INTO catalog_membership VALUES(?,?,?)', ('w','selected','edition'))
    def anchor(index, revision='r1', kind='physical_page', verified=False):
        quote='точний уривок' if index == 1 else 'exact quote'
        return NS(identity=NS(edition_id='edition',revision=revision,asset_sha256='a'*64),
            locator=NS(kind=kind,index=index,printed='iv' if verified else 'unverified',verified=verified),
            metadata=NS(title='=Title',author='Автор',edition='II',volume=None),
            quote=quote,raw_sha256='b'*64,start=0,end=len(quote))
    a,b,c=anchor(1),anchor(2,verified=True),anchor(1,'r2','logical_segment')
    records={'child':[NS(topic_id='child',evidence_id='e',anchor=a,anchors=(a,b),note='=note',references=()),
                      NS(topic_id='child',evidence_id='e2',anchor=c,anchors=(c,),note='new note',references=())],
             'hidden':[NS(topic_id='hidden',evidence_id='hidden',anchor=a,anchors=(a,),note='hidden',references=())]}
    class Catalog:
        def __init__(self, connection, workspace):
            assert connection is db and workspace == 'w'
        def _active_collection(self, collection):
            assert collection == 'selected'
    class Store:
        def __init__(self, connection, workspace, load, attest):
            assert connection is db and workspace == 'w'
        def iter_saved(self, topic, *, cancelled):
            for record in records.get(topic,()):
                if cancelled():
                    raise TimeoutError('stopped')
                yield record
    monkeypatch.setattr(matrix,'Catalog',Catalog)
    monkeypatch.setattr(matrix,'_snapshot',lambda catalog:None)
    monkeypatch.setattr(matrix,'SavedEvidenceStore',Store)
    monkeypatch.setattr(matrix,'format_citation',lambda a: f'{a.identity.revision}:{a.locator.index}')
    def add_tag(name, n=0, workspace='w', topic='child', evidence='e'):
        identity=f'tag{n}'
        db.execute('INSERT INTO research_tag VALUES(?,?,?)',(workspace,identity,name))
        db.execute('INSERT INTO research_evidence_tag VALUES(?,?,?,?)',(workspace,topic,evidence,identity))
    def export(**kwargs):
        return matrix.export_review_matrix(db,'w',lambda *a:None,lambda *a:True,**kwargs)
    try:
        yield db,add_tag,export,records
    finally:
        db.close()


def read(output):
    return list(csv.DictReader(io.StringIO(output)))


@pytest.mark.parametrize('bad', ['x'*513, '😀'*513, b'bytes', 'a\x00b', '   ', '', 12, None])
def test_invalid_stored_tag_rejected(scenario,bad):
    db,tag,export,_=scenario
    tag(bad)
    with pytest.raises(ValueError,match='tag|topic name'):
        export()


def test_too_many_tags_rejected(scenario):
    db,tag,export,_=scenario
    for n in range(101): tag(f'name{n}',n)
    with pytest.raises(ValueError,match='tags'):
        export()


@pytest.mark.parametrize('column,value', [('name','x'*513),('name',b'bytes'),('name','x\x00y'),
    ('name',' '),('id','x'*257),('parent','x'*257),('position',-1),('position',1.25),
    ('archived',2),('archived','false')])
def test_damaged_topic_rejected(scenario,column,value):
    db,tag,export,_=scenario
    db.execute(f'UPDATE research_topic SET {column}=? WHERE workspace=? AND id=?',(value,'w','child'))
    with pytest.raises(ValueError,match='topic'):
        export()


@pytest.mark.parametrize('field', ['name','tag'])
def test_oversized_sqlite_value_never_transferred(scenario,field):
    db,tag,export,_=scenario
    if field=='name':
        db.execute("UPDATE research_topic SET name=? WHERE workspace='w' AND id='child'",('x'*1000000,))
    else:
        tag('x'*1000000)
    def row_factory(cursor,row):
        assert all(not isinstance(v,(str,bytes)) or len(v)<=2048 for v in row), 'oversized SQLite transfer'
        return row
    db.row_factory=row_factory
    with pytest.raises(ValueError,match='topic|tags'):
        export()


def test_scope_revision_unknown_page_csv_round_trip(scenario):
    db,tag,export,_=scenario
    for n,name in enumerate(('😀'*512,'=SUM(1,2)','Україна','alpha','Žilina')): tag(name,n)
    tag('outside'*1000,0,workspace='other')
    tag('hidden tag',8,topic='hidden',evidence='hidden')
    before=db.total_changes
    result=export(collection='selected')
    assert result==export(collection='selected')
    rows=read(result)
    assert len(rows)==3 and db.total_changes==before
    assert [json.loads(row['revision_id_json']) for row in rows]==['r1','r1','r2']
    assert [json.loads(row['quotation_json']) for row in rows]==['точний уривок','exact quote','точний уривок']
    assert [json.loads(row['printed_page_json']) for row in rows]==[None,'iv',None]
    assert [row['locator_kind'] for row in rows]==['physical_page','physical_page','logical_segment']
    assert [row['source_slice'] for row in rows]==['1','2','1']
    assert [json.loads(row['research_note_json']) for row in rows]==['=note','=note','new note']
    assert json.loads(rows[0]['topic_path_json'])==['Методи / Methods','Дослідження']
    assert json.loads(rows[0]['tags_json'])==sorted(('😀'*512,'=SUM(1,2)','Україна','alpha','Žilina'))
    assert 'outside' not in result and 'hidden tag' not in result
    assert all(not cell or cell[0] not in '=+-@\t\r\n' for row in rows for cell in row.values())


def test_100_tags_allowed(scenario):
    db,tag,export,_=scenario
    names=[f'тег{n}' for n in range(100)]
    for n,name in enumerate(names): tag(name,n)
    assert json.loads(read(export())[0]['tags_json'])==sorted(names)


def test_cancellation_inside_tag_read(scenario):
    db,tag,export,_=scenario
    for n in range(50): tag(f'name{n}',n)
    observed=False
    def trace(sql):
        nonlocal observed
        if 'FROM research_evidence_tag' in sql: observed=True
    checks=0
    def cancelled():
        nonlocal checks
        if observed: checks+=1
        return checks>=10
    db.set_trace_callback(trace)
    with pytest.raises(TimeoutError): export(cancelled=cancelled)
    assert checks==10


def test_workspace_topic_count_limit(scenario,monkeypatch):
    db,tag,export,_=scenario
    monkeypatch.setattr(matrix,'MAX_TOPICS',2)
    with pytest.raises(ValueError,match='Too many topics'): export()


def test_membership_filter_preserves_other_revision(scenario):
    db,tag,export,records=scenario
    # Controlled historical-store records precede membership filtering.
    records['child'][0].anchor.identity.edition_id='excluded'
    rows=read(export(collection='selected'))
    assert len(rows)==1 and json.loads(rows[0]['revision_id_json'])=='r2'
