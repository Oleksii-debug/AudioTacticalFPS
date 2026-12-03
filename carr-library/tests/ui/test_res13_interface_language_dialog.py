"""Locale chooser controls and modal settlement, with synthetic native wrappers."""
from types import SimpleNamespace as NS

import pytest
from carr_library.ui import desktop_app


class Button:
    def SetLabel(self, label): self.label = label
    def SetName(self, name): self.name = name


class Dialog:
    def __init__(self, selection, outcome, log):
        self.selection, self.outcome, self.log = selection, outcome, log
        self.buttons = {1: Button(), 2: Button()}
        self.reads = 0

    def SetName(self, name): self.name = name
    def SetSelection(self, selection): self.initial = selection
    def FindWindow(self, identity): return self.buttons.get(identity)
    def ShowModal(self):
        self.log.append('show')
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def GetSelection(self):
        self.reads += 1
        return self.selection

    def Destroy(self): self.log.append('destroy')


def setup(monkeypatch, language, selection, outcome=1):
    log = []
    dialog = Dialog(selection, outcome, log)
    owner = NS(ui_language=language)
    def choose(parent, message, title, choices):
        assert parent is owner
        dialog.message, dialog.title, dialog.choices = message, title, choices
        return dialog
    def change(value):
        log.append(('change', value))
        owner.ui_language = value
    owner.set_interface_language = change
    owner.report = lambda text: log.append(('report', text))
    monkeypatch.setattr(desktop_app, 'wx', NS(SingleChoiceDialog=choose, ID_OK=1, ID_CANCEL=2), raising=False)
    return owner, dialog, log


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selection', [0, 1])
def test_chooser_localizes_its_current_language_and_settles_before_change(monkeypatch, language, selection):
    owner, dialog, log = setup(monkeypatch, language, selection)
    desktop_app.DesktopFrame.choose_interface_language(owner)
    title, prompt, ok, cancel = (
        ('Мова інтерфейсу', 'Виберіть англійську або українську мову.', 'Гаразд', 'Скасувати')
        if language == 'uk' else ('Interface language', 'Choose English or Ukrainian.', 'OK', 'Cancel'))
    assert (dialog.title, dialog.name, dialog.message) == (title, title, prompt)
    assert dialog.choices == ('English', 'Українська')
    assert dialog.initial == ('en', 'uk').index(language)
    assert dialog.buttons[1].name == ok and dialog.buttons[2].name == cancel
    assert dialog.reads == 1
    target = ('en', 'uk')[selection]
    assert owner.ui_language == target
    assert log[:3] == ['show', 'destroy', ('change', target)]
    assert log[3][0] == 'report'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancel_destroys_without_reading_selection_or_changing_language(monkeypatch, language):
    owner, dialog, log = setup(monkeypatch, language, 0, outcome=2)
    desktop_app.DesktopFrame.choose_interface_language(owner)
    assert log == ['show', 'destroy']
    assert dialog.reads == 0 and owner.ui_language == language


