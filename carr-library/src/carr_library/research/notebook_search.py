"""Bounded phrase search across one library's authenticated research evidence.

The disposable FTS index contains separate quotation pages and researcher notes.
It grants no source authority and never changes the persisted research schema.
"""
from dataclasses import dataclass
import sqlite3
from time import monotonic
import unicodedata

from .anchored_export import SavedEvidence
from .span_snapshot import EvidenceReference
from .topic_search import _close_search_resources
from .topic_tree import _VISIBLE, _id, _name, _bounded_text, _STORED_TOPIC_FIELDS, _stored_topic

MAX_ROWS = 5000
MAX_BYTES = 16 * 1024 * 1024
MAX_TOPICS = 10000


@dataclass(frozen=True)
class NotebookHit:
    evidence: SavedEvidence
    topic_path: tuple[str, ...]
    tags: tuple[str, ...]
    archived: bool
    matched_fields: tuple[str, ...]


@dataclass(frozen=True)
class NotebookSearchResult:
    hits: tuple[NotebookHit, ...]
    total_matches: int
    evidence_scanned: int
    topics_scanned: int
    truncated: bool


class _Budget:
    def __init__(self, timeout, cancelled):
        if (type(timeout) not in (int, float) or not 0 < timeout <= 60
                or not callable(cancelled)):
            raise ValueError('invalid notebook search budget')
        self.deadline = monotonic() + timeout
        self.cancelled = cancelled
        self.latched = False

    def stopped(self):
        self.latched = self.latched or bool(self.cancelled()) or monotonic() >= self.deadline
        return self.latched

    def check(self):
        if self.stopped():
            raise TimeoutError('notebook search cancelled or timed out')


class _Topics:
    """Read only ancestors needed for returned hits, within the same snapshot."""
    def __init__(self, store, budget):
        self.store, self.budget = store, budget
        self.nodes = {}
        self.size = 0

    def describe(self, topic):
        names, seen, archived = [], set(), False
        while topic is not None:
            self.budget.check()
            _id(topic)
            if topic in seen:
                raise ValueError('invalid topic ancestry')
            seen.add(topic)
            if topic not in self.nodes:
                if len(self.nodes) >= MAX_TOPICS:
                    raise ValueError('topic paths exceed notebook search budget')
                cursor = self.store.db.execute('SELECT ' + _STORED_TOPIC_FIELDS +
                    ' FROM research_topic WHERE workspace=? AND id=?', (self.store.workspace, topic))
                primary = None
                try:
                    node = cursor.fetchone()
                except BaseException as exc:
                    primary = exc
                    raise
                finally:
                    _close_search_resources(cursor, None, primary)
                self.budget.check()
                node = _stored_topic(node)
                if node.id != topic:
                    raise ValueError('unknown or invalid topic')
                parent, name, own_archived = node.parent, node.name, node.archived
                self.size += len((topic + (parent or '') + name).encode('utf-8'))
                if self.size > MAX_BYTES:
                    raise ValueError('topic paths exceed notebook search budget')
                self.nodes[topic] = parent, name, own_archived
            parent, name, own_archived = self.nodes[topic]
            names.append(name)
            archived = archived or bool(own_archived)
            topic = parent
        self.budget.check()
        return tuple(reversed(names)), archived


def _scope(store, workspace, include_archived, budget):
    if _id(workspace) != store.workspace:
        raise ValueError('workspace mismatch')
    if type(include_archived) is not bool:
        raise ValueError('explicit archive flag required')
    budget.check()
    store.tree._ready()
    budget.check()


def _tags(store, topic, evidence, budget):
    budget.check()
    # Same 100-name and 512-character limits as the review matrix. Do not
    # sort or materialize unbounded corrupt names. A missing joined tag is
    # invalid rather than silently omitted from an authenticated result.
    cursor = store.db.execute('SELECT ' + _bounded_text('t.name', 512) +
        ' FROM research_evidence_tag e LEFT JOIN research_tag t '
        'ON t.workspace=e.workspace AND t.id=e.tag '
        'WHERE e.workspace=? AND e.topic=? AND e.evidence=? LIMIT 101',
        (store.workspace, topic, evidence))
    tags = []
    primary = None
    try:
        for (name,) in cursor:
            budget.check()
            if len(tags) >= 100:
                raise ValueError('evidence tags exceed notebook search budget')
            tags.append(_name(name))
    except BaseException as exc:
        primary = exc
        raise
    finally:
        _close_search_resources(cursor, None, primary)
    budget.check()
    return tuple(sorted(tags))


