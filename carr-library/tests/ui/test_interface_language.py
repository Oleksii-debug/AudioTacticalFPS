"""Current keyboard/locale handlers with inert wx controls and real stores.

The controls disclose native presentation only as an API boundary. Library
files, source identities, locale CAS, candidate validation and menu registry
dispatch are real; this suite does not qualify native wx, keyboard or NVDA.
"""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from carr_library import interface_localization as module
from carr_library.application import LibraryApp
from carr_library.keyboard_preferences import KeymapStore
from carr_library.ui.command_registry import CommandRegistry, CommandSpec
from carr_library.ui import interface_language as ui
from carr_library.ui import keyboard_settings as keyboard

# Existing inert menu/dispatch fixture; no product or native owner is replaced.
from tests.ui.test_keyboard_manager import Frame, Menu, DynamicMenuBar


class Control:
    def __init__(self, toolkit, parent=None, identifier=None, label='', *,
                 value='', choices=(), style=0, title='', size=None, **kwargs):
        self.toolkit, self.parent = toolkit, parent
        self.identifier, self.label, self.value = identifier, label, value
        self.choices, self.selection = list(choices), -1
        self.title, self.name = title, ''
        self.destroyed = self.default = self.focused = False
        self.enabled, self.events = True, {}
        toolkit.controls.append(self)

    def _live(self):
        if self.destroyed:
            raise RuntimeError('Destroyed native-control boundary')

    def SetName(self, value):
        self._live()
        self.name = value

    def SetSelection(self, value):
        self._live()
        self.selection = value

    def GetSelection(self):
        self._live()
        return self.selection

    def GetValue(self):
        self._live()
        return self.value

    def ChangeValue(self, value):
        self._live()
        self.value = value

    SetValue = ChangeValue

    def SetFocus(self):
        self._live()
        self.focused = True

    def Bind(self, event, callback, *args):
        self.events[event] = callback

    def SetDefault(self):
        self.default = True

    def SetSizer(self, value):
        self.sizer = value

    def SetEscapeId(self, value):
        self.escape = value

    def SetMinSize(self, value):
        self.minimum = value

    def Wrap(self, value):
        if self.toolkit.wrap_error is not None:
            raise self.toolkit.wrap_error

    def Set(self, values):
        self.choices = list(values)

    def Enable(self, value=True):
        self.enabled = value

    def Disable(self):
        self.enabled = False

    def Destroy(self):
        self.destroyed = True

    def ShowModal(self):
        if self.toolkit.modal is not None:
            self.toolkit.modal(self)
        return self.toolkit.ID_CANCEL

    def EndModal(self, value):
        self.result = value


class Sizer:
    def Add(self, *args, **kwargs):
        pass


class Toolkit:
    ID_ANY, ID_OK, ID_CANCEL = -1, 1, 2
    EVT_BUTTON, EVT_CHOICE, EVT_TEXT, EVT_LISTBOX, EVT_LISTBOX_DCLICK, EVT_MENU = range(10, 16)
    VERTICAL, HORIZONTAL, ALL, EXPAND, LEFT, TOP, RIGHT, ALIGN_RIGHT = range(1, 9)
    TE_READONLY, TE_MULTILINE, FD_OPEN, FD_FILE_MUST_EXIST, FD_SAVE = 16, 32, 64, 128, 256

    def __init__(self):
        self.controls, self.modal, self.wrap_error = [], None, None
        self.file_path, self.file_action, self.file_result = None, None, self.ID_OK
        self.file_dialogs = []
        self.Window = SimpleNamespace(FindFocus=lambda: None)
        self.Menu = Menu

    def control(self, *args, **kwargs):
        return Control(self, *args, **kwargs)

    Dialog = StaticText = TextCtrl = Choice = Button = ListBox = control

    def BoxSizer(self, *args):
        return Sizer()

    WrapSizer = BoxSizer

    def FileDialog(self, *args, **kwargs):
        owner = self
        class FileChoice:
            destroyed = False
            def ShowModal(self):
                if owner.file_action is not None:
                    owner.file_action()
                return owner.file_result
            def GetPath(self):
                return str(owner.file_path)
            def Destroy(self):
                self.destroyed = True
        dialog = FileChoice()
        self.file_dialogs.append(dialog)
        return dialog

    @staticmethod
    def CallAfter(callback, *args):
        callback(*args)


