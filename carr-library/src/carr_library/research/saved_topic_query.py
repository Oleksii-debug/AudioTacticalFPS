"""Persistent topic query definitions; execution delegates to existing topic search."""
from dataclasses import dataclass
import unicodedata
from time import monotonic

from .topic_tree import TopicTree, _id, _name
from .topic_search import _close_search_resources, search_topic


@dataclass(frozen=True)
class SavedQuery:
    id: str
    name: str
    query: str
    field: str
    limit: int
    archived: bool


def _definition(name, query, field, limit):
    _name(name)
    if (not isinstance(query, str) or not query.strip() or len(query) > 500
            or any(unicodedata.category(c) in ('Cc', 'Cs') and c not in '\t\n\r' for c in query)):
        raise ValueError('invalid saved query')
    if field not in ('quote', 'note') or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid saved query options')
    return name, query, field, limit


# Keep malformed retained values from crossing the SQLite/Python boundary.
# Four bytes per allowed Unicode code point covers UTF-8 and UTF-16 databases;
# _row still enforces the original character and value contracts.
_SAVED_QUERY_COLUMNS = ','.join(
    f"CASE WHEN typeof({column})='text' AND length(CAST({column} AS BLOB))<={maximum * 4} "
    f"THEN {column} END"
    for column, maximum in (('id', 256), ('name', 512), ('query', 500), ('field', 5))
) + ",CASE WHEN typeof(result_limit)='integer' THEN result_limit END" \
    + ",CASE WHEN typeof(archived)='integer' THEN archived END"


class SavedTopicQueries:
    """One authorized workspace, caller-owned transaction; no implicit migration."""
    def __init__(self, store):
        self.store = store
        self.db = store.db
        self.workspace = _id(store.workspace)
        self.tree = TopicTree(self.db, self.workspace)

    def _topic(self, topic):
        self.tree._ready()
        if not self.db.execute('SELECT 1 FROM research_topic WHERE workspace=? AND id=?',
                               (self.workspace, _id(topic))).fetchone():
            raise ValueError('unknown topic')

    def create(self, topic, identity, name, query, *, field='quote', limit=50):
        self.tree._visible(topic)
        self.db.execute('INSERT INTO research_saved_query(workspace,topic,id,name,query,field,result_limit,archived) '
                        'VALUES(?,?,?,?,?,?,?,0)', (self.workspace, topic, _id(identity),
                                                   *_definition(name, query, field, limit)))

    def update(self, topic, identity, name, query, *, field='quote', limit=50):
        self.tree._visible(topic)
        if self.db.execute('UPDATE research_saved_query SET name=?,query=?,field=?,result_limit=? '
                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',
                           (*_definition(name, query, field, limit), self.workspace, topic,
                            _id(identity))).rowcount != 1:
            raise ValueError('unknown or archived query')

    def archive(self, topic, identity):
        self.tree._visible(topic)
        if self.db.execute('UPDATE research_saved_query SET archived=1 '
                           'WHERE workspace=? AND topic=? AND id=? AND archived=0',
                           (self.workspace, topic, _id(identity))).rowcount != 1:
            raise ValueError('unknown or archived query')

    def list_queries(self, topic, *, include_archived=False):
        self._topic(topic)
        if type(include_archived) is not bool:
            raise ValueError('explicit archive flag required')
        rows = self.db.execute('SELECT ' + _SAVED_QUERY_COLUMNS + ' '
                               'FROM research_saved_query WHERE workspace=? AND topic=? '
                               'AND (archived=0 OR ?=1) ORDER BY name,id',
                               (self.workspace, topic, int(include_archived)))
        primary = None
        try:
            return tuple(self._row(r) for r in rows)
        except BaseException as exc:
            primary = exc
            raise
        finally:
            _close_search_resources(rows, None, primary)

    @staticmethod
    def _row(row):
        identity, name, query, field, limit, archived = row
        if type(archived) is not int or archived not in (0, 1):
            raise ValueError('invalid archive state')
        return SavedQuery(_id(identity), *_definition(name, query, field, limit), bool(archived))

    def run(self, topic, identity, *, timeout=5.0, cancelled=lambda: False):
        if (type(timeout) not in (int, float) or not 0 < timeout <= 60
                or not callable(cancelled)):
            raise ValueError('invalid search budget')
        deadline = monotonic() + timeout
        latched = False

        def stopped():
            nonlocal latched
            latched = latched or bool(cancelled()) or monotonic() >= deadline
            return latched

        def check():
            if stopped():
                raise TimeoutError('topic search cancelled or timed out')

        check()
        self._topic(topic)
        check()
        row = self.db.execute('SELECT ' + _SAVED_QUERY_COLUMNS + ' '
                              'FROM research_saved_query WHERE workspace=? AND topic=? AND id=? AND archived=0',
                              (self.workspace, topic, _id(identity))).fetchone()
        check()
        if row is None:
            raise ValueError('unknown or archived query')
        q = self._row(row)
        check()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError('topic search cancelled or timed out')
        # Never expand the admitted allowance on a coarse clock.
        result = search_topic(self.store, self.workspace, topic, q.query, field=q.field, limit=q.limit,
                              timeout=min(remaining, timeout), cancelled=stopped)
        check()
        return result
