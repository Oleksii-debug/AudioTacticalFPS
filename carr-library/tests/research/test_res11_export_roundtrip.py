"""Independent readback of synthetic historical research exports."""
import csv
import io
import json
import re
from dataclasses import replace

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, format_citation
from carr_library.catalog.ris_preview import preview_ris
from carr_library.research.anchored_export import SavedEvidence, export_saved

FORMATS = ('text', 'markdown', 'csv', 'ris', 'bibtex')


def fixture():
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    other = replace(identity, edition_id='edition-b', revision='revision-2')
    first = 'prefix: =І\u0308жак\r\nexact ``` passage'
    second = 'cita\u0301cia textu; suffix'
    pages = {}
    rows = []
    for i, source in enumerate((identity, other), 1):
        metadata = Metadata('Автор', 'Research source', edition=None if i == 1 else '2')
        loc1, loc2 = Locator('physical_page', 1, 'iv', True), Locator('physical_page', 2, '99', False)
        pages[source, loc1], pages[source, loc2] = first, second
        anchors = (make_anchor(source, loc1, first, 8, len(first), metadata, text_verified=True),
                   make_anchor(source, loc2, second, 0, second.index(';'), metadata, text_verified=True))
        rows.append(SavedEvidence('topic', f'evidence-{i}', anchors[0], 'PRIVATE-NOTE', anchors))
    def load(identity, locator):
        return identity, locator, pages[identity, locator], True
    return tuple(rows), pages, load


@pytest.mark.parametrize('format', FORMATS)
def test_export_reopen_retains_locator_and_separates_notes(tmp_path, format):
    rows, pages, load = fixture()
    snapshot = pages.copy()
    data = export_saved('a', 'topic', rows, load, format=format)
    path = tmp_path / ('дослідження.' + format)
    path.write_bytes(data.encode('utf-8'))
    reopened = path.read_bytes().decode('utf-8')
    assert reopened == data and pages == snapshot
    quotes = [anchor.quote for row in rows for anchor in row.anchors]
    if format == 'csv':
        records = list(csv.DictReader(io.StringIO(reopened)))
        assert len(records) == 4
        assert [json.loads(r['quotation_json']) for r in records] == quotes
        assert [json.loads(r['research_note_json']) for r in records] == ['PRIVATE-NOTE'] * 4
        assert [json.loads(r['revision_id_json']) for r in records] == ['revision-1'] * 2 + ['revision-2'] * 2
        assert [json.loads(r['printed_page_json']) for r in records] == ['iv', None, 'iv', None]
        assert [r['physical_page'] for r in records] == ['1', '2', '1', '2']
        assert 'edition unknown' in json.loads(records[0]['citation_json'])
        assert 'edition 2' in json.loads(records[2]['citation_json'])
        assert all(r['quotation_json'].startswith('"') for r in records)
    elif format == 'text':
        recovered = [json.loads(line.split(': ', 1)[1]) for line in reopened.splitlines()
                     if line.startswith('Exact quotation: ')]
        assert recovered == quotes
        assert reopened.count('Research note: "PRIVATE-NOTE"') == 4
        assert 'edition unknown' in reopened and 'edition 2' in reopened
        assert 'printed page unknown' in reopened and 'printed page 99' not in reopened
    elif format == 'markdown':
        recovered = [json.loads(value) for _, value in re.findall(
            r'### Exact quotation\n\n(`{3,})text\n([^\n]*)\n\1(?:\n|$)', reopened)]
        assert recovered == quotes
        assert reopened.count('"PRIVATE-NOTE"') == 4
        assert 'edition unknown' in reopened and 'edition 2' in reopened
        assert 'printed page unknown' in reopened and 'printed page 99' not in reopened
    elif format == 'ris':
        # The actual strict importer rejects untagged numbered preambles that
        # the locator-only reader below would otherwise silently ignore.
        hints = preview_ris(path.read_bytes())
        assert len(hints) == 2
        assert [hint.titles for hint in hints] == [('Research source',)] * 2
        assert [hint.authors for hint in hints] == [('Автор',)] * 2
        assert [hint.editions for hint in hints] == [(), ('2',)]
        assert all(hint.metadata_verified is False for hint in hints)
        # Minimal independent line reader; not Zotero itself.
        references = []
        for line in reopened.splitlines():
            if line.startswith('TY  - '):
                references.append({})
            elif re.match(r'^[A-Z0-9]{2}  - ', line):
                references[-1][line[:2]] = line[6:]
        assert len(references) == 2
        assert [r['ID'] for r in references] == ['evidence-1', 'evidence-2']
        assert references[1]['ET'] == '2'
        assert all('PDF page 1; printed page iv' in r['N1'] and
                   'PDF page 2; printed page unknown' in r['N1'] and
                   'SP' not in r and 'EP' not in r and 'ER' in r for r in references)
        assert 'PRIVATE-NOTE' not in reopened and 'exact ``` passage' not in reopened
        assert 'printed page 99' not in reopened
    else:
        keys = re.findall(r'@misc\{(evidence_[0-9a-f]{64}),', reopened)
        assert len(keys) == len(set(keys)) == 2
        assert 'edition = {2}' in reopened and reopened.count('edition =') == 1
        assert reopened.count('PDF page 1; printed page iv') == 2
        assert reopened.count('PDF page 2; printed page unknown') == 2
        assert 'PRIVATE-NOTE' not in reopened and 'exact ``` passage' not in reopened
        assert 'printed page 99' not in reopened


