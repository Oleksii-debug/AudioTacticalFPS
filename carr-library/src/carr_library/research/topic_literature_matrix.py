"""Fresh, source-backed comparisons of the evidence in a research topic.

This is a view of the existing research store, not another database or a source
of citation authority. A call uses one authorized read snapshot and verifies
every scoped evidence item before applying an optional exact tag filter.
"""
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
import csv
import io
import re
import sqlite3

from ..citations.anchors import Anchor, format_citation
from .anchored_export import _sources
from .evidence_export import SourceReference, _block, _encoded, _reference_fields, _source_label
from .saved_evidence import SavedEvidenceStore
from .span_snapshot import EvidenceReference
from .topic_tree import Topic, TopicTree, _VISIBLE, _id, _name, _position


MAX_WORKSPACE_TOPICS = 10000
MAX_TOPICS = 1000
MAX_DEPTH = 32
MAX_EVIDENCE = 5000
MAX_SOURCES = 1000
MAX_TAGS_PER_EVIDENCE = 100
MAX_THEMES = 500
MAX_TEXT_BYTES = 16 * 1024 * 1024
MAX_EXPORT_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class MatrixSourceSpan:
    index: int
    count: int
    anchors: tuple[Anchor, ...]
    references: tuple[SourceReference, ...]


@dataclass(frozen=True)
class MatrixEvidence:
    topic_id: str
    topic_name: str
    evidence_id: str
    anchors: tuple[Anchor, ...]
    note: str
    tags: tuple[str, ...]
    references: tuple[EvidenceReference, ...] = ()
    source_spans: tuple[MatrixSourceSpan, ...] = ()

    @property
    def quotation_anchors(self):
        """Independent displayed slices; ``anchors`` remains the saved primary span."""
        return (tuple(anchor for source in self.source_spans for anchor in source.anchors)
                if self.source_spans else self.anchors)

    @property
    def quotes(self):
        return tuple(anchor.quote for anchor in self.quotation_anchors)

    @property
    def citations(self):
        return tuple(format_citation(anchor) for anchor in self.quotation_anchors)

    @property
    def locations(self):
        return tuple(anchor.locator.display() for anchor in self.quotation_anchors)


@dataclass(frozen=True)
class TopicSection:
    topic_id: str
    parent_id: str | None
    name: str
    depth: int
    path: tuple[str, ...]
    evidence: tuple[MatrixEvidence, ...]


@dataclass(frozen=True)
class SourceRow:
    edition_id: str
    revision_id: str
    asset_sha256: str
    title: str
    author: str
    edition: str
    volume: str
    evidence: tuple[MatrixEvidence, ...]

    @property
    def evidence_count(self):
        return len(self.evidence)

    @property
    def locations(self):
        return tuple(dict.fromkeys(location for item in self.evidence for location in item.locations))

    @property
    def tags(self):
        return tuple(sorted({tag for item in self.evidence for tag in item.tags}))

    @property
    def notes(self):
        return tuple(item.note for item in self.evidence)

    @property
    def theme_counts(self):
        return tuple((tag, sum(tag in item.tags for item in self.evidence)) for tag in self.tags)


@dataclass(frozen=True)
class LiteratureMatrix:
    workspace: str
    topic_id: str
    topic_name: str
    sections: tuple[TopicSection, ...]
    sources: tuple[SourceRow, ...]
    themes: tuple[str, ...]
    include_descendants: bool
    tag_filter: str | None


def _bounded_text(column, limit, *, nullable=False):
    # Fixed SQL identifiers and the existing TopicTree writer limits only.
    null_case = f'WHEN {column} IS NULL THEN NULL ' if nullable else ''
    return (f"CASE {null_case}WHEN typeof({column})='text' "
            f'AND length(CAST({column} AS BLOB)) <= {4 * limit} '
            f'AND length({column}) BETWEEN 1 AND {limit} '
            f'AND instr({column},char(0))=0 THEN {column} ELSE 0 END')


