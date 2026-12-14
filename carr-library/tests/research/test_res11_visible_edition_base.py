"""Unknown editions remain explicit without changing historical evidence."""
import csv
import io
import json
from zipfile import ZipFile

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, format_citation
from carr_library.research.anchored_export import SavedEvidence, export_saved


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
