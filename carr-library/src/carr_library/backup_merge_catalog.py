"""Finite canonical catalog merge; no identity remapping or schema inference.

Each mutable column is an existing editable product field. All other columns,
including quotation payloads and revision/page identities, must agree exactly.
Missing records are retained, never interpreted as an implicit deletion.
"""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from .audio.jobs import _close_stage_resource
from .backup_merge_history import canonical, check_stop, stage_record
from .storage.revisions import Storage, CURRENT_SCHEMA_VERSION


@dataclass(frozen=True)
class Table:
    name: str
    keys: tuple
    mutable: tuple = ()


TABLES = (
    Table('workspace', ('id',)),
    Table('catalog_asset', ('digest',)),
    Table('catalog_work', ('workspace', 'id'), ('title',)),
    Table('catalog_author', ('workspace', 'work', 'position'), ('name',)),
    Table('catalog_edition', ('workspace', 'id'), ('language', 'edition', 'volume')),
    Table('catalog_collection', ('workspace', 'id'), ('name', 'archived')),
    Table('catalog_membership', ('workspace', 'collection', 'edition')),
    Table('revision', ('id',)),
    # Only indexed/FTS references page.id. Persisted citations, readers, reviews
    # and typed components bind revision plus ordinal/physical and source bytes.
    # Allocate new local search IDs, preserving every semantic source identity.
    Table('page', ('revision', 'ordinal')),
    Table('sealed', ('revision',)),
    Table('active', ('workspace', 'edition'), ('revision',)),
    Table('workspace_meta', ('workspace',), ('name', 'description', 'archived')),
    Table('source_metadata', ('workspace', 'edition', 'revision')),
    Table('source_page_review', ('workspace', 'edition', 'revision', 'physical'), ('active',)),
    Table('research_topic', ('workspace', 'id'), ('parent', 'name', 'position', 'archived')),
    Table('research_evidence', ('workspace', 'topic', 'id'), ('note',)),
    Table('research_saved_query', ('workspace', 'topic', 'id'),
          ('name', 'query', 'field', 'result_limit', 'archived')),
    Table('research_tag', ('workspace', 'id'), ('name',)),
    Table('research_evidence_tag', ('workspace', 'topic', 'evidence', 'tag')),
    Table('academic_reference', ('workspace', 'id'),
          ('title', 'authors', 'item_type', 'year', 'container_title', 'publisher', 'volume', 'issue',
           'pages', 'doi', 'isbn', 'url', 'abstract', 'notes', 'tags', 'reading_status', 'priority',
           'rating', 'progress', 'archived', 'updated_utc', 'search_text', 'edition')),
    Table('import_publication', ('revision',)),
)

MAX_CONFLICTS = 10000

DISPLAY_TYPES = {
    'workspace': 'Library', 'workspace_meta': 'Library settings',
    'catalog_asset': 'Original source', 'catalog_work': 'Source title',
    'catalog_author': 'Source author', 'catalog_edition': 'Edition metadata',
    'catalog_collection': 'Collection', 'catalog_membership': 'Collection membership',
    'revision': 'Source revision', 'page': 'Source page or segment', 'sealed': 'Sealed source',
    'active': 'Active source revision', 'source_metadata': 'Frozen citation metadata',
    'source_page_review': 'Source page review', 'research_topic': 'Research topic',
    'research_evidence': 'Research note', 'research_saved_query': 'Saved search',
    'research_tag': 'Tag', 'research_evidence_tag': 'Evidence tag',
    'academic_reference': 'Academic reference', 'import_publication': 'Import publication',
}


def display_value(value):
    if isinstance(value, str) and len(value) > 1024:
        return {'preview': value[:1024], 'characters': len(value), 'truncated': True,
                'sha256': sha256(value.encode('utf-8')).hexdigest()}
    return value


