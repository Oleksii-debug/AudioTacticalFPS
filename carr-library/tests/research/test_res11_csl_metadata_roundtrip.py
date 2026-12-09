"""CSL date spelling and author name shape survive offline interchange."""
import json
from types import SimpleNamespace

import pytest
from carr_library.research.academic_library import _csl_authors, _csl_records, _csl_year


@pytest.mark.parametrize('field', ['family', 'given', 'suffix', 'dropping-particle',
                                  'non-dropping-particle'])
@pytest.mark.parametrize('value', [None, False, 0, [], {}],
                         ids=['null', 'bool', 'int', 'list', 'object'])
def test_literal_name_rejects_malformed_structured_fields(field, value):
    with pytest.raises(ValueError, match='literal and structured'):
        _csl_authors([{'literal': 'Наукова група', field: value}], [])


@pytest.mark.parametrize('name', ['Наукова група', 'Šimko, Ján', 'Research, Inc.'])
def test_literal_name_allows_empty_text_placeholders(name):
    warnings = []
    assert _csl_authors([{'literal': name, 'family': '', 'given': '', 'suffix': ''}],
                        warnings) == (name,)
    assert warnings == []


@pytest.mark.parametrize(('year', 'issued'), [
    ('0001', {'literal': '0001'}), ('0099', {'literal': '0099'}),
    ('0100', {'literal': '0100'}), ('00', {'literal': '00'}),
    ('0', {'date-parts': [[0]]}), ('9', {'date-parts': [[9]]}),
    ('950', {'date-parts': [[950]]}), ('2026', {'date-parts': [[2026]]}),
    ('44 BCE', {'literal': '44 BCE'}), ('близько 950', {'literal': 'близько 950'}),
    ('2020–2021', {'literal': '2020–2021'}), ('', None),
])
def test_csl_date_roundtrip_preserves_exact_spelling_and_other_metadata(year, issued):
    row = SimpleNamespace(id='a', item_type='book', title='Праця – Study – Štúdia',
        authors=('Автор', 'Ján Šimko'), year=year, container_title='', publisher='',
        edition='Друге', volume='', issue='', pages='iv–x', doi='', isbn='', url='',
        abstract='', notes='private note')
    [record] = json.loads(json.dumps(_csl_records([row], False), ensure_ascii=False))
    assert record.get('issued') == issued
    assert _csl_year(record.get('issued'), []) == year
    assert record['title'] == row.title and record['edition'] == row.edition
    assert record['page'] == row.pages
    assert _csl_authors(record['author'], []) == row.authors
    assert 'note' not in record


@pytest.mark.parametrize('year', ['0001', '0099', '00'])
def test_csl_date_roundtrip_through_library_storage_and_reopen(tmp_path, year):
    from carr_library.application import LibraryApp
    from carr_library.ui.academic_library_dialog import AcademicController

    app = LibraryApp(tmp_path / 'library')
    first = AcademicController(app, app.create_workspace('Source'))
    second = AcademicController(app, app.create_workspace('Target'))
    data = json.dumps([dict(title='Джерело', type='book', issued={'literal': year},
                            edition='Друге')], ensure_ascii=False).encode('utf-8')
    preview = first.preview(data, 'csl-json')
    original = first.get(first.import_selected(preview, (0,)).imported_ids[0])
    exported = first.export(identity=original.id, format='csl-json', include_notes=False)
    again = second.preview(exported.encode('utf-8'), 'csl-json')
    assert again.entries[0].fields['year'] == year
    imported = second.import_selected(again, (0,))
    reopened = AcademicController(LibraryApp(app.root), second.workspace)
    assert reopened.get(imported.imported_ids[0]).year == year
    assert reopened.get(imported.imported_ids[0]).edition == 'Друге'
    assert first.get(original.id) == original


def test_bad_csl_author_preview_does_not_create_reference(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.ui.academic_library_dialog import AcademicController

    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Research'))
    data = json.dumps([dict(title='Good'), dict(title='Bad', author=[
        {'literal': 'Organization', 'family': False}])]).encode('utf-8')
    with pytest.raises(ValueError, match='literal and structured'):
        controller.preview(data, 'csl-json')
    assert controller.list() == ()