@pytest.mark.parametrize('selection', [-1, 2, None, True, 0.0, '0'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_invalid_selection_never_changes_language_and_reports_after_destroy(monkeypatch, language, selection):
    owner, dialog, log = setup(monkeypatch, language, selection)
    desktop_app.DesktopFrame.choose_interface_language(owner)
    expected = 'Виберіть один елемент зі списку.' if language == 'uk' else 'Choose one item from the list.'
    assert log == ['show', 'destroy', ('report', expected)]
    assert dialog.reads == 1 and owner.ui_language == language


def test_exception_destroys_without_attempting_language_change(monkeypatch):
    owner, dialog, log = setup(monkeypatch, 'uk', 0, outcome=RuntimeError('modal failed'))
    with pytest.raises(RuntimeError, match='modal failed'):
        desktop_app.DesktopFrame.choose_interface_language(owner)
    assert log == ['show', 'destroy']
    assert owner.ui_language == 'uk' and dialog.reads == 0


@pytest.mark.parametrize('language, selection', [('en', 1), ('uk', 0)])
def test_accepted_language_is_saved_only_after_the_modal_is_destroyed(monkeypatch, language, selection):
    owner, dialog, log = setup(monkeypatch, language, selection)
    owner.remember_ui_language = lambda value: log.append(('save', value))
    desktop_app.DesktopFrame.choose_interface_language(owner)
    target = ('en', 'uk')[selection]
    assert log[:4] == ['show', 'destroy', ('change', target), ('save', target)]
    assert ('збережено' if target == 'uk' else 'saved') in log[4][1]


@pytest.mark.parametrize('language, selection', [('en', 1), ('uk', 0)])
def test_persistence_failure_keeps_chosen_session_language_and_explains_it(monkeypatch, language, selection):
    owner, dialog, log = setup(monkeypatch, language, selection)
    def failed(value):
        raise OSError('disk full')
    owner.remember_ui_language = failed
    desktop_app.DesktopFrame.choose_interface_language(owner)
    target = ('en', 'uk')[selection]
    assert owner.ui_language == target
    assert 'disk full' in log[-1][1]
    assert ('не вдалося' if target == 'uk' else 'could not be saved') in log[-1][1]


def test_cancel_does_not_call_persistent_preference_writer(monkeypatch):
    owner, dialog, log = setup(monkeypatch, 'en', 1, outcome=2)
    owner.remember_ui_language = lambda value: pytest.fail('A cancelled choice must not be saved.')
    desktop_app.DesktopFrame.choose_interface_language(owner)
    assert log == ['show', 'destroy']


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_new_library_localizes_prompts_and_preserves_literal_user_values(monkeypatch, tmp_path, language):
    from carr_library.application import LibraryApp

    library = LibraryApp(tmp_path / 'library')
    owner = NS(ui_language=language, library=library)
    owner._shell_text = lambda message, **values: desktop_app.WorkspaceFrame._shell_text(owner, message, **values)
    opened, prompts = [], []
    owner._open_workspace = opened.append
    owner.report = lambda message: pytest.fail(message)
    original_name = 'Моя бібліотека {name} & 東京'
    original_description = 'Опис {description}\r\nOriginal & source.'
    answers = iter((original_name, original_description))

    def answer(parent, title, label, value='', *, multiline=False):
        assert parent is owner and value == ''
        prompts.append((title, label, multiline))
        return next(answers)

    monkeypatch.setattr(desktop_app, 'text_dialog', answer)
    desktop_app.DesktopFrame.new_library(owner, None)
    row, = library.workspaces()
    assert (row.name, row.description) == (original_name, original_description)
    assert opened == [row.id]
    title, name, description = (
        ('Нова бібліотека', 'Назва бібліотеки', 'Опис бібліотеки (необов’язково)')
        if language == 'uk' else ('New library', 'Library name', 'Library description (optional)'))
    assert prompts == [(title, name, False), (title, description, True)]


@pytest.mark.parametrize('cancel_at', [0, 1])
def test_cancelled_ukrainian_library_creation_does_not_mutate_catalog(monkeypatch, tmp_path, cancel_at):
    from carr_library.application import LibraryApp

    library = LibraryApp(tmp_path / 'library')
    owner = NS(ui_language='uk', library=library)
    owner._shell_text = lambda message, **values: desktop_app.WorkspaceFrame._shell_text(owner, message, **values)
    owner._open_workspace = lambda identity: pytest.fail('Cancelled library was opened.')
    owner.report = lambda message: pytest.fail(message)
    answers = iter((None,) if cancel_at == 0 else ('Назва без створення', None))
    monkeypatch.setattr(desktop_app, 'text_dialog', lambda *args, **kwargs: next(answers))
    desktop_app.DesktopFrame.new_library(owner, None)
    assert library.workspaces() == ()