def read_database(path):
    db = sqlite3.connect(Path(path).absolute().as_uri() + '?mode=ro', uri=True)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA trusted_schema=OFF')
    except BaseException:
        with close_merge_database(db):
            raise
    return db


def close_merge_database(db, *, cancelled=None):
    return _close_stage_resource(
        db, label='Merge SQLite connection', close_errors=(sqlite3.Error, OSError),
        cleanup_failure_check=(lambda: check_stop(cancelled)) if cancelled is not None else None)


def conflict_id(kind, name, key):
    return sha256(canonical([kind, name, list(key)])).hexdigest()


def rows(db, table):
    # All identifiers come exclusively from the closed table declarations above.
    query = 'SELECT * FROM ' + table.name + ' ORDER BY ' + ','.join(table.keys)
    for row in db.execute(query):
        value = dict(row)
        if table.name == 'page':
            value.pop('id')
        key = tuple(value[name] for name in table.keys)
        if any(type(part) not in (str, int) for part in key):
            raise ValueError('Canonical merge record has a null or invalid identity.')
        yield key, value


def paired(first, second, table, cancelled):
    a, b = iter(rows(first, table)), iter(rows(second, table))
    left, right = next(a, None), next(b, None)
    while left is not None or right is not None:
        check_stop(cancelled)
        if right is None or left is not None and left[0] < right[0]:
            yield left[0], left[1], None
            left = next(a, None)
        elif left is None or right[0] < left[0]:
            yield right[0], None, right[1]
            right = next(b, None)
        else:
            yield left[0], left[1], right[1]
            left, right = next(a, None), next(b, None)


def immutable_diff(table, first, second):
    return tuple(name for name in first if name not in table.mutable and first[name] != second[name])


def revision_pages(db, cancelled):
    digest, selected = None, None
    for row in db.execute('SELECT * FROM page ORDER BY revision,ordinal'):
        check_stop(cancelled)
        if row['revision'] != selected:
            if selected is not None:
                yield selected, digest.hexdigest()
            selected, digest = row['revision'], sha256()
        value = dict(row)
        value.pop('id')
        digest.update(canonical(value))
    if selected is not None:
        yield selected, digest.hexdigest()


def display_context(db, table, row):
    workspace = row.get('workspace')
    workspace_row = db.execute('SELECT name FROM workspace_meta WHERE workspace=?', (workspace,)).fetchone()
    name = row.get('title') or row.get('name') or ''
    source = ''
    if table.name == 'research_evidence':
        from .citations.anchors import validate_span
        from .research.span_snapshot import decode_evidence_snapshot
        topic = db.execute('SELECT name FROM research_topic WHERE workspace=? AND id=?',
                           (workspace, row['topic'])).fetchone()
        name = topic[0] if topic else ''
        primary, _ = decode_evidence_snapshot(row['payload'], row['checksum'])
        anchors = validate_span(primary)
        source = anchors[0].metadata.title
    elif table.name in ('catalog_edition', 'active', 'source_page_review'):
        edition = row.get('edition', row.get('id'))
        work = db.execute('SELECT w.title FROM catalog_edition e JOIN catalog_work w '
            'ON w.workspace=e.workspace AND w.id=e.work WHERE e.workspace=? AND e.id=?',
            (workspace, edition)).fetchone()
        name = work[0] if work else name
    elif table.name in ('page', 'revision', 'sealed', 'import_publication'):
        revision = row.get('revision', row.get('id'))
        work = db.execute('SELECT w.title FROM revision r JOIN catalog_edition e '
            'ON e.workspace=r.workspace AND e.id=r.edition JOIN catalog_work w '
            'ON w.workspace=e.workspace AND w.id=e.work WHERE r.id=?', (revision,)).fetchone()
        name = work[0] if work else name
    return {'display_type': DISPLAY_TYPES[table.name], 'display_name': name or table.name,
            'workspace_name': workspace_row[0] if workspace_row else '', 'source_name': source}