@contextmanager
def _settle_resource(cleanup, label):
    """Retain an active read/Stop failure while releasing the owned resource."""
    try:
        yield
    except BaseException as primary:
        try:
            cleanup()
        except BaseException as secondary:
            primary.add_note('Additional research overview cleanup failure: ' + label
                             + ' (' + type(secondary).__name__ + ')')
        raise
    else:
        cleanup()


def _topics(db, workspace, topic, include_descendants, check):
    # Bound the existing TopicTree traversal before asking it for visible rows.
    count = db.execute('SELECT count(*) FROM (SELECT 1 FROM research_topic '
        'WHERE workspace=? LIMIT ?)', (workspace, MAX_WORKSPACE_TOPICS + 1)).fetchone()[0]
    if count > MAX_WORKSPACE_TOPICS:
        raise ValueError('Too many topics for a research overview.')
    tree = TopicTree(db, workspace)
    tree._visible(topic)
    fields = ','.join((_bounded_text('id', 256),
        _bounded_text('parent', 256, nullable=True), _bounded_text('name', 512),
        "CASE WHEN typeof(position)='integer' THEN position END",
        "CASE WHEN typeof(archived)='integer' THEN archived END"))
    visible = {}
    cursor = db.execute(_VISIBLE + f'SELECT {fields} FROM research_topic '
        'WHERE workspace=? AND id IN (SELECT id FROM visible)',
        (workspace, workspace, workspace))
    with _settle_resource(cursor.close, 'topic cursor'):
        for identity, parent, name, position, archived in cursor:
            check()
            identity = _id(identity)
            if identity in visible or type(archived) is not int or archived != 0:
                raise ValueError('Invalid visible topic in research overview.')
            visible[identity] = Topic(identity, _id(parent) if parent is not None else None,
                                      _name(name), _position(position), False)
    check()
    root = visible[topic]
    children = defaultdict(list)
    for row in visible.values():
        children[row.parent].append(row)
    for siblings in children.values():
        siblings.sort(key=lambda row: (row.position, row.id))
    result, seen = [], set()
    pending = [(root, 0, ())]
    while pending:
        check()
        row, depth, ancestors = pending.pop()
        if row.id in seen:
            raise ValueError('A topic cycle prevents the research overview.')
        if len(result) >= MAX_TOPICS or depth > MAX_DEPTH:
            raise ValueError('Topic count or depth exceeds the research overview limit.')
        seen.add(row.id)
        path = (*ancestors, row.name)
        result.append((row, depth, path))
        if include_descendants:
            pending.extend((child, depth + 1, path) for child in reversed(children[row.id]))
    return result


