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
    ('DOI or ISBN lookup and open-access sources...', 'Пошук за DOI або ISBN і джерела у відкритому доступі...'),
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

    item.SetItemLabel('DOI or ISBN lookup and open-access sources...')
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
            ('uk', 'Пошук за DOI або ISBN і джерела у відкритому доступі...'),
            ('en', 'DOI or ISBN lookup and open-access sources...')):
        apply_menu_language(bar, manager, labels, language)
        assert item.GetItemLabel() == expected + '\tCtrl+Alt+9'
        assert item.GetId() == 41 and manager.available(identity)
    assert store.path.read_bytes() == saved


@pytest.mark.parametrize('format', ['keybindings', 'canonical'])
@pytest.mark.parametrize('live_command', [True, False])
def test_historical_lookup_path_migrates_only_to_the_exact_live_registered_command(
        tmp_path, monkeypatch, format, live_command):
    import json
    from hashlib import sha256
    from carr_library.keybindings import Command, KeybindingStore
    from carr_library.keyboard_preferences import KeymapStore
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    from carr_library.ui.command_registry import CommandRegistry
    from carr_library.ui.keyboard_settings import _complete_menu_registry, migrate_legacy_keymap

    old_path = 'Academic/DOI lookup and open-access sources'
    identity = 'menu.' + sha256(old_path.encode('utf-8')).hexdigest()[:24]
    caption = 'DOI or ISBN lookup and open-access sources...' if live_command else 'Unrelated native command'
    item = Item(41, caption)
    bar = Bar([['&Academic', Menu(item), True]])
    frame = NS(_closing=False, IsEnabled=lambda: True, GetMenuBar=lambda: bar)
    registry = CommandRegistry(builtin_commands())
    discovered, aliases = _complete_menu_registry(frame, registry, ())
    if live_command:
        assert discovered == [(identity, item)] and aliases[old_path] == identity
    else:
        assert old_path not in aliases
    store = KeymapStore(tmp_path / 'keyboard-shortcuts.json')
    manager = KeyboardManager(frame, store=store, registry=registry)
    manager.refresh()
    monkeypatch.setattr('carr_library.ui.keyboard_settings.accelerator_tuple',
                        lambda key, identifier: (0, 0, identifier))
    if format == 'keybindings':
        older = KeybindingStore(tmp_path)
        older.save((Command(old_path, 'Old DOI lookup', ''),), {old_path: 'Ctrl+Alt+9'})
        original_path = older.path
    else:
        original_path = tmp_path / 'state/ui/shortcuts.json'
        original_path.parent.mkdir(parents=True)
        original_path.write_text(json.dumps({'schema': 1,
            'overrides': {old_path.casefold(): 'Ctrl+Alt+9'},
            'originals': {old_path.casefold(): ''}}) + '\n', encoding='utf-8')
    original_bytes = original_path.read_bytes()
    assert migrate_legacy_keymap(manager, aliases) is live_command
    assert original_path.read_bytes() == original_bytes
    if live_command:
        assert manager.overrides == {identity: 'Ctrl+Alt+9'}
        assert store.load() == {identity: 'Ctrl+Alt+9'}
        assert item.GetItemLabel() == caption + '\tCtrl+Alt+9'
        assert manager.available(identity)
        assert not migrate_legacy_keymap(manager, aliases)
        assert original_path.read_bytes() == original_bytes
    else:
        assert manager.overrides == {} and not store.path.exists()
        assert item.GetItemLabel() == caption


@pytest.mark.parametrize('problem', ['changed_original', 'duplicate_alias'])
def test_historical_lookup_alias_keeps_original_default_and_unique_target_requirements(
        tmp_path, monkeypatch, problem):
    import json
    from carr_library.keyboard_preferences import KeymapStore
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    from carr_library.ui.command_registry import CommandRegistry
    from carr_library.ui.keyboard_settings import _complete_menu_registry, migrate_legacy_keymap

    item = Item(41, 'DOI or ISBN lookup and open-access sources...')
    bar = Bar([['&Academic', Menu(item), True]])
    frame = NS(_closing=False, IsEnabled=lambda: True, GetMenuBar=lambda: bar)
    registry = CommandRegistry(builtin_commands())
    _, aliases = _complete_menu_registry(frame, registry, ())
    manager = KeyboardManager(frame, store=KeymapStore(tmp_path / 'keyboard-shortcuts.json'),
                              registry=registry)
    manager.refresh()
    monkeypatch.setattr('carr_library.ui.keyboard_settings.accelerator_tuple',
                        lambda key, identifier: (0, 0, identifier))
    old = 'academic/doi lookup and open-access sources'
    overrides, originals = {old: 'Ctrl+Alt+9'}, {old: ''}
    if problem == 'changed_original':
        originals[old] = 'Ctrl+J'
    else:
        new = 'academic/doi or isbn lookup and open-access sources'
        overrides[new], originals[new] = 'Ctrl+Alt+8', ''
    path = tmp_path / 'state/ui/shortcuts.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'schema': 1, 'overrides': overrides, 'originals': originals}) + '\n',
                    encoding='utf-8')
    before = path.read_bytes()
    assert not migrate_legacy_keymap(manager, aliases)
    assert path.read_bytes() == before and not manager.store.path.exists()
    assert manager.overrides == {} and item.GetItemLabel() == 'DOI or ISBN lookup and open-access sources...'
