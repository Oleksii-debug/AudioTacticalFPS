"""Dynamic native-menu locale admission; synthetic wrappers, no wx runtime."""
from types import SimpleNamespace as NS

import pytest
from carr_library.ui.menu_localization import capture_menu_labels, _ACTION_UK, _MENU_UK
from tests.ui.probe_paged_search_panel import load_class


# Exercise the selected package's complete class without loading native wx.
DesktopFrame = load_class('desktop_app.py', 'DesktopFrame', {
    'WorkspaceFrame': object, '__name__': __name__, '__package__': 'carr_library.ui',
})


class Item:
    def __init__(self, ident, caption, submenu=None):
        self.ident, self.caption, self.submenu = ident, caption, submenu
        self.dead = False
        self.writes = []

    def __eq__(self, other):
        if self.dead or getattr(other, 'dead', False):
            raise RuntimeError('destroyed wrapper')
        return self is other

    def GetId(self):
        if self.dead:
            raise RuntimeError('destroyed wrapper')
        return self.ident

    def GetItemLabel(self):
        if self.dead:
            raise RuntimeError('destroyed wrapper')
        return self.caption

    def SetItemLabel(self, caption):
        if self.dead:
            raise RuntimeError('destroyed wrapper')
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


def frame(bar, bindings=None):
    owner = NS(menu_bar=bar, keyboard_commands=NS(bindings=bindings or {}),
               _canonical_menu_labels=capture_menu_labels(bar), ui_language='en',
               apply_workspace_language=lambda: None, SetTitle=lambda title: None,
               cancel_button=NS(SetLabel=lambda label: None, SetName=lambda label: None))
    owner.change = lambda language: DesktopFrame.set_interface_language(owner, language)
    return owner


@pytest.mark.parametrize('initial', ['en', 'uk'])
@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('reorder', [False, True])
def test_new_registered_item_round_trips_without_recapturing_old_locale(initial, nested, reorder):
    original = Item(17, 'New library\tCtrl+Alt+9')
    library = Menu(original)
    bar = Bar(['&Library', library])
    owner = frame(bar)
    owner.change(initial)
    added = Item(18, 'Research Search Center...\tCtrl+Alt+F')
    destination = Menu(Item(19, 'Nested', Menu(added))) if nested else Menu(added)
    bar.entries.append(['&Research', destination])
    owner.keyboard_commands.bindings['research.search_center'] = NS(item=added, caption='Research Search Center...')
    if reorder:
        bar.entries.reverse()
    for language in ('uk', 'en', 'uk', 'en'):
        owner.change(language)
        expected = 'Центр пошуку для досліджень...' if language == 'uk' else 'Research Search Center...'
        assert added.caption == expected + '\tCtrl+Alt+F'
        assert owner.keyboard_commands.bindings['research.search_center'].caption == expected
        assert original.caption == ('Нова бібліотека' if language == 'uk' else 'New library') + '\tCtrl+Alt+9'
        assert next(title for title, menu in bar.entries if menu is destination) == ('Дослідження (&R)' if language == 'uk' else '&Research')


@pytest.mark.parametrize('destroyed', [False, True])
@pytest.mark.parametrize('reuse_id', [False, True])
def test_replacement_gets_its_own_canonical_label_and_old_wrapper_is_pruned(destroyed, reuse_id):
    original = Item(17, 'New library')
    menu = Menu(original)
    owner = frame(Bar(['&Library', menu]))
    owner.change('uk')
    before = len(original.writes)
    replacement = Item(17 if reuse_id else 18, 'Import books\tCtrl+Alt+8')
    menu.items[:] = [replacement]
    original.dead = destroyed
    owner.change('uk')
    assert replacement.caption == 'Імпортувати книжки\tCtrl+Alt+8'
    owner.change('en')
    assert replacement.caption == 'Import books\tCtrl+Alt+8'
    assert len(original.writes) == before
    assert all(item is not original for _, _, entries in owner._canonical_menu_labels for item, _, _ in entries)


def test_new_unknown_caption_is_preserved_including_literal_ampersand():
    owner = frame(Bar())
    owner.change('uk')
    item = Item(10, 'R&&D &custom\tCtrl+Alt+7')
    owner.menu_bar.entries.append(['R&&D', Menu(item)])
    for language in ('uk', 'en', 'uk'):
        owner.change(language)
        assert item.caption == 'R&&D &custom\tCtrl+Alt+7'
        assert owner.menu_bar.GetMenuLabel(0) == 'R&&D'
    assert not item.writes


def test_invalid_language_does_not_admit_or_mutate_new_controls():
    owner = frame(Bar())
    before = owner._canonical_menu_labels
    item = Item(10, 'New library')
    owner.menu_bar.entries.append(['&Library', Menu(item)])
    with pytest.raises(ValueError):
        owner.change('invalid')
    assert owner._canonical_menu_labels is before
    assert owner.ui_language == 'en' and not item.writes


def test_moving_live_item_and_changing_shortcut_preserves_original():
    item = Item(12, 'New library\tCtrl+N')
    old_menu = Menu(item)
    owner = frame(Bar(['&Library', old_menu]))
    owner.change('uk')
    item.caption = 'Нова бібліотека\tCtrl+Alt+9'
    old_menu.items.clear()
    owner.menu_bar.entries[:] = [['&Research', Menu(item)]]
    owner.change('en')
    assert item.caption == 'New library\tCtrl+Alt+9'
    assert all(menu is not old_menu for menu, _, _ in owner._canonical_menu_labels)


@pytest.mark.parametrize('caption,translated', sorted(_ACTION_UK.items()))
@pytest.mark.parametrize('shortcut', ['', '\tCtrl+Alt+9'])
def test_each_canonical_action_can_be_admitted_after_initial_uk_switch(caption, translated, shortcut):
    owner = frame(Bar())
    owner.change('uk')
    # Keys with ampersands are literal menu caption text, not native mnemonics.
    raw = caption.replace('&', '&&')
    item = Item(11, raw + shortcut)
    owner.menu_bar.entries.append(['&Library', Menu(item)])
    owner.change('uk')
    assert item.caption == translated + shortcut
    owner.change('en')
    assert item.caption == raw + shortcut


@pytest.mark.parametrize('caption,translated', sorted(_MENU_UK.items()))
def test_each_canonical_top_menu_can_be_admitted_after_initial_uk_switch(caption, translated):
    owner = frame(Bar())
    owner.change('uk')
    raw = '&' + caption
    owner.menu_bar.entries.append([raw, Menu()])
    owner.change('uk')
    assert owner.menu_bar.GetMenuLabel(0) == translated
    owner.change('en')
    assert owner.menu_bar.GetMenuLabel(0) == raw


def test_conflicting_previous_provenance_stays_ambiguous_across_refreshes():
    item = Item(17, 'New library')
    menu = Menu(item)
    owner = frame(Bar(['&Library', menu]))
    owner._canonical_menu_labels += ((menu, '&Research', ((item, 17, 'Import books'),)),)
    for language in ('uk', 'en', 'uk'):
        owner.change(language)
        assert item.caption == 'New library'
        assert owner.menu_bar.GetMenuLabel(0) == '&Library'
        assert not item.writes
