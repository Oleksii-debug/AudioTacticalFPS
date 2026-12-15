"""Controller transactions with real keymap files and explicit wx/menu doubles.

Actual OS key dispatch is covered by the separate native keyboard probe. These
tests exercise persistence failure, rejected imports and late module wiring.
"""
from pathlib import Path
import json
import sys
from types import SimpleNamespace

import pytest

from carr_library.keyboard_preferences import KeymapError, KeymapStore
from carr_library.ui.command_registry import CommandRegistry, CommandSpec, ShortcutError
from carr_library.ui.keyboard_labels import dialog_text, interface_language
from carr_library.ui.keyboard_settings import (
    KeyboardManager, KeyboardSettingsDialog, install_keyboard_settings, register_menu_command,
)


class MenuItem:
    def __init__(self, identifier, label):
        self.identifier, self.label = identifier, label
        self.enabled = True
        self.fail_once = False

    def GetId(self):
        return self.identifier

    def GetItemLabel(self):
        return self.label

    def SetItemLabel(self, label):
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError('Synthetic native menu failure')
        self.label = label

    def IsSeparator(self):
        return False

    def GetSubMenu(self):
        return None

    def IsEnabled(self):
        return self.enabled


class Menu:
    _next_id = 1000

    def __init__(self, items=None):
        self.items = items if items is not None else []

    def GetMenuItems(self):
        return tuple(self.items)

    def Append(self, identifier, label):
        if identifier < 0:
            Menu._next_id += 1
            identifier = Menu._next_id
        item = MenuItem(identifier, label)
        self.items.append(item)
        return item


class DynamicMenuBar:
    def __init__(self, entries):
        self.entries = entries

    def GetMenuCount(self):
        return len(self.entries)

    def GetMenuLabel(self, index):
        return self.entries[index][0]

    def GetMenu(self, index):
        return self.entries[index][1]

    def IsEnabledTop(self, index):
        return self.entries[index][2]

    def Append(self, menu, label):
        self.entries.append((label, menu, True))


class MenuBar:
    def __init__(self, items):
        self.menu = Menu(items)
        self.enabled = True

    def GetMenuCount(self):
        return 1

    def GetMenuLabel(self, index):
        assert index == 0
        return '&Library'

    def GetMenu(self, index):
        assert index == 0
        return self.menu

    def IsEnabledTop(self, index):
        return self.enabled


class Frame:
    def __init__(self):
        self.items = [MenuItem(11, 'New library\tCtrl+N'), MenuItem(12, 'Import books\tCtrl+I')]
        self.menu = MenuBar(self.items)
        self._closing = False
        self.enabled = True
        self.notices = []
        self.report = self.notices.append

    def GetMenuBar(self):
        return self.menu

    def IsEnabled(self):
        return self.enabled


@pytest.fixture
def registry():
    return CommandRegistry((
        CommandSpec('library.new', 'New library', default_shortcut='Ctrl+N'),
        CommandSpec('library.import', 'Import books', default_shortcut='Ctrl+I'),
        CommandSpec('reader.next', 'Next source location', 'reader', 'Ctrl+PageDown'),
    ))


@pytest.fixture
def manager(tmp_path, registry, monkeypatch):
    # Deliberate parser double, not native accelerator evidence.
    monkeypatch.setattr('carr_library.ui.keyboard_settings.accelerator_tuple', lambda key, identifier: (0, 0, identifier))
    frame = Frame()
    manager = KeyboardManager(frame, store=KeymapStore(tmp_path / 'keyboard-shortcuts.json'), registry=registry)
    manager.refresh()
    return manager


def snapshot(manager):
    path = manager.store.path
    return (dict(manager.overrides), path.read_bytes() if path.exists() else None,
            tuple(item.GetItemLabel() for item in manager.frame.items), manager.registry.commands(),
            tuple(manager.bindings))


@pytest.mark.parametrize('existing', [False, True], ids=['new', 'confirmed-existing'])
def test_keymap_export_keeps_file_changed_during_validation(manager, monkeypatch, tmp_path, existing):
    from unittest.mock import Mock
    private = tmp_path / 'private'
    private.mkdir()
    manager.store = KeymapStore(private / 'keyboard-shortcuts.json')
    target = tmp_path / 'exported-keymap.json'
    if existing:
        target.write_bytes(b'Approved previous keymap')
    chooser = Mock()
    chooser.ShowModal.return_value = 1
    chooser.GetPath.return_value = str(target)
    view = KeyboardSettingsDialog.__new__(KeyboardSettingsDialog)
    view.language = interface_language(manager)
    view.tr = lambda message: dialog_text(view.language, message)
    view.wx = SimpleNamespace(ID_OK=1, FD_SAVE=2, FD_OVERWRITE_PROMPT=4,
                              FileDialog=Mock(return_value=chooser))
    view.dialog = SimpleNamespace(IsModal=lambda: True, IsShown=lambda: True)
    view.manager, view.draft = manager, {'library.import': 'Ctrl+K'}
    view.original_store = manager.store
    view.original_overrides = dict(manager.overrides)
    messages = []
    view._message = messages.append
    before = snapshot(manager)
    monkeypatch.setattr('carr_library.ui.export_destination._confirm_replace', lambda *_: True)
    original = manager.validate

    def changed_during_validation(values):
        result = original(values)
        target.write_bytes(b'Newer keymap from another application')
        return result

    monkeypatch.setattr(manager, 'validate', changed_during_validation)
    view.export_map()
    assert target.read_bytes() == b'Newer keymap from another application'
    assert 'destination changed' in messages[-1]
    assert snapshot(manager) == before
    chooser.Destroy.assert_called_once()


