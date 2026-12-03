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
    frame = None

    def fail(message):
        failures.append(message)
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
        title = 'Однакова назва & Prameň'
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

        def menu_action():
            checked('catalog selection focused before menu action', wx.Window.FindFocus() is catalog.books)
            item = frame.keyboard_commands.bindings['research.search_edition'].item
            event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
            assert frame.GetEventHandler().ProcessEvent(event)
            later(selected_by_menu, 100)

        def selected_by_menu():
            checked('native menu event selects exact catalog identity', search._selected_edition == selected)
            checked('selection switches to Search and focuses query', frame.book.GetSelection() == 0 and wx.Window.FindFocus() is search.query)
            checked('typed query preserved', search.query.GetValue() == 'Railway')
            checked('metadata summary retained', title in search.edition_scope.GetValue() and '2026' in search.edition_scope.GetValue())
            checked('clear enabled after selection', search.clear_edition.IsEnabled())
            checked('query native caption names selected source', title in search.query.GetName())
            checked('rendered native query label retains literal source ampersand',
                    search.field_labels['Search words or phrase'].GetLabelText() == search.query.GetName()
                    and title in search.field_labels['Search words or phrase'].GetLabelText())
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
            checked('clear restores the rendered native query label',
                    search.field_labels['Search words or phrase'].GetLabelText()
                    == search_caption('Search words or phrase', language))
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
    result = dict(status='FAIL' if failures or len(checks) < 20 else 'PASS', language=language,
        checks=checks, errors=failures, native_keyboard='Tab and Shift+Tab via wx.UIActionSimulator',
        native_menu='Production EVT_MENU handler; physical menu traversal NOT_RUN',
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
