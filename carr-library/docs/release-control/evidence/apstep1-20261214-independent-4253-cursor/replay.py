from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
import sqlite3, tempfile, unicodedata, hashlib

def fnv(s):
    n=14695981039346656037
    for v in s.encode(): n=((n^v)*1099511628211)&((1<<64)-1)
    return f'{n:x}'
validators = "def _id(value):\n    if (not isinstance(value, str) or not value.strip() or len(value) > 256\n            or '\\x00' in value or any(unicodedata.category(c) == 'Cs' for c in value)):\n        raise ValueError('invalid topic or workspace identity')\n    return value\n\n\ndef _name(value):\n    if (not isinstance(value, str) or not value.strip() or len(value) > 512\n            or '\\x00' in value or any(unicodedata.category(c) == 'Cs' for c in value)):\n        raise ValueError('invalid topic name')\n    return value\n\n\n"
tree_methods = "    def __init__(self, db, workspace):\n        self.db = db\n        self.workspace = _id(workspace)\n\n    def _ready(self):\n        if (not self.db.in_transaction\n                or self.db.execute('PRAGMA foreign_keys').fetchone()[0] != 1\n                or self.db.execute('PRAGMA read_uncommitted').fetchone()[0]):\n            raise ValueError('consistent transaction with foreign keys required')\n\n"
helper = "def _close_search_resources(source_rows, index, primary):\n    # Both resources are released even if one cleanup fails. A secondary\n    # cleanup error must not replace the first search failure or interruption.\n    failure = primary\n    for resource, label in ((source_rows, 'source iterator'), (index, 'temporary index')):\n        try:\n            close = getattr(resource, 'close', None)\n            if callable(close):\n                close()\n        except BaseException as exc:\n            if failure is None:\n                failure = exc\n            else:\n                failure.add_note('Additional topic search cleanup failure: ' + label)\n    if primary is None and failure is not None:\n        raise failure\n"
baseline = "@dataclass(frozen=True)\nclass SavedQuery:\n    id: str\n    name: str\n    query: str\n    field: str\n    limit: int\n    archived: bool\n\n\ndef _definition(name, query, field, limit):\n    _name(name)\n    if (not isinstance(query, str) or not query.strip() or len(query) > 500\n            or any(unicodedata.category(c) in ('Cc', 'Cs') and c not in '\\t\\n\\r' for c in query)):\n        raise ValueError('invalid saved query')\n    if field not in ('quote', 'note') or type(limit) is not int or not 1 <= limit <= 100:\n        raise ValueError('invalid saved query options')\n    return name, query, field, limit\n\n\n# Keep malformed retained values from crossing the SQLite/Python boundary.\n# Four bytes per allowed Unicode code point covers UTF-8 and UTF-16 databases;\n# _row still enforces the original character and value contracts.\n_SAVED_QUERY_COLUMNS = ','.join(\n    f\"CASE WHEN typeof({column})='text' AND length(CAST({column} AS BLOB))<={maximum * 4} \"\n    f\"THEN {column} END\"\n    for column, maximum in (('id', 256), ('name', 512), ('query', 500), ('field', 5))\n) + \",CASE WHEN typeof(result_limit)='integer' THEN result_limit END\" \\\n    + \",CASE WHEN typeof(archived)='integer' THEN archived END\"\n\n\nclass SavedTopicQueries:\n    \"\"\"One authorized workspace, caller-owned transaction; no implicit migration.\"\"\"\n    def __init__(self, store):\n        self.store = store\n        self.db = store.db\n        self.workspace = _id(store.workspace)\n        self.tree = TopicTree(self.db, self.workspace)\n\n    def _topic(self, topic):\n        self.tree._ready()\n        if not self.db.execute('SELECT 1 FROM research_topic WHERE workspace=? AND id=?',\n                               (self.workspace, _id(topic))).fetchone():\n            raise ValueError('unknown topic')\n\n    def create(self, topic, identity, name, query, *, field='quote', limit=50):\n        self.tree._visible(topic)\n        self.db.execute('INSERT INTO research_saved_query(workspace,topic,id,name,query,field,result_limit,archived) '\n                        'VALUES(?,?,?,?,?,?,?,0)', (self.workspace, topic, _id(identity),\n                                                   *_definition(name, query, field, limit)))\n\n    def update(self, topic, identity, name, query, *, field='quote', limit=50):\n        self.tree._visible(topic)\n        if self.db.execute('UPDATE research_saved_query SET name=?,query=?,field=?,result_limit=? '\n                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',\n                           (*_definition(name, query, field, limit), self.workspace, topic,\n                            _id(identity))).rowcount != 1:\n            raise ValueError('unknown or archived query')\n\n    def archive(self, topic, identity):\n        self.tree._visible(topic)\n        if self.db.execute('UPDATE research_saved_query SET archived=1 '\n                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',\n                           (self.workspace, topic, _id(identity))).rowcount != 1:\n            raise ValueError('unknown or archived query')\n\n    def list_queries(self, topic, *, include_archived=False):\n        self._topic(topic)\n        if type(include_archived) is not bool:\n            raise ValueError('explicit archive flag required')\n        rows = self.db.execute('SELECT ' + _SAVED_QUERY_COLUMNS + ' '\n                               'FROM research_saved_query WHERE workspace=? AND topic=? '\n                               'AND (archived=0 OR ?=1) ORDER BY name,id',\n                               (self.workspace, topic, int(include_archived)))\n        return tuple(self._row(r) for r in rows)\n\n    @staticmethod\n    def _row(row):\n        identity, name, query, field, limit, archived = row\n        if type(archived) is not int or archived not in (0, 1):\n            raise ValueError('invalid archive state')\n        return SavedQuery(_id(identity), *_definition(name, query, field, limit), bool(archived))\n\n"
fixed = "@dataclass(frozen=True)\nclass SavedQuery:\n    id: str\n    name: str\n    query: str\n    field: str\n    limit: int\n    archived: bool\n\n\ndef _definition(name, query, field, limit):\n    _name(name)\n    if (not isinstance(query, str) or not query.strip() or len(query) > 500\n            or any(unicodedata.category(c) in ('Cc', 'Cs') and c not in '\\t\\n\\r' for c in query)):\n        raise ValueError('invalid saved query')\n    if field not in ('quote', 'note') or type(limit) is not int or not 1 <= limit <= 100:\n        raise ValueError('invalid saved query options')\n    return name, query, field, limit\n\n\n# Keep malformed retained values from crossing the SQLite/Python boundary.\n# Four bytes per allowed Unicode code point covers UTF-8 and UTF-16 databases;\n# _row still enforces the original character and value contracts.\n_SAVED_QUERY_COLUMNS = ','.join(\n    f\"CASE WHEN typeof({column})='text' AND length(CAST({column} AS BLOB))<={maximum * 4} \"\n    f\"THEN {column} END\"\n    for column, maximum in (('id', 256), ('name', 512), ('query', 500), ('field', 5))\n) + \",CASE WHEN typeof(result_limit)='integer' THEN result_limit END\" \\\n    + \",CASE WHEN typeof(archived)='integer' THEN archived END\"\n\n\nclass SavedTopicQueries:\n    \"\"\"One authorized workspace, caller-owned transaction; no implicit migration.\"\"\"\n    def __init__(self, store):\n        self.store = store\n        self.db = store.db\n        self.workspace = _id(store.workspace)\n        self.tree = TopicTree(self.db, self.workspace)\n\n    def _topic(self, topic):\n        self.tree._ready()\n        if not self.db.execute('SELECT 1 FROM research_topic WHERE workspace=? AND id=?',\n                               (self.workspace, _id(topic))).fetchone():\n            raise ValueError('unknown topic')\n\n    def create(self, topic, identity, name, query, *, field='quote', limit=50):\n        self.tree._visible(topic)\n        self.db.execute('INSERT INTO research_saved_query(workspace,topic,id,name,query,field,result_limit,archived) '\n                        'VALUES(?,?,?,?,?,?,?,0)', (self.workspace, topic, _id(identity),\n                                                   *_definition(name, query, field, limit)))\n\n    def update(self, topic, identity, name, query, *, field='quote', limit=50):\n        self.tree._visible(topic)\n        if self.db.execute('UPDATE research_saved_query SET name=?,query=?,field=?,result_limit=? '\n                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',\n                           (*_definition(name, query, field, limit), self.workspace, topic,\n                            _id(identity))).rowcount != 1:\n            raise ValueError('unknown or archived query')\n\n    def archive(self, topic, identity):\n        self.tree._visible(topic)\n        if self.db.execute('UPDATE research_saved_query SET archived=1 '\n                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',\n                           (self.workspace, topic, _id(identity))).rowcount != 1:\n            raise ValueError('unknown or archived query')\n\n    def list_queries(self, topic, *, include_archived=False):\n        self._topic(topic)\n        if type(include_archived) is not bool:\n            raise ValueError('explicit archive flag required')\n        rows = self.db.execute('SELECT ' + _SAVED_QUERY_COLUMNS + ' '\n                               'FROM research_saved_query WHERE workspace=? AND topic=? '\n                               'AND (archived=0 OR ?=1) ORDER BY name,id',\n                               (self.workspace, topic, int(include_archived)))\n        primary = None\n        try:\n            return tuple(self._row(r) for r in rows)\n        except BaseException as exc:\n            primary = exc\n            raise\n        finally:\n            _close_search_resources(rows, None, primary)\n\n    @staticmethod\n    def _row(row):\n        identity, name, query, field, limit, archived = row\n        if type(archived) is not int or archived not in (0, 1):\n            raise ValueError('invalid archive state')\n        return SavedQuery(_id(identity), *_definition(name, query, field, limit), bool(archived))\n\n"

