"""Synthetic native event routing; not a physical keyboard/UIA/NVDA test."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.ui.keyboard_settings import KeyboardManager
from carr_library.ui.job_control_state import JobControlState


class Item:
    def __init__(self, identity, submenu=None):
        self.identity = identity
        self.submenu = submenu
        self.enabled = True
        self.destroyed = False

    def GetId(self):
        if self.destroyed:
            raise RuntimeError('destroyed native item')
        return self.identity

    def IsEnabled(self):
        self.GetId()
        return self.enabled

    def IsSeparator(self): return False
    def GetSubMenu(self): return self.submenu


class Menu:
    def __init__(self, *items): self.items = list(items)
    def GetMenuItems(self): return self.items


class Bar:
    def __init__(self, *menus):
        self.menus = list(menus)
        self.enabled = dict.fromkeys(menus, True)

    def GetMenuCount(self): return len(self.menus)
    def GetMenu(self, index): return self.menus[index]
    def IsEnabledTop(self, index): return self.enabled[self.menus[index]]
    def EnableTop(self, index, enabled): self.enabled[self.menus[index]] = enabled


class Base:
    def __init__(self):
        self.handlers = {}
        self.bind_calls = []
        self.enabled = True
        self._closing = False

    def Bind(self, event, handler, source=None, id=-1, id2=-1):
        self.bind_calls.append((event, handler, source, id, id2))
        self.handlers[event, source.GetId() if source is not None else id] = handler
        return 'bound'

    def Unbind(self, event, id):
        return self.handlers.pop((event, id), None) is not None

    def GetMenuBar(self): return self.menu_bar
    def IsEnabled(self): return self.enabled


@pytest.fixture
def make_frame():
    import carr_library.ui
    source = Path(next(iter(carr_library.ui.__path__))) / 'desktop_app.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame')
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'Bind']
    cls.bases = [ast.Name(id='Base', ctx=ast.Load())]
    cls.keywords = []
    cls.body = methods or [ast.Pass()]
    wx = SimpleNamespace(ID_ANY=-1, EVT_MENU=object(), EVT_BUTTON=object(), MenuItem=Item)
    env = dict(__package__='carr_library.ui', Base=Base, wx=wx)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(source), 'exec'), env)
    return env['DesktopFrame'], wx


def fixture(make_frame, *, help_menu=False):
    cls, wx = make_frame
    frame = cls()
    leaf = Item(17)
    inner = Menu(leaf)
    parent = Item(18, inner)
    middle = Menu(parent)
    ancestor = Item(19, middle)
    top = Menu(ancestor)
    other = Menu(Item(21))
    frame.menu_bar = Bar(top, other)
    frame._canonical_menu_labels = ((top, '&Help' if help_menu else '&Library', ()),
                                    (other, '&Research', ()))
    manager = object.__new__(KeyboardManager)
    manager.frame = frame
    manager.bindings = {'target': SimpleNamespace(item=leaf)}
    events = []
    assert frame.Bind(wx.EVT_MENU, events.append, leaf) == 'bound'
    return SimpleNamespace(frame=frame, wx=wx, leaf=leaf, inner=inner, parent=parent,
                           middle=middle, ancestor=ancestor, top=top, other=other,
                           manager=manager, events=events)


def dispatch(case):
    event = object()
    case.frame.handlers[case.wx.EVT_MENU, 17](event)
    return event


@pytest.mark.parametrize('state,allowed', [
    ('live', True), ('reordered', True), ('top-disabled', False),
    ('ancestor-disabled', False), ('parent-disabled', False), ('leaf-disabled', False),
    ('detached-leaf', False), ('detached-top', False), ('same-id-replacement', False),
    ('duplicate-same-menu', False), ('duplicate-other-menu', False),
    ('duplicate-disabled-parent', False), ('destroyed', False),
    ('frame-disabled', False), ('closing', False), ('no-bar', False),
])
def test_direct_event_agrees_with_keyboard_admission(make_frame, state, allowed):
    c = fixture(make_frame)
    bar = c.frame.menu_bar
    if state == 'reordered': bar.menus.reverse()
    elif state == 'top-disabled': bar.enabled[c.top] = False
    elif state == 'ancestor-disabled': c.ancestor.enabled = False
    elif state == 'parent-disabled': c.parent.enabled = False
    elif state == 'leaf-disabled': c.leaf.enabled = False
    elif state == 'detached-leaf': c.inner.items.clear()
    elif state == 'detached-top': bar.menus.remove(c.top)
    elif state == 'same-id-replacement': c.inner.items[:] = [Item(17)]
    elif state == 'duplicate-same-menu': c.inner.items.append(Item(17))
    elif state == 'duplicate-other-menu': c.other.items.append(Item(17))
    elif state == 'duplicate-disabled-parent':
        duplicate_parent = Item(22, Menu(Item(17)))
        duplicate_parent.enabled = False
        c.other.items.append(duplicate_parent)
    elif state == 'destroyed': c.leaf.destroyed = True
    elif state == 'frame-disabled': c.frame.enabled = False
    elif state == 'closing': c.frame._closing = True
    elif state == 'no-bar': c.frame.menu_bar = None
    assert c.manager.available('target') is allowed
    event = dispatch(c)
    assert c.events == ([event] if allowed else [])


@pytest.mark.parametrize('help_menu', [True, False])
@pytest.mark.parametrize('keep_help', [True, False])
@pytest.mark.parametrize('initially_enabled', [True, False])
@pytest.mark.parametrize('edit', ['unchanged', 'force-enable', 'reorder', 'replace-bar', 'replace-top', 'new-top'])
def test_native_job_gate_respects_original_menu_ownership(make_frame, help_menu, keep_help, initially_enabled, edit):
    c = fixture(make_frame, help_menu=help_menu)
    bar = c.frame.menu_bar
    bar.enabled[c.top] = initially_enabled
    state = JobControlState(c.frame)
    c.frame._job_control_state = state
    state.lock(c.frame, keep_help=keep_help)
    if edit == 'force-enable':
        bar.enabled[c.top] = True
    elif edit == 'reorder':
        bar.menus.reverse()
    elif edit == 'replace-bar':
        c.frame.menu_bar = Bar(c.top, c.other)
    elif edit == 'replace-top':
        new = Menu(c.ancestor)
        bar.menus[0] = new
        bar.enabled[new] = True
    elif edit == 'new-top':
        c.top.items.clear()
        new = Menu(c.ancestor)
        bar.menus.append(new)
        bar.enabled[new] = True
    allowed = help_menu and keep_help and initially_enabled and edit in {'unchanged', 'force-enable', 'reorder'}
    assert c.manager.available('target') is allowed
    event = dispatch(c)
    assert c.events == ([event] if allowed else [])


@pytest.mark.parametrize('keep_help', [True, False])
@pytest.mark.parametrize('help_menu', [True, False])
def test_job_settlement_releases_direct_event_without_rebinding(make_frame, keep_help, help_menu):
    c = fixture(make_frame, help_menu=help_menu)
    state = JobControlState(c.frame)
    c.frame._job_control_state = state
    state.lock(c.frame, keep_help=keep_help)
    dispatch(c)
    c.events.clear()
    c.frame._job_control_state = None
    state.restore(c.frame)
    event = dispatch(c)
    assert c.events == [event] and c.manager.available('target')


def test_unbind_by_id_then_rebind_replacement_uses_new_identity(make_frame):
    c = fixture(make_frame)
    stale = c.frame.handlers[c.wx.EVT_MENU, 17]
    assert c.frame.Unbind(c.wx.EVT_MENU, id=17)
    replacement = Item(17)
    c.inner.items[:] = [replacement]
    new_calls = []
    c.frame.Bind(c.wx.EVT_MENU, new_calls.append, replacement)
    stale(object())
    event = dispatch(c)
    assert not c.events and new_calls == [event]


def test_non_menu_binding_and_id_only_binding_are_unchanged(make_frame):
    c = fixture(make_frame)
    button_callback = lambda event: event
    assert c.frame.Bind(c.wx.EVT_BUTTON, button_callback, Item(28)) == 'bound'
    assert c.frame.bind_calls[-1][1] is button_callback
    assert c.frame.Bind(c.wx.EVT_MENU, button_callback, id=29, id2=31) == 'bound'
    assert c.frame.bind_calls[-1] == (c.wx.EVT_MENU, button_callback, None, 29, 31)
    assert c.frame.Bind(c.wx.EVT_MENU, None, c.leaf) == 'bound'
    assert c.frame.bind_calls[-1][1] is None


def test_handler_exception_is_not_swallowed_by_admission(make_frame):
    c = fixture(make_frame)
    def broken(event):
        raise RuntimeError('service failure')
    c.frame.Bind(c.wx.EVT_MENU, broken, c.leaf)
    with pytest.raises(RuntimeError, match='service failure'):
        dispatch(c)
