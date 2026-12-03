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


# Reuse the thematic search resource contract, but exercise the semantic
# snapshot entry point with its own real SQLite cursor and transaction.
class _ObservedCursor:
    def __init__(self, cursor, original, closed):
        self.cursor = cursor
        self.original = original
        self.closed = closed

    def __iter__(self):
        return self

    def __next__(self):
        value = next(self.cursor)
        if self.original is not None:
            raise self.original
        return value

    def close(self):
        self.cursor.close()
        self.closed.append(True)
        raise OSError('secondary semantic cursor close failure')


class _ObservedConnection:
    def __init__(self, db, original):
        self.db = db
        self.original = original
        self.closed = []

    def __getattr__(self, name):
        return getattr(self.db, name)

    def execute(self, sql, *args):
        cursor = self.db.execute(sql, *args)
        if 'FROM active_page WHERE' in sql:
            return _ObservedCursor(cursor, self.original, self.closed)
        return cursor


@pytest.mark.parametrize('kind', [RuntimeError, KeyboardInterrupt, SystemExit,
                                  MemoryError, sqlite3.OperationalError])
def test_semantic_snapshot_preserves_primary_source_error(runtime, kind):
    original = kind('original source read failure')
    with closing(db_with([row()])) as db:
        observed = _ObservedConnection(db, original)
        with pytest.raises(kind) as caught:
            runtime.search(observed, 'w', {'e': 'work'}, 'railway', ranker())
        assert caught.value is original
        assert observed.closed == [True]
        assert any('semantic source cursor' in note for note in original.__notes__)
        assert db.in_transaction
        assert not runtime.calls
        hit, = runtime.search(db, 'w', {'e': 'work'}, 'railway', ranker())
        assert hit['raw_quote'] == 'railway archive'


def test_semantic_snapshot_reports_standalone_close_error(runtime):
    with closing(db_with([row()])) as db:
        observed = _ObservedConnection(db, None)
        with pytest.raises(OSError, match='secondary semantic cursor close failure'):
            runtime.search(observed, 'w', {'e': 'work'}, 'railway', ranker())
        assert observed.closed == [True]
        assert not runtime.calls
        assert db.in_transaction


@pytest.mark.parametrize('message,code', [('unrelated SQL failure', sqlite3.SQLITE_ERROR),
                                         ('independent interrupt', sqlite3.SQLITE_INTERRUPT)])
def test_rank_error_does_not_reenter_cancellation_callback(runtime, monkeypatch, message, code):
    original = sqlite3.OperationalError(message)
    original.sqlite_errorcode = code
    failed = [False]
    def cancelled():
        if failed[0]:
            raise AssertionError('callback called again after failure')
        return False
    def windows(*args, **kwargs):
        failed[0] = True
        raise original
    monkeypatch.setattr(semantic, 'search_windowed', windows)
    with pytest.raises(sqlite3.OperationalError) as caught:
        run(runtime, [row()], cancelled=cancelled)
    assert caught.value is original
    assert not runtime.calls


@pytest.mark.parametrize('error_code', [sqlite3.SQLITE_ERROR, sqlite3.SQLITE_INTERRUPT])
def test_rank_sql_error_only_translates_latched_interrupt(runtime, monkeypatch, error_code):
    original = sqlite3.OperationalError('native ranking error')
    original.sqlite_errorcode = error_code
    stopped = [False]
    def windows(*args, **kwargs):
        stopped[0] = True
        assert kwargs['cancelled']()
        raise original
    monkeypatch.setattr(semantic, 'search_windowed', windows)
    expected = TimeoutError if error_code == sqlite3.SQLITE_INTERRUPT else sqlite3.OperationalError
    with pytest.raises(expected) as caught:
        run(runtime, [row()], cancelled=lambda: stopped[0])
    if error_code == sqlite3.SQLITE_INTERRUPT:
        assert caught.value.__cause__ is original
    else:
        assert caught.value is original


def test_snapshot_fallback_checks_cancel_after_rank(runtime, monkeypatch):
    stopped = [False]
    def windows(*args, **kwargs):
        raise semantic.SemanticCapacityExceeded('synthetic token limit')
    def lexical(*args, **kwargs):
        stopped[0] = True
        return []
    monkeypatch.setattr(semantic, 'search_windowed', windows)
    monkeypatch.setattr(semantic, 'search_active', lexical)
    with pytest.raises(TimeoutError):
        run(runtime, [row()], cancelled=lambda: stopped[0])


def test_snapshot_freezes_authorized_mapping_before_callback(runtime):
    allowed = {'e': 'work'}
    def cancelled():
        allowed['other'] = 'foreign work'
        return False
    with closing(db_with([row(), row(page=2, edition='other')])) as db:
        hit, = runtime.search(db, 'w', allowed, 'railway', ranker(), cancelled=cancelled)
    assert hit['workspace_id'] == 'w'
    assert runtime.calls == [('semantic', 1)]