def test_apply_and_reopen_preserve_semantic_bindings_and_menu_display(manager):
    result = manager.apply_overrides({'library.import': 'control+shift+k', 'reader.next': ''})
    assert result == {'library.import': 'Ctrl+Shift+K', 'reader.next': ''}
    assert manager.frame.items[1].GetItemLabel() == 'Import books\tCtrl+Shift+K'
    reopened = KeyboardManager(store=KeymapStore(manager.store.path), registry=manager.registry)
    assert reopened.overrides == result
    assert reopened.shortcut('library.new') == 'Ctrl+N'


@pytest.mark.parametrize('invalid', [
    {'library.import': 'Ctrl+N'}, {'library.import': 'Ctrl+C'},
    {'unknown.command': 'Ctrl+J'}, {'library.import': False},
])
def test_rejected_maps_leave_active_persisted_and_native_menu_state_unchanged(manager, invalid):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    with pytest.raises(ValueError):
        manager.apply_overrides(invalid)
    assert snapshot(manager) == before


def test_native_parser_failure_happens_before_any_change(manager, monkeypatch):
    before = snapshot(manager)

    def unavailable(*args):
        raise ValueError('Synthetic native parser rejection')
    monkeypatch.setattr('carr_library.ui.keyboard_settings.accelerator_tuple', unavailable)
    with pytest.raises(ValueError, match='parser'):
        manager.apply_overrides({'library.import': 'Ctrl+K'})
    assert snapshot(manager) == before


def test_storage_failure_does_not_change_live_or_saved_bindings(manager, monkeypatch):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)

    def unavailable(*args):
        raise KeymapError('Synthetic read-only storage')
    monkeypatch.setattr(manager.store, 'save', unavailable)
    with pytest.raises(KeymapError, match='read-only'):
        manager.apply_overrides({'library.import': 'Ctrl+J'})
    assert snapshot(manager) == before


def test_native_apply_failure_on_first_save_does_not_create_a_settings_file(manager):
    before = snapshot(manager)
    manager.frame.items[1].fail_once = True
    with pytest.raises(RuntimeError, match='native menu failure'):
        manager.apply_overrides({'library.import': 'Ctrl+K'})
    assert snapshot(manager) == before


def test_native_apply_failure_cannot_commit_then_require_a_second_disk_write(manager, monkeypatch):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    original = manager.store.save
    calls = []

    def fail_second(*args):
        calls.append(args)
        if len(calls) > 1:
            raise KeymapError('Synthetic failure writing rollback')
        return original(*args)
    monkeypatch.setattr(manager.store, 'save', fail_second)
    manager.frame.items[1].fail_once = True
    with pytest.raises((KeymapError, RuntimeError)):
        manager.apply_overrides({'library.import': 'Ctrl+J'})
    assert snapshot(manager) == before
    assert calls == []


@pytest.mark.parametrize('case', ['wrong-context', 'detached-menu', 'live-conflict'])
def test_rejected_extension_registration_does_not_leave_partial_command_or_binding(manager, case):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    item = MenuItem(91, 'Extension action')
    if case != 'detached-menu':
        manager.frame.items.append(item)
    spec = CommandSpec('extension.action', 'Extension action',
                       'reader' if case == 'wrong-context' else 'main',
                       'Ctrl+K' if case == 'live-conflict' else 'Ctrl+J')
    before = snapshot(manager)
    with pytest.raises(ValueError):
        manager.register_menu_command(spec, item)
    assert snapshot(manager) == before
    assert 'extension.action' not in manager.registry.specs


def test_explicit_late_command_registration_is_discoverable_and_rebindable(manager):
    item = MenuItem(91, 'Extension action\tCtrl+J')
    manager.frame.items.append(item)
    spec = CommandSpec('extension.action', 'Extension action', default_shortcut='Ctrl+J')
    manager.register_menu_command(spec, item)
    assert manager.available('extension.action')
    manager.apply_overrides({'extension.action': 'Ctrl+Shift+J'})
    assert item.GetItemLabel() == 'Extension action\tCtrl+Shift+J'
    manager.refresh()
    assert manager.available('extension.action')


