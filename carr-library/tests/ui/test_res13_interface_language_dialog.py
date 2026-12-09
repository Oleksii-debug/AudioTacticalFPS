"""Locale chooser controls and modal settlement, with synthetic native wrappers."""
import ast
from importlib.resources import files
from types import ModuleType, SimpleNamespace as NS

import pytest

# These tests have always used synthetic controls, not native wx events.
# Extract the actual selected package's method so portable hosts do not need
# wxPython merely to collect these existing modal-boundary regressions.
_origin = files('carr_library').joinpath('ui/desktop_app.py')
_tree = ast.parse(_origin.read_text(encoding='utf-8'))
_frame = next(node for node in _tree.body if isinstance(node, ast.ClassDef)
              and node.name == 'DesktopFrame')
_method = next(node for node in _frame.body if isinstance(node, ast.FunctionDef)
               and node.name == 'choose_interface_language')
desktop_app = ModuleType('carr_library.ui._interface_chooser_contract')
desktop_app.__package__ = 'carr_library.ui'
exec(compile(ast.fix_missing_locations(ast.Module(body=[_method], type_ignores=[])),
             str(_origin), 'exec'), vars(desktop_app))
desktop_app.DesktopFrame = NS(choose_interface_language=desktop_app.choose_interface_language)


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


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selection', [0, 1])
def test_explicit_choice_is_saved_after_modal_settles_before_language_changes(monkeypatch, language, selection):
    owner, dialog, log = setup(monkeypatch, language, selection)
    target = ('en', 'uk')[selection]
    def remember(value):
        assert log == ['show', 'destroy']
        log.append(('save', value))
        return False
    owner.remember_ui_language = remember
    desktop_app.DesktopFrame.choose_interface_language(owner)
    assert log[:4] == ['show', 'destroy', ('save', target), ('change', target)]
    expected = ('Українську мову інтерфейсу збережено для наступних запусків.'
                if target == 'uk' else 'English interface language is saved for future launches.')
    assert log[4:] == [('report', expected)]
    assert owner.ui_language == target


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancel_never_writes_the_persistent_choice(monkeypatch, language):
    owner, dialog, log = setup(monkeypatch, language, 0, outcome=2)
    def remember(value):
        raise AssertionError('Cancellation must never save a language.')
    owner.remember_ui_language = remember
    desktop_app.DesktopFrame.choose_interface_language(owner)
    assert log == ['show', 'destroy']
    assert owner.ui_language == language


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('failure', [OSError, ValueError, RuntimeError])
def test_failed_save_retains_current_interface_and_reports_in_current_language(monkeypatch, language, failure):
    selection = 1 if language == 'en' else 0
    owner, dialog, log = setup(monkeypatch, language, selection)
    def remember(value):
        assert log == ['show', 'destroy']
        log.append(('save', value))
        raise failure('synthetic preference failure')
    owner.remember_ui_language = remember
    desktop_app.DesktopFrame.choose_interface_language(owner)
    assert owner.ui_language == language
    assert log[:3] == ['show', 'destroy', ('save', ('en', 'uk')[selection])]
    prefix = ('Не вдалося зберегти мову інтерфейсу.' if language == 'uk' else
              'Could not save the interface language.')
    assert log[3:] == [('report', prefix + ' synthetic preference failure')]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_observed_saved_choice_with_write_error_changes_ui_and_reports_warning(monkeypatch, language):
    selection = 1 if language == 'en' else 0
    owner, dialog, log = setup(monkeypatch, language, selection)
    owner.remember_ui_language = lambda value: True
    desktop_app.DesktopFrame.choose_interface_language(owner)
    target = ('en', 'uk')[selection]
    assert owner.ui_language == target
    assert log[:3] == ['show', 'destroy', ('change', target)]
    assert ('налаштуваннях' if target == 'uk' else 'present in settings') in log[3][1]
    assert 'fsync' not in log[3][1]
