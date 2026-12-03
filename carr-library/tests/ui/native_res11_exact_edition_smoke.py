"""Actual Windows wx source-selection, keyboard, paging and clearing workflow.

Run with PYTHONPATH=src;. and --language en or uk. This uses synthetic retained
sources and actual production services. It does not claim spoken NVDA or Word.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback


def run_probe(language, timeout):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.catalog.read_views import browse_editions
    from carr_library.ui import desktop_app, edition_search
    from carr_library.ui.search_labels import search_caption

    checks, failures, timers, broad_quotes = [], [], [], set()
    completed = [False]
    frame, simulator = None, None
    menu_session = dict(phase='idle', opened=False, closed=False, highlighted=None, highlights=[])

    def fail(message):
        failures.append(message)
        menu_session['phase'] = 'failed'
        if simulator is not None and menu_session['opened'] and not menu_session['closed']:
            simulator.KeyDown(wx.WXK_ESCAPE)
            simulator.KeyUp(wx.WXK_ESCAPE)
        if frame is not None:
            frame.cancel_event.set()
        loop = gui.GetMainLoop()
        if loop is not None:
            loop.ScheduleExit(1)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    gui = ProbeApp(False)

    def checked(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    def guarded(callback):
        if failures:
            return
        try:
            callback()
        except BaseException:
            fail(traceback.format_exc())

    def later(callback, delay=35):
        timers.append(wx.CallLater(delay, lambda: guarded(callback)))

    def click(button):
        assert button.IsEnabled(), button.GetName()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def settled(callback):
        if frame.working:
            later(lambda: settled(callback))
        else:
            callback()

    with TemporaryDirectory(prefix='res11-native-edition-') as temporary:
        library = LibraryApp(Path(temporary) / 'Бібліотека')
        workspace = library.create_workspace('Основна бібліотека')
        foreign = library.create_workspace('Інша бібліотека')
        texts = tuple(f'Railway selected source {index:03d} — Україна.' for index in range(105))
        original = '\f'.join(texts)
        twin_text = 'Railway same title, different original edition.'
        title = 'Однакова назва — Prameň'
        assert library.add_text(workspace, title, original, edition='2026', language='uk')['state'] == 'complete'
        assert library.add_text(workspace, title, twin_text, edition='2026', language='uk')['state'] == 'complete'
        assert library.add_text(foreign, 'Foreign source', 'Railway foreign workspace.')['state'] == 'complete'
        with library.catalog_transaction(workspace) as catalog:
            editions = browse_editions(catalog)
        selected = next(row for row in editions if row.asset == sha256(original.encode()).hexdigest())
        originals = {path.name: sha256(path.read_bytes()).hexdigest() for path in library.assets_dir.glob('*.txt')}
        frame = desktop_app.DesktopFrame(library, ui_language=language)
        if frame.active != (workspace, None):
            frame._open_workspace(workspace)
        search, catalog = frame.book.GetPage(0), frame.book.GetPage(1)
        frame.SetSize((1250, 1050))
        frame.Show()
        frame.Raise()
        simulator = wx.UIActionSimulator()

        def begin():
            checked('new command takes no existing shortcut', frame.keyboard_commands.shortcut('research.search_edition') == '')
            checked('initial exact-edition filter clear', search._selected_edition is None and not search.clear_edition.IsEnabled())
            checked('localized scope native control', search.edition_scope.GetName() == search_caption('Selected edition for search', language))
            checked('scope is keyboard focusable', search.edition_scope.AcceptsFocusFromKeyboard())
            checked('localized clear native control', search.clear_edition.GetName() == search_caption('Clear selected edition', language))
            search.query.SetValue('Railway')
            catalog.books.SetSelection(catalog.book_ids.index(selected.edition_id))
            frame.book.ChangeSelection(1)
            catalog.books.SetFocus()
            later(menu_action, 120)

        def press(key):
            assert simulator.KeyDown(key)
            assert simulator.KeyUp(key)

        def observed_menu_open(event):
            if menu_session['phase'] == 'opening' and event.GetMenu() == menu_session['menu']:
                menu_session['opened'] = True
            event.Skip()

        def observed_menu_close(event):
            if menu_session['opened']:
                menu_session['closed'] = True
            event.Skip()

        def observed_menu_highlight(event):
            if menu_session['opened'] and not menu_session['closed']:
                menu_session['highlighted'] = event.GetId()
                menu_session['highlights'].append(event.GetId())
            event.Skip()

        def await_menu(phase, predicate, done, attempts=40):
            # A callback queued for an older phase must never send another key.
            if menu_session['phase'] != phase:
                return
            assert not menu_session['closed'], 'Research menu closed before keyboard invocation.'
            if predicate():
                done()
            else:
                assert attempts > 0, 'Timed out waiting for native menu observation: ' + phase
                later(lambda: await_menu(phase, predicate, done, attempts - 1), 50)

        def menu_action():
            checked('catalog selection focused before menu action', wx.Window.FindFocus() is catalog.books)
            item = frame.keyboard_commands.bindings['research.search_edition'].item
            identity = item.GetId()
            checked('keyboard target is a concrete enabled native command',
                    isinstance(identity, int) and identity not in (0, wx.ID_ANY, wx.ID_NONE, wx.ID_SEPARATOR)
                    and item.IsEnabled())
            menu = item.GetMenu()
            positions = [index for index in range(frame.menu_bar.GetMenuCount())
                         if frame.menu_bar.GetMenu(index) == menu]
            checked('command belongs to one top-level menu', len(positions) == 1)
            label = frame.menu_bar.GetMenuLabel(positions[0])
            checked('Research preserves the same R menu mnemonic in this locale', '&r' in label.casefold())
            menu_session.update(phase='opening', menu=menu, target=identity)
            frame.Bind(wx.EVT_MENU_OPEN, observed_menu_open)
            frame.Bind(wx.EVT_MENU_CLOSE, observed_menu_close)
            frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, observed_menu_highlight)
            assert simulator.KeyDown(wx.WXK_ALT)
            try:
                press(ord('R'))
            finally:
                simulator.KeyUp(wx.WXK_ALT)
            later(lambda: await_menu('opening', lambda: menu_session['opened'], menu_opened), 50)

        def menu_opened():
            checked('Alt+R opened the actual Research menu', menu_session['opened'])
            entries = [item.GetId() for item in menu_session['menu'].GetMenuItems()
                       if not item.IsSeparator() and item.IsEnabled()]
            checked('keyboard target occurs once in a bounded traversable menu',
                    entries.count(menu_session['target']) == 1 and len(entries) <= 64)
            menu_session['path'] = entries[:entries.index(menu_session['target']) + 1]
            menu_session['phase'] = 'home'
            press(wx.WXK_HOME)
            later(lambda: await_menu('home', lambda: menu_session['highlighted'] == entries[0],
                                     lambda: advance_menu(0)), 50)

        def advance_menu(position):
            path = menu_session['path']
            assert menu_session['opened'] and not menu_session['closed']
            if position == len(path) - 1:
                checked('native highlight reached the exact command using Home and Down',
                        menu_session['highlighted'] == menu_session['target'])
                menu_session['phase'] = 'invoking'
                press(wx.WXK_RETURN)
                later(await_invocation, 50)
                return
            phase = f'down-{position + 1}'
            menu_session['phase'] = phase
            press(wx.WXK_DOWN)
            later(lambda: await_menu(phase, lambda: menu_session['highlighted'] == path[position + 1],
                                     lambda: advance_menu(position + 1)), 50)

        def await_invocation(attempts=40):
            if menu_session['phase'] != 'invoking':
                return
            if menu_session['closed'] and search._selected_edition == selected:
                selected_by_menu()
            else:
                assert attempts > 0, 'Keyboard menu selection did not reach the exact source.'
                later(lambda: await_invocation(attempts - 1), 50)

        def selected_by_menu():
            menu_session['phase'] = 'done'
            frame.Unbind(wx.EVT_MENU_OPEN, handler=observed_menu_open)
            frame.Unbind(wx.EVT_MENU_CLOSE, handler=observed_menu_close)
            frame.Unbind(wx.EVT_MENU_HIGHLIGHT_ALL, handler=observed_menu_highlight)
            checked('Return closed the Research menu after keyboard selection', menu_session['closed'])
            checked('keyboard menu invocation selects exact catalog identity', search._selected_edition == selected)
            checked('selection switches to Search and focuses query', frame.book.GetSelection() == 0 and wx.Window.FindFocus() is search.query)
            checked('typed query preserved', search.query.GetValue() == 'Railway')
            checked('metadata summary retained', title in search.edition_scope.GetValue() and '2026' in search.edition_scope.GetValue())
            checked('clear enabled after selection', search.clear_edition.IsEnabled())
            checked('query native caption names selected source', title in search.query.GetName())
            assert simulator.KeyDown(wx.WXK_SHIFT)
            try:
                assert simulator.KeyDown(wx.WXK_TAB)
                assert simulator.KeyUp(wx.WXK_TAB)
            finally:
                simulator.KeyUp(wx.WXK_SHIFT)
            later(clear_keyboard_focus, 100)

        def clear_keyboard_focus():
            checked('Shift+Tab reaches the clear-edition control', wx.Window.FindFocus() is search.clear_edition)
            assert simulator.KeyDown(wx.WXK_TAB)
            assert simulator.KeyUp(wx.WXK_TAB)
            later(query_keyboard_focus, 100)

        def query_keyboard_focus():
            checked('Tab returns from clear-edition control to query', wx.Window.FindFocus() is search.query)
            click(search.go)
            later(lambda: settled(first_done))

        def first_done():
            quotes = tuple(hit.quote for hit in search.model.hits)
            checked('selected first page has 100 exact source excerpts', len(quotes) == 100 and set(quotes).issubset(texts))
            checked('unselected twin excluded', twin_text not in quotes)
            checked('next page available for selected edition', search.next_search_page.IsEnabled())
            click(search.next_search_page)
            later(lambda: settled(second_done))

        def second_done():
            quotes = tuple(hit.quote for hit in search.model.hits)
            checked('selected next page has remaining five excerpts', len(quotes) == 5 and set(quotes).issubset(texts))
            checked('selected final page complete', not search.next_search_page.IsEnabled())
            click(search.clear_edition)
            checked('clear focuses query and resets exact source', wx.Window.FindFocus() is search.query and search._selected_edition is None)
            checked('clear invalidates all prior result pages', not search.model.hits and not search.results and search._navigation().number == 0)
            checked('clear disabled and original query label restored', not search.clear_edition.IsEnabled() and search.query.GetName() == search_caption('Search words or phrase', language))
            click(search.go)
            later(lambda: settled(broad_done))

        def broad_done():
            broad_quotes.update(hit.quote for hit in search.model.hits)
            if search.next_search_page.IsEnabled():
                click(search.next_search_page)
                later(lambda: settled(broad_done))
                return
            checked('cleared scope reaches both originals with identical metadata', broad_quotes == set(texts) | {twin_text})
            checked('foreign workspace never included', 'Railway foreign workspace.' not in broad_quotes)
            # Select once more, then change the actual library through its normal path.
            frame.search_selected_edition()
            checked('source may be selected again', search._selected_edition == selected)
            frame._open_workspace(foreign)
            replacement = frame.book.GetPage(0)
            checked('new library starts without previous exact-edition filter',
                    frame.active == (foreign, None) and replacement._selected_edition is None
                    and not replacement.clear_edition.IsEnabled())
            checked('original source bytes unchanged', originals == {
                path.name: sha256(path.read_bytes()).hexdigest() for path in library.assets_dir.glob('*.txt')})
            completed[0] = True
            gui.ExitMainLoop()

        deadline = wx.CallLater(int(timeout * 1000), lambda: fail('Native exact-edition search timed out.'))
        later(begin, 150)
        try:
            gui.MainLoop()
        finally:
            deadline.Stop()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            gui.ProcessPendingEvents()
    result = dict(status='PASS' if completed[0] and not failures else 'FAIL', language=language,
        checks=checks, errors=failures, native_keyboard='Tab and Shift+Tab via wx.UIActionSimulator',
        native_menu='Alt+R, Home, Down and Return via wx.UIActionSimulator; native open/highlight/close observed',
        native_menu_events={key: menu_session[key] for key in ('opened', 'closed', 'highlights')},
        nvda='NOT_RUN', manual_keyboard='NOT_RUN', installed_package='NOT_RUN',
        source_sha256={name: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in (('desktop_app', desktop_app), ('edition_search', edition_search))})
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'PASS' else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--timeout', type=float, default=90)
    arguments = parser.parse_args()
    if not 1 <= arguments.timeout <= 300:
        parser.error('timeout must be between 1 and 300 seconds')
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows wx session required.'}))
        return 77
    return run_probe(arguments.language, arguments.timeout)


if __name__ == '__main__':
    raise SystemExit(main())
