"""OCR catalogue presentation and lifecycle contracts; not native speech or OCR inference."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from carr_library.extract.model_catalog import models
from carr_library.ui.ocr_model_manager import create_ocr_model_manager
from test_ocr_model_manager import Executor, fake_wx, select, drain, manager, data

ROWS = tuple(row for profile in ('fast', 'best') for row in models(profile))
KINDS_UK = {'language': 'мова', 'script': 'система письма', 'auxiliary': 'допоміжна модель'}
STATES = {'en': {'installed': 'installed', 'missing': 'not installed', 'unknown': 'status unknown'},
          'uk': {'installed': 'встановлено', 'missing': 'не встановлено', 'unknown': 'стан невідомий'}}


def test_catalogue_contains_both_profiles_and_alias():
    assert len({(row.profile, row.identifier) for row in ROWS}) == len(ROWS)
    assert {'language', 'script', 'auxiliary'} <= {row.kind for row in ROWS}
    assert {row.profile for row in ROWS} == {'fast', 'best'}
    alias = next(row for row in ROWS if row.profile == 'fast' and row.identifier == 'frk')
    target = next(row for row in ROWS if row.profile == 'fast' and row.identifier == 'deu_latf')
    assert (alias.relative_path, alias.blob_sha1, alias.size) == (target.relative_path, target.blob_sha1, target.size)


@pytest.mark.parametrize('row', ROWS, ids=lambda r: f'{r.profile}-{r.identifier}')
@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['installed', 'missing', 'unknown'])
def test_catalogue_row_identity_status_and_hidden_selection(monkeypatch, row, language, state):
    fake_wx(monkeypatch)
    available = Mock(return_value=(row.identifier,) if state == 'installed' else ())
    if state == 'unknown':
        available.side_effect = ValueError('inventory {diagnostic} — тест')
    store = SimpleNamespace(available=available, install=Mock())
    def catalogue(profile, query=''):
        return (row,) if profile == row.profile and query != 'NO-MATCH-TEST' else ()
    form = create_ocr_model_manager(SimpleNamespace(ui_language=language), store,
                                    catalogue=catalogue, executor=Executor())
    if row.profile == 'best':
        form.profile.SetSelection(1)
        form.profile_changed()
    kind = KINDS_UK[row.kind] if language == 'uk' else row.kind
    assert form.entries.items == [f'{row.label} — {row.identifier} — {kind} — {STATES[language][state]}']
    form.entries.SetSelection(0)
    form.highlight_changed()
    details = form.details.value
    identifier_label = 'Ідентифікатор' if language == 'uk' else 'Identifier'
    kind_label = 'Тип' if language == 'uk' else 'Kind'
    assert f'{identifier_label}: {row.identifier}' in details
    assert f'{kind_label}: {kind}' in details
    assert all(value in details for value in (row.label, row.relative_path, row.revision, row.blob_sha1))
    unit = 'байтів' if language == 'uk' else 'bytes'
    assert f'({row.size:,} {unit})' in details
    form.entries.Check(0, True)
    form.selection_changed()
    assert f'({row.size:,} {unit})' in form.summary.value
    form.search.SetValue('NO-MATCH-TEST')
    form.filter_changed()
    assert form.entries.items == []
    assert form._selected[row.profile] == {row.identifier}
    expected = 'поза поточним пошуком: 1' if language == 'uk' else '1 outside the current search'
    assert expected in form.summary.value
    form.search.SetValue('')
    form.filter_changed()
    assert form.entries.checked == {0}
    store.install.assert_not_called()
    if state == 'unknown':
        assert 'inventory {diagnostic} — тест' in form.status.value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_factory_locale_and_accessible_names(monkeypatch, language):
    wx = fake_wx(monkeypatch)
    wx.OK, wx.ICON_INFORMATION, wx.MessageBox = 1, 2, Mock()
    frame = SimpleNamespace(ui_language=language)
    parent = SimpleNamespace(GetParent=lambda: frame)
    form = create_ocr_model_manager(parent, SimpleNamespace(available=lambda _: (), install=Mock()),
                                    catalogue=models, executor=Executor())
    expected = {
        'en': ('OCR model profile', 'Find OCR models by language, script or identifier', 'Install selected', 'Cancel operation', 'Close'),
        'uk': ('Профіль моделей OCR', 'Пошук моделей OCR за мовою, системою письма або ідентифікатором', 'Встановити вибрані', 'Скасувати операцію', 'Закрити'),
    }[language]
    assert tuple(c.name for c in (form.profile, form.search, form.install_button, form.cancel_button, form.close_button)) == expected
    assert form.search.focused and form.escape_id == wx.ID_CANCEL
    assert form.cancel_button.bindings[wx.EVT_BUTTON] == form.cancel_operation
    form.show_help()
    help_text, title, *_ = wx.MessageBox.call_args.args
    assert 'script/Latin.traineddata' in help_text and 'ukr.traineddata' in help_text
    assert title == ('Локальне встановлення моделей OCR' if language == 'uk' else 'Offline OCR model installation')
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    other = create_ocr_model_manager(parent, form.store, catalogue=models, executor=Executor())
    assert other.profile.name != form.profile.name  # reopened dialog uses current preference


@pytest.mark.parametrize('value', [None, True, False, '0', 0.0, 1.0, -1, 2, 100])
def test_invalid_profile_index_is_not_admitted(manager, value):
    manager.profile.SetSelection(value)
    manager.profile_changed()
    assert manager._profile == 'fast'
    assert manager.status.value == 'Choose Fast or Best.'


@pytest.mark.parametrize('value', [None, True, False, '0', 0.0, -1, 100])
def test_invalid_highlight_index_is_not_admitted(manager, value):
    manager.entries.SetSelection(value)
    manager.highlight_changed()
    assert manager.details.value.startswith('No model matches')


@pytest.mark.parametrize('change', ['unknown', 'duplicate', 'size', 'path', 'digest'])
def test_rejected_filtered_catalogue_keeps_rows_and_selection(manager, change):
    select(manager, 'eng')
    previous = manager._rows
    values = tuple(manager.entries.items)
    row = previous[0]
    if change == 'duplicate':
        result = (row, row)
    else:
        fields = dict(vars(row))
        key, value = {'unknown': ('identifier', 'not-admitted'), 'size': ('size', 1),
                      'path': ('relative_path', 'other.traineddata'), 'digest': ('blob_sha1', 'd'*40)}[change]
        fields[key] = value
        result = (SimpleNamespace(**fields),)
    manager.catalogue = lambda *a, **k: result
    manager.filter_changed()
    assert manager._rows == previous and tuple(manager.entries.items) == values
    assert manager.entries.checked == {0}
    assert 'catalogue changed' in manager.status.value


def test_clear_selection_does_not_depend_on_catalogue_availability(manager):
    select(manager, 'eng', 'ukr')
    manager.catalogue = Mock(side_effect=RuntimeError('offline index unavailable'))
    manager.clear_selection()
    assert manager._selected['fast'] == set() and manager.entries.checked == set()
    assert '0 models selected' in manager.summary.value
    manager.catalogue.assert_not_called()


def test_duplicate_terminal_and_idle_progress_are_ignored(manager, tmp_path):
    select(manager, 'ukr')
    manager.source.SetValue(str(tmp_path))
    manager.install_selected()
    manager.executor.run()
    drain(manager)
    previous = manager.status.value
    manager.store.available.reset_mock()
    manager._finish_install(manager._job, 'fast', ('ukr',), manager.executor.calls[-1][1])
    manager._queue_progress(manager._job, 'ukr', 1, 2)
    assert manager.status.value == previous and manager.progress.value == 1000
    assert manager.callbacks == []
    manager.store.available.assert_not_called()


def test_late_highlight_after_close_does_not_touch_controls(manager):
    manager.closed = True
    manager.entries.GetSelection = Mock(side_effect=RuntimeError('destroyed control'))
    manager.highlight_changed()
    manager.entries.GetSelection.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('outcome', ['success', 'cancel', 'failure'])
def test_localized_install_lifecycle(monkeypatch, data, tmp_path, language, outcome):
    wx = fake_wx(monkeypatch)
    form = create_ocr_model_manager(SimpleNamespace(ui_language=language), data.store,
                                    catalogue=data.catalogue, executor=Executor())
    select(form, 'ukr')
    form.source.SetValue(str(tmp_path))
    if outcome == 'failure':
        data.store.install.side_effect = ValueError('identity {mismatch} — тест')
    form.install_selected()
    assert form.pending and form.cancel_button.enabled
    assert ('Перевіряємо' if language == 'uk' else 'Verifying') in form.status.value
    form._queue_progress(form._job, 'ukr', 1, 2)
    while wx.callbacks:
        wx.callbacks.pop(0)()
    assert form.progress.value == 500
    assert ('оброблено 1 з 2 байтів' if language == 'uk' else '1 of 2 bytes processed') in form.status.value
    if outcome == 'cancel':
        form.cancel_operation()
        assert ('Запитано скасування' if language == 'uk' else 'Cancellation requested') in form.status.value
    form.executor.run()
    while wx.callbacks:
        wx.callbacks.pop(0)()
    assert not form.pending and not form.cancel_button.enabled
    expected = {'en': {'success': 'verified and available', 'cancel': 'Installation cancelled', 'failure': 'Installation not completed'},
                'uk': {'success': 'Перевірено й доступно', 'cancel': 'Встановлення скасовано', 'failure': 'Встановлення не завершено'}}
    assert expected[language][outcome] in form.status.value
    assert form.progress.value == (1000 if outcome == 'success' else 0)
    assert (form.result is not None) == (outcome == 'success')
    if outcome == 'failure':
        assert 'identity {mismatch} — тест' in form.status.value
