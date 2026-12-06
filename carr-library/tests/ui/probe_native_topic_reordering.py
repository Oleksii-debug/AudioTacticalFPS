"""Explicit desktop probe: pytest tests/ui/probe_native_topic_reordering.py.

Requires Windows, wx and ownership of the native foreground window. A skipped probe is NOT_RUN, never native
keyboard, Windows, or NVDA acceptance evidence.
"""
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_topic_reordering import topics


def _press_owned(wx, frame, expected, simulator, key, modifiers=0, *, foreground=None):
    """Never inject a key into another Windows foreground window."""
    if foreground is None:
        import ctypes
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p
    if foreground() != frame.GetHandle():
        pytest.skip('Native topic probe does not own Windows foreground focus.')
    focused = wx.Window.FindFocus()
    assert focused is expected and wx.GetTopLevelParent(focused) is frame
    assert simulator.Char(key, modifiers)


@pytest.mark.parametrize('handle, own_focus, own_parent, outcome', [
    (17, True, True, 'sent'),
    (0, True, True, 'skip'),
    (18, True, True, 'skip'),
    (17, False, True, 'fail'),
    (17, True, False, 'fail'),
])
def test_owned_key_dispatch(handle, own_focus, own_parent, outcome):
    frame = SimpleNamespace(GetHandle=lambda: 17)
    expected = object()
    focused = expected if own_focus else object()
    wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: focused),
                         GetTopLevelParent=lambda _: frame if own_parent else object())
    simulator = Mock()
    simulator.Char.return_value = True
    kwargs = {'foreground': lambda: handle}
    if outcome == 'skip':
        with pytest.raises(pytest.skip.Exception):
            _press_owned(wx, frame, expected, simulator, 9, 4, **kwargs)
    elif outcome == 'fail':
        with pytest.raises(AssertionError):
            _press_owned(wx, frame, expected, simulator, 9, 4, **kwargs)
    else:
        _press_owned(wx, frame, expected, simulator, 9, 4, **kwargs)
        simulator.Char.assert_called_once_with(9, 4)
        return
    simulator.Char.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_buttons_support_space_and_restore_tree_focus(topics, language):
    if os.name != 'nt':
        pytest.skip('Native topic keyboard check requires Windows foreground ownership.')
    wx = pytest.importorskip('wx', reason='Native wx check requires the desktop runtime.')
    from carr_library.ui.topic_panel import TopicPanel

    app = wx.App.Get() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic topic reordering', size=(700, 900))
    frame.ui_language = language
    current = TopicPanel(frame, 'a', topics.transaction)
    sizer = wx.BoxSizer(wx.VERTICAL)
    sizer.Add(current, 1, wx.EXPAND)
    frame.SetSizer(sizer)
    frame.Show()
    trace, errors, timers = [], [], []
    completed = False
    refresh = current._topic_buttons[-1][0]

    def observe(event):
        source = event.GetEventObject()
        trace.append((event.GetEventType(),
                      source.GetName() if isinstance(source, wx.Window) else None,
                      event.GetKeyCode() if isinstance(event, wx.KeyEvent) else None))
        event.Skip()

    for control in (refresh, current.status, current.tree):
        control.Bind(wx.EVT_CHAR_HOOK, observe)
        control.Bind(wx.EVT_KEY_DOWN, observe)
        control.Bind(wx.EVT_SET_FOCUS, observe)

    def exercise():
        # A real event loop, not wx.Yield() without an active MainLoop.
        assert current.status.AcceptsFocusFromKeyboard()
        assert current.status.GetName() == ('Стан операцій із темами' if language == 'uk'
                                            else 'Topic operation status')
        assert not current.status.IsEditable() and current.status.IsShownOnScreen()
        current.status.SetFocus()
        yield
        assert wx.Window.FindFocus() is current.status, 'Direct native status focus failed'
        refresh.SetFocus()
        yield
        simulator = wx.UIActionSimulator()
        _press_owned(wx, frame, refresh, simulator, wx.WXK_TAB)
        yield
        focused = wx.Window.FindFocus()
        assert focused is current.status, (
            f'Tab from Refresh reached {focused.GetName() if focused else None!r}; events={trace!r}')
        _press_owned(wx, frame, current.status, simulator, wx.WXK_TAB, wx.MOD_SHIFT)
        yield
        assert wx.Window.FindFocus() is refresh, trace
        current.tree.SelectItem(current.items['root-b'])
        up = 'Перемістити вибрану тему вгору' if language == 'uk' else 'Move selected topic up'
        down = 'Перемістити вибрану тему вниз' if language == 'uk' else 'Move selected topic down'
        for label, order in [
            (up, ('root-b', 'root-a', 'root-c')),
            (down, ('root-a', 'root-b', 'root-c')),
        ]:
            button = wx.FindWindowByLabel(label, current)
            assert isinstance(button, wx.Button) and button.AcceptsFocusFromKeyboard()
            button.SetFocus()
            yield
            _press_owned(wx, frame, button, simulator, wx.WXK_SPACE)
            yield
            assert topics.order() == order
            assert current._selected() == 'root-b'
            assert wx.Window.FindFocus() is current.tree
        current.name.SetValue('Uncommitted {draft} Україна')
        current.destination.SetSelection(2)
        root = current.tree.GetRootItem()
        items = dict(current.items)
        frame.ui_language = 'uk' if language == 'en' else 'en'
        current.apply_topic_language()
        yield
        assert wx.Window.FindFocus() is current.tree
        assert current._selected() == 'root-b' and current.items == items
        assert current.tree.GetRootItem() == root
        assert current.tree.GetItemText(root) == ('Теми та розділи' if language == 'en'
                                                  else 'Topics and sections')
        assert current.destination.GetSelection() == 2
        assert current.name.GetValue() == 'Uncommitted {draft} Україна'
        assert current.status.GetValue() == ('Тему переміщено вниз.' if language == 'en'
                                             else 'Topic moved down.')

    steps = exercise()

    def advance():
        nonlocal completed
        try:
            next(steps)
        except StopIteration:
            completed = True
            app.ExitMainLoop()
        except BaseException:
            errors.append(sys.exc_info())
            app.ExitMainLoop()
        else:
            timers.append(wx.CallLater(200, advance))

    def timed_out():
        if not completed:
            errors.append((AssertionError, AssertionError(f'Native event loop timed out; events={trace!r}'), None))
            app.ExitMainLoop()

    timers.append(wx.CallLater(200, advance))
    timers.append(wx.CallLater(15000, timed_out))
    try:
        app.MainLoop()
        if errors:
            _, error, tb = errors[0]
            raise error.with_traceback(tb)
        assert completed, trace
    finally:
        for timer in timers:
            timer.Stop()
        steps.close()
        frame.Destroy()
        app.ProcessPendingEvents()