def test_startup_saved_binding_conflicting_with_new_unmanaged_menu_uses_safe_defaults(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    KeymapStore(path).save({'library.import': 'Ctrl+K'}, registry)
    before = path.read_bytes()
    frame = Frame()
    frame.items.append(MenuItem(91, 'New module action\tCtrl+K'))
    manager = KeyboardManager(frame, store=KeymapStore(path), registry=registry)
    manager.activate_loaded()
    assert manager.overrides == {}
    assert manager.load_notice
    assert frame.items[1].GetItemLabel() == 'Import books\tCtrl+I'
    assert path.read_bytes() == before


def test_startup_default_collision_is_unassigned_with_notice_and_no_disk_write(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    frame = Frame()
    frame.items.append(MenuItem(91, 'New module action\tCtrl+I'))
    manager = KeyboardManager(frame, store=KeymapStore(path), registry=registry)
    manager.activate_loaded()
    assert manager.shortcut('library.import') == ''
    assert manager.load_notice
    assert frame.items[1].GetItemLabel() == 'Import books'
    assert not path.exists()


def test_unknown_menu_shortcut_is_a_real_conflict(manager):
    manager.frame.items.append(MenuItem(91, 'Unregistered action\tCtrl+J'))
    manager.refresh()
    before = snapshot(manager)
    with pytest.raises(ValueError, match='Unregistered action'):
        manager.apply_overrides({'library.import': 'Ctrl+J'})
    assert snapshot(manager) == before


def test_disabled_native_item_or_parent_is_unavailable(manager):
    assert manager.available('library.import')
    manager.frame.items[1].enabled = False
    assert not manager.available('library.import')
    manager.frame.items[1].enabled = True
    manager.frame.menu.enabled = False
    assert not manager.available('library.import')
    manager.frame.menu.enabled = True
    manager.frame.enabled = False
    assert not manager.available('library.import')
    manager.frame.enabled = True
    manager.frame._closing = True
    assert not manager.available('library.import')
    assert not manager.available('missing.command')


def test_root_change_loads_the_new_folders_map_without_overwriting_either(manager, tmp_path):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    previous_path = manager.store.path
    previous = previous_path.read_bytes()
    another = tmp_path / 'another-library'
    new_path = another / 'keyboard-shortcuts.json'
    KeymapStore(new_path).save({'library.import': 'Ctrl+J'}, manager.registry)
    manager.change_root(another)
    assert manager.shortcut('library.import') == 'Ctrl+J'
    assert manager.frame.items[1].GetItemLabel() == 'Import books\tCtrl+J'
    assert previous_path.read_bytes() == previous
    assert manager.store.path == new_path


def dialog_double(manager):
    dialog = object.__new__(KeyboardSettingsDialog)
    dialog.manager = manager
    dialog.language = interface_language(manager)
    dialog.tr = lambda message: dialog_text(dialog.language, message)
    dialog.original_store = manager.store
    dialog.original_overrides = dict(manager.overrides)
    dialog.draft = dict(manager.overrides)
    dialog.dialog = SimpleNamespace(EndModal=lambda result: None,
                                    IsModal=lambda: True, IsShown=lambda: True)
    dialog.messages = []
    dialog._message = dialog.messages.append
    dialog.rebuild = lambda **kwargs: None
    return dialog


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('modal,shown', [(True, False), (False, True), (False, False)])
def test_dismissed_keyboard_save_keeps_real_file_and_live_bindings(manager, language, modal, shown):
    manager.frame.ui_language = language
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    dialog = dialog_double(manager)
    dialog.draft['library.import'] = 'Ctrl+J'
    dialog.contexts = ['main']
    dialog.context = SimpleNamespace(GetSelection=lambda: 0)
    dialog.rows = []
    dialog.wx = SimpleNamespace(ID_OK=1)
    ended = []
    dialog.dialog = SimpleNamespace(EndModal=ended.append,
                                    IsModal=lambda: modal, IsShown=lambda: shown)
    dialog.save()
    assert snapshot(manager) == before
    assert not ended and not dialog.messages


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_return_after_parent_cancel_keeps_existing_draft(manager, tmp_path, language):
    manager.frame.ui_language = language
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    path = tmp_path / 'selected-keymap.json'
    KeymapStore(path).save({'library.import': 'Ctrl+J'}, manager.registry)
    dialog = dialog_double(manager)
    dialog.draft['reader.next'] = 'Ctrl+Shift+J'
    draft = dict(dialog.draft)
    dialog.wx = file_dialog_wx(path)
    original = dialog.wx.FileDialog

    class ParentCanceled(original):
        def ShowModal(self):
            dialog.dialog.IsShown = lambda: False
            return super().ShowModal()

    dialog.wx.FileDialog = ParentCanceled
    dialog.import_map()
    assert dialog.draft == draft
    assert snapshot(manager) == before
    assert not dialog.messages
    assert dialog._nested is False


def file_dialog_wx(path):
    class Chooser:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return 1

        def GetPath(self):
            return str(path)

        def Destroy(self):
            pass
    return SimpleNamespace(FileDialog=Chooser, FD_OPEN=2, FD_FILE_MUST_EXIST=4, ID_OK=1)


@pytest.mark.parametrize('raw', [
    '{broken',
    '{"version":1,"bindings":{"unknown.command":"Ctrl+J"}}',
    '{"version":1,"bindings":{"library.import":"Ctrl+N"}}',
    '{"version":1,"bindings":{"library.import":"Ctrl+C"}}',
])
def test_invalid_import_keeps_draft_live_map_and_persisted_settings(manager, tmp_path, raw):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    path = tmp_path / 'import.json'
    path.write_text(raw)
    dialog = dialog_double(manager)
    dialog.draft['reader.next'] = 'Ctrl+Shift+J'
    draft_before = dict(dialog.draft)
    dialog.wx = file_dialog_wx(path)
    dialog.import_map()
    assert dialog.draft == draft_before
    assert snapshot(manager) == before
    assert 'not imported' in dialog.messages[-1]


def test_valid_import_is_only_a_draft_until_save(manager, tmp_path):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    path = tmp_path / 'import.json'
    KeymapStore(path).save({'library.import': 'Ctrl+J'}, manager.registry)
    dialog = dialog_double(manager)
    dialog.wx = file_dialog_wx(path)
    dialog.import_map()
    assert dialog.draft == {'library.import': 'Ctrl+J'}
    assert snapshot(manager) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('removed_after_selection', [False, True])
def test_missing_import_keeps_unsaved_draft_and_saved_shortcuts(
        manager, tmp_path, language, removed_after_selection):
    manager.frame.ui_language = language
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    path = tmp_path / 'selected-keymap.json'
    dialog = dialog_double(manager)
    dialog.draft['reader.next'] = 'Ctrl+Shift+J'
    draft = dict(dialog.draft)
    dialog.wx = file_dialog_wx(path)
    if removed_after_selection:
        KeymapStore(path).save({'library.import': 'Ctrl+J'}, manager.registry)
        original = dialog.wx.FileDialog
        class RemovedSelection(original):
            def GetPath(self):
                result = super().GetPath()
                path.unlink()
                return result
        dialog.wx.FileDialog = RemovedSelection
    dialog.import_map()
    assert dialog.draft == draft
    assert snapshot(manager) == before
    assert not path.exists()
    assert dialog._nested is False
    prefix = dialog_text(language, 'Keymap not imported; the current draft was kept. ')
    detail = dialog_text(language, 'The selected keyboard settings file no longer exists. Choose it again.')
    assert dialog.messages == [prefix + detail]


def _shipping_audio_map(path, bindings):
    raw = (json.dumps({'version': 1, 'bindings': bindings}) + '\n').encode('utf-8')
    path.write_bytes(raw)
    return raw


def _register_audio_setup(manager):
    item = MenuItem(95, 'Set up local audio')
    manager.frame.items.append(item)
    manager.register_menu_command(
        CommandSpec('engines.local_audio_setup', 'Set up local audio'), item)
    return item


def test_shipping_audio_command_loads_without_rewriting_saved_settings(manager):
    _register_audio_setup(manager)
    raw = _shipping_audio_map(manager.store.path, {
        'engines.audio_setup': 'Ctrl+J', 'library.import': 'Ctrl+K'})
    reopened = KeyboardManager(store=KeymapStore(manager.store.path), registry=manager.registry)
    assert reopened.overrides == {
        'engines.local_audio_setup': 'Ctrl+J', 'library.import': 'Ctrl+K'}
    assert reopened.load_notice == ''
    assert reopened._pending_saved is None
    assert manager.store.path.read_bytes() == raw


def test_shipping_audio_command_recovers_when_module_registers_late(tmp_path, registry):
    path = tmp_path / 'keyboard-shortcuts.json'
    raw = _shipping_audio_map(path, {
        'engines.audio_setup': 'Ctrl+J', 'library.import': 'Ctrl+K'})
    manager = KeyboardManager(Frame(), store=KeymapStore(path), registry=registry)
    manager.activate_loaded()
    assert manager.overrides == {} and manager.load_notice
    item = _register_audio_setup(manager)
    assert manager.overrides == {
        'engines.local_audio_setup': 'Ctrl+J', 'library.import': 'Ctrl+K'}
    assert manager.load_notice == '' and manager._pending_saved is None
    assert item.GetItemLabel() == 'Set up local audio\tCtrl+J'
    assert manager.frame.items[1].GetItemLabel() == 'Import books\tCtrl+K'
    assert path.read_bytes() == raw


def test_shipping_audio_import_waits_for_explicit_save_then_writes_current_id(manager, tmp_path):
    _register_audio_setup(manager)
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    imported = tmp_path / 'shipping-map.json'
    raw = _shipping_audio_map(imported, {'engines.audio_setup': 'Ctrl+J'})
    dialog = dialog_double(manager)
    dialog.wx = file_dialog_wx(imported)
    dialog.import_map()
    assert dialog.draft == {'engines.local_audio_setup': 'Ctrl+J'}
    assert snapshot(manager) == before
    manager.apply_overrides(dialog.draft)
    assert json.loads(manager.store.path.read_text())['bindings'] == {
        'engines.local_audio_setup': 'Ctrl+J'}
    assert imported.read_bytes() == raw


@pytest.mark.parametrize('shortcut', ['Ctrl+J', ''])
def test_shipping_and_current_ids_accept_identical_assignments_without_data_loss(manager, shortcut):
    _register_audio_setup(manager)
    raw = _shipping_audio_map(manager.store.path, {
        'engines.audio_setup': shortcut.lower(), 'engines.local_audio_setup': shortcut})
    reopened = KeyboardManager(store=KeymapStore(manager.store.path), registry=manager.registry)
    assert reopened.overrides == {'engines.local_audio_setup': shortcut}
    assert reopened.load_notice == ''
    assert manager.store.path.read_bytes() == raw


@pytest.mark.parametrize('shortcut', ['Ctrl+K', ''])
def test_shipping_and_current_ids_reject_different_assignments_without_rewriting(manager, shortcut):
    _register_audio_setup(manager)
    raw = _shipping_audio_map(manager.store.path, {
        'engines.audio_setup': 'Ctrl+J', 'engines.local_audio_setup': shortcut})
    reopened = KeyboardManager(store=KeymapStore(manager.store.path), registry=manager.registry)
    assert reopened.overrides == {}
    assert 'conflicting bindings' in reopened.load_notice
    assert manager.store.path.read_bytes() == raw


def test_shipping_audio_alias_still_checks_other_commands_and_preserves_import_draft(manager, tmp_path):
    _register_audio_setup(manager)
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    before = snapshot(manager)
    path = tmp_path / 'conflicting-shipping-map.json'
    raw = _shipping_audio_map(path, {'engines.audio_setup': 'Ctrl+I'})
    dialog = dialog_double(manager)
    dialog.wx = file_dialog_wx(path)
    dialog.import_map()
    assert dialog.draft == before[0]
    assert snapshot(manager) == before
    assert 'assigned to both' in dialog.messages[-1]
    assert path.read_bytes() == raw


def test_shipping_audio_alias_keeps_original_store_identity_for_concurrent_edits(manager):
    from carr_library.keyboard_preferences import KeymapChangedError
    _register_audio_setup(manager)
    _shipping_audio_map(manager.store.path, {'engines.audio_setup': 'Ctrl+J'})
    manager._load()
    assert manager.overrides == {'engines.local_audio_setup': 'Ctrl+J'}
    newer = _shipping_audio_map(manager.store.path, {'engines.audio_setup': 'Ctrl+K'})
    with pytest.raises(KeymapChangedError):
        manager.apply_overrides({'engines.local_audio_setup': 'Ctrl+Shift+J'})
    assert manager.overrides == {'engines.local_audio_setup': 'Ctrl+J'}
    assert manager.store.path.read_bytes() == newer


def test_settings_open_before_root_change_cannot_save_into_new_library(manager, tmp_path):
    dialog = dialog_double(manager)
    dialog.draft['library.import'] = 'Ctrl+K'
    manager.change_root(tmp_path / 'new-library')
    before = snapshot(manager)
    dialog.save()
    assert snapshot(manager) == before
    assert 'folder changed' in dialog.messages[-1]


def test_pending_saved_module_map_activates_only_after_all_command_ids_are_known(tmp_path, registry):
    specs = (CommandSpec('extension.one', 'First extension', default_shortcut='Ctrl+J'),
             CommandSpec('extension.two', 'Second extension', default_shortcut='Ctrl+H'))
    complete = CommandRegistry((*registry.commands(), *specs))
    path = tmp_path / 'keyboard-shortcuts.json'
    expected = {'library.import': 'Ctrl+K', 'extension.one': 'Ctrl+Shift+J', 'extension.two': ''}
    KeymapStore(path).save(expected, complete)
    raw = path.read_bytes()
    frame = Frame()
    first, second = MenuItem(91, 'First extension\tCtrl+J'), MenuItem(92, 'Second extension\tCtrl+H')
    frame.items.extend((first, second))
    manager = KeyboardManager(frame, store=KeymapStore(path), registry=registry)
    manager.activate_loaded()
    assert manager.overrides == {} and manager.load_notice
    manager.register_menu_command(specs[0], first)
    assert manager.overrides == {}  # Do not apply a partial imported map.
    assert path.read_bytes() == raw
    manager.register_menu_command(specs[1], second)
    assert manager.overrides == expected
    assert not manager.load_notice
    assert frame.items[1].GetItemLabel() == 'Import books\tCtrl+K'
    assert first.GetItemLabel() == 'First extension\tCtrl+Shift+J'
    assert second.GetItemLabel() == 'Second extension'
    assert path.read_bytes() == raw


def test_native_registration_failure_rolls_back_registry_bindings_and_active_profile(manager):
    manager.apply_overrides({'library.import': 'Ctrl+K'})
    item = MenuItem(91, 'Extension action\tCtrl+J')
    manager.frame.items.append(item)
    before = snapshot(manager)
    item.fail_once = True
    with pytest.raises(RuntimeError, match='native menu failure'):
        manager.register_menu_command(CommandSpec('extension.action', 'Extension action',
                                                  default_shortcut='Ctrl+J'), item)
    assert snapshot(manager) == before


def test_failed_registration_cannot_partly_activate_a_pending_saved_map(tmp_path, registry):
    spec = CommandSpec('extension.action', 'Extension action', default_shortcut='Ctrl+J')
    path = tmp_path / 'keyboard-shortcuts.json'
    expected = {'library.import': 'Ctrl+K', 'extension.action': 'Ctrl+Shift+J'}
    KeymapStore(path).save(expected, CommandRegistry((*registry.commands(), spec)))
    frame = Frame()
    item = MenuItem(91, 'Extension action\tCtrl+J')
    frame.items.append(item)
    manager = KeyboardManager(frame, store=KeymapStore(path), registry=registry)
    manager.activate_loaded()
    before = snapshot(manager)
    item.fail_once = True
    with pytest.raises(RuntimeError):
        manager.register_menu_command(spec, item)
    assert snapshot(manager) == before
    assert manager.load_notice
    manager.register_menu_command(spec, item)
    assert manager.overrides == expected
    assert not manager.load_notice
    assert manager.store.path.read_bytes() == before[1]


def test_inserted_top_level_menu_does_not_change_enablement_of_registered_command(manager):
    item = MenuItem(91, 'Extension action\tCtrl+J')
    manager.frame.items.append(item)
    manager.register_menu_command(CommandSpec('extension.action', 'Extension action',
                                              default_shortcut='Ctrl+J'), item)
    assert manager.available('extension.action')
    manager.frame.menu = DynamicMenuBar([
        ('&New top menu', Menu(), True), ('&Library', Menu(manager.frame.items), False),
    ])
    manager.refresh()
    assert manager.bindings['extension.action'].top_index == 1
    assert not manager.available('extension.action')


def test_registration_queued_before_installation_preserves_saved_module_profile(tmp_path, monkeypatch):
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    frame = Frame()
    frame.library = SimpleNamespace(root=tmp_path)
    frame.menu = DynamicMenuBar([('&Library', Menu(frame.items), True)])
    frame.Bind = lambda *args, **kwargs: None
    item = MenuItem(91, 'Extension action\tCtrl+J')
    frame.items.append(item)
    spec = CommandSpec('extension.action', 'Extension action', default_shortcut='Ctrl+J')
    path = tmp_path / 'keyboard-shortcuts.json'
    expected = {'extension.action': 'Ctrl+Shift+J', 'library.import': 'Ctrl+K'}
    KeymapStore(path).save(expected, CommandRegistry((*builtin_commands(), spec)))
    raw = path.read_bytes()
    register_menu_command(frame, spec, item)
    with pytest.raises(ValueError, match='already waiting'):
        register_menu_command(frame, spec, item)
    fake_wx = SimpleNamespace(Menu=Menu, ID_ANY=-1, EVT_MENU=object(),
                              CallAfter=lambda callback, *args: callback(*args))
    monkeypatch.setitem(sys.modules, 'wx', fake_wx)
    manager = install_keyboard_settings(frame)
    assert manager.overrides == expected
    assert manager.available('extension.action')
    assert item.GetItemLabel() == 'Extension action\tCtrl+Shift+J'
    assert path.read_bytes() == raw
    assert not frame._pending_keyboard_commands


def test_legacy_menu_map_migrates_once_without_changing_original(manager):
    from carr_library.keybindings import Command, KeybindingStore
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    old = KeybindingStore(manager.store.path.parent)
    old.save((Command('Library/Import books', 'Import books', 'Ctrl+I'),),
             {'Library/Import books': 'Ctrl+Shift+K'})
    before = old.path.read_bytes()
    mapping = {'Library/Import books': 'library.import'}
    assert migrate_legacy_keymap(manager, mapping)
    assert manager.overrides == {'library.import': 'Ctrl+Shift+K'}
    assert manager.frame.items[1].GetItemLabel() == 'Import books\tCtrl+Shift+K'
    assert old.path.read_bytes() == before
    # A later valid modern preference is never replaced by an old profile.
    manager.apply_overrides({'library.import': 'Ctrl+J'})
    assert not migrate_legacy_keymap(manager, mapping)
    assert KeymapStore(manager.store.path).load() == {'library.import': 'Ctrl+J'}
    assert old.path.read_bytes() == before


@pytest.mark.parametrize('old_id,shortcut', [
    ('Removed/Command', 'Ctrl+K'), ('Library/Import books', 'Ctrl+N'),
])
def test_incompatible_legacy_map_preserves_bytes_and_current_defaults(manager, old_id, shortcut):
    from carr_library.keybindings import Command, KeybindingStore
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    old = KeybindingStore(manager.store.path.parent)
    old.save((Command(old_id, 'Legacy command'),), {old_id: shortcut})
    before = old.path.read_bytes()
    assert not migrate_legacy_keymap(manager, {'Library/Import books': 'library.import'})
    assert manager.overrides == {}
    assert not manager.store.path.exists()
    assert old.path.read_bytes() == before
    assert 'kept unchanged' in manager.load_notice


def canonical_shortcuts(manager, overrides=None, originals=None):
    path = manager.store.path.parent / 'state' / 'ui' / 'shortcuts.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps({'schema': 1,
        'overrides': overrides if overrides is not None else {'library/import books': 'F24'},
        'originals': originals if originals is not None else {'library/import books': 'Ctrl+I'}},
        ensure_ascii=False, indent=2) + '\r\n').encode('utf-8')
    path.write_bytes(raw)
    return path, raw