for name,fragment,expected in [('validators',validators,'69a432344ea1ae11'),('tree_methods',tree_methods,'eafc1ed29a6f337'),('helper',helper,'e69155d9eb8725b8'),('baseline',baseline,'2ea4ce9a20ebd4df'),('fixed',fixed,'b6ea80215fea6f12')]:
    assert fnv(fragment)==expected,(name,len(fragment),fnv(fragment),expected)
    print('VERIFIED',name,len(fragment),expected)

class CursorProxy:
    def __init__(self,cursor,owner): self.cursor=cursor; self.owner=owner
    def __iter__(self): return iter(self.cursor)
    def close(self):
        self.owner.closes+=1
        self.cursor.close() # actual SQLite resource release, then simulated cleanup-report error
        if self.owner.fail_close: raise OSError('injected cursor close report')
class ConnectionProxy:
    def __init__(self,db,fail_close): self.db=db; self.fail_close=fail_close; self.closes=0
    @property
    def in_transaction(self): return self.db.in_transaction
    def execute(self,sql,args=()):
        cursor=self.db.execute(sql,args)
        if sql.startswith('SELECT ') and 'FROM research_saved_query' in sql:
            return CursorProxy(cursor,self)
        return cursor

def scenario(fragment,malformed,fail_close,archived):
    ns={'dataclass':dataclass,'unicodedata':unicodedata,'__name__':__name__}
    exec(validators+'class TopicTree:\n'+tree_methods+'\n'+helper+'\n'+fragment,ns)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'Бібліотека.sqlite'
        reader=sqlite3.connect(path,timeout=0); writer=sqlite3.connect(path,timeout=0)
        try:
            reader.execute('PRAGMA foreign_keys=ON'); reader.execute('PRAGMA journal_mode=DELETE')
            reader.execute('CREATE TABLE research_topic(workspace,id)')
            reader.execute('CREATE TABLE research_saved_query(workspace,topic,id,name,query,field,result_limit,archived)')
            reader.execute("INSERT INTO research_topic VALUES('a','t')")
            reader.executemany('INSERT INTO research_saved_query VALUES(?,?,?,?,?,?,?,?)',[
                ('a','t','first','A first','' if malformed else 'valid','quote',5,0),
                ('a','t','second','B second','valid','note',5,0),
                ('a','t','archive','C archive','valid','quote',5,1),
                ('b','t','other','D other','untouched','quote',5,0)])
            reader.commit(); reader.execute('BEGIN')
            proxy=ConnectionProxy(reader,fail_close)
            service=ns['SavedTopicQueries'](SimpleNamespace(db=proxy,workspace='a'))
            error=None; rows=None
            try: rows=service.list_queries('t',include_archived=archived)
            except (ValueError,OSError) as exc: error=exc
            reader.rollback()
            if malformed:
                assert isinstance(error,ValueError) and str(error)=='invalid saved query',repr(error)
                assert error.__traceback__ is not None
            elif fail_close:
                assert isinstance(error,OSError) and rows is None,(error,rows)
            else: assert error is None and [r.id for r in rows]==['first','second']+(['archive'] if archived else [])
            writer.execute("UPDATE research_saved_query SET query='repaired' WHERE workspace='a' AND id='first'"); writer.commit()
            if malformed and fail_close: assert error.__notes__==['Additional topic search cleanup failure: source iterator']
            assert proxy.closes==1, f'expected one explicit close, got {proxy.closes}'
            proxy.fail_close=False; reader.execute('BEGIN'); retry=service.list_queries('t',include_archived=archived)
            assert retry[0].query=='repaired' and proxy.closes==2
            assert reader.execute("SELECT query FROM research_saved_query WHERE workspace='b'").fetchone()==('untouched',)
            assert reader.execute('PRAGMA integrity_check').fetchone()==('ok',)
            reader.rollback()
        finally: writer.close(); reader.close()

for name,frag in [('baseline',baseline),('fixed',fixed)]:
    passed=failed=0
    for bad,close,archive in [(False,False,False),(False,True,False),(True,True,False),(True,False,True),(False,True,True),(True,True,True)]:
        try: scenario(frag,bad,close,archive); passed+=1; print('PASS',name,bad,close,archive)
        except Exception as exc: failed+=1; print('FAIL',name,bad,close,archive,str(exc))
    print('TOTAL',name,passed,failed)
    if name=='fixed': assert failed==0
print('SQLite',sqlite3.sqlite_version)
