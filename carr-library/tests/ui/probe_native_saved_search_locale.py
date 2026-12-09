"""Native source-only saved-search probe. No physical keyboard/NVDA claims."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

from probe_literature_matrix_providers import observe
from probe_native_topic_reordering import _press_owned


EXPECTED = {
    'en': ('Saved search name', 'Words to find in this topic',
           'Search within saved quotations or research notes',
           'Maximum results, 1 to 100', 'Saved search results',
           ('Saved quotations', 'Research notes')),
    'uk': ('Назва збереженого пошуку', 'Слова для пошуку в цій темі',
           'Пошук у збережених цитатах або дослідницьких нотатках',
           'Максимальна кількість результатів, від 1 до 100',
           'Результати збереженого пошуку',
           ('Збережені цитати', 'Дослідницькі нотатки')),
}
NAME = 'Prameň & Україна {literal}'
QUERY = 'Україна & {query}'
RESULT = 'Exact quotation: Україна & {literal}\nResearch note: Prameň'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['accept', 'cancel', 'results', 'manager-results'])
def test_native_saved_search_dialog(language, mode):
    if os.name != 'nt':
        pytest.skip('Native Windows required')
    wx = pytest.importorskip('wx')
    from carr_library.ui.query_manager import QueryDialogs
    from carr_library.ui.desktop_app import show_text

    expected = EXPECTED[language]
    result_title = expected[4] + ' — ' + NAME
    app = wx.App.Get() or wx.App(False)
    parent = wx.Frame(None, title='Synthetic saved search host', size=(960, 760))
    parent.ui_language = language
    parent.Show()
    timers, errors, outcomes, observations, mismatches = [], [], [], [], []
    complete = False

    def modal():
        windows = [window for window in wx.GetTopLevelWindows()
                   if isinstance(window, wx.Dialog) and window.GetParent() is parent
                   and window.IsModal() and window.IsShown()]
        assert len(windows) == 1
        return windows[0]

    def close_owned():
        for window in wx.GetTopLevelWindows():
            if (isinstance(window, wx.Dialog) and window.GetParent() is parent
                    and window.IsModal() and window.IsShown()):
                window.EndModal(wx.ID_CANCEL)

    def verify_text_providers(dialog, controls):
        focused = wx.Window.FindFocus()
        targets = [dict(control=key, hwnd=int(control.GetHandle()), expected_name=name,
                        expected_value=value, expected_focus=control is focused,
                        expected_readonly=not control.IsEditable(), value_pattern='multiline' if control.IsMultiLine() else 'value')
                   for key, control, name, value in controls]
        rows = observe(app, targets, 15)
        observations.extend(rows)
        for target, row in zip(targets, rows, strict=True):
            for layer in ('uia', 'msaa'):
                provider = row[layer]
                value = provider.get('value_observation', {})
                focus = provider.get('has_focus') if layer == 'uia' else bool(int(provider.get('state', 0)) & 4)
                good = (row.get('hwnd') == target['hwnd']
                        and provider.get('result') == 'OBSERVED'
                        and provider.get('name') == target['expected_name']
                        and provider.get('role') == (50004 if layer == 'uia' else 42)
                        and focus is target['expected_focus']
                        and (layer != 'msaa' or bool(int(provider.get('state', 0)) & 64) is target['expected_readonly'])
                        and value.get('result') == 'OBSERVED' and value.get('complete') is True
                        and isinstance(value.get('value'), str)
                        and value['value'].replace('\r\n', '\n') == target['expected_value'])
                if not good:
                    mismatches.append((target['control'], layer))

    def exercise():
        dialog = modal()
        children = list(dialog.GetChildren())
        texts = [child for child in children if isinstance(child, wx.TextCtrl)]
        simulator = wx.UIActionSimulator()
        if mode in ('results', 'manager-results'):
            assert len(texts) == 1
            reader = texts[0]
            assert reader.GetName() == result_title
            preceding = children[children.index(reader) - 1]
            assert isinstance(preceding, wx.StaticText) and preceding.GetLabelText() == result_title
            assert reader.GetValue() == RESULT and not reader.IsEditable()
            assert reader.GetInsertionPoint() == 0
            assert wx.Window.FindFocus() is reader
            verify_text_providers(dialog, [('results', reader, result_title, RESULT)])
            _press_owned(wx, dialog, reader, simulator, wx.WXK_TAB)
            yield
            close = dialog.FindWindow(wx.ID_CANCEL)
            assert isinstance(close, wx.Button) and wx.Window.FindFocus() is close
            _press_owned(wx, dialog, close, simulator, wx.WXK_TAB, wx.MOD_SHIFT)
            yield
            assert wx.Window.FindFocus() is reader
            _press_owned(wx, dialog, reader, simulator, wx.WXK_ESCAPE)
            return
        assert len(texts) == 2
        name, query = texts
        assert (name.GetName(), query.GetName()) == expected[:2]
        assert (name.GetValue(), query.GetValue()) == (NAME, QUERY)
        assert not name.IsMultiLine() and query.IsMultiLine()
        choice, = [child for child in children if isinstance(child, wx.Choice)]
        limit, = [child for child in children if isinstance(child, wx.SpinCtrl)]
        assert (choice.GetName(), limit.GetName()) == expected[2:4]
        assert tuple(choice.GetItems()) == expected[5] and choice.GetSelection() == 0
        assert (limit.GetMin(), limit.GetMax(), limit.GetValue()) == (1, 100, 1)
        assert dialog.FindWindow(wx.ID_OK).GetId() == wx.ID_OK
        assert dialog.FindWindow(wx.ID_CANCEL).GetId() == wx.ID_CANCEL
        assert wx.Window.FindFocus() is name
        verify_text_providers(dialog, [('name', name, expected[0], NAME),
                                       ('query', query, expected[1], QUERY)])
        _press_owned(wx, dialog, name, simulator, wx.WXK_TAB)
        yield
        assert wx.Window.FindFocus() is query
        _press_owned(wx, dialog, query, simulator, wx.WXK_TAB, wx.MOD_SHIFT)
        yield
        assert wx.Window.FindFocus() is name
        choice.SetSelection(1)
        limit.SetValue(100)
        _press_owned(wx, dialog, name, simulator,
                     wx.WXK_ESCAPE if mode == 'cancel' else ord('O'),
                     0 if mode == 'cancel' else wx.MOD_ALT)

    steps = exercise()

    def advance():
        nonlocal complete
        try:
            next(steps)
        except StopIteration:
            complete = True
        except BaseException:
            errors.append(sys.exc_info())
            close_owned()
        else:
            timers.append(wx.CallLater(200, advance))

    def timeout():
        errors.append((AssertionError, AssertionError('Saved-search modal timed out'), None))
        close_owned()

    def show():
        try:
            timers.append(wx.CallLater(250, advance))
            timers.append(wx.CallLater(30000, timeout))
            if mode == 'results':
                outcomes.append(show_text(parent, result_title, RESULT))
            elif mode == 'manager-results':
                outcomes.append(QueryDialogs().show(parent, result_title, RESULT))
            else:
                current = SimpleNamespace(name=NAME, query=QUERY, field='quote', limit=1)
                outcomes.append(QueryDialogs().definition(parent, 'Synthetic search definition', current))
        except BaseException:
            errors.append(sys.exc_info())
        finally:
            app.ExitMainLoop()

    wx.CallAfter(show)
    try:
        app.MainLoop()
        print(json.dumps(dict(language=language, mode=mode, source_sha=os.getenv('TESTED_SHA'),
                              observations=observations, mismatches=mismatches,
                              physical_keyboard='NOT_RUN', nvda='NOT_RUN'), ensure_ascii=True))
        if errors:
            _, error, tb = errors[0]
            raise error.with_traceback(tb)
        assert complete
        assert outcomes == ([dict(name=NAME, query=QUERY, field='note', limit=100)]
                            if mode == 'accept' else [None])
        assert not mismatches, mismatches
    finally:
        for timer in timers:
            timer.Stop()
        steps.close()
        parent.Destroy()
        app.ProcessPendingEvents()
