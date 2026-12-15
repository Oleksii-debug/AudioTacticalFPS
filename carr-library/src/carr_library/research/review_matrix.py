"""A source-backed literature-review matrix across visible research topics.

The caller owns one authorized read transaction and the historical attestors.
Source quotations come only from SavedEvidenceStore, never mutable catalog text.
Each page/segment remains a separate row; research notes occupy their own column.
"""
import csv
import io

from ..catalog.membership import Catalog
from ..catalog.read_views import _snapshot
from ..citations.anchors import format_citation
from .anchored_export import _sources
from .evidence_export import _encoded
from .saved_evidence import SavedEvidenceStore
from .topic_tree import TopicTree, _id, _name


MAX_TOPICS = 10000
MAX_TOPIC_DEPTH = 256
MAX_EVIDENCE = 50000
MAX_SOURCE_SLICES = 100000
MAX_BYTES = 64 * 1024 * 1024
MAX_TAGS_PER_EVIDENCE = 100

HEADERS = (
    'text_encoding', 'workspace_id_json', 'collection_id_json',
    'topic_id_json', 'topic_path_json', 'evidence_id_json',
    'title_json', 'author_json', 'edition_json', 'volume_json',
    'source_slice', 'source_slices', 'citation_json', 'quotation_json',
    'research_note_json', 'tags_json', 'edition_id_json', 'revision_id_json',
    'asset_sha256_json', 'raw_text_sha256_json', 'locator_kind',
    'physical_page', 'logical_segment', 'printed_page_json',
    'printed_page_verified', 'start', 'end',
)
SOURCE_HEADERS = ('source_group', 'source_groups', 'source_records_json')


class _BoundedOutput(io.StringIO):
    def __init__(self):
        super().__init__(newline='')
        self.bytes_written = 0

    def write(self, value):
        self.bytes_written += len(value.encode('utf-8'))
        if self.bytes_written > MAX_BYTES:
            raise ValueError('The review matrix is too large. Export a smaller collection.')
        return super().write(value)


class _MatrixRows:
    """One bounded read, with legacy CSV bytes when no references are emitted.

    The final header is known only after the last authenticated record. Retain
    bounded encoded rows, charging the exact applicable output size before each
    append. Extra fields are also bounded by MAX_SOURCE_SLICES and the byte
    budget once any referenced source is present; no second source read occurs.
    """
    def __init__(self):
        self.buffer = io.StringIO(newline='')
        self.writer = csv.writer(self.buffer, lineterminator='\n')
        self.header = self._encode(HEADERS)
        self.source_header = self._encode(HEADERS + SOURCE_HEADERS)
        self.regular_bytes = len(self.header.encode('utf-8'))
        self.source_bytes = len(self.source_header.encode('utf-8'))
        self.referenced = False
        self.rows = []
        self._check_size()

    def _encode(self, values):
        self.buffer.seek(0)
        self.buffer.truncate()
        self.writer.writerow(values)
        return self.buffer.getvalue()

    def _check_size(self):
        if (self.source_bytes if self.referenced else self.regular_bytes) > MAX_BYTES:
            raise ValueError('The review matrix is too large. Export a smaller collection.')

    def append(self, values, source_index, source_count, memberships, referenced):
        regular = self._encode(values)
        origins = [dict(topic_id=ref.topic_id, evidence_id=ref.evidence_id,
                        checksum=ref.checksum) for ref in memberships]
        extra = self._encode((source_index, source_count, _encoded(origins)))
        size = len(regular.encode('utf-8'))
        self.regular_bytes += size
        # Replacing the first LF with a comma leaves the byte sum unchanged.
        self.source_bytes += size + len(extra.encode('utf-8'))
        self.referenced = self.referenced or referenced
        self._check_size()
        self.rows.append((regular, extra))

    def getvalue(self, check):
        output = _BoundedOutput()
        output.write(self.source_header if self.referenced else self.header)
        for regular, extra in self.rows:
            check()
            output.write(regular[:-1] + ',' + extra if self.referenced else regular)
        check()
        return output.getvalue()


def _topic_paths(topics, check):
    """Retain a path as separate literal names, including names containing '/'."""
    by_id = {topic.id: topic for topic in topics}
    result = {}
    for topic in topics:
        check()
        names, seen, node = [], set(), topic
        while node is not None:
            check()
            if node.id in seen:
                raise ValueError('The topic hierarchy contains a cycle.')
            seen.add(node.id)
            names.append(node.name)
            if len(names) > MAX_TOPIC_DEPTH:
                raise ValueError('The topic hierarchy is too deep for a review matrix.')
            if node.parent is not None and node.parent not in by_id:
                raise ValueError('A visible topic has no visible parent.')
            node = by_id.get(node.parent)
        result[topic.id] = tuple(reversed(names))
    return result


def _admit_topics(db, workspace, check):
    """Bound the workspace tree before the recursive reader loads its fields."""
    count = db.execute('SELECT count(*) FROM (SELECT 1 FROM research_topic '
        'WHERE workspace=? LIMIT ?)', (workspace, MAX_TOPICS + 1)).fetchone()[0]
    check()
    if count > MAX_TOPICS:
        raise ValueError('Too many topics for a single review matrix.')
    # Match the existing TopicTree identity/name/order and archive contracts.
    # The byte bounds run in SQLite before a value can cross into Python.
    invalid = db.execute("""SELECT 1 FROM research_topic WHERE workspace=? AND (
        typeof(id) != 'text' OR length(CAST(id AS BLOB)) > 1024
        OR length(id) NOT BETWEEN 1 AND 256 OR instr(id,char(0)) != 0
        OR (parent IS NOT NULL AND (typeof(parent) != 'text'
            OR length(CAST(parent AS BLOB)) > 1024
            OR length(parent) NOT BETWEEN 1 AND 256 OR instr(parent,char(0)) != 0))
        OR typeof(name) != 'text' OR length(CAST(name AS BLOB)) > 2048
        OR length(name) NOT BETWEEN 1 AND 512 OR instr(name,char(0)) != 0
        OR typeof(position) != 'integer' OR position NOT BETWEEN 0 AND 2147483647
        OR typeof(archived) != 'integer' OR archived NOT IN (0,1)) LIMIT 1""",
        (workspace,)).fetchone()
    check()
    if invalid is not None:
        raise ValueError('Invalid stored topic fields in review matrix.')


