"""Publication-edition UI behavior with real application transactions.

Handler tests use the shared control doubles; actual wx construction, focus and
button events are checked separately by native_res11_academic_edition_smoke.py.
"""
import json
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.ui import academic_library_dialog as ui
from carr_library.ui.academic_labels import UK
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui.test_academic_library_dialog import (
    _Control, _Window, controller, draft, native_handlers,
)


def translator(language):
    return dialog_translator(SimpleNamespace(ui_language=language), UK)


def test_from_book_explicitly_copies_publication_edition_without_changing_source(controller):
    app, workspace = controller.library, controller.workspace
    imported = app.add_text(workspace, 'Точний текст', 'The original railway wording.',
        authors=('Автор джерела',), edition='2-ге, виправлене; {original}')
    before = app.edition_metadata(workspace, imported['edition'])
    source_bytes = app.assets.resolve(imported['asset']).read_bytes()
    values = controller.from_book(imported['edition'])
    assert values['edition'] == before.edition
    assert values['edition_id'] == before.edition_id
    raw = draft(**values)
    raw['authors'] = '\n'.join(values['authors'])
    saved = controller.create(ui.form_values(raw))
    updated = controller.update(saved, {'edition': 'Бібліографічне уточнення — 2nd revised'})
    reopened = ui.AcademicController(LibraryApp(app.root), workspace).get(saved.id)
    assert reopened == updated and reopened.edition_id == before.edition_id
    assert reopened.edition == 'Бібліографічне уточнення — 2nd revised'
    assert app.edition_metadata(workspace, before.edition_id) == before
    assert app.assets.resolve(imported['asset']).read_bytes() == source_bytes


def test_linking_existing_book_does_not_infer_or_replace_publication_edition(controller):
    imported = controller.library.add_text(controller.workspace, 'Local edition', 'Source.',
                                           edition='Catalog edition')
    assert ui.initial_fields()['edition'] == ''
    linked_only = controller.create(ui.form_values(draft(edition_id=imported['edition'])))
    assert linked_only.edition_id == imported['edition'] and linked_only.edition == ''
    reference = controller.create(ui.form_values(draft(edition='2nd revised')))
    linked = controller.update(reference, {'edition_id': imported['edition']})
    assert linked.edition == '2nd revised'
    assert ui.initial_fields(linked)['edition'] == '2nd revised'
    unlinked = controller.update(linked, {'edition_id': None})
    assert unlinked.edition == linked.edition and unlinked.edition_id is None


def test_from_book_missing_publication_edition_remains_explicitly_unknown(controller):
    imported = controller.library.add_text(controller.workspace, 'Book 1956', 'Source.')
    values = controller.from_book(imported['edition'])
    assert values['edition'] == ''
    saved = controller.create(values)
    assert saved.edition == '' and saved.year == ''


def test_saved_publication_edition_is_not_silently_refreshed_from_source(controller):
    app, workspace = controller.library, controller.workspace
    imported = app.add_text(workspace, 'Book', 'Source.', edition='First label')
    original = app.edition_metadata(workspace, imported['edition'])
    saved = controller.create(controller.from_book(imported['edition']))
    app.update_metadata(workspace, original.edition_id, title=original.title,
                        expected_metadata=original, edition='Reviewed catalog label')
    assert controller.get(saved.id).edition == 'First label'
    assert controller.from_book(original.edition_id)['edition'] == 'Reviewed catalog label'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_publication_edition_is_readable_without_translating_user_metadata(controller, language):
    t = translator(language)
    row = controller.create(ui.form_values(draft(edition='Reading — Видання {number}')))
    assert f'{t("Publication edition")}:\nReading — Видання {{number}}' in ui.reference_details(row, translate=t)
    assert f'{t("Publication edition")}: Reading — Видання {{number}}' in ui.reference_labels((row,), translate=t)[0]
    assert f'{t("Local book")}:\n{t("No linked local book")}' in ui.reference_details(row, translate=t)
    unknown = controller.create(ui.form_values(draft(title='Unknown edition')))
    assert f'{t("Publication edition")}:\n{t("Not entered")}' in ui.reference_details(unknown, translate=t)


