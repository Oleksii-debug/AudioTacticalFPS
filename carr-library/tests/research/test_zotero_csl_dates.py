"""Regressions from unmodified CSL exports of real Zotero 10.0.10 books.

The saved files came from synthetic references imported through the desktop
connector and exported through its local API. They are not formatter mocks.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

from carr_library.application import LibraryApp
from carr_library.citations import csl
from carr_library.research.academic_library import _csl_year
from carr_library.ui.academic_library_dialog import AcademicController


FIXTURES = Path(__file__).parent / 'fixtures'


@pytest.mark.parametrize('origin', ['ris', 'csl'])
def test_real_zotero_books_import_render_export_and_reopen(tmp_path, origin):
    raw = (FIXTURES / f'zotero_10_0_10_books_from_{origin}.json').read_bytes()
    records = json.loads(raw)
    before = deepcopy(records)
    assert all(row['issued'] == {'date-parts': [['2026']]} for row in records)
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Returned from actual Zotero')
    controller = AcademicController(app, workspace)
    preview = controller.preview(raw, 'csl-json')
    assert controller.list() == ()  # Preview is still read-only.
    result = controller.import_selected(preview, (0, 1))
    reopened = AcademicController(LibraryApp(app.root), workspace)
    rows = tuple(reopened.get(identity) for identity in result.imported_ids)
    assert len({row.id for row in rows}) == 2
    assert {row.edition for row in rows} == {'Перше', 'Друге'}
    for row in rows:
        assert row.title == 'Дослідження — Štúdia'
        assert row.authors == ('Шевченко, Олена',)
        assert row.year == '2026' and row.item_type == 'book'
        assert row.edition_id is None and row.notes == ''
    assert app.browse(workspace) == ()  # External IDs never create source authority.
    exported = json.loads(reopened.export(format='csl-json'))
    assert {row['edition'] for row in exported} == {'Перше', 'Друге'}
    assert all(row['issued'] == {'date-parts': [[2026]]} for row in exported)
    formatted = csl.render(records, style='apa', locale='uk-UA')
    assert len(formatted.entries) == 2 and len(formatted.citations) == 2
    assert all('2026' in entry and 'Дослідження' in entry for entry in formatted.entries)
    assert any('Перше' in entry for entry in formatted.entries)
    assert any('Друге' in entry for entry in formatted.entries)
    assert records == before


@pytest.mark.parametrize('year', ['0001', '0099', '00', '0', '-44', '2026'])
def test_numeric_string_year_is_not_rewritten_during_import(year):
    issued = {'date-parts': [[year]]}
    assert _csl_year(issued, []) == year
    assert issued == {'date-parts': [[year]]}


@pytest.mark.parametrize('parts', [
    ['2024', '02', '29'], [2000, '2', 29], ['-4', '2', '29'],
    ['0', '2', '29'], ['2024', '2'], ['2026'],
])
def test_numeric_string_dates_render_without_mutating_source(parts):
    record = {'id': 'date', 'type': 'book', 'title': 'Дослідження — Štúdia',
              'issued': {'date-parts': [parts]}}
    before = deepcopy(record)
    result = csl.render([record], style='harvard')
    assert 'Дослідження' in result.bibliography
    assert record == before


@pytest.mark.parametrize('part', [True, False, None, 2026.0, [], {}, '', ' ',
    ' 2026', '2026 ', '+2026', '2e3', '2026.0', '٢٠٢٦', '2026\x00', '0' * 33])
def test_malformed_string_date_preview_has_no_partial_writes(tmp_path, part):
    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Research'))
    records = [dict(title='Valid', issued={'date-parts': [['2026']]}),
               dict(title='Invalid', issued={'date-parts': [[part]]})]
    with pytest.raises(ValueError, match='date'):
        controller.preview(json.dumps(records).encode('utf-8'), 'csl-json')
    assert controller.list() == ()


@pytest.mark.parametrize('parts', [
    ['2026', '2', '31'], ['2023', '2', '29'], ['1900', '2', '29'],
    ['2024', '4', '31'], ['10000'], ['-10000'], ['2024', '0'],
    ['2024', '13'], ['2024', '2', '0'], ['2024', '2', '32'],
    ['2026.0'], ['2e3'], [True], ['0' * 33],
])
def test_bad_dates_still_fail_before_citation_runtime(parts, monkeypatch):
    monkeypatch.setitem(sys.modules, 'quickjs', None)
    record = {'id': 'date', 'type': 'book', 'title': 'A source',
              'issued': {'date-parts': [parts]}}
    before = deepcopy(record)
    with pytest.raises(ValueError, match='date'):
        csl.render([record])
    assert record == before
