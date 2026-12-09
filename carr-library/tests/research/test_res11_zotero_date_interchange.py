"""Actual Zotero CSL date representation through the ordinary metadata import."""
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.research.academic_library import _csl_year
from carr_library.ui.academic_library_dialog import AcademicController


@pytest.mark.parametrize('year', ['2002', '0099', '-44', '0'])
def test_zotero_numeric_string_year_is_preserved_through_import_export_reopen(tmp_path, year):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Returned Zotero metadata')
    controller = AcademicController(app, workspace)
    payload = json.dumps([{'id': 'http://zotero.org/users/local/qualification/items/ABCD1234',
        'type': 'book', 'title': 'Архів і дослідження', 'edition': '2',
        'author': [{'family': 'Koval', 'given': 'Olena'}],
        'issued': {'date-parts': [[year]]}}], ensure_ascii=False).encode('utf-8')
    preview = controller.preview(payload, 'csl-json')
    assert preview.entries[0].fields['year'] == year
    result = controller.import_selected(preview, (0,))
    row = controller.get(result.imported_ids[0])
    assert row.year == year and row.edition == '2'
    assert row.authors == ('Koval, Olena',)
    assert row.edition_id is None and not app.browse(workspace)
    assert row.id != 'ABCD1234', 'External metadata IDs are not source identities.'
    exported = json.loads(controller.export(format='csl-json'))
    assert _csl_year(exported[0]['issued'], []) == year
    reopened = AcademicController(LibraryApp(app.root), workspace)
    assert reopened.get(row.id) == row


def test_mixed_string_integer_date_parts_keep_existing_first_year_warning():
    warnings = []
    assert _csl_year({'date-parts': [['2002', 4, '09'], [2003]]}, warnings) == '2002'
    assert warnings == ['The publication date is imported as the first year only.']


@pytest.mark.parametrize('value', [True, False, None, 2002.5, '2002.0', '2e3',
    ' 2002', '2002 ', '2002\n', '\u0662\u0660\u0660\u0662', '\uff12\uff10\uff10\uff12',
    '', '-', '+2002', '2002/03', '2' * 33, [], {}])
def test_malformed_string_date_batch_never_publishes_partial_metadata(tmp_path, value):
    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Unchanged library'))
    original = controller.create({'title': 'Previously saved reference', 'year': '2001'})
    payload = json.dumps([{'title': 'Valid first row', 'issued': {'date-parts': [['2002']]}},
                          {'title': 'Invalid second row', 'issued': {'date-parts': [[value]]}}]).encode()
    with pytest.raises(ValueError, match='Invalid CSL date-parts'):
        controller.preview(payload, 'csl-json')
    assert controller.list() == (original,)


def test_external_total_page_count_is_not_relabelled_as_page_extent_or_pinpoint(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('CSL page meaning'))
    payload = json.dumps([{'type': 'book', 'title': 'Actual Zotero output shape',
        'edition': '2', 'number-of-pages': '200-245',
        'issued': {'date-parts': [['2002']]}}]).encode()
    preview = controller.preview(payload, 'csl-json')
    assert preview.entries[0].fields['pages'] == ''
    assert 'CSL fields not imported: number-of-pages.' in preview.entries[0].warnings
    row = controller.get(controller.import_selected(preview, (0,)).imported_ids[0])
    assert row.pages == '' and row.edition_id is None
    assert not app.browse(controller.workspace)
