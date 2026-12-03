"""Cross-candidate locale/dispatch contract on synthetic controls, not native evidence."""
from types import SimpleNamespace as NS
import re

import pytest
from carr_library.ui.keyboard_settings import KeyboardManager
from carr_library.ui.menu_localization import apply_menu_language, capture_menu_labels


class Item:
    def __init__(self, ident, caption, submenu=None):
        self.ident, self.caption, self.submenu = ident, caption, submenu
        self.enabled = True

    def GetId(self): return self.ident
    def GetItemLabel(self): return self.caption
    def SetItemLabel(self, caption): self.caption = caption
    def GetSubMenu(self): return self.submenu
    def IsEnabled(self): return self.enabled
    def IsSeparator(self): return False


class Menu:
    def __init__(self, *items): self.items = items
    def GetMenuItems(self): return self.items


class Bar:
    def __init__(self, entries): self.entries = list(entries)
    def GetMenuCount(self): return len(self.entries)
    def GetMenu(self, index): return self.entries[index][1]
    def GetMenuLabel(self, index): return self.entries[index][0]
    def SetMenuLabel(self, index, title): self.entries[index][0] = title
    def IsEnabledTop(self, index): return self.entries[index][2]


@pytest.mark.parametrize('command,translated', [
    ('Rename or describe library', 'Перейменувати бібліотеку або змінити опис'),
    ('DOI/ISBN lookup and open-access sources...', 'Пошук за DOI/ISBN і джерела у відкритому доступі...'),
    ('Resume interrupted import', 'Продовжити перерваний імпорт'),
    ('Edit selected book metadata', 'Редагувати метадані вибраної книжки'),
    ('Edit selected evidence tags', 'Редагувати мітки вибраного джерельного свідчення'),
])
def test_locale_roundtrip_preserves_live_nested_command_contract(command, translated):
    titles = ('&File', '&Library', '&Research', '&Bibliography', '&Academic', '&Help',
              '&Source', 'Rea&ding', 'A&udio', 'S&ettings', '&Tools', '&Options',
              'Lan&guages', 'Do&cuments')
    leaf = Item(17, command + '\tCtrl+Alt+9')
    parent = Item(18, 'Nested', Menu(leaf))
    bar = Bar([[title, Menu(parent) if i == 1 else Menu(), True]
               for i, title in enumerate(titles)])
    manager = object.__new__(KeyboardManager)
    manager.frame = NS(_closing=False, IsEnabled=lambda: True, GetMenuBar=lambda: bar)
    binding = NS(item=leaf, top_index=1, caption=command)
    manager.bindings = {'test.action': binding}
    labels = capture_menu_labels(bar)
    for language in ('uk', 'en', 'uk', 'en'):
        apply_menu_language(bar, manager, labels, language)
        expected = translated if language == 'uk' else command
        assert binding.caption == expected
        assert leaf.GetItemLabel() == expected + '\tCtrl+Alt+9'
        assert leaf.GetId() == 17
        keys = [re.search(r'(?<!&)&([A-Za-z])', bar.GetMenuLabel(i))[1].upper()
                for i in range(bar.GetMenuCount())]
        assert len(keys) == len(set(keys)) == 14
        assert manager.available('test.action')
        parent.enabled = False
        assert not manager.available('test.action')
        parent.enabled = True
        assert manager.available('test.action')
    bar.entries.insert(0, ['&Z', Menu(), False])
    assert manager.available('test.action')
    bar.entries[2][2] = False
    assert not manager.available('test.action')


def test_identifier_lookup_caption_preserves_old_saved_command_identity(tmp_path):
    from hashlib import sha256
    from carr_library.keyboard_preferences import KeymapStore
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    from carr_library.ui.command_registry import CommandRegistry, CommandSpec
    from carr_library.ui.keyboard_settings import _complete_menu_registry
    from carr_library.ui.productivity import collect_commands

    old_caption = 'DOI lookup and open-access sources...'
    item = Item(41, old_caption)
    bar = Bar([['&Academic', Menu(item), True]])
    old_path = collect_commands(bar)[0].command.identity
    assert old_path == 'Academic/DOI lookup and open-access sources'
    identity = 'menu.' + sha256(old_path.encode('utf-8')).hexdigest()[:24]
    old_registry = CommandRegistry((CommandSpec(identity, old_caption, 'main', ''),))
    store = KeymapStore(tmp_path / 'keyboard-shortcuts.json')
    store.save({identity: 'Ctrl+Alt+9'}, old_registry)
    saved = store.path.read_bytes()

    item.SetItemLabel('DOI/ISBN lookup and open-access sources...')
    frame = NS(_closing=False, IsEnabled=lambda: True, GetMenuBar=lambda: bar)
    registry = CommandRegistry(builtin_commands())
    discovered, _ = _complete_menu_registry(frame, registry, ())
    assert discovered == [(identity, item)]
    manager = KeyboardManager(frame, store=store, registry=registry)
    manager.refresh()
    assert manager.bindings[identity].item is item
    assert manager.shortcut(identity) == 'Ctrl+Alt+9'
    assert manager.available(identity) and not manager.load_notice
    labels = capture_menu_labels(bar)
    for language, expected in (
            ('uk', 'Пошук за DOI/ISBN і джерела у відкритому доступі...'),
            ('en', 'DOI/ISBN lookup and open-access sources...')):
        apply_menu_language(bar, manager, labels, language)
        assert item.GetItemLabel() == expected + '\tCtrl+Alt+9'
        assert item.GetId() == 41 and manager.available(identity)
    assert store.path.read_bytes() == saved
