"""Independent readback of synthetic historical research exports."""
import csv
import io
import json
import re
from dataclasses import replace

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, format_citation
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


# Presentation must not confuse invisible metadata with an identified author,
# title, or volume. Keep the historical values in the reversible CSV fields.
_VISIBLE_METADATA_CASES = (
    ('', False), (' ', False), ('\u00a0', False), ('\u200b', False),
    ('\u0301', False), ('\u2800', False), ('\u3164', False), ('\ufdd0', False),
    ('Автор', True), ('Prameň', True), ('2', True), ('\u0301A', True),
)


@pytest.mark.parametrize('label,visible', _VISIBLE_METADATA_CASES)
def test_invisible_metadata_copy_and_reversible_export(label, visible):
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    locator = Locator('logical_segment', 1)
    raw = 'Ґрунт та citácia'
    metadata = Metadata(label, label, volume=label, edition=label)
    anchor = make_anchor(identity, locator, raw, 0, len(raw), metadata, text_verified=True)
    row = SavedEvidence('topic', 'evidence-1', anchor, 'separate note')

    def load(source, location):
        assert (source, location) == (identity, locator)
        return source, location, raw, True

    location = 'Segment 1 (unpaginated)'
    copied = (f'{label}, {label}, vol. {label}, edition {label}, {location}' if visible
              else f'Unknown author, Unknown title, edition unknown, {location}')
    citation = (f'{label}, {label}, edition {label}, volume {label}, {location}' if visible
                else f'Unknown author, Unknown title, edition unknown, volume unknown, {location}')
    assert format_citation(anchor) == copied
    record, = csv.DictReader(io.StringIO(export_saved('a', 'topic', [row], load, format='csv')))
    assert json.loads(record['citation_json']) == citation
    for field in ('author', 'title', 'edition', 'volume'):
        assert json.loads(record[field + '_json']) == label
    assert json.loads(record['quotation_json']) == raw
    assert json.loads(record['research_note_json']) == 'separate note'
    assert json.loads(record['revision_id_json']) == identity.revision
    for fmt in ('text', 'markdown'):
        data = export_saved('a', 'topic', [row], load, format=fmt)
        assert json.dumps(citation, ensure_ascii=False) in data
    assert anchor.metadata == metadata and anchor.quote == raw


@pytest.mark.parametrize('label,visible', _VISIBLE_METADATA_CASES)
@pytest.mark.parametrize('fmt', ['html', 'docx'])
def test_dossier_bibliography_discloses_invisible_metadata(label, visible, fmt):
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    locator = Locator('logical_segment', 1)
    raw = 'Ґрунт та citácia'
    metadata = Metadata(label, label, volume=label, edition=label)
    anchor = make_anchor(identity, locator, raw, 0, len(raw), metadata, text_verified=True)
    row = SavedEvidence('topic', 'evidence-1', anchor, 'separate note')

    def load(source, location):
        assert (source, location) == (identity, locator)
        return source, location, raw, True

    data = export_saved('a', 'topic', [row], load, format=fmt)
    expected = (f'{label}. {label}. Edition {label}; volume {label}.' if visible
                else 'Author unknown. Title unknown. Edition unknown; volume unknown.')
    if fmt == 'docx':
        from docx import Document
        paragraphs = [p.text for p in Document(io.BytesIO(data)).paragraphs]
        assert expected in paragraphs
        assert raw in paragraphs and 'separate note' in paragraphs
    else:
        from html import escape
        assert '<p class="paragraph">' + escape(expected) + '</p>' in data
        assert raw in data and 'separate note' in data
    assert anchor.metadata == metadata and anchor.quote == raw


@pytest.mark.parametrize('fmt', ['ris', 'bibtex'])
@pytest.mark.parametrize('label,visible', [
    ('', False), (' ', False), ('\u00a0', False), ('\u0301', False),
    ('\u2800', False), ('\u3164', False), ('Автор', True),
    ('Prameň', True), ('2', True), ('\u0301A', True),
])
def test_interchange_omits_nonidentifying_bibliographic_fields(fmt, label, visible):
    identity = Identity('a', 'edition-a', 'a' * 64, 'revision-1')
    locator = Locator('logical_segment', 1)
    raw = 'Ґрунт та citácia'
    meta = Metadata(label, label, volume=label, edition=label)
    anchor = make_anchor(identity, locator, raw, 0, len(raw), meta, text_verified=True)
    row = SavedEvidence('topic', 'evidence-1', anchor, 'PRIVATE-NOTE')

    def load(source, location):
        assert (source, location) == (identity, locator)
        return source, location, raw, True

    data = export_saved('a', 'topic', [row], load, format=fmt)
    if fmt == 'ris':
        from carr_library.research._vendor_rispy.config import TAG_KEY_MAPPING
        keys = {'title', 'authors', 'edition', 'volume'}
        present = {TAG_KEY_MAPPING.get(line[:2]) for line in data.splitlines()
                   if re.match(r'^[A-Z0-9]{2}  - ', line)} & keys
        assert present == (keys if visible else set())
        assert 'ER  - ' in data
    else:
        for name in ('title', 'author', 'edition', 'volume'):
            assert ('  ' + name + ' = ' in data) is visible
        assert data.count('@misc{') == 1
    assert ('edition unknown' in data) is not visible
    assert 'Segment 1 (unpaginated)' in data
    assert 'PRIVATE-NOTE' not in data and raw not in data
    csv_data = export_saved('a', 'topic', [row], load, format='csv')
    record, = csv.DictReader(io.StringIO(csv_data))
    for name in ('title', 'author', 'edition', 'volume'):
        assert json.loads(record[name + '_json']) == label
    assert anchor.metadata == meta and anchor.quote == raw


@pytest.mark.parametrize('fmt', ['ris', 'bibtex'])
@pytest.mark.parametrize('field', ['title', 'author', 'edition', 'volume'])
def test_interchange_omission_never_bypasses_control_validation(fmt, field):
    rows, _, load = fixture()
    original = rows[0]
    anchors = tuple(replace(a, metadata=replace(a.metadata, **{field: '\u200b'}))
                    for a in original.anchors)
    row = replace(original, anchor=anchors[0], span=anchors)
    with pytest.raises(ValueError, match='unsafe'):
        export_saved('a', 'topic', [row], load, format=fmt)
