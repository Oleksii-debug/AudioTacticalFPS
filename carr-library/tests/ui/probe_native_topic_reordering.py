"""Explicit desktop probe: pytest tests/ui/probe_native_topic_reordering.py.

Requires wx and an active display. A skipped probe is NOT_RUN, never native
keyboard, Windows, or NVDA acceptance evidence.
"""
import os
import time

import pytest

from test_topic_reordering import topics


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_buttons_support_space_and_restore_tree_focus(topics, language):
    if os.name != 'nt' and not os.environ.get('DISPLAY'):
        pytest.skip('Native wx keyboard check requires a display.')
    wx = pytest.importorskip('wx', reason='Native wx check requires the desktop runtime.')
    from carr_library.ui.topic_panel import TopicPanel

    app = wx.App.Get() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic topic reordering', size=(700, 900))
    frame.ui_language = language
    current = TopicPanel(frame, 'a', topics.transaction)
    frame.Show()

    def pump():
        for _ in range(10):
            wx.Yield()
            time.sleep(0.01)

    try:
        pump()
        assert current.status.AcceptsFocusFromKeyboard()
        assert current.status.GetName() == ('Стан операцій із темами' if language == 'uk'
                                            else 'Topic operation status')
        refresh = current._topic_buttons[-1][0]
        refresh.SetFocus()
        pump()
        assert wx.Window.FindFocus() is refresh
        simulator = wx.UIActionSimulator()
        assert simulator.Char(wx.WXK_TAB)
        pump()
        assert wx.Window.FindFocus() is current.status
        assert simulator.Char(wx.WXK_TAB, wx.MOD_SHIFT)
        pump()
        assert wx.Window.FindFocus() is refresh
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
            pump()
            assert wx.Window.FindFocus() is button
            simulator = wx.UIActionSimulator()
            assert simulator.KeyDown(wx.WXK_SPACE)
            pump()
            assert simulator.KeyUp(wx.WXK_SPACE)
            pump()
            assert topics.order() == order
            assert current._selected() == 'root-b'
            assert wx.Window.FindFocus() is current.tree
        current.name.SetValue('Uncommitted {draft} Україна')
        current.destination.SetSelection(2)
        root = current.tree.GetRootItem()
        items = dict(current.items)
        frame.ui_language = 'uk' if language == 'en' else 'en'
        current.apply_topic_language()
        pump()
        assert wx.Window.FindFocus() is current.tree
        assert current._selected() == 'root-b' and current.items == items
        assert current.tree.GetRootItem() == root
        assert current.tree.GetItemText(root) == ('Теми та розділи' if language == 'en'
                                                  else 'Topics and sections')
        assert current.destination.GetSelection() == 2
        assert current.name.GetValue() == 'Uncommitted {draft} Україна'
        assert current.status.GetValue() == ('Тему переміщено вниз.' if language == 'en'
                                             else 'Topic moved down.')
    finally:
        frame.Destroy()
        pump()