def build_literature_matrix(app, workspace, topic, *, include_descendants=False,
                            tag_filter=None, cancelled=lambda: False):
    """Compare exact edition/revision snapshots; titles never become identities.

    Descendants follow TopicTree sibling order (position, ID), in pre-order.
    Archived topics and their descendants are excluded. A tag filter is one
    exact, case-sensitive tag name, or None for all evidence. Tags describe the
    user's research; they do not verify a source or imply a model judgment.

    Limits are explicit: 10,000 workspace topics, 1,000 selected topics, depth
    32, 5,000 evidence items, 1,000 source revisions, 500 distinct tags and 16 MiB
    of stored evidence/notes/tag text. Exceeding a limit raises, never truncates.
    """
    if type(include_descendants) is not bool or not callable(cancelled):
        raise ValueError('Explicit descendant selection and cancellation callback required.')
    if tag_filter is not None and (not isinstance(tag_filter, str) or not tag_filter.strip()
            or len(tag_filter) > 512 or '\x00' in tag_filter):
        raise ValueError('Choose one exact tag name or no tag filter.')
    if tag_filter is not None:
        tag_filter.encode('utf-8', errors='strict')
    latched = False
    callback_error = None

    def stopped():
        nonlocal latched
        if callback_error is not None:
            raise callback_error
        latched = latched or bool(cancelled())
        return latched

    def progress():
        # sqlite3 swallows exceptions from progress callbacks. Retain the
        # original failure and interrupt SQL; the normal Python path re-raises it.
        nonlocal callback_error
        try:
            return stopped()
        except Exception as exc:
            callback_error = exc
            return True

    def check():
        if stopped():
            raise TimeoutError('Research overview cancelled.')

    check()
    sections, grouped, metadata = [], {}, {}
    themes = set()
    total_items = total_bytes = 0
    with app.read(workspace) as db:
        db.set_progress_handler(progress, 1000)
        with _settle_resource(lambda: db.set_progress_handler(None, 0), 'progress handler'):
            try:
                selected = _topics(db, workspace, topic, include_descendants, check)
                load, attest_metadata, _ = app._loaders(db, workspace, cancelled=stopped)
                store = SavedEvidenceStore(db, workspace, load, attest_metadata)
                for selected_topic, depth, path in selected:
                    check()
                    count, size = db.execute('SELECT count(*),coalesce(sum(size),0) FROM '
                        '(SELECT length(CAST(payload AS BLOB))+length(CAST(note AS BLOB)) AS size '
                        'FROM research_evidence WHERE workspace=? AND topic=? LIMIT ?)',
                        (workspace, selected_topic.id, MAX_EVIDENCE + 1)).fetchone()
                    total_items += count
                    total_bytes += size
                    if total_items > MAX_EVIDENCE or total_bytes > MAX_TEXT_BYTES:
                        raise ValueError('Evidence count or text exceeds the research overview limit.')
                    tags = defaultdict(list)
                    cursor = db.execute(
                        f"SELECT {_bounded_text('e.evidence', 256)},{_bounded_text('e.tag', 256)},"
                        f"{_bounded_text('t.name', 512)},"
                        'EXISTS(SELECT 1 FROM research_evidence r WHERE r.workspace=e.workspace '
                        'AND r.topic=e.topic AND r.id=e.evidence) FROM research_evidence_tag e '
                        'LEFT JOIN research_tag t ON t.workspace=e.workspace AND t.id=e.tag '
                        'WHERE e.workspace=? AND e.topic=? ORDER BY e.evidence,t.name',
                        (workspace, selected_topic.id))
                    with _settle_resource(cursor.close, 'tag cursor'):
                        for evidence_id, tag_id, tag, exists in cursor:
                            check()
                            _id(evidence_id)
                            _id(tag_id)
                            _name(tag)
                            if not exists or tag in tags[evidence_id]:
                                raise ValueError('Invalid or duplicate research evidence tag.')
                            tags[evidence_id].append(tag)
                            total_bytes += len(tag.encode('utf-8'))
                            themes.add(tag)
                            if (len(tags[evidence_id]) > MAX_TAGS_PER_EVIDENCE
                                    or len(themes) > MAX_THEMES or total_bytes > MAX_TEXT_BYTES):
                                raise ValueError('Tags exceed the research overview limit.')
                    items = []
                    # Even filtered-out evidence is verified: a filter must never
                    # turn a damaged or revoked scoped source into a green report.
                    rows = store.iter_saved(selected_topic.id, cancelled=stopped)
                    with _settle_resource(rows.close, 'saved evidence iterator'):
                        for saved in rows:
                            check()
                            item_tags = tuple(tags.get(saved.evidence_id, ()))
                            if tag_filter is not None and tag_filter not in item_tags:
                                continue
                            item = MatrixEvidence(selected_topic.id, selected_topic.name,
                                saved.evidence_id, saved.anchors, saved.note, item_tags, saved.references)
                            source_spans = _sources(saved)
                            projections = {}
                            for number, (anchors, memberships) in enumerate(source_spans, 1):
                                check()
                                identity, meta = anchors[0].identity, anchors[0].metadata
                                key = (identity.edition_id, identity.revision)
                                source = (identity.asset_sha256, meta.title, meta.author or '',
                                          meta.edition or '', meta.volume or '')
                                if key not in grouped:
                                    if len(grouped) >= MAX_SOURCES:
                                        raise ValueError('Too many source revisions for a research overview.')
                                    grouped[key], metadata[key] = [], source
                                elif metadata[key] != source:
                                    raise ValueError('Conflicting immutable metadata for one source revision.')
                                projections.setdefault(key, []).append(MatrixSourceSpan(
                                    number, len(source_spans), anchors, memberships))
                            for key, spans in projections.items():
                                # One citing record per source, even if it cites several
                                # spans of that source. Never replace its primary anchor
                                # or use a referenced record's private note or tags.
                                projected = replace(item, source_spans=tuple(spans)) if saved.references else item
                                grouped[key].append(projected)
                            items.append(item)
                    sections.append(TopicSection(selected_topic.id, selected_topic.parent,
                        selected_topic.name, depth, path, tuple(items)))
                check()
            except (sqlite3.OperationalError, InterruptedError) as exc:
                if stopped():
                    raise TimeoutError('Research overview cancelled.') from exc
                raise
    check()
    sources = tuple(SourceRow(*key, *metadata[key], tuple(items)) for key, items in grouped.items())
    shown_themes = tuple(sorted({tag for source in sources for tag in source.tags}))
    return LiteratureMatrix(workspace, topic, sections[0].name, tuple(sections), sources,
                             shown_themes, include_descendants, tag_filter)


