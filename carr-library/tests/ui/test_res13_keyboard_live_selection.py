"""Identity admission and invalid native selection handling in keyboard settings."""
import sys
from types import SimpleNamespace
import pytest
from carr_library.ui import keyboard_settings as ks


class Item:
    def __init__(self, number, *, destroyed=False, submenu=None):
        self.number, self.destroyed, self.submenu = number, destroyed, submenu
    def GetId(self):
        if self.destroyed: raise RuntimeError('destroyed wrapper')
        return self.number
    def GetSubMenu(self): return self.submenu
    def IsSeparator(self): return False


def menu(*items):
    return SimpleNamespace(GetMenuItems=lambda: items)


def manager(*menus):
    m = object.__new__(ks.KeyboardManager)
    bar = SimpleNamespace(GetMenuCount=lambda: len(menus), GetMenu=lambda i: menus[i])
    m.frame = SimpleNamespace(GetMenuBar=lambda: bar)
    return m


@pytest.mark.parametrize('position', [0, 1, 2])
@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('kind', ['live', 'stale_same_id', 'duplicate', 'duplicate_same_item', 'missing', 'destroyed'])
def test_registration_requires_unique_live_native_item(position, nested, kind):
    target = Item(17, destroyed=kind == 'destroyed')
    live = Item(17) if kind in ('stale_same_id', 'destroyed') else target
    leaf = Item(19) if kind == 'missing' else live
    menus = [menu(Item(30+i)) for i in range(3)]
    menus[position] = menu(Item(99, submenu=menu(leaf))) if nested else menu(leaf)
    if kind in ('duplicate', 'duplicate_same_item'):
        menus[(position+1)%3] = menu(live if kind == 'duplicate_same_item' else Item(17))
    m = manager(*menus)
    if kind == 'live':
        assert m._top_index(target) == position
    else:
        with pytest.raises(ValueError): m._top_index(target)


@pytest.mark.parametrize('kind', ['removed', 'replaced', 'destroyed', 'live', 'unavailable'])
def test_invocation_does_not_reread_replaced_binding(monkeypatch, kind):
    m = manager()
    old, new = Item(17), Item(42)
    binding = SimpleNamespace(item=old)
    m.bindings = {'command': binding}
    events = []
    def available(command):
        if kind == 'removed': m.bindings.clear()
        if kind == 'replaced': m.bindings[command] = SimpleNamespace(item=new)
        if kind == 'destroyed': old.destroyed = True
        return kind != 'unavailable'
    m.available = available
    class Event:
        def __init__(self, event_type, identifier): self.identifier = identifier
        def SetEventObject(self, frame): self.frame = frame
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(CommandEvent=Event, EVT_MENU=SimpleNamespace(typeId=83)))
    m.frame.GetEventHandler = lambda: SimpleNamespace(ProcessEvent=lambda event: events.append(event.identifier) or True)
    assert m.invoke('command') == (kind == 'live')
    assert events == ([17] if kind == 'live' else [])


class Control:
    def __init__(self, index=-1, value=''):
        self.index, self.value, self.enabled, self.rows = index, value, True, []
    def GetSelection(self): return self.index
    def SetSelection(self, i): self.index = i
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value
    def Set(self, rows): self.rows, self.index = rows, -1
    def Enable(self): self.enabled = True
    def Disable(self): self.enabled = False


def dialog(context=0, command=0, *, empty=False):
    d = object.__new__(ks.KeyboardSettingsDialog)
    d.language, d.tr = 'en', lambda x: x
    d.contexts = ['main', 'reader']
    d.context, d.commands = Control(context), Control(command)
    d.search, d.shortcut = Control(value=''), Control(value='Ctrl+J')
    d.rows = [] if empty else [SimpleNamespace(command_id='main.one'), SimpleNamespace(command_id='main.two')]
    d.draft = {'main.one': 'Ctrl+A'}
    d.applied, d.messages, d.ended = [], [], []
    d.original_store = object()
    registry = SimpleNamespace(commands=lambda c: [SimpleNamespace(command_id=c+'.one', label=c+'.one'), SimpleNamespace(command_id=c+'.two', label=c+'.two')],
                               shortcut=lambda cid, draft: draft.get(cid, ''))
    d.manager = SimpleNamespace(store=d.original_store, registry=registry, validate=lambda value: value,
                                apply_overrides=lambda value: d.applied.append(dict(value)), overrides={})
    d.original_overrides = dict(d.manager.overrides)
    d._message = d.messages.append
    d.dialog = SimpleNamespace(EndModal=d.ended.append,
                               IsModal=lambda: True, IsShown=lambda: True)
    d.wx = SimpleNamespace(ID_OK=1)
    return d


