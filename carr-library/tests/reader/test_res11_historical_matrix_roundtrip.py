"""Exercise real saved spans, context re-resolution and CSV with synthetic files.

The caller's historical loader and metadata attestor are deliberately local
fixtures, not LibraryApp's retained-asset/PDF attestation implementation.
"""
import csv
from dataclasses import replace
from hashlib import sha256
import io
import json
import sqlite3

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, digest, make_anchor
from carr_library.reader.context import open_context
from carr_library.research.saved_evidence import SavedEvidenceStore
from carr_library.research import review_matrix as matrix


@pytest.fixture
def library(tmp_path, monkeypatch):
    path=tmp_path/'research.sqlite'
    db=sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript('''
        CREATE TABLE research_topic(workspace,id,parent,name,position,archived,PRIMARY KEY(workspace,id));
        CREATE TABLE research_evidence(workspace,topic,id,payload,checksum,note,PRIMARY KEY(workspace,topic,id));
        CREATE TABLE research_tag(workspace,id,name,PRIMARY KEY(workspace,id));
        CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
        CREATE TABLE catalog_membership(workspace,collection,edition);
    ''')
    db.execute('BEGIN')
    db.executemany('INSERT INTO research_topic VALUES(?,?,?,?,?,?)',[
        ('w','topic',None,'Історія / History',0,0),('other','topic',None,'Private',0,0)])
    db.execute('INSERT INTO catalog_membership VALUES(?,?,?)',('w','selected','e'))
    sources={}
    metadata={}
    def source(revision,pages,meta,edition='e',workspace='w'):
        raw=json.dumps(pages,ensure_ascii=False).encode('utf-8')
        file=tmp_path/(workspace+'-'+revision+'.json')
        file.write_bytes(raw)
        identity=Identity(workspace,edition,sha256(raw).hexdigest(),revision)
        sources[identity]=file
        metadata[identity]=meta
        return identity
    pages=['Вступ: точна цитата','Second page; заключення.']
    loc1=Locator('physical_page',1,'i',False)
    loc2=Locator('physical_page',2,'ii',True)
    meta=Metadata('Автор','Перший заголовок','I','First')
    old=source('old',pages,meta)
    newmeta=Metadata('Author','Updated title','II','Second')
    newpages=['Updated edition — nový text']
    new=source('new',newpages,newmeta)
    logical=Locator('logical_segment',1)
    outside=source('outside',['Excluded quotation'],meta,edition='excluded')
    other=source('private',['Private note'],meta,workspace='other')
    def load(identity,locator):
        if identity not in sources:
            raise ValueError('missing historical source')
        raw=sources[identity].read_bytes()
        if sha256(raw).hexdigest()!=identity.asset_sha256:
            raise ValueError('original source changed')
        return identity,locator,json.loads(raw)[locator.index-1],True
    def attest(identity,meta):
        return metadata.get(identity)==meta
    a=make_anchor(old,loc1,pages[0],7,len(pages[0]),meta,text_verified=True)
    b=make_anchor(old,loc2,pages[1],0,11,meta,text_verified=True)
    c=make_anchor(new,logical,newpages[0],0,len(newpages[0]),newmeta,text_verified=True)
    d=make_anchor(outside,logical,'Excluded quotation',0,8,meta,text_verified=True)
    p=make_anchor(other,logical,'Private note',0,7,meta,text_verified=True)
    store=SavedEvidenceStore(db,'w',load,attest)
    store.save('topic','old',(a,b),'Old note')
    store.save('topic','new',c,'New note')
    store.save('topic','excluded',d,'Excluded note')
    SavedEvidenceStore(db,'other',load,attest).save('topic','old',p,'Private note')
    db.commit()
    db.close()
    db=sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('BEGIN')
    store=SavedEvidenceStore(db,'w',load,attest)
    class Catalog:
        def __init__(self,connection,workspace):
            assert connection is db and workspace=='w'
        def _active_collection(self,collection):
            assert collection=='selected'
    monkeypatch.setattr(matrix,'Catalog',Catalog)
    monkeypatch.setattr(matrix,'_snapshot',lambda catalog:None)
    def export(**kwargs):
        return matrix.export_review_matrix(db,'w',load,attest,collection='selected',**kwargs)
    try:
        yield db,store,export,sources,metadata,(old,new,outside,other),(a,b,c),load
    finally:
        db.close()


