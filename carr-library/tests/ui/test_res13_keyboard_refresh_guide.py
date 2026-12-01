"""Synthetic keyboard refresh and bilingual F1 guide contracts; no native evidence."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from carr_library.ui.command_registry import CommandRegistry, CommandSpec
from carr_library.ui.keyboard_settings import KeyboardManager
from carr_library.ui.menu_localization import apply_menu_language, capture_menu_labels


class Item:
    def __init__(self, ident, caption, *, token=None):
        self.ident, self.caption = ident, caption
        self.token = object() if token is None else token
        self.dead = False
        self.writes = []

    def __eq__(self, other):
        return isinstance(other, Item) and self.token is other.token

    def GetId(self):
        if self.dead:
            raise RuntimeError('deleted native item')
        return self.ident

    def GetItemLabel(self):
        if self.dead:
            raise RuntimeError('deleted native item')
        return self.caption

    def SetItemLabel(self, caption):
        if self.dead:
            raise RuntimeError('deleted native item')
        self.writes.append(caption)
        self.caption = caption

    def GetSubMenu(self): return None
    def IsSeparator(self): return False
    def IsEnabled(self): return not self.dead


class Menu:
    def __init__(self, *items): self.items = list(items)
    def GetMenuItems(self): return tuple(self.items)


class Bar:
    def __init__(self, *entries): self.entries = list(entries)
    def GetMenuCount(self): return len(self.entries)
    def GetMenu(self, index): return self.entries[index][1]
    def GetMenuLabel(self, index): return self.entries[index][0]
    def SetMenuLabel(self, index, label): self.entries[index][0] = label
    def IsEnabledTop(self, index): return True


def manager_for(bar, specs, bindings, overrides=None, language='en'):
    manager = object.__new__(KeyboardManager)
    manager.frame = NS(bar=bar, ui_language=language, _closing=False)
    manager.frame.GetMenuBar = lambda: manager.frame.bar
    manager.frame.IsEnabled = lambda: True
    manager.registry = CommandRegistry(specs)
    manager.bindings = {identity: NS(item=item, caption=item.GetItemLabel().split('\t', 1)[0], top_index=0)
                        for identity, item in bindings.items()}
    manager.overrides = {} if overrides is None else dict(overrides)
    manager._adapters = ()
    manager._unmanaged = {}
    return manager


def scenario():
    old = Item(17, 'Old action\tCtrl+Alt+9')
    menu = Menu(old)
    bar = Bar(['&Tools', menu])
    spec = CommandSpec('test.action', 'Old action', 'main', 'Ctrl+Alt+9')
    manager = manager_for(bar, [spec], {'test.action': old})
    return manager, old, menu, bar


@pytest.mark.parametrize('destroyed', [False, True])
def test_reused_id_does_not_restore_stale_binding(destroyed):
    manager, old, menu, _ = scenario()
    replacement = Item(17, 'Unrelated action\tCtrl+Alt+8')
    menu.items[:] = [replacement]
    old.dead = destroyed
    manager.refresh()
    assert 'test.action' not in manager.bindings
    assert manager._unmanaged == {'Ctrl+Alt+8': 'Unrelated action'}
    assert not old.writes and not replacement.writes
    assert not manager.available('test.action')


def test_duplicate_id_cannot_be_retained_as_explicit_binding():
    manager, old, menu, _ = scenario()
    duplicate = Item(17, 'Duplicate action\tCtrl+Alt+8')
    menu.items.append(duplicate)
    manager._discover()
    assert 'test.action' not in manager.bindings
    assert manager._unmanaged == {'Ctrl+Alt+9': 'Old action', 'Ctrl+Alt+8': 'Duplicate action'}
    assert not manager.available('test.action')


def test_live_wrapper_and_caption_are_used_when_native_item_is_same():
    manager, old, menu, bar = scenario()
    current = Item(17, 'Нова назва\tCtrl+Alt+9', token=old.token)
    menu.items[:] = [current]
    bar.entries.insert(0, ['&Help', Menu()])
    manager.refresh()
    binding = manager.bindings['test.action']
    assert binding.item is current
    assert binding.top_index == 1
    assert current.GetItemLabel() == 'Нова назва\tCtrl+Alt+9'
    assert not old.writes and manager.available('test.action')


def test_missing_menu_bar_clears_bindings_without_touching_saved_overrides():
    manager, old, _, _ = scenario()
    manager.overrides = {'test.action': 'Ctrl+Alt+7'}
    manager.frame.bar = None
    manager.refresh()
    assert manager.bindings == manager._unmanaged == {}
    assert manager.overrides == {'test.action': 'Ctrl+Alt+7'}
    assert not old.writes


def test_removed_item_drops_binding():
    manager, old, menu, _ = scenario()
    menu.items.clear()
    manager.refresh()
    assert manager.bindings == manager._unmanaged == {}
    assert not old.writes


def test_same_live_item_retains_override_when_menu_moves():
    manager, old, _, bar = scenario()
    manager.overrides = {'test.action': 'Ctrl+Alt+7'}
    bar.entries.insert(0, ['&Help', Menu()])
    manager.refresh()
    assert manager.bindings['test.action'].top_index == 1
    assert old.GetItemLabel() == 'Old action\tCtrl+Alt+7'
    assert manager.available('test.action')


def test_builtin_discovery_still_works_and_locale_roundtrip_keeps_override():
    item = Item(23, 'New library\tCtrl+N')
    bar = Bar(['&Library', Menu(item)])
    manager = manager_for(bar, [CommandSpec('library.new', 'New library', 'main', 'Ctrl+N')],
                          {}, {'library.new': 'Ctrl+Alt+7'})
    manager.refresh()
    labels = capture_menu_labels(bar)
    for language, caption in [('uk', 'Нова бібліотека'), ('en', 'New library'), ('uk', 'Нова бібліотека')]:
        apply_menu_language(bar, manager, labels, language)
        manager.frame.ui_language = language
        manager.refresh()
        assert item.GetItemLabel() == caption + '\tCtrl+Alt+7'
        assert manager.bindings['library.new'].item is item
        assert manager.available('library.new')


def guide_manager(language):
    specs = [CommandSpec('library.new', 'New library', 'main', 'Ctrl+N'),
             CommandSpec('library.metadata', 'Edit selected book metadata', 'main', 'Ctrl+Shift+M'),
             CommandSpec('reader.where', 'Where am I?', 'reader', 'Ctrl+Shift+L'),
             CommandSpec('library.archive', 'Archive library')]
    item = Item(21, 'New library\tCtrl+N')
    metadata = Item(22, 'Edit selected book metadata\tCtrl+Shift+M')
    bar = Bar(['&Library', Menu(item, metadata)])
    return manager_for(bar, specs, {'library.new': item, 'library.metadata': metadata},
                       {'library.new': 'Ctrl+Alt+7', 'library.metadata': ''}, language)


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_guide_uses_live_locale_and_effective_shortcuts(language):
    manager = guide_manager(language)
    result = manager.help_text()
    if language == 'uk':
        assert 'Поточні скорочення головного вікна:' in result
        assert 'Ctrl+Alt+7: Нова бібліотека' in result
        assert 'Не призначено: Редагувати метадані вибраної книжки' in result
        assert 'Центр дослідницького пошуку' in result
        assert 'Unknown printed pagination' not in result
    else:
        assert 'Current Main window shortcuts:' in result
        assert 'Ctrl+Alt+7: New library' in result
        assert 'Not assigned: Edit selected book metadata' in result
    assert 'Where am I?' not in result and 'Archive library' not in result
    assert manager.overrides == {'library.new': 'Ctrl+Alt+7', 'library.metadata': ''}


def test_guide_updates_without_recreating_registry_or_saved_map():
    manager = guide_manager('en')
    registry, overrides = manager.registry, manager.overrides
    en = manager.help_text()
    manager.frame.ui_language = 'uk'
    uk = manager.help_text()
    manager.frame.ui_language = 'en'
    assert manager.help_text() == en and uk != en
    assert manager.registry is registry and manager.overrides is overrides


@pytest.fixture
def desktop_help():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/desktop_app.py'
    parsed = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(node for node in parsed.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'help')
    calls = []
    env = {'__package__': 'carr_library.ui', '__name__': 'carr_library.ui._guide_probe',
           'show_text': lambda parent, title, text: calls.append((title, text))}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), 'exec'), env)
    return env['help'], calls


@pytest.mark.parametrize('language,expected', [('en', 'Keyboard guide'), ('uk', 'Посібник з керування клавіатурою')])
def test_f1_dialog_title_and_text_use_current_language(desktop_help, language, expected):
    help_action, calls = desktop_help
    manager = guide_manager(language)
    help_action(NS(ui_language=language, keyboard_commands=manager), None)
    assert calls == [(expected, manager.help_text())]


def test_uk_fallback_is_localized_and_does_not_claim_unavailable_assignments(desktop_help):
    help_action, calls = desktop_help
    help_action(NS(ui_language='uk'), None)
    title, text = calls[0]
    assert title == 'Посібник з керування клавіатурою'
    assert 'Реєстр клавіатурних команд ще не готовий' in text
    assert 'Ctrl+' not in text


def test_en_fallback_preserves_existing_guide(desktop_help):
    help_action, calls = desktop_help
    help_action(NS(ui_language='en'), None)
    title, text = calls[0]
    assert title == 'Keyboard guide'
    assert 'Ctrl+N creates a library.' in text