def _matrix_tags(db, workspace, topic, evidence, check):
    """Read at most the tag writer's 100 names; reject damaged values in SQL."""
    check()
    cursor = db.execute("""SELECT CASE WHEN typeof(t.name)='text'
        AND length(CAST(t.name AS BLOB)) <= 2048
        AND length(t.name) BETWEEN 1 AND 512 AND instr(t.name,char(0))=0
        THEN t.name END
        FROM research_evidence_tag e LEFT JOIN research_tag t
        ON t.workspace=e.workspace AND t.id=e.tag
        WHERE e.workspace=? AND e.topic=? AND e.evidence=? LIMIT ?""",
        (workspace, topic, evidence, MAX_TAGS_PER_EVIDENCE + 1))
    tags = []
    try:
        for (name,) in cursor:
            check()
            if name is None or len(tags) >= MAX_TAGS_PER_EVIDENCE:
                raise ValueError('Invalid stored tags in review matrix.')
            tags.append(_name(name))
    except BaseException as error:
        try:
            cursor.close()
        except BaseException:
            error.add_note('Review matrix tag cursor cleanup also failed; release could not be confirmed.')
        raise
    else:
        cursor.close()
    check()
    # For valid Unicode, code-point order matches SQLite's UTF-8 BINARY order.
    return tuple(sorted(tags))


def export_review_matrix(db, workspace, load_page, attest_metadata, *,
                         collection=None, cancelled=lambda: False):
    """Return complete CSV, or fail before a caller publishes any output.

    Includes evidence from visible topics only. A collection is matched against
    current catalog membership, while quotation attribution remains historical.
    All candidate evidence is authenticated before collection filtering, so a
    damaged saved record is never silently bypassed or trusted for its identity.
    Text cells use the existing reversible JSON encoding to protect spreadsheet
    readers from formula execution without altering source text.
    """
    if not callable(cancelled):
        raise ValueError('A cancellation callback is required.')

    def check():
        if cancelled():
            raise TimeoutError('Review matrix export cancelled.')

    check()
    catalog = Catalog(db, workspace)
    _snapshot(catalog)
    if collection is not None:
        catalog._active_collection(collection)
    tree = TopicTree(db, workspace)
    _admit_topics(db, workspace, check)
    topics = tree.list_topics()
    for topic in topics:
        check()
        _id(topic.id)
        if topic.parent is not None:
            _id(topic.parent)
        _name(topic.name)
    paths = _topic_paths(topics, check)
    store = SavedEvidenceStore(db, workspace, load_page, attest_metadata)
    output = _MatrixRows()
    evidence_count = slice_count = 0
    for topic in sorted(topics, key=lambda item: (paths[item.id], item.id)):
        check()
        for saved in store.iter_saved(topic.id, cancelled=cancelled):
            check()
            evidence_count += 1
            if evidence_count > MAX_EVIDENCE:
                raise ValueError('Too many saved items for a single review matrix.')
            groups = _sources(saved)
            tags = None
            for source_index, (anchors, memberships) in enumerate(groups, 1):
                check()
                # Membership filters the cited source, not the primary source
                # of the research note. Every source was authenticated above.
                if collection is not None and not db.execute(
                        'SELECT 1 FROM catalog_membership WHERE workspace=? '
                        'AND collection=? AND edition=?',
                        (workspace, collection, anchors[0].identity.edition_id)).fetchone():
                    continue
                if tags is None:
                    tags = _matrix_tags(db, workspace, topic.id, saved.evidence_id, check)
                for position, anchor in enumerate(anchors, 1):
                    check()
                    slice_count += 1
                    if slice_count > MAX_SOURCE_SLICES:
                        raise ValueError('Too many source slices for a single review matrix.')
                    identity, locator, metadata = anchor.identity, anchor.locator, anchor.metadata
                    output.append((
                        'json-string-v1', _encoded(workspace), _encoded(collection),
                        _encoded(topic.id), _encoded(paths[topic.id]),
                        _encoded(saved.evidence_id), _encoded(metadata.title),
                        _encoded(metadata.author), _encoded(metadata.edition),
                        _encoded(metadata.volume), position, len(anchors),
                        _encoded(format_citation(anchor)), _encoded(anchor.quote),
                        _encoded(saved.note), _encoded(tags), _encoded(identity.edition_id),
                        _encoded(identity.revision), _encoded(identity.asset_sha256),
                        _encoded(anchor.raw_sha256), locator.kind,
                        locator.index if locator.kind == 'physical_page' else '',
                        locator.index if locator.kind == 'logical_segment' else '',
                        _encoded(locator.printed if locator.verified else None),
                        'true' if locator.verified else 'false', anchor.start, anchor.end,
                    ), source_index, len(groups), memberships, bool(saved.references))
    check()
    return output.getvalue(check)
