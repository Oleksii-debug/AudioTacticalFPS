"""Explicit resumable indexing and complete-scope retrieval.

LibraryApp, Catalog, retained originals and the existing resource broker remain
the authority. The corpus file contains disposable derivatives. It cannot grant
workspace access, source access, verification, citations or action permissions.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import heapq
import math
import sqlite3
from uuid import uuid4

from ..catalog.membership import Catalog
from ..catalog.read_views import _selection
from ..citations.anchors import Identity
from ..operations.broker import ResourceBroker
from ..operations.models import ResourceRequest
from ..research.topic_tree import TopicTree
from ..semantic import APPROVED_MANIFEST, OfflineSemanticRanker
from ..semantic_cache import model_identity
from ..semantic_corpus import (
    CONTRACT, CorpusBudget, CorpusIndex, canonical, scope_value, window_identity,
)
from . import thematic
from .pagination import SearchPage, _metadata_rows, _read_source, _scope_snapshot
from .semantic_windows import source_windows


@dataclass(frozen=True)
class CorpusStatus:
    state: str
    requested_scope: tuple
    indexed_scope: tuple | None
    generation: str | None
    scope_editions: int
    indexed_sources: int
    indexed_windows: int
    next_position: tuple | None
    reason: str

    @property
    def complete(self):
        return self.state == 'complete'

    def to_dict(self):
        return dict(state=self.state, requested_scope=dict(self.requested_scope),
            indexed_scope=None if self.indexed_scope is None else dict(self.indexed_scope),
            generation=self.generation, scope_editions=self.scope_editions,
            indexed_sources=self.indexed_sources, indexed_windows=self.indexed_windows,
            next_position=None if self.next_position is None else list(self.next_position),
            reason=self.reason)


@dataclass(frozen=True)
class CorpusSearch(SearchPage):
    generation: str
    indexed_windows: int
    requested_limit: int


def _model(app, *, required=False):
    ranker = app.semantic_ranker
    if ranker is None and not required:
        return model_identity(APPROVED_MANIFEST)
    if not isinstance(ranker, OfflineSemanticRanker):
        raise ValueError('Configure the verified local semantic model before indexing or indexed retrieval.')
    cache = app.semantic_cache
    return cache.model if cache is not None else model_identity(APPROVED_MANIFEST)


def _descriptor(app, db, workspace, filters, model, check):
    _, selected, params = _selection(Catalog(db, workspace), **filters)
    snapshot, count = _scope_snapshot(db, selected, params, check)
    expected = db.execute('WITH selected AS (' + selected + ') '
        'SELECT count(*) FROM selected s JOIN active_page p ON p.workspace=s.workspace '
        'AND p.edition=s.id AND p.asset=s.asset', params).fetchone()[0]
    missing = db.execute('WITH selected AS (' + selected + ') SELECT count(*) FROM selected s '
        'WHERE NOT EXISTS(SELECT 1 FROM active_page p WHERE p.workspace=s.workspace '
        'AND p.edition=s.id AND p.asset=s.asset)', params).fetchone()[0]
    root, database = app.root.stat(), app.database.stat()
    binding = sha256(canonical([str(app.root), [root.st_dev, root.st_ino],
        [database.st_dev, database.st_ino], workspace, model, CONTRACT, filters])).hexdigest()
    check()
    return dict(scope=filters, binding=binding, snapshot=snapshot, scope_editions=count,
                expected_sources=expected, missing_editions=missing), selected, params


def _same(record, descriptor):
    return record is not None and all(record[key] == value for key, value in descriptor.items())


def _status(filters, record, descriptor, *, problem=None):
    requested = tuple(filters.items())
    if record is None:
        return CorpusStatus('absent', requested, None, None, descriptor['scope_editions'],
            0, 0, None, 'No durable index exists for this workspace/model. Build the selected scope.')
    indexed = tuple(record['scope'].items())
    state = ('stale' if not _same(record, descriptor) else
             'blocked' if problem or record['blocked'] else
             'complete' if record['complete'] else 'building')
    reason = (problem or record['blocked'] or
        ('The current source/filter scope differs; rebuild or resume the selected scope.' if state == 'stale'
         else 'All selected sources are covered; retrieval ranks over this whole scope.' if state == 'complete'
         else 'Committed batches are recoverable. Resume indexing to cover the remaining sources.'))
    return CorpusStatus(state, requested, indexed, record['generation'], record['scope_editions'],
        record['indexed_sources'], record['indexed_windows'],
        None if record['position'] is None else tuple(record['position']), reason)


@contextmanager
def _operation(app, workspace, *, timeout, cancelled, budget, write, model_work=True):
    from ..application import _SearchBudget
    limits = CorpusBudget() if budget is None else budget
    if type(limits) is not CorpusBudget:
        raise ValueError('Choose a validated corpus resource budget.')
    control = _SearchBudget(timeout, cancelled, maximum=86400.0 if write else 3600.0)
    control.check()
    # Authorize before any derived-directory or broker mutation.
    with app.read(workspace, budget=control):
        control.check()
    broker = ResourceBroker.for_app(app.root, cancelled=control.stopped)
    disk = 2 * limits.max_bytes if write else 512 * 1024**2 if model_work else 0
    request = ResourceRequest(cpu_slots=2 if model_work else 1,
        memory_bytes=1536 * 1024**2 if model_work else 64 * 1024**2,
        disk_bytes=disk, disk_path=app.root if disk else None,
        devices=('semantic-corpus:' + sha256(workspace.encode('utf-8')).hexdigest(),))
    with broker.reserve(request, operation_id='semantic-corpus-' + uuid4().hex,
            cancelled=control.stopped, timeout=min(60.0, control.remaining()),
            run_timeout=control.remaining()) as lease:
        def check():
            control.check()
            lease.checkpoint()
        yield limits, control, check
        check()


def status(app, workspace, *, filters, timeout, cancelled, budget):
    filters = scope_value(filters)
    model = _model(app)
    with _operation(app, workspace, timeout=timeout, cancelled=cancelled, budget=budget, write=False, model_work=False) as (limits, control, check):
        with app.read(workspace, budget=control) as db:
            descriptor, _, _ = _descriptor(app, db, workspace, filters, model, check)
        index = CorpusIndex(app.root, workspace, model, budget=limits, check=check)
        record = index.manifest()
        problem = None
        if _same(record, descriptor):
            try:
                with index.open() as db:
                    index.audit(db, record, partial=not record['complete'])
            except ValueError as error:
                problem = str(error)
        with app.read(workspace, budget=control) as db:
            current, _, _ = _descriptor(app, db, workspace, filters, model, check)
        return _status(filters, record, current, problem=problem)


def _batch(app, workspace, filters, model, record, ranker, maximum, control, check):
    """Load a bounded exact page/window batch in one authorized source snapshot."""
    pages, texts = [], []
    position, exhausted, blocked = record['position'], True, ''
    characters = 0
    with app.read(workspace, budget=control) as db:
        descriptor, selected, params = _descriptor(app, db, workspace, filters, model, check)
        if not _same(record, descriptor):
            raise ValueError('The source scope changed during indexing; resume the current selected scope.')
        checked_assets = {}
        rows = _metadata_rows(db, selected, params, position, maximum)
        try:
            for row in rows:
                check()
                if len(texts) >= maximum or len(pages) >= maximum:
                    exhausted = False
                    break
                length = row[9]
                if type(length) is not int or not 0 <= length <= 200_000:
                    blocked = 'A selected source exceeds the per-page semantic window budget; revise its segmentation.'
                    exhausted = False
                    break
                if characters + length > 5_000_000:
                    exhausted = False
                    break
                try:
                    raw, _, _ = _read_source(db, row, workspace, check)
                    app._retained_source(db, workspace, Identity(workspace, row[2], row[4], row[3]),
                        checked_assets=checked_assets, cancelled=control.stopped)
                    spans = source_windows(ranker.tokenizer, raw, check=check) if raw else ()
                except (ValueError, FileNotFoundError) as error:
                    blocked = ('Selected source cannot be indexed: ' + str(error))[:512]
                    exhausted = False
                    break
                offset = (record['position'][3] if record['position'] is not None
                    and [row[2], row[5], row[0]] == record['position'][:3]
                    and record['position'][3] is not None else 0)
                if offset and (not any(start == offset for start, _ in spans) or offset >= len(raw)):
                    raise ValueError('The committed source offset is not a current semantic window boundary.')
                remaining = [(start, end) for start, end in spans if start >= offset]
                chosen = remaining[:maximum - len(texts)]
                if raw and not chosen:
                    raise ValueError('A selected raw source has no admitted semantic windows.')
                for start, end in chosen:
                    identity = window_identity(workspace, row[2], row[3], row[0], row[10], start, end)
                    texts.append(((workspace, row[2], row[3], identity), raw[start:end]))
                pages.append((tuple(row), raw, chosen))
                characters += len(raw)
                tail = chosen[-1][1] if chosen else 0
                position = [row[2], row[5], row[0], None if tail == len(raw) else tail]
                if tail < len(raw):
                    exhausted = False
                    break
        finally:
            rows.close()
        check()
    return pages, texts, position, exhausted, blocked


@contextmanager
def _revalidate(app, workspace, filters, model, record, pages, control, check):
    """Freshly bind bytes, catalog and active revisions after inference."""
    with app.read(workspace, budget=control) as db:
        descriptor, selected, params = _descriptor(app, db, workspace, filters, model, check)
        if not _same(record, descriptor):
            raise ValueError('The source scope changed before the index batch could commit.')
        checked_assets = {}
        for expected, raw, spans in pages:
            check()
            row = db.execute('WITH selected AS (' + selected + ') '
                'SELECT p.id,p.workspace,p.edition,p.revision,p.asset,p.ordinal,p.physical,'
                'p.printed,p.verified,length(p.raw),p.digest,s.work FROM selected s '
                'JOIN active_page p ON p.workspace=s.workspace AND p.edition=s.id AND p.asset=s.asset '
                'WHERE p.id=:current_page', dict(params, current_page=expected[0])).fetchone()
            if row is None or tuple(row) != expected:
                raise ValueError('An indexed source changed during model inference.')
            current, _, _ = _read_source(db, row, workspace, check)
            if current != raw:
                raise ValueError('Indexed raw text changed during model inference.')
            app._retained_source(db, workspace, Identity(workspace, row[2], row[4], row[3]),
                checked_assets=checked_assets, cancelled=control.stopped)
        check()
        # Caller commits the derived batch while this short, fresh source
        # snapshot is held; no inference occurs in this transaction.
        yield descriptor


def build(app, workspace, *, filters, batch_windows, max_batches, timeout, cancelled, progress, budget):
    filters = scope_value(filters)
    if (type(batch_windows) is not int or not 1 <= batch_windows <= 512
            or type(max_batches) is not int or not 1 <= max_batches <= 1_000_000
            or progress is not None and not callable(progress)):
        raise ValueError('Choose bounded indexing batches and a callable progress observer.')
    model = _model(app, required=True)
    with _operation(app, workspace, timeout=timeout, cancelled=cancelled, budget=budget, write=True) as (limits, control, check):
        with app.read(workspace, budget=control) as db:
            descriptor, _, _ = _descriptor(app, db, workspace, filters, model, check)
        index = CorpusIndex(app.root, workspace, model, budget=limits, check=check)
        record = index.prepare(descriptor)
        # An explicit build may repair recognized corrupted derivatives. Valid
        # exact-key vectors survive, while incomplete coverage is never reused
        # as evidence of completion. Unknown schemas are refused by open().
        try:
            with index.open() as db:
                index.audit(db, record, partial=not record['complete'])
        except ValueError:
            record = index.prepare(descriptor, reset=True)
        if record['complete']:
            with app.read(workspace, budget=control) as db:
                current, _, _ = _descriptor(app, db, workspace, filters, model, check)
            return _status(filters, record, current)
        for _ in range(max_batches):
            check()
            pages, texts, position, exhausted, blocked = _batch(
                app, workspace, filters, model, record, app.semantic_ranker, batch_windows, control, check)
            if record['indexed_windows'] + len(texts) > limits.max_entries:
                blocked = 'The selected corpus exceeds its configured covered-vector budget.'
                pages, texts, position, exhausted = [], [], record['position'], False
            if texts:
                try:
                    app.semantic_ranker.embed_many(texts, cancelled=control.stopped,
                        timeout=min(60.0, control.remaining()), cache=index)
                except ValueError as error:
                    # Refuse this batch without advancing its cursor. Previously
                    # committed source batches remain durable and resumable.
                    blocked = ('Semantic batch cannot be admitted: ' + str(error))[:512]
                    pages, position, exhausted = [], record['position'], False
            if exhausted and record['missing_editions']:
                blocked = 'Selected editions have no active extracted sources. Import or repair them before completion.'
            with _revalidate(app, workspace, filters, model, record, pages, control, check) as descriptor:
                record = index.commit(record, pages, position=position,
                    complete=exhausted and not blocked, blocked=blocked)
            observation = _status(filters, record, descriptor)
            if progress is not None:
                progress(observation)
            check()
            if record['complete'] or blocked:
                with app.read(workspace, budget=control) as db:
                    current, _, _ = _descriptor(app, db, workspace, filters, model, check)
                return _status(filters, record, current)
        with app.read(workspace, budget=control) as db:
            current, _, _ = _descriptor(app, db, workspace, filters, model, check)
        return _status(filters, record, current)


class _Ranked:
    """A bounded heap whose root is the worst retained stable parent rank."""
    __slots__ = ('score', 'key', 'source', 'span')

    def __init__(self, score, key, source, span):
        self.score, self.key, self.source, self.span = score, key, source, span

    def __lt__(self, other):
        return self.score < other.score or self.score == other.score and self.key > other.key


def _rank(index, record, query, query_vector, ranker, limit, check):
    groups = thematic._groups(query)
    lexical, semantic, metadata = [], [], {}
    heap = []
    with index.open() as db:
        if index._read_manifest(db) != record:
            raise ValueError('The selected corpus generation changed before retrieval.')
        def consume(source, spans):
            check()
            if not spans:
                return
            best = None
            for identity, start, end, key, vector in spans:
                score = math.fsum(left * right for left, right in zip(query_vector, vector))
                if not math.isfinite(score):
                    raise ValueError('Invalid corpus semantic score.')
                if best is None or score > best[0]:
                    best = (score, start, end, identity)
            if best[0] < ranker.minimum_similarity:
                return
            key = (index.workspace, source['edition'], source['revision'], str(source['page']))
            candidate = _Ranked(best[0], key, dict(source), (best[1], best[2], best[3]))
            if len(heap) < limit:
                heapq.heappush(heap, candidate)
            elif heap[0] < candidate:
                heapq.heapreplace(heap, candidate)
        index.audit(db, record, consume=consume)
        if groups:
            expression = ' AND '.join('(' + ' OR '.join(map(thematic._quote, group)) + ')' for group in groups)
            cursor = db.execute('SELECT s.*,bm25(source_text) AS relevance FROM source_text '
                'JOIN source s ON s.page=source_text.rowid WHERE source_text MATCH ? '
                'ORDER BY relevance,s.edition COLLATE BINARY,s.revision COLLATE BINARY,CAST(s.page AS TEXT) COLLATE BINARY LIMIT ?',
                (expression, limit))
            try:
                for row in cursor:
                    check()
                    key = (index.workspace, row['edition'], row['revision'], str(row['page']))
                    lexical.append(key)
                    metadata[key] = (dict(row), (0, row['length'], None))
            finally:
                cursor.close()
        for item in sorted(heap, key=lambda item: (-item.score, item.key)):
            semantic.append(item.key)
            metadata[item.key] = (item.source, item.span)
        index.check()
    return lexical, semantic, metadata


def search(app, workspace, query, *, filters, limit, timeout, cancelled,
           authorized_topic, result_mode, on_status, budget):
    filters = scope_value(filters)
    model = _model(app, required=True)
    if (not isinstance(query, str) or not query.strip() or len(query) > 500
            or result_mode not in (None, 'short', 'thematic')
            or on_status is not None and not callable(on_status)):
        raise ValueError('Choose a nonblank bounded indexed query and a valid result presentation.')
    thematic._groups(query)
    with _operation(app, workspace, timeout=timeout, cancelled=cancelled, budget=budget, write=False) as (limits, control, check):
        if type(limit) is not int or not 1 <= limit <= limits.max_results:
            raise ValueError('The requested top-k exceeds the declared result budget.')
        with app.read(workspace, budget=control) as db:
            if authorized_topic is not None:
                TopicTree(db, workspace)._visible(authorized_topic)
            descriptor, _, _ = _descriptor(app, db, workspace, filters, model, check)
        index = CorpusIndex(app.root, workspace, model, budget=limits, check=check)
        record = index.manifest()
        if not _same(record, descriptor) or not record['complete']:
            raise ValueError('Build or resume the exact selected scope before whole-scope indexed retrieval.')
        if on_status is not None:
            on_status('Ranking the complete selected scope; every displayed source is freshly verified.')
        vector, = app.semantic_ranker.embed_many(((None, query),), cancelled=control.stopped,
            timeout=min(60.0, control.remaining()), cache=app.semantic_cache)
        lexical, semantic, metadata = _rank(index, record, query, vector, app.semantic_ranker, limits.max_results, check)
        keys = sorted(metadata)
        works = {key: metadata[key][0]['work'] for key in keys}
        ranked = thematic.fuse_scoped_rankings(workspace, keys, lexical, semantic,
            limit=limit, max_results=limits.max_results, work_ids=works)
        hits, characters = [], 0
        with app.read(workspace, budget=control) as db:
            if authorized_topic is not None:
                TopicTree(db, workspace)._visible(authorized_topic)
            current, selected, params = _descriptor(app, db, workspace, filters, model, check)
            if current != descriptor or index.manifest() != record:
                raise ValueError('The selected sources or corpus generation changed during retrieval.')
            checked_assets = {}
            for key, score in ranked:
                check()
                saved, span = metadata[key]
                row = db.execute('WITH selected AS (' + selected + ') '
                    'SELECT p.id,p.workspace,p.edition,p.revision,p.asset,p.ordinal,p.physical,'
                    'p.printed,p.verified,length(p.raw),p.digest,s.work FROM selected s '
                    'JOIN active_page p ON p.workspace=s.workspace AND p.edition=s.id AND p.asset=s.asset '
                    'WHERE p.id=:current_page', dict(params, current_page=saved['page'])).fetchone()
                expected = (saved['page'], workspace, saved['edition'], saved['revision'], saved['asset'],
                    saved['ordinal'], saved['physical'], saved['printed'], saved['verified'],
                    saved['length'], saved['digest'], saved['work'])
                if row is None or tuple(row) != expected:
                    raise ValueError('A ranked source is no longer in the selected active scope.')
                characters += saved['length']
                if characters > limits.max_result_characters:
                    raise ValueError('The requested ranked sources exceed the declared result-text budget; reduce top-k.')
                raw, base, _ = _read_source(db, row, workspace, check)
                app._retained_source(db, workspace, Identity(workspace, row[2], row[4], row[3]),
                    checked_assets=checked_assets, cancelled=control.stopped)
                start, end, identity = span
                if not 0 <= start < end <= len(raw):
                    raise ValueError('An indexed result has no exact current raw span.')
                if identity is not None and identity != window_identity(workspace, row[2], row[3],
                        row[0], row[10], start, end):
                    raise ValueError('The ranked window no longer binds this exact raw source.')
                hits.append(dict(base, start=start, end=end, raw_quote=raw[start:end],
                    score=score, reason='Whole-scope local semantic/BM25 reciprocal-rank fusion; relevance is not verification.'))
            results, selections = app._materialize_search(db, workspace, hits, control,
                query=query, mode='semantic', collection=filters['collection'], result_mode=result_mode)
            check()
        response = CorpusSearch(tuple(results), None, record['expected_sources'], record['scope_editions'],
            'Top-k relevance over the complete selected scope; stable source ties and work diversity.',
            record['generation'], record['indexed_windows'], limit)
    # The final lease/deadline check and resource release must also succeed
    # before publishing action handles. A failed exit leaves old handles intact.
    app._selections.update(selections)
    capacity = max(2000, limit)
    while len(app._selections) > capacity:
        del app._selections[next(iter(app._selections))]
    return response