def _validate_row(row, workspace, topic, evidence):
    # Fresh selection/copy must bind the returned row just as search does.
    if (not isinstance(row, SavedEvidence) or row.topic_id != topic or row.evidence_id != evidence
            or not row.anchors or row.anchors[0] != row.anchor
            or type(row.references) is not tuple
            or any(not isinstance(ref, EvidenceReference) or ref.topic != topic
                   or ref.evidence == evidence or not ref.anchors for ref in row.references)
            or any(a.identity.workspace != workspace for a in row.source_anchors)):
        raise ValueError('invalid or cross-scope saved evidence')


def _hit(store, row, fields, topics, include_archived, budget):
    path, archived = topics.describe(row.topic_id)
    if archived and not include_archived:
        raise ValueError('unknown or archived topic')
    tags = _tags(store, row.topic_id, row.evidence_id, budget)
    budget.check()
    return NotebookHit(row, path, tags, archived, fields)


def get_notebook_hit(store, workspace, topic, evidence, *, include_archived=False,
                     timeout=60.0, cancelled=lambda: False):
    """Fresh source, metadata, note, tag and ancestry verification for one hit."""
    budget = _Budget(timeout, cancelled)
    _scope(store, workspace, include_archived, budget)
    _id(topic)
    _id(evidence)
    topics = _Topics(store, budget)
    _, archived = topics.describe(topic)
    if archived and not include_archived:
        raise ValueError('unknown or archived topic')
    row = store.get_saved(topic, evidence, cancelled=budget.stopped)
    budget.check()
    _validate_row(row, workspace, topic, evidence)
    return _hit(store, row, (), topics, include_archived, budget)