def test_canonical_menu_preferences_migrate_by_current_path_and_original_default(manager):
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    path, raw = canonical_shortcuts(manager)
    assert migrate_legacy_keymap(manager, {})
    assert manager.overrides == {'library.import': 'F24'}
    assert manager.frame.items[1].GetItemLabel() == 'Import books\tF24'
    assert KeymapStore(manager.store.path).load() == {'library.import': 'F24'}
    assert path.read_bytes() == raw and 'original file was kept' in manager.load_notice
    manager.apply_overrides({'library.import': 'Ctrl+J'})
    assert not migrate_legacy_keymap(manager, {})
    assert KeymapStore(manager.store.path).load() == {'library.import': 'Ctrl+J'}
    assert path.read_bytes() == raw


@pytest.mark.parametrize('overrides,originals', [
    ({'library/import books': 'Ctrl+J'}, {'library/import books': 'Ctrl+Shift+I'}),
    ({'removed/import books': 'Ctrl+J'}, {'removed/import books': 'Ctrl+I'}),
    ({'library/import books': 'Ctrl+N'}, {'library/import books': 'Ctrl+I'}),
    ({'library/import books': 'Ctrl+C'}, {'library/import books': 'Ctrl+I'}),
])
def test_incompatible_canonical_shortcuts_preserve_defaults_and_source(manager, overrides, originals):
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    path, raw = canonical_shortcuts(manager, overrides, originals)
    before = snapshot(manager)
    assert not migrate_legacy_keymap(manager, {})
    assert snapshot(manager) == before
    assert path.read_bytes() == raw and 'kept unchanged' in manager.load_notice


