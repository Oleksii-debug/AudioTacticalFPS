"""OCR installation presentation and unchanged worker selection in both languages."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.ocr_model_manager import create_ocr_model_manager
from tests.ui.test_ocr_model_manager import Control, Executor, data, drain, fake_wx, select


@pytest.fixture
def localized_manager(data, monkeypatch):
    original = Control.__init__

    def initialize(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.style = kwargs.get('style', 0)
        self.title = kwargs.get('title', '')

    monkeypatch.setattr(Control, '__init__', initialize)
    wx = fake_wx(monkeypatch)

    def create(language):
        parent = SimpleNamespace(ui_language=language)
        form = create_ocr_model_manager(parent, data.store, catalogue=data.catalogue, executor=Executor())
        form.callbacks = wx.callbacks
        return form, parent, wx

    return create


@pytest.mark.parametrize('language,title,profile_name,summary_name,status_name', [
    ('en', 'Offline OCR model manager', 'OCR model profile',
     'Selected models and disk-size estimate', 'OCR model installation status and errors'),
    ('uk', 'Менеджер офлайн-моделей OCR', 'Профіль моделей OCR',
     'Вибрані моделі та потрібне місце на диску', 'Стан установлення моделей OCR та помилки'),
])
def test_native_ocr_captions_readable_fields_and_keyboard_controls(
        localized_manager, data, language, title, profile_name, summary_name, status_name):
    form, parent, wx = localized_manager(language)
    assert form.title == title and form.profile.name == profile_name
    assert form.summary.name == summary_name and form.status.name == status_name
    for field in (form.summary, form.details, form.status):
        previous = form.children[form.children.index(field) - 1]
        assert previous.label == field.name
    for field in (form.summary, form.details, form.source, form.status):
        assert field.style & wx.TE_MULTILINE and field.style & wx.TE_READONLY
    for button in (form.select_button, form.clear_button, form.refresh_button,
                   form.choose_button, form.install_button, form.cancel_button, form.help_button, form.close_button):
        assert button.name and '&' not in button.name
    assert form.search.focused and form.escape_id == wx.ID_CANCEL
    assert [row.identifier for row in form._rows] == ['eng', 'ukr', 'script/Latin', 'osd']
    data.store.install.assert_not_called()


def test_ukrainian_install_keeps_captured_language_ids_paths_and_report(localized_manager, data, tmp_path):
    form, parent, wx = localized_manager('uk')
    parent.ui_language = 'en'
    select(form, 'eng', 'ukr')
    assert 'Вибрано моделей: 2' in form.summary.value and '(3,072 байтів)' in form.summary.value
    assert 'Англійська — eng — мова — установлено' in form.entries.items
    form.entries.SetSelection(2)
    form.highlight_changed()
    assert 'script/Latin.traineddata' in form.details.value and 'a' * 40 in form.details.value
    source = tmp_path / 'Моделі {source} & exact'
    form.source.SetValue(str(source))
    form.install_selected()
    assert form.pending and form.cancel_button.enabled
    assert form.status.value.startswith('Перевіряються та встановлюються моделі fast')
    form.executor.run()
    assert data.store.install.call_args.args == ('fast', source, ('eng', 'ukr'))
    drain(form)
    assert form.result.installed == ('eng', 'ukr')
    assert 'Установлено зараз: 1; були встановлені раніше: 1' in form.status.value
    assert '(2,048 байтів)' in form.status.value and form.progress.value == 1000


@pytest.mark.parametrize('failure', ['unknown', 'selection', 'cancel'])
def test_ukrainian_failure_or_cancellation_does_not_claim_installation(
        localized_manager, data, tmp_path, failure):
    form, parent, wx = localized_manager('uk')
    form.source.SetValue(str(tmp_path))
    if failure != 'selection':
        select(form, 'ukr')
    diagnostic = 'Model {identifier} & exact failure'
    if failure == 'unknown':
        data.store.install.side_effect = ValueError(diagnostic)
    form.install_selected()
    if failure == 'selection':
        assert not form.executor.calls
        assert 'Виберіть принаймні одну модель' in form.status.value
    else:
        if failure == 'cancel':
            form.cancel_operation()
        form.executor.run()
        drain(form)
        assert form.status.value == ('Установлення не завершено: ' + diagnostic if failure == 'unknown'
            else 'Установлення скасовано. Попередній активний набір моделей збережено.')
    assert form.result is None and data.installed['fast'] == {'eng'}


def test_ukrainian_progress_has_literal_model_id_and_does_not_take_focus(localized_manager, tmp_path):
    form, parent, wx = localized_manager('uk')
    select(form, 'ukr')
    form.source.SetValue(str(tmp_path))
    form.install_selected()
    form.status.focused = False
    form._queue_progress(form._job, 'ukr', 12, 100)
    drain(form)
    assert form.status.value == 'ukr: оброблено 12 із 100 байтів.'
    assert not form.status.focused
