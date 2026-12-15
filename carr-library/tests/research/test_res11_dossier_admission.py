"""Regression: all dossier formats share source admission and safe locators."""
from dataclasses import replace
import csv
import io
import json
from io import BytesIO
from zipfile import ZipFile
from types import SimpleNamespace
from xml.etree import ElementTree as ET
from html.parser import HTMLParser

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, digest, format_citation
from carr_library.research.anchored_export import SavedEvidence, export_saved
from carr_library.research.evidence_export import Evidence, export_topic

FORMATS = ('text', 'markdown', 'csv', 'ris', 'bibtex', 'docx', 'html')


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



def row():
    raw = 'Ґрунт та cita\u0301cia'
    return Evidence('library', 'topic', 'id', 'edition', 'r1', 'a'*64,
                    digest(raw), 'physical_page', 1, None, 'iv', True,
                    raw, 0, len(raw), raw, 'Title', 'Автор', '', True, 'note')


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('field,value', [('note', 0), ('title', None), ('author', False),
                                        ('edition', 12), ('volume', []), ('note', '\ud800')])
def test_shared_admission_rejects_malformed_text(format, field, value):
    with pytest.raises(ValueError):
        export_topic('library', 'topic', [replace(row(), **{field:value})], format=format)


@pytest.mark.parametrize('format', FORMATS)
def test_shared_admission_requires_record_type(format):
    with pytest.raises(ValueError):
        export_topic('library', 'topic', [SimpleNamespace(**vars(row()))], format=format)


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('field,value', [('author', 0), ('edition', False), ('volume', []), ('title', None)])
def test_saved_export_rejects_invalid_metadata_before_loading(format, field, value):
    identity = Identity('library', 'edition', 'a'*64, 'r1')
    locator = Locator('physical_page', 1, 'iv', True)
    metadata = replace(Metadata('Автор', 'Title'), **{field:value})
    anchor = make_anchor(identity, locator, 'text', 0, 4, metadata, text_verified=True)
    calls=[]
    def load(*args):
        calls.append(args)
        return identity, locator, 'text', True
    with pytest.raises(ValueError):
        export_saved('library','topic',[SavedEvidence('topic','id',anchor)],load,format=format)
    assert not calls


@pytest.mark.parametrize('format', ('docx','html'))
@pytest.mark.parametrize('label', ('iv\ufffe', 'x\uffff', '2\u200d'))
def test_document_locator_uses_reversible_encoding(format,label):
    data = export_topic('library','topic',[replace(row(),printed_label=label)],format=format)
    expected = 'PDF page 1; printed page ' + label
    if format == 'docx':
        from docx import Document
        texts = [p.text for p in Document(BytesIO(data)).paragraphs]
    else:
        class Parser(HTMLParser):
            def __init__(self): super().__init__(); self.parts=[]
            def handle_data(self,data): self.parts.append(data)
        parser=Parser();parser.feed(data);texts=parser.parts
    matches=[text for text in texts if '(JSON string)' in text and 'PDF page 1; printed page' in text]
    assert len(matches)==2
    for text in matches:
        value=text[text.index('"PDF page'):text.index(' (JSON string)')]
        assert json.loads(value)==expected