def _stable_unique_names(db, other, table, active_only, side, cancelled):
    # These are the two canonical natural uniqueness rules, not a discovery of
    # arbitrary schemas. Ambiguous editable names remain explicit decisions;
    # only a name present for every available version can be a fixed blocker.
    where = ' WHERE archived=0' if active_only else ''
    query = ('SELECT workspace,id,name FROM ' + table + where
             + ' ORDER BY workspace,name,id')
    columns = 'name,archived' if active_only else 'name'
    for row in db.execute(query):
        check_stop(cancelled)
        peer = other.execute('SELECT ' + columns + ' FROM ' + table
            + ' WHERE workspace=? AND id=?', (row['workspace'], row['id'])).fetchone()
        if peer is not None and (peer['name'] != row['name']
                or active_only and peer['archived'] != 0):
            continue
        yield row['workspace'], row['name'], row['id'], side


def natural_unique_blockers(first, second, cancelled):
    # Each input independently obeys these unique rules, so a streamed name
    # can have at most one owner per input. No full catalog is held in memory.
    from heapq import merge as merge_sorted
    for table, active_only in (('catalog_collection', True), ('research_tag', False)):
        previous = None
        streams = (_stable_unique_names(first, second, table, active_only, 'first', cancelled),
                   _stable_unique_names(second, first, table, active_only, 'second', cancelled))
        for row in merge_sorted(*streams):
            check_stop(cancelled)
            if previous is not None and previous[:2] == row[:2] and previous[2] != row[2]:
                values = {item[3]: {'workspace': item[0], 'id': item[2], 'name': item[1]}
                          for item in (previous, row)}
                # Different owners of one fixed name necessarily originate in
                # opposite inputs; same-input duplicates were already refused.
                if set(values) != {'first', 'second'}:
                    raise ValueError('Canonical unique-name inventory is contradictory.')
                workspace = first.execute('SELECT name FROM workspace_meta WHERE workspace=?',
                                          (row[0],)).fetchone()
                yield {'id': conflict_id('unique-name', table, (*row[:2], previous[2], row[2])),
                       'kind': 'catalog', 'label': table + ': ' + row[0] + ' / ' + row[1],
                       'reason': 'Distinct logical identities share one unique workspace name.',
                       'display_type': DISPLAY_TYPES[table], 'display_name': row[1],
                       'workspace_name': workspace[0] if workspace else '', 'source_name': '',
                       'first_preview': values['first'], 'second_preview': values['second']}
            previous = row