def test_migration_rechecks_canonical_source_under_its_native_lock(manager, monkeypatch):
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    path, _ = canonical_shortcuts(manager)
    before = snapshot(manager)
    actual = manager.store.save
    changed = None
    def interleaved(*args, **kwargs):
        nonlocal changed
        _, changed = canonical_shortcuts(manager, {'library/import books': 'Ctrl+J'})
        return actual(*args, **kwargs)
    monkeypatch.setattr(manager.store, 'save', interleaved)
    assert not migrate_legacy_keymap(manager, {})
    assert changed and path.read_bytes() == changed
    assert snapshot(manager) == before
    assert 'changed after migration' in manager.load_notice


def test_canonical_migration_does_not_overwrite_late_current_settings(manager, monkeypatch):
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    path, raw = canonical_shortcuts(manager)
    actual = manager.store.save
    def interleaved(*args, **kwargs):
        KeymapStore(manager.store.path).save({'library.import': 'Ctrl+J'}, manager.registry)
        return actual(*args, **kwargs)
    monkeypatch.setattr(manager.store, 'save', interleaved)
    assert not migrate_legacy_keymap(manager, {})
    assert manager.overrides == {} and 'changed in another window' in manager.load_notice
    assert KeymapStore(manager.store.path).load() == {'library.import': 'Ctrl+J'}
    assert path.read_bytes() == raw


