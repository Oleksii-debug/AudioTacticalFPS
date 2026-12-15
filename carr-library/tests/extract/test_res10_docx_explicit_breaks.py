"""Authored Word page/column breaks must not fuse neighbouring source words."""
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run

from carr_library.extract.docx_ordered import extract_docx


def snapshot(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def content_run(document, location):
    paragraph = (document.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
                 if location == 'cell' else document.add_paragraph())
    if location != 'hyperlink':
        return paragraph.add_run(), ([1, 1, 1, 1] if location == 'cell' else [1])
    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('w:anchor'), 'LocalBookmark')
    run = OxmlElement('w:r')
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    return Run(run, paragraph), [1]


@pytest.mark.parametrize('kind', (WD_BREAK.PAGE, WD_BREAK.COLUMN))
@pytest.mark.parametrize('location', ('paragraph', 'hyperlink', 'cell'))
def test_explicit_break_preserves_word_boundary_and_exact_original(kind, location):
    document = Document()
    run, locator = content_run(document, location)
    run.add_text('Перед')
    run.add_break(kind)
    run.add_text('Після Číslo')
    data = snapshot(document)
    digest = sha256(data).hexdigest()

    # This is the real upstream omission, rather than a mocked parser result.
    parsed = Document(BytesIO(data))
    paragraph = (parsed.tables[0].cell(0, 0).paragraphs[0]
                 if location == 'cell' else parsed.paragraphs[0])
    assert paragraph.text == 'ПередПісля Číslo'

    first = extract_docx(data)
    repeated = extract_docx(data)
    assert repeated == first
    record, = first['records']
    expected = 'Перед\nПісля Číslo'
    assert record['raw_text'] == expected
    assert record['text_sha256'] == sha256(expected.encode('utf-8')).hexdigest()
    assert record['logical_locator'] == locator
    assert first['status'] == 'review_required'
    assert 'layout_not_verified' in first['warnings']
    assert record['physical_index'] is record['printed_label'] is None
    assert record['printed_label_verified'] is False
    assert first['provenance']['asset_sha256'] == digest
    assert sha256(data).hexdigest() == digest


def test_word_saved_separate_runs_do_not_add_a_second_boundary_for_layout_marker():
    document = Document()
    paragraph = document.add_paragraph('Chapter')
    paragraph.add_run().add_break(WD_BREAK.PAGE)
    following = paragraph.add_run()
    following._r.append(OxmlElement('w:lastRenderedPageBreak'))
    following.add_text('Opening')
    record, = extract_docx(snapshot(document))['records']
    assert record['raw_text'] == 'Chapter\nOpening'
    assert record['logical_locator'] == [1]


def test_automatic_layout_marker_does_not_split_continuous_source_word():
    document = Document()
    run = document.add_paragraph('inter').add_run()
    run._r.append(OxmlElement('w:lastRenderedPageBreak'))
    run.add_text('national')
    record, = extract_docx(snapshot(document))['records']
    assert record['raw_text'] == 'international'


def test_leading_consecutive_and_trailing_authored_breaks_are_retained_in_order():
    document = Document()
    run = document.add_paragraph().add_run()
    run.add_break(WD_BREAK.PAGE)
    run.add_text('First')
    run.add_break(WD_BREAK.COLUMN)
    run.add_break(WD_BREAK.PAGE)
    run.add_text('Second')
    run.add_break(WD_BREAK.COLUMN)
    record, = extract_docx(snapshot(document))['records']
    assert record['raw_text'] == '\nFirst\n\nSecond\n'


@pytest.mark.parametrize('kind', (WD_BREAK.LINE, WD_BREAK.LINE_CLEAR_LEFT,
                                 WD_BREAK.LINE_CLEAR_RIGHT, WD_BREAK.TEXT_WRAPPING))
def test_existing_line_break_variants_remain_unchanged(kind):
    document = Document()
    run = document.add_paragraph('Before').add_run()
    run.add_break(kind)
    run.add_text('After')
    record, = extract_docx(snapshot(document))['records']
    assert record['raw_text'] == 'Before\nAfter'


@pytest.mark.parametrize('kind', ('', 'section', 'PAGE'))
def test_unknown_explicit_break_type_cannot_silently_disappear(kind):
    document = Document()
    run = document.add_paragraph('Before').add_run()
    element = OxmlElement('w:br')
    element.set(qn('w:type'), kind)
    run._r.append(element)
    run.add_text('After')
    with pytest.raises(ValueError, match='unsupported body break type'):
        extract_docx(snapshot(document))


def test_real_import_and_reopen_keep_searchable_words_and_unverified_original(tmp_path):
    from carr_library.application import LibraryApp

    source = tmp_path / 'Авторські межі.docx'
    document = Document()
    run = document.add_paragraph('Boundarybefore').add_run()
    run.add_break(WD_BREAK.PAGE)
    run.add_text('Boundaryafter')
    run.add_break(WD_BREAK.COLUMN)
    run.add_text('Boundarylast')
    document.save(source)
    original = source.read_bytes()
    digest = sha256(original).hexdigest()

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source breaks')
    result = app.import_file(workspace, source)
    assert result['state'] == 'complete' and result['isolated'] is True
    assert result['verified'] is False
    assert app.assets.resolve(digest).read_bytes() == original
    assert source.read_bytes() == original
    expected = 'Boundarybefore\nBoundaryafter\nBoundarylast'

    for current in (app, LibraryApp(app.root)):
        for word in ('Boundarybefore', 'Boundaryafter', 'Boundarylast'):
            hit, = current.search(workspace, word)
            assert hit.verified is False
            assert expected in current.preview(workspace, hit.ref, hit.revision)
            with pytest.raises(ValueError, match='unverified'):
                current.copy(workspace, hit.ref, hit.revision, 'quote')
        assert current.search(workspace, 'BoundarybeforeBoundaryafterBoundarylast') == ()
        with current.read(workspace) as db:
            assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
    assert app.assets.resolve(digest).read_bytes() == original
