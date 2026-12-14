"""Bilingual OCR manager and exactly-once terminal callbacks; wx doubles only."""
from concurrent.futures import Future
from string import Formatter
from types import SimpleNamespace
from unittest.mock import Mock
import re

import pytest

from carr_library.ui import ocr_model_manager as ui
from carr_library.ui.studio_dialog_language import dialog_translator
from test_ocr_model_manager import Control, Executor, data, manager, drain, select, fake_wx


NAMES = (
    ('profile', 'OCR model profile', 'Профіль моделей OCR'),
    ('search', 'Find OCR models by language, script or identifier', 'Пошук моделей OCR за мовою, системою письма або ідентифікатором'),
    ('entries', 'OCR models; Space selects or clears a model', 'Моделі OCR; пробіл встановлює або знімає позначку моделі'),
    ('summary', 'Selected models and disk-size estimate', 'Вибрані моделі й оцінка місця на диску'),
    ('details', 'Selected model details and verified catalogue identity', 'Відомості про вибрану модель і перевірена ідентичність у каталозі'),
    ('source', 'Offline model source folder', 'Локальна папка джерела моделей'),
    ('progress', 'Current model copy progress', 'Прогрес копіювання поточної моделі'),
    ('status', 'OCR model installation status and errors', 'Стан встановлення моделей OCR та помилки'),
)
BUTTONS = (
    ('select_button', 'Select &all shown', 'Позначити всі показані (&A)'),
    ('clear_button', 'C&lear selection', 'Очистити вибір (&L)'),
    ('refresh_button', '&Refresh installed', 'Оновити встановлені (&R)'),
    ('choose_button', 'Choose &source folder…', 'Вибрати папку джерела… (&S)'),
    ('install_button', '&Install selected', 'Встановити вибрані (&I)'),
    ('cancel_button', 'Cancel &operation', 'Скасувати операцію (&O)'),
    ('help_button', '&Help', 'Довідка (&H)'),
    ('close_button', '&Close', 'Закрити (&C)'),
)