def test_two_older_formats_require_review_instead_of_guessing_which_to_keep(manager):
    from carr_library.keybindings import Command, KeybindingStore
    from carr_library.ui.keyboard_settings import migrate_legacy_keymap
    path, raw = canonical_shortcuts(manager)
    old = KeybindingStore(manager.store.path.parent)
    old.save((Command('Library/Import books', 'Import books', 'Ctrl+I'),),
             {'Library/Import books': 'Ctrl+J'})
    previous = old.path.read_bytes()
    assert not migrate_legacy_keymap(manager, {'Library/Import books': 'library.import'})
    assert not manager.store.path.exists() and manager.overrides == {}
    assert 'Two older shortcut formats' in manager.load_notice
    assert path.read_bytes() == raw and old.path.read_bytes() == previous


def test_canonical_menu_paths_keep_escaped_ampersands_and_nested_menu_identity(manager):
    from carr_library.legacy_ui_preferences import current_menu_map, menu_part
    assert menu_part('&R&&D…\tCtrl+J') == 'r&d'
    item = MenuItem(81, '&First && second...\tCtrl+J')
    parent = MenuItem(82, '&Nested…')
    parent.GetSubMenu = lambda: Menu([item])
    manager.frame.menu = DynamicMenuBar([('&R&&D', Menu([parent]), True)])
    manager.register_menu_command(CommandSpec('extension.nested', 'Nested', default_shortcut='Ctrl+J'), item)
    assert current_menu_map(manager) == {'r&d/nested/first & second': ('extension.nested', 'Ctrl+J')}


