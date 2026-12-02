"""Synthetic V5 schema and exact receipt-state qualification, not an app import.

Uses direct SQLite fixture writes intentionally; tests the existing schema and
worker's publication digest, not parsers, native workers or retained storage.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys

import pytest
from carr_library.catalog.membership import Catalog
from carr_library.ingest.worker import _publication_state
from carr_library.storage.revisions import SCHEMA_V5


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


def connect(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    return db


def init(path):
    db = connect(path)
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript(SCHEMA_V5)
    for w in ('бібліотека-а', 'knižnica-b'):
        db.execute('INSERT INTO workspace VALUES(?)', (w,))
        db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', (w,w))
        db.execute('BEGIN')
        c = Catalog(db, w)
        c.create_collection('c1', 'Українська')
        c.create_collection('c2', 'Slovenčina')
        db.commit()
    return db


def record(w, i, root):
    raw = f'Оригінал {i}: ґ ї є č š e\u0301'
    data = raw.encode('utf-8')
    manifest = dict(sha256=sha256(data).hexdigest(), mime='text/plain', size=len(data))
    source = str(Path(root) / f'документ-{i}.txt')
    rev = digest(f'{w}/{i}/v1')
    return dict(version=1, request_id=digest(f'{w}/{i}/request')[:32], data_dir=str(root),
                source=source, workspace=w, metadata=dict(work_id=f'work-{i}', edition_id=f'edition-{i}',
                title=f'Назва {i}', authors=['Автор č'], language='uk', edition='1', volume=None,
                collections=['c1','c2']), config={'fixture': True}, expected_manifest=manifest,
                asset_sha256=manifest['sha256'], job=rev, raw=raw, attempt=digest(f'{w}/{i}/attempt')[:32])


def stage(db, r, *, register=True, receipt=True):
    w, m, rev, raw = r['workspace'], r['metadata'], r['job'], r['raw']
    c = Catalog(db, w)
    if register:
        c.add_work(m['work_id'], m['title'], m['authors'])
        c.add_edition(m['edition_id'], m['work_id'], r['expected_manifest'],
                      language=m['language'], edition=m['edition'], volume=m['volume'])
        for collection in m['collections']:
            c.assign(collection, m['edition_id'])
    db.execute('INSERT INTO revision VALUES(?,?,?,?,?)', (rev,w,m['edition_id'],r['asset_sha256'],'fixture-config'))
    p = db.execute('INSERT INTO page(revision,ordinal,physical,printed,verified,raw,digest) '
                   'VALUES(?,1,NULL,NULL,0,?,?)', (rev,raw,digest(raw))).lastrowid
    db.execute('INSERT INTO sealed VALUES(?)', (rev,))
    old = db.execute('SELECT revision FROM active WHERE workspace=? AND edition=?', (w,m['edition_id'])).fetchone()
    if old:
        db.execute('DELETE FROM indexed WHERE id IN (SELECT id FROM page WHERE revision=?)', (old[0],))
    db.execute('INSERT INTO active VALUES(?,?,?) ON CONFLICT(workspace,edition) DO UPDATE SET revision=excluded.revision',
               (w,m['edition_id'],rev))
    db.execute('INSERT INTO indexed VALUES(?,?)', (p,raw))
    db.execute('INSERT INTO source_metadata VALUES(?,?,?,?,?,?,?)', (w,m['edition_id'],rev,'; '.join(m['authors']),m['title'],m['volume'],m['edition']))
    state = _publication_state(db,r,rev)
    if receipt:
        db.execute('INSERT INTO import_publication VALUES(?,?,?,?)', (rev,r['request_id'],r['attempt'],state['sha256']))
    return state


def snapshot(db):
    tables = ('catalog_asset','catalog_edition','catalog_membership','revision','page','sealed','active','indexed','source_metadata','import_publication')
    return tuple(db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in tables)


def check(db):
    assert db.execute('PRAGMA user_version').fetchone()[0] == 5
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not db.execute('PRAGMA foreign_key_check').fetchall()
    db.execute("INSERT INTO page_fts(page_fts,rank) VALUES('integrity-check',1)")


def test_two_libraries_mass_receipts(tmp_path):
    db = init(tmp_path/'Бібліотека.sqlite')
    try:
        paths = {}
        for i in range(500):
            r = record('бібліотека-а',i,tmp_path)
            p = Path(r['source']); p.write_text(r['raw'],encoding='utf-8'); paths[p] = r['asset_sha256']
        for w in ('бібліотека-а','knižnica-b'):
            db.execute('BEGIN')
            for i in range(500):
                r = record(w,i,tmp_path); stage(db,r)
            db.commit()
        assert snapshot(db) == (500,1000,2000,1000,1000,1000,1000,1000,1000,1000)
        for w in ('бібліотека-а','knižnica-b'):
            assert len(Catalog(db,w).editions('c1')) == 500
            for i in range(500):
                r = record(w,i,tmp_path)
                state = _publication_state(db,r,r['job'])
                receipt = db.execute('SELECT sha256 FROM import_publication WHERE revision=?',(r['job'],)).fetchone()[0]
                assert state['sha256'] == receipt and state['completed'] == 1
        assert all(sha256(p.read_bytes()).hexdigest() == h for p,h in paths.items())
        check(db)
    finally:
        db.close()


@pytest.mark.parametrize('commit',[False,True])
def test_actual_process_exit_at_commit_boundary(tmp_path,commit, source_child_env):
    path = tmp_path/'крах.sqlite'; db = init(path); db.close()
    code = """import os,runpy,sys