def test_reopen_old_and_new_revisions_preserve_exact_anchors_and_notes(library):
    db,store,export,sources,metadata,identities,anchors,load=library
    a,b,c=anchors
    original={key:sha256(file.read_bytes()).hexdigest() for key,file in sources.items()}
    saved=store.get_saved('topic','old')
    assert saved.anchors==(a,b)
    context=open_context('w',saved.anchors,load)
    assert context.clipboard('w',0,'quote',load)==a.quote
    assert context.clipboard('w',1,'quote',load)==b.quote
    assert 'printed page unverified' in context.clipboard('w',0,'citation',load)
    assert 'p. ii (PDF page 2)' in context.clipboard('w',1,'citation',load)
    store.edit_note('topic','old','Edited research note')
    changed=store.get_saved('topic','old')
    assert changed.checksum==saved.checksum and changed.anchors==saved.anchors
    before=db.total_changes
    rows=list(csv.DictReader(io.StringIO(export())))
    assert db.total_changes==before and len(rows)==3
    assert [json.loads(row['revision_id_json']) for row in rows]==['new','old','old']
    assert [json.loads(row['quotation_json']) for row in rows]==[c.quote,a.quote,b.quote]
    assert [json.loads(row['printed_page_json']) for row in rows]==[None,None,'ii']
    assert [json.loads(row['title_json']) for row in rows]==['Updated title','Перший заголовок','Перший заголовок']
    assert [json.loads(row['research_note_json']) for row in rows]==['New note','Edited research note','Edited research note']
    assert [int(row['end'])-int(row['start']) for row in rows]==[len(c.quote),len(a.quote),len(b.quote)]
    assert all(json.loads(row['workspace_id_json'])=='w' for row in rows)
    assert 'Private note' not in export() and 'Excluded note' not in export()
    assert original=={key:sha256(file.read_bytes()).hexdigest() for key,file in sources.items()}


@pytest.mark.parametrize('fault', ['missing','bytes','metadata','checksum','offset','workspace'])
def test_reopen_rejects_bad_historical_identity_even_outside_collection(library,fault):
    db,store,export,sources,metadata,identities,anchors,load=library
    old,new,outside,other=identities
    if fault=='missing':
        del sources[outside]
    elif fault=='bytes':
        sources[outside].write_bytes(b'changed original')
    elif fault=='metadata':
        metadata[outside]=replace(metadata[outside],title='Wrong revision title')
    else:
        payload,checksum=db.execute("SELECT payload,checksum FROM research_evidence WHERE workspace='w' AND id='excluded'").fetchone()
        data=json.loads(payload)
        if fault=='checksum':
            checksum='0'*64
        else:
            if fault=='offset': data['anchors'][0]['start']=1
            else: data['anchors'][0]['identity']['workspace']='other'
            payload=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            checksum=digest(payload)
        db.execute("UPDATE research_evidence SET payload=?,checksum=? WHERE workspace='w' AND id='excluded'",(payload,checksum))
    with pytest.raises(ValueError):
        export()


def test_copy_revalidates_current_historical_bytes(library):
    db,store,export,sources,metadata,identities,anchors,load=library
    saved=store.get_saved('topic','old')
    context=open_context('w',saved.anchors,load)
    sources[identities[0]].write_bytes(b'not the same original')
    with pytest.raises(ValueError,match='original source changed'):
        context.clipboard('w',0,'quote',load)


def test_cancelled_matrix_never_returns_partial_rows(library):
    db,store,export,sources,metadata,identities,anchors,load=library
    checks=0
    def stopped():
        nonlocal checks
        checks+=1
        return checks>=30
    with pytest.raises(TimeoutError):
        export(cancelled=stopped)
    assert checks==30