def test_change_library_migrates_canonical_map_and_keeps_original(manager, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(CallAfter=lambda callback, *args: callback(*args)))
    another = tmp_path / 'another'
    another.mkdir()
    old_store = manager.store
    manager.store = KeymapStore(another / 'keyboard-shortcuts.json')
    path, raw = canonical_shortcuts(manager)
    manager.store = old_store
    manager.change_root(another)
    assert manager.overrides == {'library.import': 'F24'}
    assert path.read_bytes() == raw


# Retained from the qualified bilingual #3016/#3080 handoff; use the live
# diagnostic presentation boundary, not a direct translation-table lookup.
@pytest.mark.parametrize("value, english, ukrainian", [
    ("xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "A shortcut must be text of at most 64 characters.", "Скорочення має бути текстом завдовжки не більше 64 символів."),
    ("Ctrl+\tK", "A shortcut cannot contain control characters.", "Скорочення не може містити керівних символів."),
    ("Ctrl++K", "Use a shortcut such as Ctrl+Shift+K, or leave it empty.", "Введіть скорочення, наприклад Ctrl+Shift+K, або залиште поле порожнім."),
    ("Win+K", "Only Ctrl, Alt and Shift modifiers are supported.", "Підтримуються лише модифікатори Ctrl, Alt і Shift."),
    ("Ctrl+Ctrl+K", "A shortcut cannot repeat a modifier.", "У скороченні не можна повторювати модифікатор."),
    ("Ctrl+F25", "Unsupported key. Use a letter, digit, F1–F24 or a named navigation key.", "Непідтримувана клавіша. Використайте літеру, цифру, F1–F24 або названу клавішу навігації."),
    ("Ctrl+C", "This key combination is reserved for native editing, navigation, screen-reader or operating-system controls.", "Цю комбінацію зарезервовано для редагування, навігації, програми екранного доступу або системного керування."),
])
def test_shortcut_error_localization(value, english, ukrainian):
    from carr_library.ui.command_registry import normalize_shortcut
    from carr_library.ui.keyboard_labels import diagnostic_argument
    with pytest.raises(ShortcutError) as error:
        normalize_shortcut(value)
    assert str(error.value) == english
    assert dialog_text("en", diagnostic_argument(error.value)) == english
    assert dialog_text("uk", diagnostic_argument(error.value)) == ukrainian


@pytest.mark.parametrize("raw, english, ukrainian", [
    (b"not-json", "The keyboard settings are not valid UTF-8 JSON.", "Налаштування клавіатури не є коректним JSON у кодуванні UTF-8."),
    (b"{}", "The keyboard settings format is unsupported.", "Формат налаштувань клавіатури не підтримується."),
    (b'{"version":1,"version":1,"bindings":{}}', "The keyboard settings contain a duplicate JSON key.", "Налаштування клавіатури містять повторюваний ключ JSON."),
])
def test_keymap_error_localization(raw, english, ukrainian):
    from carr_library.keyboard_preferences import validate_keymap
    from carr_library.ui.keyboard_labels import diagnostic_argument
    with pytest.raises(KeymapError) as error:
        validate_keymap(raw)
    assert str(error.value) == english
    assert dialog_text("en", diagnostic_argument(error.value)) == english
    assert dialog_text("uk", diagnostic_argument(error.value)) == ukrainian


def _install_broken_keymap_picker(dialog, *, primary, cleanup, stage='ShowModal'):
    destroyed = []

    class BrokenChooser:
        def ShowModal(self):
            if stage == 'ShowModal':
                raise primary
            return dialog.wx.ID_OK

        def GetPath(self):
            if stage == 'GetPath':
                raise primary
            return '/unused-keymap.json'

        def Destroy(self):
            destroyed.append(True)
            raise cleanup

    dialog.wx = SimpleNamespace(
        FileDialog=lambda *args, **kwargs: BrokenChooser(),
        ID_OK=1, ID_CANCEL=0, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
    )
    return destroyed


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
@pytest.mark.parametrize('stage', ['ShowModal', 'GetPath'])
def test_keymap_picker_failure_keeps_primary_user_diagnostic_when_destroy_fails(
        manager, operation, stage):
    dialog = dialog_double(manager)
    primary = RuntimeError('Synthetic picker failure')
    cleanup = OSError('Synthetic picker cleanup failure')
    destroyed = _install_broken_keymap_picker(
        dialog, primary=primary, cleanup=cleanup, stage=stage)

    getattr(dialog, operation)()

    assert destroyed == [True]
    assert dialog.messages and 'Synthetic picker failure' in dialog.messages[-1]
    assert 'Synthetic picker cleanup failure' not in dialog.messages[-1]
    assert dialog._nested is False


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_keymap_picker_keyboard_interrupt_survives_cleanup_failure(manager, operation):
    dialog = dialog_double(manager)
    primary = KeyboardInterrupt('Synthetic picker interrupt')
    cleanup = OSError('Synthetic picker cleanup failure')
    destroyed = _install_broken_keymap_picker(dialog, primary=primary, cleanup=cleanup)

    with pytest.raises(KeyboardInterrupt) as caught:
        getattr(dialog, operation)()

    assert caught.value is primary
    assert destroyed == [True]
    assert any('Keyboard dialog cleanup also failed: OSError' in note
               for note in caught.value.__notes__)
    assert dialog._nested is False


@pytest.mark.parametrize('operation', ['import_map', 'export_map'])
def test_keymap_picker_cleanup_only_failure_is_visible_and_normal_retry_works(
        manager, tmp_path, monkeypatch, operation):
    dialog = dialog_double(manager)
    cleanup = OSError('Synthetic cleanup-only failure')
    destroyed = []

    class CancelChooser:
        def ShowModal(self):
            return dialog.wx.ID_CANCEL

        def Destroy(self):
            destroyed.append('failed')
            raise cleanup

    dialog.wx = SimpleNamespace(
        FileDialog=lambda *args, **kwargs: CancelChooser(),
        ID_OK=1, ID_CANCEL=0, FD_OPEN=2, FD_FILE_MUST_EXIST=4, FD_SAVE=8,
    )
    if operation == 'import_map':
        path = tmp_path / 'valid-keymap.json'
        KeymapStore(path).save({'library.import': 'Ctrl+J'}, manager.registry)
    else:
        path = tmp_path / 'exported-keymap.json'
        writes = []
        monkeypatch.setattr(
            'carr_library.ui.keyboard_settings.approve_export_destination',
            lambda *args, **kwargs: object())
        monkeypatch.setattr(
            'carr_library.ui.keyboard_settings.write_export',
            lambda *args, **kwargs: writes.append((args, kwargs)))

    getattr(dialog, operation)()
    assert any('Synthetic cleanup-only failure' in message for message in dialog.messages)
    assert dialog._nested is False

    class WorkingChooser:
        def ShowModal(self):
            return dialog.wx.ID_OK

        def GetPath(self):
            return str(path)

        def Destroy(self):
            destroyed.append('retry')

    dialog.wx.FileDialog = lambda *args, **kwargs: WorkingChooser()
    getattr(dialog, operation)()

    assert destroyed == ['failed', 'retry']
    assert dialog._nested is False
    if operation == 'import_map':
        assert dialog.draft == {'library.import': 'Ctrl+J'}
        assert 'Keymap imported into the draft.' in dialog.messages[-1]
    else:
        assert len(writes) == 1
        assert 'The draft keymap was exported.' in dialog.messages[-1]


def test_keymap_picker_does_not_suppress_process_control_from_destroy(manager):
    dialog = dialog_double(manager)
    primary = RuntimeError('Synthetic picker failure')
    interrupt = KeyboardInterrupt('Synthetic picker cleanup interrupt')

    class InterruptedChooser:
        def ShowModal(self):
            raise primary

        def Destroy(self):
            raise interrupt

    dialog.wx = SimpleNamespace(
        FileDialog=lambda *args, **kwargs: InterruptedChooser(),
        FD_OPEN=2, FD_FILE_MUST_EXIST=4, ID_OK=1,
    )
    with pytest.raises(KeyboardInterrupt) as caught:
        dialog._choose_keymap_path(importing=True)

    assert caught.value is interrupt
    assert caught.value.__context__ is primary