def preview(first, second, *, cancelled=lambda: False):
    conflicts, blockers, counts = [], [], {}
    identities = [sha256(), sha256()]
    check_stop(cancelled)
    with close_merge_database(read_database(first), cancelled=cancelled) as a, \
            close_merge_database(read_database(second), cancelled=cancelled) as b:
        for table in TABLES:
            first_count = second_count = merged_count = 0
            for key, left, right in paired(a, b, table, cancelled):
                merged_count += 1
                for position, row in enumerate((left, right)):
                    if row is not None:
                        identities[position].update(canonical([table.name, row]))
                first_count += left is not None
                second_count += right is not None
                if left is None or right is None or left == right:
                    continue
                if len(conflicts) + len(blockers) >= MAX_CONFLICTS:
                    raise ValueError('Too many conflicts for one explicit merge review.')
                item = {'id': conflict_id('catalog', table.name, key), 'kind': 'catalog',
                        'label': table.name + ': ' + ' / '.join(map(str, key)),
                        'first_sha256': sha256(canonical(left)).hexdigest(),
                        'second_sha256': sha256(canonical(right)).hexdigest(),
                        **display_context(a, table, left)}
                changed = immutable_diff(table, left, right)
                if changed:
                    blockers.append(dict(item, reason='Contradictory immutable fields: ' + ', '.join(changed)))
                else:
                    item['first_preview'] = {name: display_value(left[name]) for name in table.mutable if left[name] != right[name]}
                    item['second_preview'] = {name: display_value(right[name]) for name in table.mutable if left[name] != right[name]}
                    conflicts.append(item)
            counts[table.name] = {'first': first_count, 'second': second_count, 'merged': merged_count}
        # The publication primary key is revision, but one immutable request
        # attempt also has exactly one published revision. Stream that second
        # canonical key before offering a merge that SQLite would later refuse.
        attempts = Table('import_publication', ('request_id', 'attempt'))
        for key, left, right in paired(a, b, attempts, cancelled):
            if left is None or right is None or left['revision'] == right['revision']:
                continue
            if len(conflicts) + len(blockers) >= MAX_CONFLICTS:
                raise ValueError('Too many conflicts for one explicit merge review.')
            blockers.append({'id': conflict_id('import-attempt', attempts.name, key),
                'kind': 'catalog', 'label': attempts.name + ': ' + ' / '.join(key),
                'reason': 'Contradictory immutable fields: revision',
                'first_sha256': sha256(canonical(left)).hexdigest(),
                'second_sha256': sha256(canonical(right)).hexdigest(),
                'first_preview': left, 'second_preview': right,
                **display_context(a, attempts, left)})
        for item in natural_unique_blockers(a, b, cancelled):
            if len(conflicts) + len(blockers) >= MAX_CONFLICTS:
                raise ValueError('Too many conflicts for one explicit merge review.')
            blockers.append(item)
        # A sealed revision cannot acquire extra pages merely because their
        # surrogate keys do not collide. Preserve the complete revision graph.
        pages = dict(revision_pages(a, cancelled))
        for revision, digest in revision_pages(b, cancelled):
            if revision in pages and pages[revision] != digest:
                blockers.append({'id': conflict_id('sealed-revision', 'page', (revision,)),
                    'kind': 'immutable', 'label': 'Sealed revision pages: ' + revision,
                    'reason': 'The same sealed source revision has different page identities or contents.'})
    check_stop(cancelled)
    return {'conflicts': conflicts, 'blockers': blockers, 'tables': counts,
            'first_sha256': identities[0].hexdigest(), 'second_sha256': identities[1].hexdigest()}


def merge(first, second, destination, decisions, *, history_directory, cancelled=lambda: False):
    """Construct a new canonical database; return losing editable row bytes."""
    lost = []
    with closing(read_database(first)) as a, closing(read_database(second)) as b, \
            closing(Storage(destination, schema_version=CURRENT_SCHEMA_VERSION)) as target:
        target.db.set_progress_handler(lambda: int(bool(cancelled())), 10000)
        try:
            with target.transaction():
                target.db.execute('PRAGMA defer_foreign_keys=ON')
                for table in TABLES:
                    for key, left, right in paired(a, b, table, cancelled):
                        selected = left if left is not None else right
                        if left is not None and right is not None and left != right:
                            if immutable_diff(table, left, right):
                                raise ValueError('Contradictory immutable catalog identity: ' + table.name)
                            choice = decisions[conflict_id('catalog', table.name, key)]
                            selected = left if choice == 'first' else right
                            losing = right if choice == 'first' else left
                            lost.append(stage_record(history_directory, table.name + ': ' + ' / '.join(map(str, key)),
                                'second' if choice == 'first' else 'first', 'catalog',
                                {'table': table.name, 'key': list(key), 'record': losing}))
                        names = tuple(selected)
                        statement = ('INSERT INTO ' + table.name + '(' + ','.join(names) + ') VALUES('
                                     + ','.join('?' for _ in names) + ')')
                        target.db.execute(statement, tuple(selected[name] for name in names))
                target.db.execute('INSERT INTO indexed SELECT id,raw FROM active_page')
                target._check()
            check_stop(cancelled)
        except sqlite3.Error:
            check_stop(cancelled)
            raise
        finally:
            target.db.set_progress_handler(None, 0)
    return lost