@pytest.mark.parametrize('format', ('docx','html'))
def test_real_document_roundtrip_historical_evidence(format,tmp_path):
    rows,pages,load=fixture()
    snapshot=pages.copy()
    data=export_saved('a','topic',rows,load,format=format,title='Дослідження <script>')
    path=tmp_path / ('цитати.'+format)
    path.write_bytes(data if isinstance(data,bytes) else data.encode('utf-8'))
    quotes=[a.quote for row in rows for a in row.anchors]
    if format=='docx':
        from docx import Document
        doc=Document(path)
        actual=[json.loads(p.text) if p.style.name.endswith('JSON') else p.text for p in doc.paragraphs if p.style.name.startswith('Dossier Quotation')]
        text='\n'.join(p.text for p in doc.paragraphs)
        assert sum(p.style.name=='Dossier Note' for p in doc.paragraphs)==2
        with ZipFile(path) as archive:
            assert archive.testzip() is None
            for name in archive.namelist():
                if name.endswith('.rels'):
                    root=ET.fromstring(archive.read(name))
                    # No source-derived external relationships; template relationships are internal.
                    assert not any(e.get('TargetMode')=='External' for e in root)
            assert b'w:fldSimple' not in archive.read('word/document.xml')
    else:
        from lxml import html
        doc=html.fromstring(path.read_bytes().decode('utf-8'))
        actual=[json.loads(e.text_content()) if e.get('data-encoding')=='json-string' else e.text_content() for e in doc.xpath('//blockquote')]
        text=doc.text_content()
        assert len(doc.xpath('//pre[@class="note"]'))==2
        assert not doc.xpath('//script|//iframe|//a[@href]|//img[@src]')
    assert actual==quotes
    assert 'revision-1' in text and 'revision-2' in text
    assert 'printed page unknown' in text and 'printed page 99' not in text
    assert 'Edition unknown' in text and 'Edition 2' in text
    assert 'Дослідження <script>' in text
    assert pages==snapshot


# Exact handoff edition regressions, retained in the existing strict dossier selector.
def _fixture(edition):
    identity = Identity('library', 'edition-a', 'a' * 64, 'revision-1')
    locator = Locator('logical_segment', 1)
    raw = 'Ґрунт та citácia'
    anchor = make_anchor(identity, locator, raw, 0, len(raw),
                         Metadata('Автор', 'Prameň', '1', edition),
                         text_verified=True)
    row = SavedEvidence('topic', 'evidence-1', anchor, 'PRIVATE-NOTE')

    def load(source, location):
        assert (source, location) == (identity, locator)
        return source, location, raw, True

    return anchor, row, load


@pytest.mark.parametrize('edition,expected', [
    (None, 'unknown'), ('', 'unknown'), (' \t', 'unknown'),
    ('\u200b', 'unknown'), ('\u2060', 'unknown'), ('\u034f', 'unknown'),
    ('\u0301\u20dd', 'unknown'), ('\u2800', 'unknown'),
    ('\u115f', 'unknown'), ('\u3164', 'unknown'), ('\u00a0\u2060', 'unknown'),
    ('2', '2'), (' 2 ', ' 2 '), ('第２版', '第２版'),
    ('٢', '٢'), ('e\u0301', 'e\u0301'),
])
def test_visible_edition_in_copy_and_five_dossier_formats(edition, expected):
    anchor, row, load = _fixture(edition)
    assert 'edition ' + expected + ',' in format_citation(anchor)
    citation = ('Автор, Prameň, edition ' + expected
                + ', volume 1, Segment 1 (unpaginated)')

    def render(format):
        return export_saved('library', 'topic', [row], load, format=format)

    record, = csv.DictReader(io.StringIO(render('csv')))
    assert json.loads(record['citation_json']) == citation
    assert json.loads(record['edition_json']) == (edition or '')
    assert json.loads(record['quotation_json']) == anchor.quote
    assert json.loads(record['research_note_json']) == row.note
    assert json.loads(record['revision_id_json']) == 'revision-1'
    for format in ('text', 'markdown'):
        assert json.dumps(citation, ensure_ascii=False) in render(format)
    visible = 'Edition ' + expected + '; volume 1.'
    assert visible in render('html')
    with ZipFile(io.BytesIO(render('docx'))) as package:
        assert visible in package.read('word/document.xml').decode('utf-8')
    assert anchor.metadata.edition == edition
    assert anchor.quote == 'Ґрунт та citácia'


@pytest.mark.parametrize('edition', ['\u034f', '\u0301\u20dd', '\u2800', '\u115f', '\u3164'])
@pytest.mark.parametrize('format', ['ris', 'bibtex'])
def test_noncontrol_blank_edition_is_omitted_from_bibliographic_field(edition, format):
    anchor, row, load = _fixture(edition)
    result = export_saved('library', 'topic', [row], load, format=format)
    assert 'edition unknown' in result
    assert 'PRIVATE-NOTE' not in result and anchor.quote not in result
    assert 'ET  - ' not in result if format == 'ris' else 'edition = ' not in result
    assert anchor.metadata.edition == edition


