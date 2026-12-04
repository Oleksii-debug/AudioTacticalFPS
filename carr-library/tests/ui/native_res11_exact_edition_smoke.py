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
import time
import traceback

from probe_literature_matrix_providers import observe, ROLES


def run_probe(language, timeout):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.catalog.read_views import browse_editions
    from carr_library.ui import (desktop_app, edition_search, search_panel,
                                 accessible_edit_name, literal_static_text)
    from carr_library.ui.search_labels import search_caption

    checks, failures, timers, broad_quotes = [], [], [], set()
    completed = [False]
    provider = dict(status='NOT_RUN', rows=[], targets=[], followups=[],
        value_normalization='CRLF to LF for the multiline source summary only; no trimming',
        nvda='NOT_RUN', manual_keyboard='NOT_RUN')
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

    def observe_controls(targets, *, observation=None):
        if observation is None:
            observation = provider
        phase = observation.get('phase')
        label = ('provider observation runs once for this flow' if phase is None
                 else f'{phase} provider observation runs once')
        checked(label, observation['status'] == 'NOT_RUN')
        observation.update(status='FAIL', targets=targets)
        remaining = min(15.0, probe_deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError('No time remains for the native provider observation.')
        observation['rows'] = observe(gui, targets, remaining)
        # observe() pumps wx events, including the outer watchdog. Never resume
        # key input or access a modal control after that watchdog has failed.
        if failures:
            return False
        for target, row in zip(targets, observation['rows'], strict=True):
            control = target['control']
            checked(f'{control} provider response is for the requested native handle',
                    row.get('hwnd') == target['hwnd'] and row.get('control') == control)
            uia, msaa = row['uia'], row['msaa']
            checked(f'{control} UIA exposes the exact localized name, role and focus',
                    uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                    and uia.get('role') == target['expected_uia_role']
                    and uia.get('enabled') is True and uia.get('focusable') is True
                    and uia.get('has_focus') is target['expected_focus'])
            state = msaa.get('state')
            checked(f'{control} MSAA exposes the exact localized name, role and focus',
                    msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                    and msaa.get('role') == target['expected_msaa_role']
                    and isinstance(state, int) and not state & 1 and bool(state & 0x100000)
                    and bool(state & 4) is target['expected_focus'])
            if target['value_required']:
                checked(f'{control} MSAA exposes the actual read-only state',
                        bool(state & 0x40) is target['expected_readonly'])
                for layer, actual in (('uia', uia), ('msaa', msaa)):
                    value = actual.get('value_observation', {})
                    method = ('IAccessible.accValue(CHILDID_SELF)' if layer == 'msaa' else
                              'IUIAutomationTextPattern.DocumentRange.GetText'
                              if target['value_pattern'] == 'text' else
                              'IUIAutomationValuePattern.CurrentValue')
                    if layer == 'uia' and target['value_pattern'] == 'multiline':
                        methods = ('IUIAutomationTextPattern.DocumentRange.GetText',
                                   'IUIAutomationValuePattern.CurrentValue',
                                   'IUIAutomationLegacyIAccessiblePattern.CurrentValue')
                        attempts = value.get('attempts', [])
                        checked(f'{control} UIA preserves every attempted value API without hiding errors',
                                isinstance(attempts, list) and 1 <= len(attempts) <= len(methods)
                                and all(isinstance(item, dict) for item in attempts)
                                and tuple(item.get('method') for item in attempts) == methods[:len(attempts)]
                                and all(item.get('result') == 'UNAVAILABLE' for item in attempts[:-1])
                                and attempts[-1] == {key: item for key, item in value.items()
                                                     if key != 'attempts'})
                        method = methods[len(attempts) - 1]
                    checked(f'{control} {layer} returns a complete value through the requested API',
                            value.get('result') == 'OBSERVED' and value.get('complete') is True
                            and value.get('method') == method and isinstance(value.get('value'), str))
                    displayed = value['value']
                    if target['value_pattern'] in ('text', 'multiline'):
                        displayed = displayed.replace('\r\n', '\n')
                    checked(f'{control} {layer} exposes the complete literal display value',
                            displayed == target['expected_value'])
        observation['status'] = 'PASS'
        return True


    def observe_query_reset(control, phase):
        wanted = ('clear', 'workspace')
        history = provider['followups']
        checked('query reset observations follow selection, clear and workspace order',
                provider['status'] == 'PASS' and len(history) < len(wanted)
                and phase == wanted[len(history)]
                and all(row['status'] == 'PASS' for row in history))
        checked(f'{phase} leaves the query focused before provider observation',
                wx.Window.FindFocus() is control)
        # These are fixture/locale expectations, never wx Name/Value readback.
        name = 'Пошукові слова або фраза' if language == 'uk' else 'Search words or phrase'
        value = 'Railway' if phase == 'clear' else ''
        handle = int(control.GetHandle())
        checked(f'{phase} query has an owned native handle for fresh observation', handle > 0)
        target = dict(control='query', hwnd=handle, language=language,
            expected_name=name, expected_uia_role=ROLES['text'][0],
            expected_msaa_role=ROLES['text'][1], value_pattern='value',
            value_required=True, expected_value=value, expected_focus=True,
            expected_readonly=False)
        record = dict(phase=phase, status='NOT_RUN', rows=[], targets=[])
        history.append(record)
        if not observe_controls([target], observation=record):
            return False
        checked(f'{phase} provider observation preserves query focus',
                wx.Window.FindFocus() is control)
        return True

    def providers_complete():
        history = provider['followups']
        return (provider['status'] == 'PASS'
                and [row['phase'] for row in history] == ['clear', 'workspace']
                and all(row['status'] == 'PASS' for row in history))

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
        title = 'Однакова назва — Prameň & AT&T'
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
            # Expectations are literal synthetic metadata and localized labels;
            # provider values never come from wx.GetValue or wx.GetName.
            if language == 'uk':
                names = ('Вибране видання для пошуку',
                         'Пошукові слова або фраза у вибраному виданні: ' + title,
                         'Зняти обмеження за вибраним виданням')
                summary = title + '\nАвтори: Не зазначено\nВидання: 2026; мова: uk; том: Не зазначено'
            else:
                names = ('Selected edition for search',
                         'Search words or phrase in selected edition: ' + title,
                         'Clear selected edition')
                summary = title + '\nAuthors: Not specified\nEdition: 2026; language: uk; volume: Not specified'
            checked('query native label preserves the complete literal title',
                    search.field_labels['Search words or phrase'].GetLabelText() == names[1])
            targets = []
            for key, control, role, name, value, pattern, focused, readonly in (
                    ('scope', search.edition_scope, 'text', names[0], summary, 'multiline', False, True),
                    ('query', search.query, 'text', names[1], 'Railway', 'value', True, False),
                    ('clear', search.clear_edition, 'button', names[2], None, 'value', False, False)):
                handle = int(control.GetHandle())
                checked(f'{key} has a native handle for independent provider observation', handle > 0)
                targets.append(dict(control=key, hwnd=handle, language=language, expected_name=name,
                    expected_uia_role=ROLES[role][0], expected_msaa_role=ROLES[role][1],
                    value_pattern=pattern, value_required=value is not None, expected_value=value,
                    expected_focus=focused, expected_readonly=readonly))
            if not observe_controls(targets):
                return
            checked('provider observation preserves the selected-source query focus',
                    wx.Window.FindFocus() is search.query)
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
            if not observe_query_reset(search.query, 'clear'):
                return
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
            if not observe_query_reset(replacement.query, 'workspace'):
                return
            checked('original source bytes unchanged', originals == {
                path.name: sha256(path.read_bytes()).hexdigest() for path in library.assets_dir.glob('*.txt')})
            completed[0] = True
            gui.ExitMainLoop()

        probe_deadline = time.monotonic() + timeout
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
    result = dict(status='PASS' if completed[0] and providers_complete() and not failures else 'FAIL', language=language,
        checks=checks, errors=failures, native_keyboard='Tab and Shift+Tab via wx.UIActionSimulator',
        native_menu='Alt+R, Home, Down and Return via wx.UIActionSimulator; native open/highlight/close observed',
        native_menu_events={key: menu_session[key] for key in ('opened', 'closed', 'highlights')},
        nvda='NOT_RUN', manual_keyboard='NOT_RUN', installed_package='NOT_RUN',
        native_providers=provider,
        provider_helpers_sha256={name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')},
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        source_sha256={name: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in (('desktop_app', desktop_app), ('edition_search', edition_search),
                                 ('search_panel', search_panel),
                                 ('accessible_edit_name', accessible_edit_name),
                                 ('literal_static_text', literal_static_text))})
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