@pytest.mark.parametrize('format', FORMATS)
def test_export_rejects_stale_revision_and_cross_scope(format):
    rows, pages, load = fixture()
    with pytest.raises(ValueError, match='scope'):
        export_saved('b', 'topic', rows, load, format=format)
    anchor = rows[0].anchors[1]
    pages[anchor.identity, anchor.locator] += ' changed'
    with pytest.raises(ValueError, match='digest'):
        export_saved('a', 'topic', rows, load, format=format)


# Explicit uncertainty is a display contract, not a change to stored metadata.
_EDITION_CASES = [(None, 'unknown'), ('', 'unknown'), (' \t', 'unknown'),
                  ('\u00a0', 'unknown'), ('2', '2'), (' 2 ', ' 2 ')]
_LOCATION_CASES = [
    (Locator('physical_page', 1, 'iv', True),
     'p. iv (PDF page 1)', 'PDF page 1; printed page iv'),
    (Locator('physical_page', 2, '99', False),
     'PDF page 2 (printed page unverified)', 'PDF page 2; printed page unknown'),
    (Locator('logical_segment', 1),
     'Segment 1 (unpaginated)', 'Segment 1 (unpaginated)'),
]


@pytest.mark.parametrize('edition,expected', _EDITION_CASES)
@pytest.mark.parametrize('locator,copy_location,export_location', _LOCATION_CASES)
def test_copied_citation_states_unknown_edition(edition, expected, locator, copy_location, export_location):
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    metadata = Metadata('Автор', 'Prameň', volume='1', edition=edition)
    raw = 'Ґрунт та citácia'
    anchor = make_anchor(identity, locator, raw, 0, len(raw), metadata, text_verified=True)
    assert format_citation(anchor) == f'Автор, Prameň, vol. 1, edition {expected}, {copy_location}'
    assert anchor.metadata.edition == edition and anchor.quote == raw


@pytest.mark.parametrize('edition,expected', _EDITION_CASES)
@pytest.mark.parametrize('locator,copy_location,export_location', _LOCATION_CASES)
def test_exported_citation_states_unknown_edition(edition, expected, locator, copy_location, export_location):
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    metadata = Metadata('Автор', 'Prameň', volume='1', edition=edition)
    raw = 'Ґрунт та citácia'
    anchor = make_anchor(identity, locator, raw, 0, len(raw), metadata, text_verified=True)
    row = SavedEvidence('topic', 'evidence-1', anchor, 'separate note')

    def load(source, location):
        assert source == identity and location == locator
        return source, location, raw, True

    citation = f'Автор, Prameň, edition {expected}, volume 1, {export_location}'
    result = export_saved('a', 'topic', [row], load, format='csv')
    record, = csv.DictReader(io.StringIO(result))
    assert json.loads(record['citation_json']) == citation
    assert json.loads(record['quotation_json']) == raw
    assert json.loads(record['edition_json']) == (edition or '')
    assert json.loads(record['revision_id_json']) == 'revision-1'
    for format in ('text', 'markdown'):
        result = export_saved('a', 'topic', [row], load, format=format)
        assert json.dumps(citation, ensure_ascii=False) in result
    assert anchor.metadata.edition == edition



