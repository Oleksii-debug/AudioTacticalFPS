"""Localized catalog commands with real scoped services; reports retain original data."""
from string import Formatter
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.research.export_file import ExportReceipt
from carr_library.ui import catalog_insights_actions as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui import probe_catalog_insights_actions as probe


@pytest.fixture
def catalog_case():
    case = probe.CatalogInsightsActionsTests(methodName='runTest')
    case.setUp()
    try:
        yield case
    finally:
        case.doCleanups()


def test_fixed_catalog_templates_preserve_placeholders_and_format_ids():
    formatter = Formatter()
    for original, translated in ui._UK.items():
        fields = lambda value: sorted((name, spec, conversion)
            for _, name, spec, conversion in formatter.parse(value) if name is not None)
        assert fields(original) == fields(translated), original
        assert dialog_translator(SimpleNamespace(ui_language='en'), ui._UK)(original) == original
    assert tuple((row[0], row[2], row[3].split('|')[1]) for row in ui.FORMATS) == (
        ('csv', 'csv', '*.csv'), ('markdown', 'md', '*.md'), ('text', 'txt', '*.txt'))


@pytest.mark.parametrize('command', ['overview', 'checklist'])
def test_language_change_updates_existing_action_but_preserves_report_data(catalog_case, command):
    case = catalog_case
    name = 'Library overview {user collection} & Україна'
    collection = case.library.create_collection(case.workspace, name)
    with case.library.catalog_transaction(case.workspace) as catalog:
        catalog.assign(collection, case.edition)
    actions, dialogs = case.actions()
    scope = actions._capture()
    pairs = actions._authorize(scope)
    index = next(i for i, pair in enumerate(pairs, 1) if pair == (collection, name))
    dialogs.answers = iter((index, index))
    evidence = case.library.evidence(case.workspace, case.topic)
    case.frame.ui_language = 'en'
    getattr(actions, command)()
    original_report = dialogs.shown[-1][1]
    case.frame.ui_language = 'uk'
    getattr(actions, command)()
    assert case.frame.errors == []
    assert dialogs.choices[-1][0] == 'Область звіту'
    assert dialogs.choices[-1][2][0] == 'Усі джерела цієї бібліотеки'
    assert dialogs.choices[-1][2][index] == f'Колекція {index}: {name}'
    assert name in original_report and dialogs.shown[-1][1] == original_report
    assert dialogs.shown[-1][0] == ('Огляд бібліотеки' if command == 'overview'
        else 'Перелік перевірок метаданих та індексації джерел')
    assert case.frame.jobs[-1] == ('Підготовка огляду бібліотеки' if command == 'overview'
        else 'Підготовка переліку перевірок метаданих та індексації джерел')
    assert case.frame.origin.value == 'UNSAVED PRIVATE DRAFT' and case.frame.origin.focused
    assert case.library.evidence(case.workspace, case.topic) == evidence
    case.assert_private_content_absent(original_report)


@pytest.mark.parametrize('index', range(3))
def test_each_translated_export_format_keeps_exact_output_bytes_and_path(catalog_case, index):
    case = catalog_case
    format, _, extension, _ = ui.FORMATS[index]
    english = case.root / ('English {original}.' + extension)
    ukrainian = case.root / ('Україна {original} & title.' + extension)
    actions, dialogs = case.actions((0, index, 0, index), destination=english)
    case.frame.ui_language = 'en'
    actions.export_matrix()
    assert english.is_file()
    dialogs.path = ukrainian
    case.frame.ui_language = 'uk'
    actions.export_matrix()
    assert case.frame.errors == []
    assert dialogs.destinations == [format, format]
    assert ukrainian.read_bytes() == english.read_bytes()
    assert dialogs.choices[-1][0] == 'Формат таблиці порівняння джерел'
    assert dialogs.choices[-1][2] == ['Таблиця CSV (*.csv)', 'Таблиця Markdown (*.md)', 'Звичайний текст (*.txt)']
    assert case.frame.messages[-1] == ('Таблицю порівняння джерел збережено в ' + str(ukrainian)
        + '. Цитати й нотатки не включено.')
    assert case.frame.jobs[-1] == 'Експорт таблиці порівняння джерел'
    case.assert_private_content_absent(ukrainian.read_text(encoding='utf-8'))


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index', range(3))
@pytest.mark.parametrize('accepted', [False, True])
def test_native_destination_keeps_format_pattern_default_filename_and_cancel(monkeypatch, tmp_path, language, index, accepted):
    exact = tmp_path / 'Private {original} & Україна'
    picker = SimpleNamespace(ShowModal=lambda: int(accepted), GetPath=Mock(return_value=str(exact)), Destroy=Mock())
    create = Mock(return_value=picker)
    wx = SimpleNamespace(FileDialog=create, FD_SAVE=2, ID_OK=1)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    frame = SimpleNamespace(ui_language=language)
    format, _, extension, wildcard = ui.FORMATS[index]
    assert ui.InsightsDialogs().destination(frame, format) == (exact if accepted else None)
    assert create.call_args.args[1] == ('Зберегти таблицю порівняння джерел' if language == 'uk'
        else 'Save source comparison matrix')
    assert create.call_args.kwargs['defaultFile'] == 'source-comparison-matrix.' + extension
    assert create.call_args.kwargs['wildcard'].split('|')[1::2] == wildcard.split('|')[1::2]
    assert create.call_args.kwargs['style'] == wx.FD_SAVE
    assert picker.GetPath.call_count == int(accepted)
    picker.Destroy.assert_called_once()


