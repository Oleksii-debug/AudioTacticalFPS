"""Synthetic on-disk public LibraryApp replay; no model, hardware or network."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
import pytest
from carr_library.application import LibraryApp
from carr_library.research import outline_export as outline


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def snapshot(app):
    with app.read() as db:
        return tuple(db.iterdump()), tuple(db.execute('PRAGMA integrity_check').fetchone()), tuple(db.execute('PRAGMA foreign_key_check'))


@pytest.mark.parametrize('phase',['sizes','tags','rows'])
@pytest.mark.parametrize('failure',['stop','read','sqlite','cleanup-only'])
def test_public_export_reopen(tmp_path, monkeypatch, phase, failure):
    root=tmp_path/'library'
    app=LibraryApp(root)
    workspace=app.create_workspace('Українська бібліотека')
    foreign=app.create_workspace('Інша бібліотека')
    topic=app.create_topic(workspace,'Дослідження')
    child=app.create_topic(workspace,'Транспорт',parent=topic)
    other=app.create_topic(foreign,'Інші дані')
    paths=[]
    for i,(ws,t,body) in enumerate(((workspace,topic,'Український транспорт — synthetic Alpha.'),(workspace,child,'Український транспорт — synthetic Beta.'),(foreign,other,'Український транспорт — foreign sentinel.'))):
        path=tmp_path/f'Джерело {i}.txt'
        path.write_text(body,encoding='utf-8');paths.append(path)
        app.import_file(ws,path,title=f'Назва {i}',language='uk')
        hits=app.search(ws,'транспорт',mode='word',title=f'Назва {i}')
        assert len(hits)==1 and hits[0].verified
        item=app.save_hit(ws,t,hits[0].ref,hits[0].revision,note=f'Примітка {i}')
        app.set_evidence_tags(ws,t,item,['Україна','transport'])
    before=snapshot(app); assert before[1:]==(('ok',),())
    hashes={str(p.relative_to(tmp_path)):digest(p) for p in paths}
    retained={str(p.relative_to(root)):digest(p) for p in (root/'originals').rglob('*') if p.is_file()}
    expected=app.export_outline(workspace,topic)
    assert 'Topics: 2. Evidence records: 2.' in expected
    assert 'Примітка 0' in expected and 'Примітка 1' in expected
    assert 'Примітка 2' not in expected and 'foreign sentinel' not in expected
    assert 'Україна' in expected
    original_read=app.read
    primary={'read':RuntimeError('observer read failure'),'sqlite':sqlite3.OperationalError('SQLite read failure')}.get(failure)
    cleanup=OSError('injected resource cleanup failure')
    faults=[]
    class Fault:
        def __init__(self, real): self.real=real;self.reads=0;self.closes=0
        def __iter__(self): return self
        def __next__(self):
            if primary is not None and self.reads==1: raise primary
            row=next(self.real); self.reads+=1;return row
        def close(self):
            self.closes+=1;self.real.close();raise cleanup
    def wrap(resource):
        if faults:return resource
        f=Fault(resource);faults.append(f);return f
    class Proxy:
        def __init__(self,db): self.db=db
        def __getattr__(self,name):return getattr(self.db,name)
        def execute(self,sql,*args):
            result=self.db.execute(sql,*args)
            if ((phase=='sizes' and sql.startswith('SELECT length(CAST(payload AS BLOB))')) or (phase=='tags' and 'FROM research_evidence_tag e LEFT JOIN research_tag t' in sql)):
                return wrap(result)
            return result
    @contextmanager
    def proxy_read(*args,**kwargs):
        with original_read(*args,**kwargs) as db: yield Proxy(db)
    with monkeypatch.context() as mp:
        if phase=='rows':
            original=outline.SavedEvidenceStore.iter_saved
            def rows(store,*a,**kw):return wrap(original(store,*a,**kw))
            mp.setattr(outline.SavedEvidenceStore,'iter_saved',rows)
        else:mp.setattr(app,'read',proxy_read)
        if failure=='stop':
            with pytest.raises(InterruptedError,match='Research outline export cancelled') as exc:
                app.export_outline(workspace,topic,cancelled=lambda: bool(faults and faults[0].reads))
            assert 'OSError' in ' '.join(exc.value.__notes__)
        else:
            with pytest.raises(type(primary or cleanup)) as exc:
                app.export_outline(workspace,topic)
            assert exc.value is (primary or cleanup)
            if primary is not None:assert 'OSError' in ' '.join(exc.value.__notes__)
        assert len(faults)==1 and faults[0].closes==1
    assert snapshot(app)==before
    del app
    reopened=LibraryApp(root)
    assert reopened.export_outline(workspace,topic)==expected
    assert snapshot(reopened)==before
    assert {str(p.relative_to(tmp_path)):digest(p) for p in paths}==hashes
    assert {str(p.relative_to(root)):digest(p) for p in (root/'originals').rglob('*') if p.is_file()}==retained
