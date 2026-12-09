"""Localization against changed native menu graphs (synthetic controls only)."""
from types import SimpleNamespace as NS

import pytest
from carr_library.ui.menu_localization import apply_menu_language, capture_menu_labels


class Item:
    def __init__(self, ident, caption, submenu=None):
        self.ident, self.caption, self.submenu = ident, caption, submenu
        self.dead = False
        self.writes = []

    def GetId(self):
        if self.dead:
            raise RuntimeError('destroyed item')
        return self.ident

    def GetItemLabel(self):
        if self.dead:
            raise RuntimeError('destroyed item')
        return self.caption

    def SetItemLabel(self, caption):
        if self.dead:
            raise RuntimeError('destroyed item')
        self.writes.append(caption)
        self.caption = caption

    def IsSeparator(self): return False
    def GetSubMenu(self): return self.submenu


class Menu:
    def __init__(self, *items): self.items = list(items)
    def GetMenuItems(self): return tuple(self.items)


class Bar:
    def __init__(self, *entries): self.entries = list(entries)
    def GetMenuCount(self): return len(self.entries)
    def GetMenu(self, index): return self.entries[index][1]
    def GetMenuLabel(self, index): return self.entries[index][0]
    def SetMenuLabel(self, index, label): self.entries[index][0] = label


def scenario():
    book = Item(17, 'New library\tCtrl+Alt+9')
    research = Item(18, 'Research Search Center...\tCtrl+Alt+F')
    library_menu, research_menu = Menu(book), Menu(research)
    bar = Bar(['&Library', library_menu], ['&Research', research_menu])
    keyboard = NS(bindings={'library.new': NS(item=book, caption='New library'),
                            'research.search_center': NS(item=research, caption='Research Search Center...')})
    return bar, keyboard, book, research, library_menu, research_menu, capture_menu_labels(bar)


def test_reordering_top_menus_preserves_each_native_identity():
    bar, keyboard, book, research, _, _, labels = scenario()
    bar.entries.reverse()
    for language, titles in [('uk', ['Дослідження (&R)', 'Бібліотека (&L)']),
                             ('en', ['&Research', '&Library']),
                             ('uk', ['Дослідження (&R)', 'Бібліотека (&L)'])]:
        apply_menu_language(bar, keyboard, labels, language)
        assert [x[0] for x in bar.entries] == titles
        assert book.GetItemLabel().endswith('\tCtrl+Alt+9')
        assert research.GetItemLabel().endswith('\tCtrl+Alt+F')
    assert keyboard.bindings['library.new'].caption == 'Нова бібліотека'


@pytest.mark.parametrize('destroyed', [False, True])
def test_removed_top_menu_is_not_touched(destroyed):
    bar, keyboard, book, research, _, _, labels = scenario()
    bar.entries.pop(0)
    book.dead = destroyed
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert bar.GetMenuLabel(0) == 'Дослідження (&R)'
    assert not book.writes
    assert research.GetItemLabel().endswith('\tCtrl+Alt+F')


@pytest.mark.parametrize('destroyed', [False, True])
def test_reused_id_does_not_translate_replacement_or_its_binding(destroyed):
    bar, keyboard, book, _, library_menu, _, labels = scenario()
    replacement = Item(17, 'Unrelated action\tCtrl+Alt+8')
    library_menu.items[:] = [replacement]
    keyboard.bindings['replacement'] = NS(item=replacement, caption='Unrelated action')
    book.dead = destroyed
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert not book.writes and not replacement.writes
    assert replacement.GetItemLabel() == 'Unrelated action\tCtrl+Alt+8'
    assert keyboard.bindings['replacement'].caption == 'Unrelated action'


def test_new_menu_keeps_its_title_and_uncaptured_items():
    bar, keyboard, book, _, _, _, labels = scenario()
    new = Item(100, 'Unknown custom action\tCtrl+Alt+7')
    bar.entries.insert(0, ['&Custom', Menu(new)])
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert bar.GetMenuLabel(0) == '&Custom'
    assert bar.GetMenuLabel(1) == 'Бібліотека (&L)'
    assert new.GetItemLabel() == 'Unknown custom action\tCtrl+Alt+7' and not new.writes
    assert book.GetItemLabel() == 'Нова бібліотека\tCtrl+Alt+9'


def test_moving_a_captured_item_to_new_menu_preserves_its_canonical_caption():
    bar, keyboard, book, _, library_menu, _, labels = scenario()
    library_menu.items.clear()
    bar.entries.append(['&Custom', Menu(book)])
    for language, expected in [('uk', 'Нова бібліотека'), ('en', 'New library')]:
        apply_menu_language(bar, keyboard, labels, language)
        assert book.GetItemLabel() == expected + '\tCtrl+Alt+9'
        assert bar.GetMenuLabel(2) == '&Custom'
        assert keyboard.bindings['library.new'].caption == expected


def test_duplicate_numeric_id_updates_only_matching_binding():
    bar, keyboard, book, research, _, _, _ = scenario()
    research.ident = book.ident
    labels = capture_menu_labels(bar)
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert keyboard.bindings['library.new'].caption == 'Нова бібліотека'
    assert keyboard.bindings['research.search_center'].caption == 'Центр пошуку для досліджень...'
    assert keyboard.bindings['research.search_center'].caption == research.GetItemLabel().split('\t')[0]


def test_removed_nested_item_does_not_mutate_stale_wrapper():
    book = Item(17, 'New library\tCtrl+N')
    sub = Menu(book)
    parent = Item(18, 'Nested', sub)
    bar = Bar(['&Library', Menu(parent)])
    keyboard = NS(bindings={'library.new': NS(item=book, caption='New library')})
    labels = capture_menu_labels(bar)
    sub.items.clear()
    book.dead = True
    apply_menu_language(bar, keyboard, labels, 'uk')
    assert not book.writes
    assert bar.GetMenuLabel(0) == 'Бібліотека (&L)'


def test_invalid_language_rejected_without_writes():
    bar, keyboard, book, research, _, _, labels = scenario()
    with pytest.raises(ValueError):
        apply_menu_language(bar, keyboard, labels, 'xx')
    assert not book.writes and not research.writes
    assert [x[0] for x in bar.entries] == ['&Library', '&Research']
