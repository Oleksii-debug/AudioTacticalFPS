"""Real Windows wx modal probe; no physical input or NVDA acceptance claim."""
import os
import sys

import pytest

from probe_native_topic_reordering import _press_owned


_EXPECTED = {
    'en': {
        'title': 'Advanced search query builder',
        'current': 'Current query; shown for reference only',
        'all': 'All of these; one word or phrase per line',
        'any': 'Any of these; one word or phrase per line',
        'exclude': 'Exclude; one word or phrase per line',
        'preview': 'Generated query preview',
        'status': 'Query builder status',
        'positive': 'Enter at least one positive term in All, Any, or both Nearby fields.',
        'built': 'Query built. Review the preview, then choose Use query.',
        'help_title': 'Advanced query help',
        'help_name': 'Advanced query syntax and builder help',
        'help_fragment': 'distinct, nonoverlapping occurrences',
        'use': 'Use generated query in Search',
        'cancel': 'Cancel; keep existing query',
    },
    'uk': {
        'title': 'Конструктор розширеного пошукового запиту',
        'current': 'Поточний запит; лише для ознайомлення',
        'all': 'Усі ці слова або фрази; одне слово або фраза на рядок',
        'any': 'Будь-яке з цих слів або фраз; одне слово або фраза на рядок',
        'exclude': 'Виключити; одне слово або фраза на рядок',
        'preview': 'Попередній перегляд створеного запиту',
        'status': 'Стан конструктора запиту',
        'positive': 'Введіть принаймні одну позитивну умову в поля Усі, Будь-яке або в обидва поля близьких фраз.',
        'built': 'Запит побудовано. Перегляньте його, потім виберіть Використати запит.',
        'help_title': 'Довідка з розширеного пошуку',
        'help_name': 'Синтаксис розширеного запиту та довідка конструктора',
        'help_fragment': 'Потрібні різні входження без перекриття',
        'use': 'Використати створений запит у пошуку',
        'cancel': 'Скасувати; зберегти попередній запит',
    },
}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('finish', ['cancel', 'use'])
def test_native_query_modal_keyboard_language_and_literal_result(language, finish):
    if os.name != 'nt':
        pytest.skip('Native query keyboard check requires Windows foreground ownership.')
    wx = pytest.importorskip('wx')
    from carr_library.ui.advanced_search import QueryBuilderDialog

    expected = _EXPECTED[language]
    original = '"Prameň & Україна {literal}" AND NOT "fiction"'
    generated = '"Україна" AND "AND" AND NOT "fiction"'
    app = wx.App.Get() or wx.App(False)
    parent = wx.Frame(None, title='Synthetic localized query host', size=(960, 760))
    parent.ui_language = language
    parent.Show()
    form = QueryBuilderDialog(wx, parent, original)
    timers, errors, results = [], [], []
    complete = False

    def close_owned_modal():
        for window in reversed(wx.GetTopLevelWindows()):
            if (isinstance(window, wx.Dialog) and window.IsModal()
                    and (window is form.dialog or wx.GetTopLevelParent(window.GetParent()) is form.dialog
                         or window.GetParent() is form.dialog)):
                window.EndModal(wx.ID_CANCEL)
                if window is not form.dialog:
                    wx.CallAfter(close_owned_modal)
                return

    def fail(error):
        errors.append(error)
        close_owned_modal()

    def focus(control):
        actual = wx.Window.FindFocus()
        assert actual is control, (
            control.GetName(), actual.GetName() if actual is not None else None)

    def exercise():
        assert form.dialog.IsModal()
        assert form.dialog.GetTitle() == expected['title']
        assert form.current.GetName() == expected['current']
        assert form.current.GetValue() == original
        for control, name in ((form.current, 'current'), (form.preview, 'preview'),
                              (form.status, 'status')):
            assert control.GetName() == expected[name]
            assert not control.IsEditable() and control.AcceptsFocusFromKeyboard()
        for field, name in (('all_terms', 'all'), ('any_terms', 'any'),
                            ('excluded_terms', 'exclude')):
            assert form.fields[field].GetName() == expected[name]
            assert form.fields[field].GetValue() == ''
        assert form.use_button.GetName() == expected['use']
        assert form.cancel_button.GetName() == expected['cancel']
        assert not form.use_button.IsEnabled()
        simulator = wx.UIActionSimulator()
        all_terms, any_terms = form.fields['all_terms'], form.fields['any_terms']
        excluded = form.fields['excluded_terms']
        focus(all_terms)
        _press_owned(wx, form.dialog, all_terms, simulator, wx.WXK_TAB)
        yield
        focus(any_terms)
        _press_owned(wx, form.dialog, any_terms, simulator, wx.WXK_TAB, wx.MOD_SHIFT)
        yield
        focus(all_terms)

        # Alt+B must invoke Build in either locale, without changing user input.
        excluded.SetValue('fiction')
        _press_owned(wx, form.dialog, all_terms, simulator, ord('B'), wx.MOD_ALT)
        yield
        focus(form.status)
        assert form.status.GetValue() == expected['positive']
        assert excluded.GetValue() == 'fiction'
        assert not form.use_button.IsEnabled() and form.preview.GetValue() == ''

        # The Help mnemonic opens a real nested modal; Escape returns to Help.
        _press_owned(wx, form.dialog, form.status, simulator, ord('H'), wx.MOD_ALT)
        yield
        help_windows = [window for window in wx.GetTopLevelWindows()
                        if isinstance(window, wx.Dialog) and window.IsModal()
                        and window is not form.dialog and window.GetParent() is form.dialog]
        assert len(help_windows) == 1
        help_dialog = help_windows[0]
        assert help_dialog.GetTitle() == expected['help_title']
        readers = [child for child in help_dialog.GetChildren() if isinstance(child, wx.TextCtrl)]
        assert len(readers) == 1
        reader = readers[0]
        assert reader.GetName() == expected['help_name'] and not reader.IsEditable()
        assert expected['help_fragment'] in reader.GetValue()
        focus(reader)
        _press_owned(wx, help_dialog, reader, simulator, wx.WXK_ESCAPE)
        yield
        focus(form.help_button)

        all_terms.SetValue('Україна\nAND')
        all_terms.SetFocus()
        yield
        _press_owned(wx, form.dialog, all_terms, simulator, ord('B'), wx.MOD_ALT)
        yield
        focus(form.preview)
        assert form.preview.GetValue() == generated
        assert form.status.GetValue() == expected['built'] and form.use_button.IsEnabled()
        _press_owned(wx, form.dialog, form.preview, simulator, wx.WXK_TAB)
        yield
        focus(form.status)
        _press_owned(wx, form.dialog, form.status, simulator, wx.WXK_TAB, wx.MOD_SHIFT)
        yield
        focus(form.preview)
        assert form.preview.GetValue() == generated
        assert form.current.GetValue() == original
        _press_owned(wx, form.dialog, form.preview, simulator,
                     ord('C') if finish == 'cancel' else ord('U'), wx.MOD_ALT)

    steps = exercise()

    def advance():
        nonlocal complete
        try:
            next(steps)
        except StopIteration:
            complete = True
        except BaseException:
            fail(sys.exc_info())
        else:
            timers.append(wx.CallLater(200, advance))

    def timed_out():
        if not results:
            fail((AssertionError, AssertionError('Localized modal did not complete within 20 seconds'), None))

    def show():
        try:
            timers.append(wx.CallLater(200, advance))
            timers.append(wx.CallLater(20000, timed_out))
            results.append(form.show())
        except BaseException:
            errors.append(sys.exc_info())
        finally:
            app.ExitMainLoop()

    wx.CallAfter(show)
    try:
        app.MainLoop()
        if errors:
            _, error, tb = errors[0]
            raise error.with_traceback(tb)
        assert complete
        assert results == [None if finish == 'cancel' else generated]
    finally:
        for timer in timers:
            timer.Stop()
        steps.close()
        parent.Destroy()
        app.ProcessPendingEvents()