n=runpy.run_path(sys.argv[1]); db=n['connect'](sys.argv[2]); r=n['record']('бібліотека-а',9,sys.argv[3]); db.execute('BEGIN'); n['stage'](db,r)
if sys.argv[4]=='True': db.commit()
os._exit(73)
"""
    result = subprocess.run([sys.executable,'-c',code,__file__,str(path),str(tmp_path),str(commit)], env=source_child_env, timeout=30)
    assert result.returncode == 73
    db = connect(path)
    try:
        r = record('бібліотека-а',9,tmp_path)
        if not commit:
            assert snapshot(db) == (0,)*10
            assert _publication_state(db,r,r['job']) is None
            db.execute('BEGIN'); stage(db,r); db.commit()
        assert snapshot(db) == (1,1,2,1,1,1,1,1,1,1)
        state = _publication_state(db,r,r['job'])
        assert db.execute('SELECT sha256 FROM import_publication').fetchone()[0] == state['sha256']
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('INSERT INTO import_publication VALUES(?,?,?,?)',(r['job'],r['request_id'],r['attempt'],state['sha256']))
        assert snapshot(db) == (1,1,2,1,1,1,1,1,1,1)
        check(db)
    finally:
        db.close()


@pytest.mark.parametrize('mutation',['workspace','asset','job','title','authors','collection','manifest','edition'])
def test_changed_request_rejected(tmp_path,mutation):
    db = init(tmp_path/'mut.sqlite'); r = record('бібліотека-а',0,tmp_path)
    try:
        db.execute('BEGIN'); stage(db,r); db.commit(); changed = deepcopy(r)
        if mutation == 'workspace': changed['workspace'] = 'knižnica-b'
        elif mutation == 'asset': changed['asset_sha256'] = '0'*64
        elif mutation == 'job': changed['job'] = '0'*64
        elif mutation == 'title': changed['metadata']['title'] = 'Інша'
        elif mutation == 'authors': changed['metadata']['authors'] = ['Інший']
        elif mutation == 'collection': changed['metadata']['collections'] = ['unknown']
        elif mutation == 'manifest': changed['expected_manifest']['size'] += 1
        elif mutation == 'edition': changed['metadata']['edition_id'] = 'unknown'
        with pytest.raises(ValueError): _publication_state(db,changed,r['job'])
        check(db)
    finally: db.close()


def test_superseded_revision_preserves_exact_receipt(tmp_path):
    db = init(tmp_path/'history.sqlite'); r = record('бібліотека-а',0,tmp_path)
    try:
        db.execute('BEGIN'); old = stage(db,r); db.commit()
        new = deepcopy(r); new['job'] = digest('new revision'); new['request_id'] = 'a'*32; new['attempt'] = 'b'*32
        new['raw'] = 'Нова похідна редакція '+r['raw']; new['metadata']['title'] = 'Нова назва'
        db.execute('BEGIN'); db.execute('UPDATE catalog_work SET title=? WHERE workspace=? AND id=?', (new['metadata']['title'],r['workspace'],r['metadata']['work_id']))
        stage(db,new,register=False); db.commit()
        with pytest.raises(ValueError): _publication_state(db,r,r['job'])
        assert _publication_state(db,r,r['job'],allow_superseded=True) == old
        assert db.execute('SELECT raw FROM page WHERE revision=?',(r['job'],)).fetchone()[0] == r['raw']
        assert db.execute('SELECT sha256 FROM import_publication WHERE revision=?',(r['job'],)).fetchone()[0] == old['sha256']
        assert db.execute('SELECT count(*) FROM page_fts WHERE page_fts MATCH ?',('похідна',)).fetchone()[0] == 1
        check(db)
    finally: db.close()


@pytest.mark.parametrize('operation',['update','delete','replace-revision','replace-attempt','unknown-revision'])
def test_immutable_receipt_constraints(tmp_path,operation):
    db=init(tmp_path/'constraints.sqlite'); a=record('бібліотека-а',0,tmp_path); b=record('knižnica-b',0,tmp_path)
    try:
        db.execute('BEGIN'); state=stage(db,a); stage(db,b,receipt=False); db.commit()
        original=tuple(db.execute('SELECT * FROM import_publication').fetchone())
        with pytest.raises(sqlite3.IntegrityError):
            if operation=='update': db.execute('UPDATE import_publication SET sha256=?',('0'*64,))
            elif operation=='delete': db.execute('DELETE FROM import_publication')
            elif operation=='replace-revision': db.execute('INSERT OR REPLACE INTO import_publication VALUES(?,?,?,?)',(a['job'],'0'*32,'1'*32,'2'*64))
            elif operation=='replace-attempt': db.execute('INSERT OR REPLACE INTO import_publication VALUES(?,?,?,?)',(b['job'],a['request_id'],a['attempt'],state['sha256']))
            else: db.execute('INSERT INTO import_publication VALUES(?,?,?,?)',('0'*64,'0'*32,'1'*32,'2'*64))
        assert tuple(db.execute('SELECT * FROM import_publication').fetchone()) == original
        check(db)
    finally: db.close()
