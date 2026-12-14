"""Two independent process phases using the original and corrected package."""
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import sys
import socket
from unittest.mock import patch

base = Path(sys.argv[1]).resolve()
phase = sys.argv[2]
package = Path(sys.argv[3]).resolve()
sys.path.insert(0, str(package))
import carr_library
from carr_library import application
from carr_library.application import LibraryApp
from carr_library.research.query_manager import QueryManager
assert Path(carr_library.__file__).resolve().is_relative_to(package)


def git_blob(path):
    data = path.read_bytes()
    return sha256(data).hexdigest()


def snapshot(app, workspace, topic, query):
    m = QueryManager(app, workspace, topic)
    with closing(sqlite3.connect(app.database)) as db:
        integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
        version = db.execute('PRAGMA user_version').fetchone()[0]
        rows = [list(r) for r in db.execute('SELECT workspace,topic,id,name,query,field,result_limit,archived FROM research_saved_query ORDER BY workspace,topic,id')]
    return dict(query=asdict(m.get(query)), evidence=[dict(id=e.evidence_id, quote=e.anchor.quote, note=e.note) for e in app.evidence(workspace,topic)], query_rows=rows, schema=version, integrity=integrity, assets={p.relative_to(app.root).as_posix():git_blob(p) for p in app.assets_dir.rglob('*') if p.is_file()})


def run():
    app = LibraryApp(base/'library')
    state_file=base/'old_state.json'
    if phase=='create':
        workspace=app.create_workspace('Old package library')
        topic=app.create_topic(workspace,'Old topic')
        app.add_text(workspace,'Old original','Railway history and archives. Незмінний матеріал.')
        hit,=app.search(workspace,'history')
        app.save_hit(workspace,topic,hit.ref,hit.revision,'Стара примітка')
        query=QueryManager(app,workspace,topic).create('Старий запит','history')
        state=dict(workspace=workspace,topic=topic,query=query.id,snapshot=snapshot(app,workspace,topic,query.id))
        state_file.write_text(json.dumps(state,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
        print(json.dumps({'phase':phase,'state_sha256':git_blob(state_file),'schema':state['snapshot']['schema'],'integrity':state['snapshot']['integrity'],'evidence':len(state['snapshot']['evidence'])},ensure_ascii=False))
        return
    state=json.loads(state_file.read_text())
    workspace,topic,query=state['workspace'],state['topic'],state['query']
    before=snapshot(app,workspace,topic,query)
    assert before==state['snapshot']
    manager=QueryManager(app,workspace,topic)
    definition=manager.get(query)
    assert manager.run(definition)[0].evidence.anchor.quote=='history'
    if phase=='corrected':
        primary=RuntimeError('old library observer interrupted')
        state_signal={'inside':False,'raised':False,'complete':False}
        real=application._schema_signature
        def signature(db):
            state_signal['inside']=True
            try:
                db.execute('WITH RECURSIVE n(v) AS (SELECT 1 UNION ALL SELECT v+1 FROM n WHERE v<20000) SELECT sum(v) FROM n').fetchone()
                state_signal['complete']=True
            finally:
                state_signal['inside']=False
            return real(db)
        def observer():
            if state_signal['inside'] and not state_signal['raised']:
                state_signal['raised']=True
                raise primary
            return False
        with patch.object(application,'_schema_signature',signature):
            try:
                manager.run(definition,cancelled=observer)
            except BaseException as e:
                assert e is primary,repr(e)
            else:
                raise AssertionError('observer failure disappeared')
        assert state_signal['raised'] and not state_signal['complete']
        assert manager.run(definition)[0].evidence.anchor.quote=='history'
    assert snapshot(LibraryApp(app.root),workspace,topic,query)==before
    print(json.dumps({'phase':phase,'state_sha256':git_blob(state_file),'integrity':before['integrity'],'retained_evidence':len(before['evidence']),'retained_assets':len(before['assets']),'query_unchanged':True,'exact_original_quote':'history'},ensure_ascii=False))


def offline(*a,**kw):
    raise AssertionError('Network forbidden in local proof')

with patch.object(socket.socket,'connect',offline),patch.object(socket.socket,'connect_ex',offline),patch.object(socket,'create_connection',offline),patch.object(socket,'getaddrinfo',offline):
    run()