@pytest.mark.parametrize('value', [None, 2, 2.5, ['Second']])
def test_invalid_publication_edition_retains_draft_and_saves_nothing(controller, value):
    raw = draft(edition=value, notes='Keep this draft')
    before = dict(raw)
    with pytest.raises(ValueError, match='Введіть видання публікації'):
        controller.create(ui.form_values(raw, translate=translator('uk')))
    assert raw == before and controller.list() == ()


@pytest.mark.parametrize('format', ['text', 'ris', 'bibtex', 'csl-json', 'csv'])
def test_saved_form_exports_publication_edition_but_not_private_notes(controller, format):
    row = controller.create(ui.form_values(draft(edition='Second revised', notes='PRIVATE-NOTE-TOKEN')))
    exported = controller.export(identity=row.id, format=format)
    assert 'Second revised' in exported
    assert 'PRIVATE-NOTE-TOKEN' not in exported
    assert row.edition_id is None


def test_duplicate_review_distinguishes_editions_without_merging(controller):
    first = controller.create(ui.form_values(draft(edition='1st')))
    second = controller.create(ui.form_values(draft(edition='2nd revised')))
    text = controller.duplicate_report(translate=translator('uk'))
    assert 'Видання публікації: 1st' in text
    assert 'Видання публікації: 2nd revised' in text
    assert {row.id for row in controller.list()} == {first.id, second.id}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_preview_selection_displays_and_imports_exact_publication_edition(
        controller, native_handlers, language):
    data = json.dumps([
        {'type': 'book', 'title': 'Same title', 'edition': '1st'},
        {'type': 'book', 'title': 'Same title', 'edition': '2-ге {literal}'},
    ], ensure_ascii=False).encode()
    preview = controller.preview(data, 'csl-json')
    _, _, preview_type, _, _, _ = ui._native_types()
    window = preview_type.__new__(preview_type)
    _Window.__init__(window)
    window._translate = translator(language)
    window.controller, window.preview, window.result = controller, preview, None
    window.details, window.status = _Control(), _Control()
    window.entries = SimpleNamespace(GetSelection=lambda: 1, IsChecked=lambda index: index == 1)
    window.skip_duplicates = _Control(False)
    window.on_selected()
    assert f'{translator(language)("Publication edition")}:\n2-ге {{literal}}' in window.details.value
    assert all(call[0] != 'SetFocus' for call in window.details.calls)
    assert controller.list() == ()  # Preview is review only.
    window.on_import()
    row, = controller.list()
    assert row.edition == '2-ге {literal}' and row.edition_id is None
    assert window.result.imported_ids == (row.id,)
    assert window.return_code == native_handlers.wx.ID_OK


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_native_editor_save_retains_publication_edition_until_retry(
        controller, native_handlers, language):
    window = native_handlers.make('editor', controller)
    window._translate = translator(language)
    window.controls['edition'].SetValue('Друге; Revised {literal}')
    window.controls['notes'].SetValue('Private draft')

    def failed_save(values):
        raise ValueError('Synthetic storage failure')

    window.save = failed_save
    window.on_save()
    assert window.pending and not window.controls['edition'].enabled
    window.executor.finish()
    native_handlers.drain()
    assert not window.pending and window.modal
    assert window.controls['edition'].value == 'Друге; Revised {literal}'
    assert window.controls['notes'].value == 'Private draft'
    assert window.status.calls[-1] == ('SetFocus', ())
    assert 'Synthetic storage failure' in window.status.value
    assert controller.list() == ()
    window.save, window.executor = controller.create, None
    window.on_save()
    row, = controller.list()
    assert row.edition == 'Друге; Revised {literal}' and row.notes == 'Private draft'
    assert window.saved == row and window.return_code == native_handlers.wx.ID_OK


def test_declined_discard_retains_unsaved_publication_edition(controller, native_handlers):
    window = native_handlers.make('editor', controller)
    window.controls['edition'].SetValue('Unsaved revised edition')
    window.on_cancel()
    assert window.modal and window.return_code is None
    assert window.controls['edition'].value == 'Unsaved revised edition'
    assert controller.list() == ()
