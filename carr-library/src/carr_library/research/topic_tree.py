"""Candidate research topic service; migration and caller authorization are external."""
from dataclasses import dataclass
import unicodedata


@dataclass(frozen=True)
class Topic:
    id: str
    parent: str | None
    name: str
    position: int
    archived: bool


def _id(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or '\x00' in value or any(unicodedata.category(c) == 'Cs' for c in value)):
        raise ValueError('invalid topic or workspace identity')
    return value


def _name(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 512
            or '\x00' in value or any(unicodedata.category(c) == 'Cs' for c in value)):
        raise ValueError('invalid topic name')
    return value


def _position(value):
    if type(value) is not int or not 0 <= value <= 2**31 - 1:
        raise ValueError('invalid topic order')
    return value


def _text_predicate(column, maximum):
    """SQL fragment for fixed internal column names, never user-supplied SQL.

    Match the existing identifier/name character limits and bound UTF-8 bytes
    before SQLite transfers the value. Python validators still check whitespace
    and Unicode semantics; this does not change the writer contract.
    """
    return (f"(typeof({column})='text' AND length(CAST({column} AS BLOB)) <= {4*maximum} "
            f"AND length({column}) BETWEEN 1 AND {maximum} AND instr({column},char(0))=0)")


def _bounded_text(column, maximum):
    return f'CASE WHEN {_text_predicate(column, maximum)} THEN {column} END'


# NULL is reserved for a genuine root parent. A bounded integer sentinel keeps
# malformed non-NULL parents distinct and preserves the identity error contract.
_STORED_TOPIC_FIELDS = ','.join((
    _bounded_text('id', 256),
    'CASE WHEN parent IS NULL THEN NULL WHEN ' + _text_predicate('parent', 256) +
    ' THEN parent ELSE 0 END',
    _bounded_text('name', 512),
    "CASE WHEN typeof(position)='integer' AND position BETWEEN 0 AND 2147483647 THEN position END",
    "CASE WHEN typeof(archived)='integer' AND archived IN (0,1) THEN archived END",
))


def _stored_topic(row):
    if row is None:
        raise ValueError('unknown or invalid stored topic')
    if type(row[4]) is not int or row[4] not in (0, 1):
        raise ValueError('invalid topic archive state')
    return Topic(_id(row[0]), _id(row[1]) if row[1] is not None else None,
                 _name(row[2]), _position(row[3]), bool(row[4]))


def _settled_topic_read(rows, consume, *, label):
    """Settle a read before returning it, preserving the original failure."""
    try:
        result = consume(rows)
    except BaseException as error:
        try:
            rows.close()
        except BaseException:
            error.add_note(label + ' cursor cleanup also failed.')
        raise
    else:
        rows.close()
        return result


# Native SQLite tree traversal. Adapted from the PR17 bootstrap move_topic
# recursive descendant query; this service never creates or migrates tables.
_VISIBLE = '''WITH RECURSIVE visible(id) AS (
    SELECT id FROM research_topic WHERE workspace=? AND parent IS NULL AND archived=0
    UNION
    SELECT t.id FROM research_topic t JOIN visible v ON t.parent=v.id
      WHERE t.workspace=? AND t.archived=0
) '''


class TopicTree:
    """Bind to one already-authorized workspace and caller-owned transaction.

    Mutations require the caller's BEGIN IMMEDIATE (e.g. Storage.transaction).
    No implicit commit, migration, global query, deletion, or source mutation.
    """
    def __init__(self, db, workspace):
        self.db = db
        self.workspace = _id(workspace)

    def _ready(self):
        if (not self.db.in_transaction
                or self.db.execute('PRAGMA foreign_keys').fetchone()[0] != 1
                or self.db.execute('PRAGMA read_uncommitted').fetchone()[0]):
            raise ValueError('consistent transaction with foreign keys required')

    def _visible(self, topic):
        self._ready()
        if not self.db.execute(_VISIBLE + 'SELECT 1 FROM visible WHERE id=?',
                               (self.workspace, self.workspace, _id(topic))).fetchone():
            raise ValueError('unknown or archived topic')

    def create(self, topic, name, *, parent=None, position=0):
        self._ready()
        if parent is not None:
            self._visible(parent)
        self.db.execute('INSERT INTO research_topic(workspace,id,parent,name,position,archived) '
                        'VALUES(?,?,?,?,?,0)',
                        (self.workspace, _id(topic), parent, _name(name), _position(position)))

    def rename(self, topic, name):
        self._visible(topic)
        self.db.execute('UPDATE research_topic SET name=? WHERE workspace=? AND id=?',
                        (_name(name), self.workspace, topic))

    def move(self, topic, parent=None, *, position=0):
        self._visible(topic)
        if parent is not None:
            self._visible(parent)
            # PR17's UNION-based traversal terminates even on malformed cycles.
            if self.db.execute('''WITH RECURSIVE d(id) AS (
                SELECT ? UNION SELECT t.id FROM research_topic t JOIN d ON t.parent=d.id
                WHERE t.workspace=?) SELECT 1 FROM d WHERE id=?''',
                (topic, self.workspace, parent)).fetchone():
                raise ValueError('topic cycle')
        self.db.execute('UPDATE research_topic SET parent=?,position=? WHERE workspace=? AND id=?',
                        (parent, _position(position), self.workspace, topic))

    def archive(self, topic):
        self._visible(topic)
        self.db.execute('UPDATE research_topic SET archived=1 WHERE workspace=? AND id=?',
                        (self.workspace, topic))

    def restore(self, topic, *, expected=None):
        """Restore one archived node without changing its descendants or parent.

        Restoring an ancestor reveals its previously active descendants. Nodes
        archived separately stay archived and require their own explicit action.
        The caller owns the same write transaction used by create/move/archive.
        """
        self._ready()
        rows = self.db.execute('SELECT ' + _STORED_TOPIC_FIELDS +
                               ' FROM research_topic WHERE workspace=? AND id=?',
                               (self.workspace, _id(topic)))
        current = _settled_topic_read(rows, lambda cursor: _stored_topic(cursor.fetchone()),
                                      label='Topic restore')
        if expected is not None and (not isinstance(expected, Topic) or expected != current):
            raise ValueError('This topic changed while it was selected. Refresh before restoring it.')
        if not current.archived:
            raise ValueError('This topic is not archived.')
        if current.parent is not None:
            try:
                self._visible(current.parent)
            except ValueError as exc:
                raise ValueError('Restore the archived parent topic first.') from exc
        self.db.execute('UPDATE research_topic SET archived=0 WHERE workspace=? AND id=? AND archived=1',
                        (self.workspace, current.id))

    def list_topics(self, *, include_archived=False):
        self._ready()
        fields = 'SELECT ' + _STORED_TOPIC_FIELDS + ' FROM research_topic WHERE workspace=? '
        order = 'ORDER BY parent IS NOT NULL,parent,position,id'
        if type(include_archived) is not bool:
            raise ValueError('explicit archive flag required')
        if include_archived:
            rows = self.db.execute(fields + order, (self.workspace,))
        else:
            rows = self.db.execute(_VISIBLE + fields + 'AND id IN (SELECT id FROM visible) ' + order,
                                   (self.workspace, self.workspace, self.workspace))
        return _settled_topic_read(rows, lambda cursor: tuple(_stored_topic(row) for row in cursor),
                                   label='Topic inventory')