@pytest.mark.parametrize('edition', [None, '', ' ', '\u00a0', '\u2003', '2', ' 2 '])
@pytest.mark.parametrize('format', ['ris', 'bibtex'])
def test_interchange_explicit_edition_uncertainty(edition, format):
    rows, pages, load = fixture()
    original = rows[0]
    anchors = tuple(replace(a, metadata=replace(a.metadata, edition=edition))
                    for a in original.anchors)
    row = replace(original, anchor=anchors[0], span=anchors)
    snapshot = pages.copy()
    result = export_saved('a', 'topic', [row], load, format=format)
    known = bool(edition and edition.strip())
    locator = 'Source locator: PDF page 1; printed page iv; PDF page 2; printed page unknown'
    if not known:
        locator += '; edition unknown'
    if format == 'ris':
        lines = result.splitlines()
        assert 'N1  - ' + locator in lines
        assert [line for line in lines if line.startswith('ET  - ')] == (
            ['ET  - ' + edition] if known else [])
        assert sum(line.startswith('TY  - ') for line in lines) == 1
        assert not any(line.startswith(('SP  - ', 'EP  - ')) for line in lines)
    else:
        assert 'note = {' + locator + '}' in result
        assert result.count('edition = ') == int(known)
        if known:
            assert 'edition = {' + edition + '}' in result
        assert result.count('@misc{') == 1
    assert 'PRIVATE-NOTE' not in result and 'exact ' + chr(96) * 3 + ' passage' not in result
    assert 'printed page 99' not in result
    assert pages == snapshot and row.anchor.metadata.edition == edition


@pytest.mark.parametrize('format,edition,error', [
    ('ris', '\t', 'unsafe multiline RIS metadata'),
    ('ris', '\n', 'unsafe multiline RIS metadata'),
    ('bibtex', '\x85', 'unsafe control character'),
    ('bibtex', '\x1c', 'unsafe control character'),
])
def test_interchange_unknown_edition_does_not_bypass_control_validation(format, edition, error):
    rows, _, load = fixture()
    row = rows[0]
    anchors = tuple(replace(a, metadata=replace(a.metadata, edition=edition))
                    for a in row.anchors)
    row = replace(row, anchor=anchors[0], span=anchors)
    with pytest.raises(ValueError, match=error):
        export_saved('a', 'topic', [row], load, format=format)