def harness(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    frame = Frame()
    frame.library, frame.working, frame.busy = app, False, False
    frame.menu = DynamicMenuBar([('&Library', Menu(frame.items), True)])
    frame.Bind = lambda *args, **kwargs: None
    toolkit = Toolkit()
    monkeypatch.setitem(sys.modules, 'wx', toolkit)
    monkeypatch.setattr(keyboard, 'accelerator_tuple', lambda key, identifier: (0, 0, identifier))
    manager = keyboard.install_keyboard_settings(frame)
    return app, frame, manager, toolkit


def candidate_file(tmp_path):
    value = json.loads(module.english_pack().raw)
    entry = next(row for row in module.load_catalog().entries if row.label_uk == 'Українська')
    value.update(locale='uk', language_id=entry.id,
                 provenance='Synthetic complete-key candidate, no translation qualification.')
    path = tmp_path / 'candidate.json'
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return path


def test_actual_registry_preserves_old_bindings_and_registers_locale_before_caption_changes(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    expected = {'library.new': 'Ctrl+Shift+J'}
    manager.apply_overrides(expected)
    raw = manager.store.path.read_bytes()
    binding = manager.bindings['options.interface_language']
    identifier = binding.item.GetId()
    assert manager.registry.get('options.interface_language').label == 'Interface language'
    binding.caption = 'Синтетичний підпис'
    binding.item.SetItemLabel(binding.caption)
    manager.refresh()
    assert manager.bindings['options.interface_language'].item.GetId() == identifier
    assert binding.item.GetItemLabel() == 'Синтетичний підпис'
    assert manager.shortcut('library.new') == 'Ctrl+Shift+J'
    assert manager.store.path.read_bytes() == raw
    assert json.loads(raw)['bindings'] == expected
    assert not (app.root / module.PREFERENCE_FILENAME).exists()


def test_current_keyboard_constructor_uses_messages_and_distinct_english_mnemonics(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    calls = []
    real = manager.text
    def observed(key, **values):
        calls.append((key, values))
        return real(key, **values)
    monkeypatch.setattr(manager, 'text', observed)
    dialog = keyboard.KeyboardSettingsDialog(frame, manager)
    assert dialog.dialog.title == 'Keyboard shortcuts'
    assert dialog.context.choices == ['Main window', 'Reading Desk']
    assert 'context.main' in [key for key, _ in calls]
    assert 'context.reader' in [key for key, _ in calls]
    assert dialog.search.name == 'Filter keyboard commands'
    labels = [control.label for control in toolkit.controls if control.label.startswith(
        ('&Assign', 'Reset se', 'Reset all', '&Import keymap', '&Export keymap', '&Save'))]
    assert set(labels) == {'&Assign shortcut', 'Reset se&lected', 'Reset all &defaults',
                          '&Import keymap...', '&Export keymap...', '&Save'}
    assert len({module._mnemonic(label) for label in labels}) == len(labels)
    assert not manager.store.path.exists()
    dialog.dialog.Destroy()


def test_locale_form_defaults_to_close_and_only_offers_active_english(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    assert dialog.selection.choices == ['English (current complete default)']
    assert dialog.selection.GetSelection() == 0
    assert 'No interface language preference' in dialog.status.GetValue()
    assert dialog.dialog.escape == toolkit.ID_CANCEL
    defaults = [control for control in toolkit.controls if control.default]
    assert len(defaults) == 1 and defaults[0].identifier == toolkit.ID_CANCEL
    assert defaults[0].label == '&Close'
    assert not dialog.show()
    assert dialog.dialog.destroyed and dialog.closed
    assert not (app.root / module.PREFERENCE_FILENAME).exists()


def test_actual_save_reopen_and_passive_candidate_review_do_not_change_keymap_or_source(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    workspace = app.create_workspace('Source language stays independent')
    assert app.add_text(workspace, 'Original title', 'Незмінна цитата. Pôvodný text.')['state'] == 'complete'
    originals = {p.name: p.read_bytes() for p in app.assets_dir.glob('*.txt')}
    manager.apply_overrides({'library.new': 'Ctrl+Shift+J'})
    keymap = manager.store.path.read_bytes()
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    assert dialog.save()
    raw = dialog.store.path.read_bytes()
    assert module.validate_preference(raw) == module.InterfacePreference()
    toolkit.file_path = candidate_file(tmp_path)
    candidate_raw = toolkit.file_path.read_bytes()
    assert dialog.review()
    assert 'remains inactive' in dialog.status.GetValue()
    assert toolkit.file_dialogs[-1].destroyed
    assert dialog.store.path.read_bytes() == raw
    assert manager.store.path.read_bytes() == keymap
    assert {p.name: p.read_bytes() for p in app.assets_dir.glob('*.txt')} == originals
    assert toolkit.file_path.read_bytes() == candidate_raw
    dialog.show()
    reopened = ui.InterfaceLanguageDialog(frame, manager)
    assert 'English is active' in reopened.status.GetValue()
    reopened.show()


@pytest.mark.parametrize('change', ['closing', 'working', 'busy', 'store', 'library'])
def test_scope_revocation_after_native_file_choice_prevents_candidate_admission(tmp_path, monkeypatch, change):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    toolkit.file_path = candidate_file(tmp_path)
    original = toolkit.file_path.read_bytes()
    def revoke():
        if change in ('closing', 'working', 'busy'):
            setattr(frame, '_closing' if change == 'closing' else change, True)
        elif change == 'store':
            manager.store = KeymapStore(tmp_path / 'another.json')
        else:
            frame.library = object()
    toolkit.file_action = revoke
    monkeypatch.setattr(ui, 'read_pack', lambda path: pytest.fail('Revoked modal scope reached candidate I/O'))
    assert not dialog.review()
    assert toolkit.file_dialogs[-1].destroyed
    assert not dialog.store.path.exists()
    assert toolkit.file_path.read_bytes() == original
    dialog.show()


@pytest.mark.parametrize('change', ['closing', 'store', 'library'])
def test_current_save_refuses_revoked_scope_without_writing_either_root(tmp_path, monkeypatch, change):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    other = LibraryApp(tmp_path / 'other')
    if change == 'closing':
        frame._closing = True
    elif change == 'store':
        manager.store = KeymapStore(other.root / 'keyboard-shortcuts.json')
    else:
        frame.library = other
    assert not dialog.save()
    assert not (app.root / module.PREFERENCE_FILENAME).exists()
    assert not (other.root / module.PREFERENCE_FILENAME).exists()
    dialog.show()


def test_competing_preference_is_preserved_by_real_handler_cas(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    raw = json.dumps(replace(module.InterfacePreference(), pack_sha256='0' * 64).to_dict()).encode('utf-8')
    dialog.store.path.write_bytes(raw)
    assert not dialog.save()
    assert dialog.store.path.read_bytes() == raw
    assert 'another window' in dialog.status.GetValue()
    dialog.show()


def test_destroyed_status_and_parent_cannot_replace_scope_failure_or_write(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    dialog.status.Destroy()
    frame._closing = True
    assert not dialog.save()
    assert not dialog.store.path.exists()
    dialog.show()
    assert not ui.show_interface_language(frame, manager)


def test_partial_native_constructor_failure_destroys_only_its_owned_dialog(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    error = RuntimeError('Original constructor boundary')
    toolkit.wrap_error = error
    with pytest.raises(RuntimeError) as failure:
        ui.InterfaceLanguageDialog(frame, manager)
    assert failure.value is error
    dialogs = [control for control in toolkit.controls if control.title == 'Interface language']
    assert len(dialogs) == 1 and dialogs[0].destroyed
    assert not (app.root / module.PREFERENCE_FILENAME).exists()


def test_restored_unavailable_request_is_explicit_english_and_preserved_until_save(tmp_path, monkeypatch):
    app, frame, manager, toolkit = harness(tmp_path, monkeypatch)
    value = replace(module.InterfacePreference(), pack_sha256='0' * 64).to_dict()
    raw = json.dumps(value).encode('utf-8')
    path = app.root / module.PREFERENCE_FILENAME
    path.write_bytes(raw)
    manager._load_locale()
    assert 'English is active for the entire interface' in manager.locale_notice
    dialog = ui.InterfaceLanguageDialog(frame, manager)
    assert 'English is active for the entire interface' in dialog.status.GetValue()
    assert path.read_bytes() == raw
    assert not dialog.show()
    assert path.read_bytes() == raw
    reset = ui.InterfaceLanguageDialog(frame, manager)
    assert reset.save()
    assert module.validate_preference(path.read_bytes()) == module.InterfacePreference()
    reset.show()
