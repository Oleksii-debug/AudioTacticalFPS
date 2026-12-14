"""Exercise the normal keyboard controller with real persistence and menu doubles."""
from contextlib import contextmanager
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import keyboard_preferences as preferences
from carr_library.keyboard_preferences import KeymapError, KeymapStore
from carr_library.ui import keyboard_settings as settings
from carr_library.ui.command_registry import CommandRegistry, CommandSpec
from carr_library.ui.keyboard_labels import dialog_text


class KeymapMenuItem:
    def __init__(self):
        self.label = 'Import books\tCtrl+I'

    def GetId(self): return 12
    def GetItemLabel(self): return self.label
    def SetItemLabel(self, label): self.label = label
    def IsSeparator(self): return False
    def GetSubMenu(self): return None


@pytest.fixture
def keymap_consumer(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'accelerator_tuple', lambda _, identity: (0, 0, identity))
    registry = CommandRegistry((CommandSpec('library.import', 'Import books', default_shortcut='Ctrl+I'),))
    item = KeymapMenuItem()
    menu = SimpleNamespace(GetMenuItems=lambda: (item,))
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabel=lambda _: '&Library', GetMenu=lambda _: menu)
    manager = settings.KeyboardManager(SimpleNamespace(GetMenuBar=lambda: bar),
                                       store=KeymapStore(tmp_path / 'keyboard-shortcuts.json'), registry=registry)
    manager.refresh()
    return manager, item


def expected_live(manager, item, value):
    assert manager.overrides == value
    assert item.label == 'Import books\t' + value.get('library.import', 'Ctrl+I')
    reopened = settings.KeyboardManager(store=KeymapStore(manager.store.path), registry=manager.registry)
    assert reopened.overrides == value
    assert reopened.shortcut('library.import') == manager.shortcut('library.import')
    assert not list(manager.store.path.parent.glob('.*.tmp'))


def fail_after_publication(monkeypatch, primary):
    original = preferences.exclusive_writer

    @contextmanager
    def guard(*args, **kwargs):
        with original(*args, **kwargs):
            yield
        raise primary

    monkeypatch.setattr(preferences, 'exclusive_writer', guard)


@pytest.mark.parametrize('previous', [False, True])
@pytest.mark.parametrize('failure', [OSError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('phase', ['before', 'after'])
def test_keymap_live_and_reopened_state_settle_at_publication(
        keymap_consumer, monkeypatch, previous, failure, phase):
    manager, item = keymap_consumer
    old = {'library.import': 'Ctrl+K'} if previous else {}
    new = {'library.import': 'Ctrl+J'}
    if previous:
        manager.apply_overrides(old)
    before = manager.store.path.read_bytes() if previous else None
    primary = failure('controlled save failure')
    descriptors = []
    real_fdopen = os.fdopen

    def fdopen(descriptor, mode, *args, **kwargs):
        if mode == 'wb':
            descriptors.append(descriptor)
            raise primary
        return real_fdopen(descriptor, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        if phase == 'before':
            patch.setattr(preferences.os, 'fdopen', fdopen)
        else:
            fail_after_publication(patch, primary)
        with pytest.raises(KeymapError if failure is OSError else failure) as caught:
            manager.apply_overrides(new)
        actual = caught.value.__cause__ if failure is OSError else caught.value
        assert actual is primary
    if phase == 'before':
        assert len(descriptors) == 1
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
        assert (manager.store.path.read_bytes() if manager.store.path.exists() else None) == before
        expected_live(manager, item, old)
        assert not getattr(caught.value, 'keymap_committed', False)
    else:
        assert manager.store.path.read_bytes() != before
        expected_live(manager, item, new)
        assert getattr(caught.value, 'keymap_committed', False)
    assert manager.apply_overrides({'library.import': 'Ctrl+Shift+K'}) == {'library.import': 'Ctrl+Shift+K'}
    expected_live(manager, item, {'library.import': 'Ctrl+Shift+K'})


@pytest.mark.parametrize('primary_type', [OSError, KeyboardInterrupt])
@pytest.mark.parametrize('cleanup_type', [OSError, KeyboardInterrupt])
def test_keymap_rollback_does_not_replace_primary_failure(
        keymap_consumer, monkeypatch, primary_type, cleanup_type):
    manager, item = keymap_consumer
    old = {'library.import': 'Ctrl+K'}
    manager.apply_overrides(old)
    old_bytes = manager.store.path.read_bytes()
    primary = primary_type('primary render failure')
    cleanup = cleanup_type('rollback render failure')
    real_set = item.SetItemLabel
    count = 0

    def set_label(label):
        nonlocal count
        count += 1
        real_set(label)
        raise primary if count == 1 else cleanup

    expected = cleanup if primary_type is OSError and cleanup_type is KeyboardInterrupt else primary
    with monkeypatch.context() as patch:
        patch.setattr(item, 'SetItemLabel', set_label)
        with pytest.raises(type(expected)) as caught:
            manager.apply_overrides({'library.import': 'Ctrl+J'})
        assert caught.value is expected
        note = ('Keyboard settings operation failed before rollback: OSError' if expected is cleanup
                else 'Keyboard settings rollback also failed: ' + cleanup_type.__name__)
        assert note in getattr(caught.value, '__notes__', ())
    assert count == 2
    assert manager.store.path.read_bytes() == old_bytes
    expected_live(manager, item, old)
    manager.apply_overrides({'library.import': 'Ctrl+J'})
    expected_live(manager, item, {'library.import': 'Ctrl+J'})


@pytest.mark.parametrize('language, message', [
    ('en', 'Shortcuts were saved, but cleanup failed. '),
    ('uk', 'Скорочення збережено, але завершення операції не вдалося. '),
])
def test_dialog_reports_committed_map_after_cleanup_failure(keymap_consumer, monkeypatch, language, message):
    manager, item = keymap_consumer
    old, new = {'library.import': 'Ctrl+K'}, {'library.import': 'Ctrl+J'}
    manager.apply_overrides(old)
    view = settings.KeyboardSettingsDialog.__new__(settings.KeyboardSettingsDialog)
    view.original_store, view.original_overrides = manager.store, dict(old)
    view.manager, view.draft = manager, dict(new)
    view.contexts, view.rows = ['main'], [manager.registry.get('library.import')]
    view.context = SimpleNamespace(GetSelection=lambda: 0)
    view._selected = lambda: view.rows[0]
    view.shortcut = SimpleNamespace(GetValue=lambda: new['library.import'])
    view.tr = lambda text: dialog_text(language, text)
    view.dialog = SimpleNamespace(IsModal=lambda: True, IsShown=lambda: True, EndModal=Mock())
    view.wx = SimpleNamespace(ID_OK=1)
    view._message = Mock()
    with monkeypatch.context() as patch:
        fail_after_publication(patch, OSError('controlled cleanup failure'))
        view.save()
    view._message.assert_called_once_with(message + 'controlled cleanup failure')
    assert view.original_overrides == new
    assert not view._saving
    view.dialog.EndModal.assert_not_called()
    expected_live(manager, item, new)
    view.save()
    view.dialog.EndModal.assert_called_once_with(1)
    expected_live(manager, item, new)