def search_notebook(store, workspace, query, *, field='both', tag=None,
                    include_archived=False, limit=50, timeout=60.0,
                    cancelled=lambda: False):
    """Search every eligible record before publishing a complete, bounded result.

    Text is a case-insensitive NFC token phrase, never an FTS operator. Quotes
    include every authenticated referenced source, indexed one anchor at a time;
    no match crosses a page, independent source or note boundary.
    An exact tag filters the verification scope before any source is loaded.
    Counts describe all authenticated eligible evidence and its distinct topics,
    including nonmatches. Empty topics are not counted. The result limit caps
    returned hits, not verification or the exact total match count.

    Caller owns the source transaction and its SQLite progress handler. The
    application supplies one outer deadline for transaction and source reads;
    native readers cooperate and may finish their current call before stopping.
    """
    budget = _Budget(timeout, cancelled)
    _scope(store, workspace, include_archived, budget)
    if field not in ('quote', 'note', 'both') or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid notebook search options')
    if not isinstance(query, str) or len(query) > 500 or any(
            unicodedata.category(c) in ('Cc', 'Cs') and c not in '\t\n\r' for c in query):
        raise ValueError('invalid query')
    if tag is not None:
        _name(tag)
    query = unicodedata.normalize('NFC', query).strip()
    if not query and tag is None:
        raise ValueError('enter a phrase or an exact tag')

    prefix, params = ('', []) if include_archived else (_VISIBLE, [workspace, workspace])
    where = ' FROM research_evidence e WHERE e.workspace=?'
    params.append(workspace)
    if not include_archived:
        where += ' AND e.topic IN (SELECT id FROM visible)'
    if tag is not None:
        where += (' AND EXISTS(SELECT 1 FROM research_evidence_tag et '
            'JOIN research_tag t ON t.workspace=et.workspace AND t.id=et.tag '
            'WHERE et.workspace=e.workspace AND et.topic=e.topic AND et.evidence=e.id AND t.name=?)')
        params.append(tag)
    # Counts are exact for accepted scopes. Above the existing row ceiling
    # there is no need to aggregate every additional eligible record.
    count, size, topic_count = store.db.execute(prefix + 'SELECT count(*), '
        'coalesce(sum(payload_bytes+note_bytes),0),count(DISTINCT topic) FROM ('
        'SELECT e.topic AS topic,length(CAST(e.payload AS BLOB)) AS payload_bytes,'
        'length(CAST(e.note AS BLOB)) AS note_bytes' + where + ' LIMIT ?)',
        (*params, MAX_ROWS + 1)).fetchone()
    budget.check()
    if count > MAX_ROWS or size > MAX_BYTES:
        raise ValueError('notebook exceeds search budget; narrow it with an exact tag')

    rows, documents = [], {}
    source = store.db.execute(prefix + 'SELECT ' + _bounded_text('e.topic', 256) + ',' +
        _bounded_text('e.id', 256) + where + ' ORDER BY e.topic,e.id', params)
    index = primary = None
    callback_error = None

    def progress():
        # SQLite converts exceptions from progress callbacks into SQLITE_INTERRUPT.
        # Retain the original failure so it cannot be reported as user cancellation.
        nonlocal callback_error
        if callback_error is not None:
            return 1
        try:
            return int(budget.stopped())
        except BaseException as exc:
            callback_error = exc
            return 1

    try:
        index = sqlite3.connect(':memory:')
        index.set_progress_handler(progress, 1000)
        index.execute('PRAGMA temp_store=MEMORY')
        index.execute('''CREATE VIRTUAL TABLE saved_fts USING fts5(text,
            tokenize="unicode61 remove_diacritics 0 categories 'L* N* Co M*'")''')
        for topic, evidence in source:
            budget.check()
            if len(rows) >= count:
                raise ValueError('inconsistent saved evidence snapshot')
            _id(topic)
            _id(evidence)
            row = store.get_saved(topic, evidence, cancelled=budget.stopped)
            _validate_row(row, workspace, topic, evidence)
            rows.append(row)
            if query:
                texts = ([(a.quote, 'quote') for a in row.source_anchors] if field in ('quote', 'both') else [])
                if field in ('note', 'both'):
                    texts.append((row.note, 'note'))
                for text, matched_field in texts:
                    budget.check()
                    document = len(documents) + 1
                    documents[document] = len(rows) - 1, matched_field
                    index.execute('INSERT INTO saved_fts(rowid,text) VALUES(?,?)',
                                  (document, unicodedata.normalize('NFC', text)))
        budget.check()
        if len(rows) != count:
            raise ValueError('inconsistent saved evidence snapshot')
        found = {}
        if query:
            expression = '"' + query.replace('"', '""') + '"'
            matches = index.execute('SELECT rowid FROM saved_fts WHERE saved_fts MATCH ? '
                                    'ORDER BY bm25(saved_fts),rowid', (expression,))
            for (document,) in matches:
                budget.check()
                position, matched_field = documents[document]
                found.setdefault(position, set()).add(matched_field)
        else:
            found = {position: set() for position in range(len(rows))}
        budget.check()
        topics = _Topics(store, budget)
        hits = []
        for position, fields in found.items():
            if len(hits) == limit:
                break
            hits.append(_hit(store, rows[position], tuple(f for f in ('quote', 'note') if f in fields),
                             topics, include_archived, budget))
        budget.check()
        return NotebookSearchResult(tuple(hits), len(found), count, topic_count, len(found) > limit)
    except BaseException as exc:
        primary = exc
        if isinstance(exc, sqlite3.OperationalError):
            if callback_error is not None and callback_error is not exc:
                primary = callback_error
                raise callback_error from exc
            # Preserve the notebook's existing native interruption contract.
            # Never poll cancellation after an unrelated SQL failure.
            if callback_error is None and getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT:
                primary = TimeoutError('notebook search cancelled or timed out')
                raise primary from exc
        raise
    finally:
        _close_search_resources(source, index, primary)
