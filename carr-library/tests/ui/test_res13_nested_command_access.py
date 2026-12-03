"""Synthetic menu hierarchy and command dispatch; not native Windows evidence."""
import sys
from types import SimpleNamespace

import pytest
from carr_library.ui.keyboard_settings import KeyboardManager


class Item:
    def __init__(self, ident, children=None):
        self.ident = ident
        self.enabled = True
        self.children = None if children is None else Menu(children)

    def GetId(self): return self.ident
    def IsEnabled(self): return self.enabled
    def IsSeparator(self): return False
    def GetSubMenu(self): return self.children


class Menu:
    def __init__(self, items): self.items = items
    def GetMenuItems(self): return tuple(self.items)


class Bar:
    def __init__(self, entries): self.entries = entries
    def GetMenuCount(self): return len(self.entries)
    def GetMenu(self, index): return self.entries[index][0]
    def IsEnabledTop(self, index): return self.entries[index][1]


class Event:
    def __init__(self, kind, ident): self.kind, self.ident = kind, ident
    def SetEventObject(self, frame): self.frame = frame


@pytest.fixture
def scenario(monkeypatch):
    leaf = Item(17)
    inner = Item(18, [leaf])
    outer = Item(19, [inner])
    bar = Bar([(Menu([outer]), True)])
    events = []
    frame = SimpleNamespace(_closing=False, enabled=True, bar=bar)
    frame.IsEnabled = lambda: frame.enabled
    frame.GetMenuBar = lambda: frame.bar
    frame.GetEventHandler = lambda: SimpleNamespace(
        ProcessEvent=lambda event: events.append(event) or True)
    manager = object.__new__(KeyboardManager)
    manager.frame = frame
    manager.bindings = {'test.action': SimpleNamespace(item=leaf, top_index=0)}
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(
        CommandEvent=Event, EVT_MENU=SimpleNamespace(typeId=3)))
    return SimpleNamespace(manager=manager, leaf=leaf, inner=inner,
                           outer=outer, frame=frame, bar=bar, events=events)


@pytest.mark.parametrize('case,expected', [
    ('enabled', True), ('leaf-disabled', False), ('inner-disabled', False),
    ('outer-disabled', False), ('top-disabled', False), ('frame-disabled', False),
    ('closing', False), ('detached', False), ('missing-bar', False),
    ('reordered-enabled', True), ('reordered-disabled', False),
    ('duplicate-id', False), ('recycled-id', False), ('destroyed', False),
    ('reenabled', True),
])
def test_current_menu_path_controls_dispatch(scenario, case, expected):
    s = scenario
    if case == 'leaf-disabled': s.leaf.enabled = False
    elif case == 'inner-disabled': s.inner.enabled = False
    elif case == 'outer-disabled': s.outer.enabled = False
    elif case == 'top-disabled': s.bar.entries[0] = (s.bar.entries[0][0], False)
    elif case == 'frame-disabled': s.frame.enabled = False
    elif case == 'closing': s.frame._closing = True
    elif case == 'detached': s.inner.children.items.clear()
    elif case == 'missing-bar': s.frame.bar = None
    elif case == 'reordered-enabled': s.bar.entries.insert(0, (Menu([]), False))
    elif case == 'reordered-disabled':
        s.bar.entries[0] = (s.bar.entries[0][0], False)
        s.bar.entries.insert(0, (Menu([]), True))
    elif case == 'duplicate-id': s.outer.children.items.append(Item(17))
    elif case == 'recycled-id': s.inner.children.items[:] = [Item(17)]
    elif case == 'destroyed':
        def destroyed(): raise RuntimeError('deleted native item')
        s.leaf.IsEnabled = destroyed
    elif case == 'reenabled':
        s.inner.enabled = False
        # Observe live ancestor state on the same binding, without refresh.
        assert not s.manager.available('test.action')
        s.inner.enabled = True
    assert s.manager.available('test.action') is expected
    assert s.manager.invoke('test.action') is expected
    assert len(s.events) == int(expected)
    if expected:
        assert s.events[0].ident == 17
        assert s.events[0].frame is s.frame