@pytest.mark.parametrize('edition', ['\u200b', '\u2060', '\u00a0\u2060'])
@pytest.mark.parametrize('format', ['ris', 'bibtex'])
def test_unknown_edition_does_not_bypass_existing_control_rejection(edition, format):
    _, row, load = _fixture(edition)
    with pytest.raises(ValueError, match='unsafe'):
        export_saved('library', 'topic', [row], load, format=format)


def test_real_base_with_format_control_remains_exact_in_copied_citation():
    edition = 'A\u200d12'
    anchor, _, _ = _fixture(edition)
    assert 'edition ' + edition + ',' in format_citation(anchor)
    assert anchor.metadata.edition == edition


@pytest.mark.parametrize('edition,display', [
    ('\u034f', 'unknown'), ('\u2800', 'unknown'), ('\u3164', 'unknown'),
    ('第２版', '第２版'),
])
def test_edition_visibility_survives_notebook_reopen_restore(tmp_path, edition, display):
    """Actual public LibraryApp import, save, export, reopen and restore."""
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source metadata')
    topic = app.create_topic(workspace, 'Exact citation')
    source = tmp_path / 'Джерело.txt'
    original = 'Ґрунт та citácia. Exact source marker.\r\n'.encode('utf-8')
    source.write_bytes(original)
    imported = app.import_file(workspace, source, title='Records', authors=('Автор',),
                               edition=edition, volume='I')
    assert imported['state'] == 'complete' and imported['verified'] is True
    hit, = app.search(workspace, 'Ґрунт та citácia')
    evidence_id = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Separate annotation')
    saved, = app.evidence(workspace, topic)
    assert saved.anchor.metadata.edition == edition
    assert saved.anchor.quote == 'Ґрунт та citácia'
    assert app.assets.resolve(imported['asset']).read_bytes() == original

    def checked_exports(current):
        evidence, = current.evidence(workspace, topic)
        assert evidence == saved and evidence.evidence_id == evidence_id
        assert current.get_notebook_hit(workspace, topic, evidence_id).evidence == saved
        assert current.assets.resolve(imported['asset']).read_bytes() == original
        exports = {fmt: current.export_topic(workspace, topic, format=fmt)
                   for fmt in ('csv', 'text', 'markdown', 'html', 'docx', 'ris', 'bibtex')}
        record, = csv.DictReader(io.StringIO(exports['csv']))
        assert json.loads(record['edition_json']) == edition
        assert json.loads(record['quotation_json']) == saved.anchor.quote
        assert json.loads(record['revision_id_json']) == saved.anchor.identity.revision
        citation = f'Автор, Records, edition {display}, volume I, Segment 1 (unpaginated)'
        assert json.loads(record['citation_json']) == citation
        for fmt in ('text', 'markdown'):
            assert json.dumps(citation, ensure_ascii=False) in exports[fmt]
        visible = f'Edition {display}; volume I.'
        assert visible in exports['html']
        with ZipFile(io.BytesIO(exports['docx'])) as package:
            assert package.testzip() is None
            assert visible in package.read('word/document.xml').decode('utf-8')
        for fmt in ('ris', 'bibtex'):
            assert 'Separate annotation' not in exports[fmt]
            assert saved.anchor.quote not in exports[fmt]
        if display == 'unknown':
            assert 'ET  - ' not in exports['ris'] and 'edition = ' not in exports['bibtex']
            assert all('edition unknown' in exports[fmt] for fmt in ('ris', 'bibtex'))
        else:
            assert f'ET  - {edition}' in exports['ris']
            assert f'edition = {{{edition}}}' in exports['bibtex']
        return exports

    before = checked_exports(app)
    reopened = LibraryApp(app.root)
    assert checked_exports(reopened) == before
    backup = tmp_path / 'backup'
    checksum = reopened.backup(backup)
    source.unlink()
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', checksum))
    assert checked_exports(restored) == before