def form_for(language, data, monkeypatch, *, nested=False):
    wx = fake_wx(monkeypatch)
    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.title = kwargs['title']
    class Button(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if len(args) > 2:
                self.label = args[2]
    wx.Dialog, wx.Button = Dialog, Button
    parent = SimpleNamespace(ui_language=language)
    if nested:
        owner = parent
        parent = SimpleNamespace(GetParent=lambda: owner)
    return ui.create_ocr_model_manager(parent, data.store, catalogue=data.catalogue,
                                       executor=Executor()), wx


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('attr,en,uk', NAMES)
def test_accessible_names(language, attr, en, uk, data, monkeypatch):
    form, _ = form_for(language, data, monkeypatch, nested=True)
    assert getattr(form, attr).name == (uk if language == 'uk' else en)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('attr,en,uk', BUTTONS)
def test_button_captions(language, attr, en, uk, data, monkeypatch):
    form, _ = form_for(language, data, monkeypatch)
    assert getattr(form, attr).label == (uk if language == 'uk' else en)


@pytest.mark.parametrize('language', ['en', 'uk', 'unsupported'])
def test_title_profile_choices_and_mnemonics(language, data, monkeypatch):
    form, wx = form_for(language, data, monkeypatch, nested=True)
    assert form.title == ('Менеджер локальних моделей OCR' if language == 'uk' else 'Offline OCR model manager')
    assert form.profile.items == (['Fast — пріоритет швидкості', 'Best — пріоритет точності розпізнавання']
                                  if language == 'uk' else [label for _, label in ui.PROFILES])
    labels = [getattr(form, name).label for name, _, _ in BUTTONS]
    for control in (form.profile, form.search, form.entries):
        labels.append(form.children[form.children.index(control)-1].label)
    keys = [re.search(r'&([A-Za-z])', label).group(1).lower() for label in labels]
    assert len(keys) == len(set(keys))
    assert form.escape_id == wx.ID_CANCEL and form.search.focused
    assert form._profile == 'fast'
    data.store.install.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('query', ['eng', 'ukr', 'script/Latin', 'missing', 'Ω'])
def test_filter_does_not_change_selected_ids(language, query, data, monkeypatch):
    form, _ = form_for(language, data, monkeypatch)
    select(form, 'eng', 'ukr', 'script/Latin')
    form.search.SetValue(query)
    form.filter_changed()
    assert form._selected['fast'] == {'eng', 'ukr', 'script/Latin'}
    assert '7,168' in form.summary.value
    hidden = len(form._selected['fast'] - {row.identifier for row in form._rows})
    assert (f'поза поточним пошуком: {hidden}' if language == 'uk' else f'{hidden} outside') in form.summary.value
    if not form._rows:
        assert ('не знайдено моделей' if language == 'uk' else 'No model matches') in form.details.value
    data.store.install.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('value', [0, 1, 1024, 1024**2, 1024**3-1, 1024**3, 3*1024**3, 2**40])
def test_byte_display_preserves_exact_numeric_value(language, value, data, monkeypatch):
    form, _ = form_for(language, data, monkeypatch)
    text = ui.format_bytes(value, form._tr)
    assert f'({value:,} ' in text
    assert text.endswith('байтів)' if language == 'uk' else 'bytes)')
    assert ('GiB' if value >= 1024**3 else 'MiB') in text


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [True, False])
def test_folder_picker_and_help(language, accepted, data, monkeypatch):
    form, wx = form_for(language, data, monkeypatch)
    chooser = SimpleNamespace(ShowModal=lambda: wx.ID_OK if accepted else wx.ID_CANCEL,
                              GetPath=Mock(return_value='/папка/{Ω}'), Destroy=Mock())
    wx.DirDialog = Mock(return_value=chooser)
    form.source.SetValue('/previous')
    form.choose_folder()
    assert wx.DirDialog.call_args.args[1] == ('Виберіть локальну папку з файлами traineddata' if language == 'uk' else 'Choose the offline folder containing traineddata files')
    assert form.source.value == ('/папка/{Ω}' if accepted else '/previous')
    chooser.Destroy.assert_called_once()
    wx.OK, wx.ICON_INFORMATION, wx.MessageBox = 1, 2, Mock()
    form.show_help()
    instructions, title, _, owner = wx.MessageBox.call_args.args
    assert owner is form
    assert title == ('Локальне встановлення моделей OCR' if language == 'uk' else 'Offline OCR model installation')
    assert 'script/Latin.traineddata' in instructions and 'ukr.traineddata' in instructions
    assert ('не є автоматичним визначенням мови' if language == 'uk' else 'not automatic language detection') in instructions


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('outcome', ['submit_error', 'missing_folder', 'missing_selection'])
def test_install_status_and_terminal_controls(language, outcome, data, monkeypatch, tmp_path):
    form, wx = form_for(language, data, monkeypatch)
    if outcome != 'missing_selection':
        select(form, 'eng', 'ukr')
    if outcome != 'missing_folder':
        form.source.SetValue(str(tmp_path / 'папка {Ω}'))
    diagnostic = 'raw {помилка} / Ω'
    if outcome == 'submit_error':
        form.executor.submit = Mock(side_effect=RuntimeError(diagnostic))
    if outcome == 'worker_error':
        data.store.install.side_effect = ValueError(diagnostic)
    form.install_selected()
    if form.pending:
        if outcome == 'cancel':
            form.cancel_operation()
            assert ('Запитано скасування' if language == 'uk' else 'Cancellation requested') in form.status.value
        form.executor.run()
        while wx.callbacks:
            wx.callbacks.pop(0)()
    expected = {
        'success': ('selected models verified', 'Перевірено й доступно'),
        'cancel': ('Installation cancelled', 'Встановлення скасовано'),
        'worker_error': ('Installation not completed', 'Встановлення не завершено'),
        'submit_error': ('Installation could not start', 'Не вдалося розпочати встановлення'),
        'missing_folder': ('Choose an offline source folder', 'Спочатку виберіть локальну папку'),
        'missing_selection': ('Select at least one model', 'Виберіть принаймні одну модель'),
    }[outcome]
    assert expected[language == 'uk'] in form.status.value
    assert not form.pending and not form.cancel_button.enabled
    assert all(c.enabled for c in form.mutable)
    if outcome in ('worker_error', 'submit_error'):
        assert diagnostic in form.status.value
    if outcome == 'success':
        assert form.progress.value == 1000 and form.result.installed == ('eng', 'ukr')
        assert '2,048' in form.status.value
    else:
        assert form.result is None


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('complete,total', [(0,1), (1,3), (2,3), (3,3), (999,1000), (1000,1000)])
def test_progress_does_not_steal_focus_or_claim_completion(language, complete, total, data, monkeypatch, tmp_path):
    form, wx = form_for(language, data, monkeypatch)
    select(form, 'ukr')
    form.source.SetValue(str(tmp_path))
    form.install_selected()
    form.status.focused = False
    form._queue_progress(form._job, 'ukr', complete, total)
    assert len(wx.callbacks) == 1
    wx.callbacks.pop(0)()
    assert form.progress.value == min(999, complete*1000//total)
    assert ('оброблено' if language == 'uk' else 'bytes processed') in form.status.value
    assert not form.status.focused and form.result is None


def test_template_placeholders_and_untrusted_values_preserved():
    formatter = Formatter()
    for en, uk in ui._UK.items():
        fields = lambda s: sorted((name, spec, conv) for _, name, spec, conv in formatter.parse(s) if name is not None)
        assert fields(en) == fields(uk), en
    diagnostic = 'Ω {literal} / український шлях'
    translate = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
    assert translate('Model status could not be refreshed: {error}', error=diagnostic).endswith(diagnostic)
    assert translate('unknown {literal}') == 'unknown {literal}'