def _item_source_spans(item):
    return item.source_spans or (MatrixSourceSpan(1, 1, item.anchors, ()),)


def _source_groups_data(item):
    """Bind independent spans to positions in the existing quotation array."""
    groups, first = [], 1
    for source in _item_source_spans(item):
        groups.append(dict(source_group=source.index, source_groups=source.count,
            quotation_indices=list(range(first, first + len(source.anchors))),
            source_records=[dict(topic_id=ref.topic_id, evidence_id=ref.evidence_id,
                                 checksum=ref.checksum) for ref in source.references]))
        first += len(source.anchors)
    return groups


def _inline(value, *, table_cell=False):
    """A reversible code span; table separators need a separate Markdown escape."""
    value = _encoded(value)
    fence = '`' * (max([0] + [len(run) for run in re.findall(r'`+', value)]) + 1)
    if table_cell:
        value = value.replace('|', '\\|')
    return f'{fence} {value} {fence}'


def _bounded_export(chunks, cancelled):
    result, size = [], 0
    for chunk in chunks:
        if cancelled():
            raise TimeoutError('Research export cancelled.')
        size += len(chunk.encode('utf-8'))
        if size > MAX_EXPORT_BYTES:
            raise ValueError('Research export exceeds the output size limit.')
        result.append(chunk)
    if cancelled():
        raise TimeoutError('Research export cancelled.')
    return ''.join(result)


