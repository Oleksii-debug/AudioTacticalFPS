"""Synthetic SQLite adapter regression. No model or native runtime."""
from hashlib import sha256
import sqlite3
from types import SimpleNamespace
from contextlib import closing
import pytest
from carr_library import semantic

def ranker():
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.tokenizer = object()
    return obj

def row(page=1, ordinal=1, physical=1, raw='railway archive', printed=None, verified=0, edition='e', workspace='w'):
    return (page, workspace, edition, 'rev', 'a'*64, ordinal, physical, printed, verified, raw, sha256(raw.encode()).hexdigest())

def db_with(rows):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)')
    db.executemany('INSERT INTO active_page VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
    return db

@pytest.fixture
def runtime(monkeypatch):
    calls=[]
    def windows(workspace, passages, query, **kw):
        calls.append(('semantic',len(passages)))
        return [dict(parent_passage_id=p.passage_id, physical_index=p.physical_index,
                     segment_index=p.segment_index, page_sha256=p.page_sha256,
                     reason='hybrid stub', raw_quote=p.raw_page) for p in passages[:1]]
    def lexical(*args, **kw):
        calls.append(('fallback',))
        return []
    monkeypatch.setattr(semantic, 'search_windowed', windows)
    monkeypatch.setattr(semantic, 'search_active', lexical)
    return SimpleNamespace(search=semantic.search_snapshot, calls=calls)

def run(runtime, rows, **kw):
    with closing(db_with(rows)) as db:
        return runtime.search(db,'w',{'e':'work'},'railway',ranker(),**kw)

@pytest.mark.parametrize('label,verified', [('17\n18',1),('17\t18',1),('17\u202e',1),('17\u2028',1),('17\0',0),(17,0),(b'17',0)])
def test_invalid_labels(runtime,label,verified):
    with pytest.raises(ValueError):
        run(runtime,[row(printed=label,verified=verified)])
    assert not runtime.calls

@pytest.mark.parametrize('first,second',[('',''),('','railway'),('railway','')])
def test_duplicate_even_blank(runtime,first,second):
    with pytest.raises(ValueError,match='Duplicate'):
        run(runtime,[row(raw=first),row(ordinal=2,physical=2,raw=second)])
    assert not runtime.calls

@pytest.mark.parametrize('label,verified,expected',[(None,0,None),('17',1,'17'),('xvii',0,None)])
def test_valid_label(runtime,label,verified,expected):
    hit,=run(runtime,[row(printed=label,verified=verified)])
    assert hit['printed_label']==expected and hit['printed_label_verified'] is bool(verified)
    assert hit['raw_quote']=='railway archive'

def test_logical_segment(runtime):
    hit,=run(runtime,[row(physical=None,ordinal=7)])
    assert hit['locator_kind']=='logical_segment' and hit['segment_index']==7

def test_oversize_sql_transfer(runtime):
    # Full SQL limit, not a monkeypatched constant. 40,000,001 ASCII bytes.
    with closing(db_with([])) as db:
        db.execute("INSERT INTO active_page VALUES (1,'w','e','rev',?,1,1,NULL,0,replace(hex(zeroblob(20000000)), '0','x')||'x',?)",('a'*64,'0'*64))
        transferred=[]
        def capture(cursor,values):
            if len(values)==11: transferred.append(None if values[9] is None else len(values[9]))
            return values
        db.row_factory=capture
        with pytest.raises(ValueError):
            runtime.search(db,'w',{'e':'work'},'railway',ranker())
        assert transferred==[None]
    assert not runtime.calls

def test_aggregate_character_budget(runtime):
    raw='x'*5_000_001
    with pytest.raises(ValueError,match='character budget'):
        run(runtime,[row(raw=raw),row(page=2,ordinal=2,physical=2,raw=raw)])
    assert not runtime.calls

def test_fallback_does_not_skip_later_corrupt_row(runtime):
    rows=[row(page=i,ordinal=i,physical=i) for i in range(1,502)]
    rows.append(row(page=502,ordinal=502,physical=502,printed='17\n18',verified=1))
    with pytest.raises(ValueError): run(runtime,rows)
    assert not runtime.calls

def test_valid_fallback(runtime):
    statuses=[]
    assert run(runtime,[row(page=i,ordinal=i,physical=i) for i in range(1,502)],on_status=statuses.append)==[]
    assert runtime.calls==[('fallback',)] and len(statuses)==1

def test_blank_row_budget(runtime):
    with pytest.raises(ValueError,match='row budget'):
        run(runtime,[row(page=i,ordinal=i,physical=i,raw='') for i in range(1,20002)])
    assert not runtime.calls

def test_scope_and_cancellation(runtime):
    hit,=run(runtime,[row(),row(page=2,workspace='foreign'),row(page=3,edition='other')])
    assert hit['workspace_id']=='w' and runtime.calls==[('semantic',1)]
    runtime.calls.clear()
    with pytest.raises(TimeoutError): run(runtime,[row()],cancelled=lambda:True)
    assert not runtime.calls