INVALID = [-1, -2, 2, 99, None, False, 1.0, '0']


@pytest.mark.parametrize('context', INVALID)
@pytest.mark.parametrize('command', [0, -1])
def test_invalid_context_clears_rows_and_disables_shortcut(context, command):
    d = dialog(context, command)
    original = dict(d.draft)
    d.rebuild()
    assert d.rows == [] and d.commands.rows == [] and not d.shortcut.enabled
    assert d.draft == original


@pytest.mark.parametrize('index', INVALID)
def test_invalid_command_does_not_read_another_row(index):
    d = dialog(command=index)
    with pytest.raises(ValueError): d._selected()
    d.selected()
    assert not d.shortcut.enabled and d.shortcut.value == ''


@pytest.mark.parametrize('context', INVALID)
@pytest.mark.parametrize('empty', [False, True])
def test_save_rejects_missing_or_invalid_context(context, empty):
    d = dialog(context, empty=empty)
    d.save()
    assert not d.applied and not d.ended and d.messages
    assert d.draft == {'main.one': 'Ctrl+A'}


@pytest.mark.parametrize('command', INVALID)
def test_save_rejects_invalid_selection_when_rows_exist(command):
    d = dialog(command=command)
    d.save()
    assert not d.applied and not d.ended and d.messages
    assert d.draft == {'main.one': 'Ctrl+A'}


@pytest.mark.parametrize('context', [0, 1])
@pytest.mark.parametrize('command', [0, 1])
def test_valid_context_rebuild_preserves_selected_semantic_command(context, command):
    d = dialog(context, command)
    d.rebuild()
    assert [r.command_id for r in d.rows] == [d.contexts[context]+'.one', d.contexts[context]+'.two']
    assert d.commands.index == (command if context == 0 else 0)
    assert d.shortcut.enabled


def test_empty_filtered_list_can_save_existing_draft():
    d = dialog(empty=True, command=-1)
    d.save()
    assert d.applied == [{'main.one': 'Ctrl+A'}] and d.ended == [1]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('method', ['rebuild', 'selected'])
def test_cancelled_modal_ignores_queued_selection_events(language, method):
    from unittest.mock import Mock
    d = dialog()
    d.language = language
    d.commands, d.shortcut, d.context, d.search = (Mock() for _ in range(4))
    d.commands.GetSelection.return_value = 0
    d.context.GetSelection.return_value = 0
    d.search.GetValue.return_value = ''
    d.dialog = Mock()
    original_rows = tuple(d.rows)
    original_draft = dict(d.draft)

    def modal():
        # Windows can deliver pending events after Cancel hides the window
        # but before ShowModal has unwound to its finally block.
        d.dialog.IsModal.return_value = True
        d.dialog.IsShown.return_value = False
        assert not getattr(d, '_settled', False)
        getattr(d, method)()
        return 0

    d.dialog.ShowModal.side_effect = modal
    assert not d.show()
    assert tuple(d.rows) == original_rows and d.draft == original_draft
    for control in (d.commands, d.shortcut, d.context, d.search):
        assert not control.mock_calls
    assert not d.applied and not d.ended
    d.dialog.Destroy.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['construction', 'visible'])
def test_selection_events_remain_available_before_and_during_live_modal(language, stage):
    from unittest.mock import Mock
    d = dialog()
    d.language = language
    d.dialog = Mock()
    d.dialog.IsModal.return_value = False
    d.dialog.IsShown.return_value = False

    def modal():
        d.dialog.IsModal.return_value = True
        d.dialog.IsShown.return_value = True
        d.rebuild()
        return 0

    if stage == 'construction':
        d.rebuild()
        d.dialog.Destroy.assert_not_called()
    else:
        d.dialog.ShowModal.side_effect = modal
        assert not d.show()
        d.dialog.Destroy.assert_called_once()
    assert d.commands.index == 0
    assert d.shortcut.enabled and d.shortcut.value == 'Ctrl+A'
    assert not d.applied and not d.ended
