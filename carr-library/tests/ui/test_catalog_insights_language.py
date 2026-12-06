"""Localized catalog commands with real scoped services; reports retain original data."""
from dataclasses import asdict, replace
from string import Formatter
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.catalog import insights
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
    report = dialogs.shown[-1][1]
    assert name in original_report and name in report
    assert report != original_report
    assert 'Колекція: ' + name in report
    assert 'не є новою перевіркою автентичності джерела' in report
    if command == 'overview':
        assert 'Видань джерел: 1.' in report
        assert 'Активних одиниць тексту: 1; проіндексованих одиниць тексту: 1.' in report
        assert 'Мову не вказано: джерел — 1.' in report
    else:
        assert 'ID джерела: ' + case.edition in report and 'Історія' in report
        assert 'Автори: Не записано' in report
        assert 'Не вигадуйте метадані, щоб очистити цей список.' in report
        assert 'Додайте відомі імена авторів у розділі «Книжки й колекції».' in report
    assert dialogs.shown[-1][0] == ('Огляд бібліотеки' if command == 'overview'
        else 'Перелік перевірок метаданих та індексації джерел')
    assert case.frame.jobs[-1] == ('Підготовка огляду бібліотеки' if command == 'overview'
        else 'Підготовка переліку перевірок метаданих та індексації джерел')
    assert case.frame.origin.value == 'UNSAVED PRIVATE DRAFT' and case.frame.origin.focused
    assert case.library.evidence(case.workspace, case.topic) == evidence
    case.assert_private_content_absent(original_report)
    case.assert_private_content_absent(report)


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
    assert ui.InsightsDialogs().destination(frame, format) == (str(exact) if accepted else None)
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


@pytest.mark.parametrize('formatter', [insights.format_overview, insights.format_checklist])
def test_display_translation_never_treats_metadata_or_unknown_warnings_as_captions(catalog_case, formatter):
    from carr_library.research.literature_matrix import render_literature_matrix

    case = catalog_case
    source = insights.analyze_catalog(case.library, case.workspace, collection=case.collection)
    warning = ('3 stored evidence record(s) could not be linked to a source. '
               'Their counts, topics and tags are omitted; inspect Evidence and Notes.')
    row = replace(source.sources[0], title='Untitled source', authors=('Not recorded',),
                  language='Unknown language', collections=('Languages:',),
                  issues=tuple(insights.ISSUE_LABELS))
    analysis = replace(source, workspace_name='Library overview',
                       collection_name='No checklist items were found in this scope.',
                       sources=(row,), warnings=(warning, 'Library overview', 'Original {diagnostic} & path'))
    before = asdict(analysis)
    default_report = formatter(analysis)
    exports = {kind: render_literature_matrix(analysis, format=kind) for kind in ('csv', 'markdown', 'text')}
    translate = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    report = formatter(analysis, translate=translate)
    assert 'Бібліотека: Library overview' in report
    assert 'Колекція: No checklist items were found in this scope.' in report
    assert '\n\nLibrary overview\n\nOriginal {diagnostic} & path' in report
    assert 'Збережених записів джерельних свідчень, які не вдалося пов’язати з джерелом: 3.' in report
    if formatter is insights.format_overview:
        assert 'Unknown language: джерел — 1.' in report
        assert 'Languages:: джерел — 1.' in report
    else:
        assert '\n\n1. Untitled source\nID джерела: ' + row.edition_id in report
        assert '\nАвтори: Not recorded\n' in report
        assert all(translate(label) in report for label in insights.ISSUE_LABELS.values())
    assert asdict(analysis) == before
    assert formatter(analysis) == default_report
    assert formatter(analysis, translate=dialog_translator(SimpleNamespace(ui_language='en'), ui._UK)) == default_report
    assert {kind: render_literature_matrix(analysis, format=kind) for kind in exports} == exports


@pytest.mark.parametrize('formatter', [insights.format_overview, insights.format_checklist])
def test_empty_real_catalog_has_localized_fixed_explanation(catalog_case, formatter):
    case = catalog_case
    workspace = case.library.create_workspace('Empty {raw library}')
    analysis = insights.analyze_catalog(case.library, workspace)
    translate = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    report = formatter(analysis, translate=translate)
    assert 'Бібліотека: Empty {raw library}' in report
    assert 'Область: усі джерела цієї бібліотеки.' in report
    assert 'У цій області немає джерел. Імпортуйте джерело або виберіть іншу колекцію.' in report
    assert insights.NOTICE not in report
    assert 'Тексти джерел і дослідницькі нотатки не включено.' in report
    assert analysis.sources == ()


def test_complete_real_catalog_has_localized_empty_checklist(catalog_case):
    case = catalog_case
    analysis = insights.analyze_catalog(case.library, case.workspace)
    complete = next(row for row in analysis.sources if row.title == 'Complete source')
    collection = case.library.create_collection(case.workspace, 'Complete {user collection}')
    with case.library.catalog_transaction(case.workspace) as catalog:
        catalog.assign(collection, complete.edition_id)
    analysis = insights.analyze_catalog(case.library, case.workspace, collection=collection)
    assert len(analysis.sources) == 1 and analysis.sources[0].issues == ()
    translate = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    report = insights.format_checklist(analysis, translate=translate)
    assert 'Колекція: Complete {user collection}' in report
    assert report.endswith('У цій області не знайдено пунктів для перевірки.')