def export_matrix(app, workspace, topic, *, format='csv', include_descendants=True,
                  tag_filter=None, cancelled=lambda: False):
    """Export a newly verified comparison; no previously displayed rows are used.

    CSV has one row per exact edition/revision. Untrusted text and structured
    cells use reversible JSON, so source strings cannot become spreadsheet
    formulas. Evidence IDs, topic paths, quotation slices, citations and notes
    use the same item order. Quotations stay separate; notes remain user text.
    """
    if format not in ('csv', 'markdown'):
        raise ValueError('Choose CSV or Markdown for a literature matrix.')
    matrix = build_literature_matrix(app, workspace, topic,
        include_descendants=include_descendants, tag_filter=tag_filter, cancelled=cancelled)

    def chunks():
        if format == 'csv':
            buffer = io.StringIO(newline='')
            writer = csv.writer(buffer, lineterminator='\n')
            def row(values):
                buffer.seek(0)
                buffer.truncate()
                writer.writerow(values)
                return buffer.getvalue()
            referenced = any(item.source_spans for source in matrix.sources for item in source.evidence)
            extra_headers = ('source_groups_json',) if referenced else ()
            yield row(('text_encoding', 'workspace_id_json', 'root_topic_id_json',
                'include_descendants', 'tag_filter_json',
                'edition_id_json', 'revision_id_json', 'asset_sha256_json', 'title_json',
                'author_json', 'edition_json', 'volume_json', 'evidence_count',
                'locations_json', 'themes_json', 'theme_counts_json', 'evidence_ids_json',
                'topic_paths_json', 'quotation_slices_json', 'citations_json', 'research_notes_json') + extra_headers)
            paths = {section.topic_id: section.path for section in matrix.sections}
            for source in matrix.sources:
                refs = [(item.topic_id, item.evidence_id) for item in source.evidence]
                extra = (_encoded([_source_groups_data(item) for item in source.evidence]),) if referenced else ()
                yield row(('json-v1', _encoded(workspace), _encoded(topic),
                    'true' if include_descendants else 'false', _encoded(tag_filter),
                    *(_encoded(getattr(source, key)) for key in ('edition_id', 'revision_id',
                        'asset_sha256', 'title', 'author', 'edition', 'volume')),
                    source.evidence_count, _encoded(source.locations), _encoded(source.tags),
                    _encoded(source.theme_counts), _encoded(refs),
                    _encoded([paths[item.topic_id] for item in source.evidence]),
                    _encoded([item.quotes for item in source.evidence]),
                    _encoded([item.citations for item in source.evidence]), _encoded(source.notes)) + extra)
            return
        yield '# Literature review matrix\n\n'
        yield ('Text fields use reversible JSON strings. Quotations are exact source slices; '
               'research notes and themes are supplied by the researcher.\n\n')
        for label, value in (('Library ID', workspace), ('Root topic', matrix.topic_name),
                ('Root topic ID', topic), ('Include descendants', include_descendants),
                ('Exact tag filter', tag_filter)):
            yield f'**{label}**\n\n{_block(value)}\n\n'
        yield '| Source | Title | Author | Evidence | Themes |\n| --- | --- | --- | ---: | --- |\n'
        for number, source in enumerate(matrix.sources, 1):
            yield f'| {number} | {_inline(source.title, table_cell=True)} | {_inline(source.author, table_cell=True)} | {source.evidence_count} | {_inline(source.tags, table_cell=True)} |\n'
        if not matrix.sources:
            yield '\nNo matching saved evidence.\n'
        for number, source in enumerate(matrix.sources, 1):
            yield f'\n## Source {number}\n\n'
            for label, value in (('Title', source.title), ('Author', source.author),
                    ('Edition', source.edition), ('Volume', source.volume),
                    ('Edition ID', source.edition_id), ('Revision ID', source.revision_id),
                    ('Asset SHA-256', source.asset_sha256), ('Theme counts', source.theme_counts)):
                yield f'### {label}\n\n{_block(value)}\n\n'
            for item in source.evidence:
                yield f'### Evidence\n\n{_block((item.topic_id, item.evidence_id))}\n\n'
                for span in _item_source_spans(item):
                    if item.source_spans:
                        yield f'**{_source_label(span.index, span.count)}**\n\n'
                        for label, value in _reference_fields(span.references):
                            yield f'**{label}**\n\n{_block(value)}\n\n'
                    for index, anchor in enumerate(span.anchors, 1):
                        yield f'**Source slice {index} of {len(span.anchors)}**\n\n'
                        for label, value in (('Exact quotation', anchor.quote),
                                ('Citation', format_citation(anchor)), ('Location', anchor.locator.display())):
                            yield f'**{label}**\n\n{_block(value)}\n\n'
                for label, value in (('Research note', item.note), ('Researcher tags', item.tags)):
                    yield f'**{label}**\n\n{_block(value)}\n\n'

    return _bounded_export(chunks(), cancelled)