def test_scope_cancel_is_localized_and_keeps_existing_destination(catalog_case):
    case = catalog_case
    case.frame.ui_language = 'uk'
    case.destination.write_bytes(b'Original approved bytes')
    actions, dialogs = case.actions((None,))
    actions.export_matrix()
    assert case.frame.jobs == [] and dialogs.destinations == []
    assert case.frame.messages[-1] == 'Звіт скасовано. Жодного файла експорту не змінено.'
    assert case.destination.read_bytes() == b'Original approved bytes' and case.frame.origin.focused


@pytest.mark.parametrize('problem', ['busy', 'no_library', 'invalid_choice'])
def test_admission_failures_remain_failures_with_localized_explanation(catalog_case, problem):
    case = catalog_case
    case.frame.ui_language = 'uk'
    actions, dialogs = case.actions((True,) if problem == 'invalid_choice' else (0,))
    if problem == 'busy':
        case.frame.busy = True
    elif problem == 'no_library':
        case.frame.active = None
    actions.overview()
    assert not case.frame.jobs and not dialogs.shown and not dialogs.destinations
    expected = {
        'busy': 'Операція вже виконується.',
        'no_library': 'Спочатку відкрийте бібліотеку.',
        'invalid_choice': 'Виберіть одну область звіту.',
    }[problem]
    assert case.frame.messages[-1].startswith('Огляд бібліотеки — не завершено: ' + expected)


def test_external_failure_details_are_payloads_not_translation_keys(catalog_case, monkeypatch):
    case = catalog_case
    case.frame.ui_language = 'uk'
    actions, dialogs = case.actions()
    error = ValueError('Library overview {exact worker detail} & original')
    monkeypatch.setattr(ui, 'analyze_catalog', Mock(side_effect=error))
    actions.overview()
    assert case.frame.errors == [error]
    assert case.frame.messages[-1] == 'Огляд бібліотеки — не завершено: ' + str(error)
    assert dialogs.shown == [] and not case.destination.exists()


def test_late_cancel_keeps_saved_receipt_and_original_cleanup_warning(catalog_case, monkeypatch):
    case = catalog_case
    case.frame.ui_language = 'uk'
    warning = 'Cleanup {original worker warning}'
    writer = ui.write_export
    def saved(*args, **kwargs):
        receipt = writer(*args, **kwargs)
        return ExportReceipt(receipt.path, warning)
    monkeypatch.setattr(ui, 'write_export', saved)
    case.frame.after_worker = case.frame.cancel_event.set
    actions, _ = case.actions((0, 0))
    actions.export_matrix()
    assert case.destination.is_file() and not case.frame.errors
    message = case.frame.messages[-1]
    assert message.startswith('Файл таблиці збережено до виявлення скасування або зміни бібліотеки.')
    assert message.endswith(warning) and str(case.destination) not in message


def test_translation_is_captured_before_worker_without_native_parent_access(catalog_case):
    case = catalog_case
    calls = []
    def parent():
        assert threading.get_ident() == case.frame.main_thread
        calls.append(True)
        return SimpleNamespace(ui_language='uk')
    case.frame.GetParent = parent
    actions, _ = case.actions()
    case.frame.before_worker = lambda: setattr(case.frame, 'active', (case.other_workspace, None))
    actions.overview()
    assert calls and len(case.frame.errors) == 1
    assert str(case.frame.errors[0]) == 'Вибрана бібліотека або тема змінилася. Відкрийте команду знову.'
    assert case.frame.messages[-1].startswith('Огляд бібліотеки — не завершено:')