@pytest.mark.parametrize('route', ['matrix', 'outline'])
@pytest.mark.parametrize('phase', ['topics', 'tags', 'rows', 'handler'])
@pytest.mark.parametrize('failure', ['read-close', 'sqlite-close', 'stop-close', 'close', 'normal'])
def test_topic_report_resource_settlement_and_reopen(tmp_path, monkeypatch, route, phase, failure):
    from contextlib import contextmanager
    from hashlib import sha256
    import sqlite3
    from carr_library.application import LibraryApp
    from carr_library.research import topic_literature_matrix as matrix, outline_export

    root = tmp_path / 'library'
    app = LibraryApp(root)
    workspace = app.create_workspace('Україна')
    foreign = app.create_workspace('Окрема бібліотека')
    topic = app.create_topic(workspace, 'Транспорт')
    child = app.create_topic(workspace, 'Čítanie', parent=topic)
    other = app.create_topic(foreign, 'Окремі дані')
    paths = []
    for i, (scope, selected) in enumerate(((workspace, topic), (workspace, topic),
                                            (workspace, child), (foreign, other))):
        path = tmp_path / f'Джерело {i}.txt'
        path.write_text(f'Український транспорт — synthetic sample {i}.', encoding='utf-8')
        paths.append(path)
        app.import_file(scope, path, title=f'Назва {i}', language='uk')
        hits = app.search(scope, 'транспорт', mode='word', title=f'Назва {i}')
        assert len(hits) == 1 and hits[0].verified
        item = app.save_hit(scope, selected, hits[0].ref, hits[0].revision, note=f'Нотатка {i}')
        app.set_evidence_tags(scope, selected, item, ['Україна', 'transport'])

    def run(instance, cancelled=lambda: False):
        if route == 'matrix':
            return matrix.export_matrix(instance, workspace, topic, format='csv', cancelled=cancelled)
        return outline_export.export_topic_outline(instance, workspace, topic, cancelled=cancelled)

    expected = run(app)
    assert all(f'Нотатка {i}' in expected for i in range(3))
    assert 'Нотатка 3' not in expected and foreign not in expected

    def snapshot(instance):
        with instance.read() as db:
            assert tuple(db.execute('PRAGMA integrity_check').fetchone()) == ('ok',)
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            return tuple(db.iterdump())

    def digests():
        return {str(p): sha256(p.read_bytes()).hexdigest()
                for p in paths + [p for p in (root / 'originals').rglob('*') if p.is_file()]}

    before, original_hashes = snapshot(app), digests()
    primary = {'read-close': RuntimeError('injected report read failure'),
               'sqlite-close': sqlite3.OperationalError('injected report SQLite failure')}.get(failure)
    cleanup = OSError('injected report cleanup failure')
    faults, resets, handler_active = [], [], []
    observed = False

    class Fault:
        def __init__(self, real):
            self.real = real
            self.reads = self.closes = 0

        def __iter__(self):
            return self

        def __next__(self):
            if primary is not None and self.reads == 1 and phase != 'rows':
                raise primary
            value = next(self.real)
            self.reads += 1
            return value

        def close(self):
            self.closes += 1
            self.real.close()
            if failure != 'normal':
                raise cleanup

    def wrap(real):
        if faults:
            return real
        item = Fault(real)
        faults.append(item)
        return item

    class Proxy:
        def __init__(self, db):
            self.db = db

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, query, *args):
            cursor = self.db.execute(query, *args)
            if ((phase == 'topics' and 'WHERE workspace=? AND id IN (SELECT id FROM visible)' in query)
                    or (phase == 'tags' and 'WHERE e.workspace=? AND e.topic=? ORDER BY e.evidence,t.name' in query)):
                return wrap(cursor)
            return cursor

        def set_progress_handler(self, handler, steps):
            result = self.db.set_progress_handler(handler, steps)
            if handler is not None:
                handler_active.append(True)
            else:
                resets.append(True)
                if phase == 'handler' and failure != 'normal':
                    raise cleanup
            return result

    original_read = app.read

    @contextmanager
    def proxy_read(*args, **kwargs):
        with original_read(*args, **kwargs) as db:
            yield Proxy(db)

    def cancelled():
        return failure == 'stop-close' and (observed or bool(faults and faults[0].reads))

    with monkeypatch.context() as mp:
        mp.setattr(app, 'read', proxy_read)
        if phase == 'rows':
            original = matrix.SavedEvidenceStore.iter_saved

            def iter_saved(store, *args, **kwargs):
                return wrap(original(store, *args, **kwargs))

            mp.setattr(matrix.SavedEvidenceStore, 'iter_saved', iter_saved)
        if phase in ('rows', 'handler'):
            original_sources = matrix._sources

            def sources(*args):
                nonlocal observed
                observed = True
                if primary is not None:
                    raise primary
                return original_sources(*args)

            mp.setattr(matrix, '_sources', sources)
        if failure == 'normal':
            assert run(app, cancelled=cancelled) == expected
        elif failure == 'stop-close':
            with pytest.raises(TimeoutError, match='Research overview cancelled') as exc:
                run(app, cancelled=cancelled)
            assert any('Additional research overview cleanup failure:' in note for note in exc.value.__notes__)
        else:
            error = primary if primary is not None else cleanup
            with pytest.raises(type(error)) as exc:
                run(app, cancelled=cancelled)
            assert exc.value is error
            if primary is not None:
                assert any('Additional research overview cleanup failure:' in note for note in exc.value.__notes__)
        assert handler_active == [True] and resets == [True]
        if phase != 'handler':
            assert len(faults) == 1 and faults[0].closes == 1

    assert snapshot(app) == before
    reopened = LibraryApp(root)
    assert run(reopened) == expected
    assert snapshot(reopened) == before and digests() == original_hashes
