"""Actual source Search Center labels, error focus and native provider values.

Use only the disposable Windows acceptance runner with synthetic retained text.
UIA and MSAA are observed independently from another process; wx names/values
never supply provider expectations. This is not spoken or manual NVDA evidence.
"""
import argparse
import ctypes
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[2]
EXPECTED = {
    'en': {
        'query': 'Search query (Enter starts search)',
        'results': 'Search results with library and verification status',
        'status': 'Search Center status',
        'initial': 'Only the current library is checked initially. Choose libraries and enter a query.',
        'error': 'Enter a search query.',
        'retrieval': 'Retrieval method',
        'retrieval_values': ('Exact phrase', 'Whole word', 'All words on one page',
                             'Thematic (local keywords)', 'Semantic (local model)'),
        'ranking': 'Ranking for thematic and semantic search',
        'ranking_values': ('Work diversity first', 'Relevance first'),
    },
    'uk': {
        'query': 'Пошуковий запит (Enter запускає пошук)',
        'results': 'Результати пошуку з бібліотекою та станом перевірки',
        'status': 'Стан центру пошуку',
        'initial': 'Спочатку позначено лише поточну бібліотеку. Виберіть бібліотеки й введіть запит.',
        'error': 'Введіть пошуковий запит.',
        'retrieval': 'Метод пошуку',
        'retrieval_values': ('Точна фраза', 'Ціле слово', 'Усі слова на одній сторінці',
                             'Тематичний (локальні ключові слова)', 'Семантичний (локальна модель)'),
        'ranking': 'Ранжування тематичного й семантичного пошуку',
        'ranking_values': ('Спочатку різні праці', 'Спочатку найвідповідніші результати'),
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def validate_rows(targets, rows):
    require(len(rows) == len(targets), 'Every actual provider target must be observed.')
    methods = ('IUIAutomationTextPattern.DocumentRange.GetText',
               'IUIAutomationValuePattern.CurrentValue',
               'IUIAutomationLegacyIAccessiblePattern.CurrentValue')
    for target, row in zip(targets, rows, strict=True):
        name = target['control']
        require(row.get('hwnd') == target['hwnd'] and row.get('control') == name,
                name + ': a response belongs to another native control.')
        uia, msaa = row['uia'], row['msaa']
        enabled = target.get('expected_enabled', True)
        require(uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                and uia.get('role') == target['expected_uia_role']
                and uia.get('enabled') is enabled and (not enabled or uia.get('focusable') is True)
                and uia.get('has_focus') is target['expected_focus'],
                name + ': actual UIA name, role, enabled state or focus did not match.')
        state = msaa.get('state')
        require(msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                and msaa.get('role') == target['expected_msaa_role']
                and type(state) is int and bool(state & 1) is (not enabled)
                and (not enabled or bool(state & 0x100000))
                and bool(state & 4) is target['expected_focus'],
                name + ': actual MSAA name, role, enabled state or focus did not match.')
        if 'expected_value' not in target:
            continue
        if 'expected_readonly' in target:
            require(bool(state & 0x40) is target['expected_readonly'],
                    name + ': actual MSAA read-only state did not match.')
        for layer, actual in (('uia', uia), ('msaa', msaa)):
            value = actual.get('value_observation', {})
            method = ('IAccessible.accValue(CHILDID_SELF)' if layer == 'msaa'
                      else 'IUIAutomationValuePattern.CurrentValue')
            if layer == 'uia' and target['value_pattern'] == 'legacy':
                method = 'IUIAutomationLegacyIAccessiblePattern.CurrentValue'
            if layer == 'uia' and target['value_pattern'] == 'multiline':
                attempts = value.get('attempts')
                require(type(attempts) is list and 1 <= len(attempts) <= 3
                        and all(type(item) is dict for item in attempts)
                        and tuple(item.get('method') for item in attempts) == methods[:len(attempts)]
                        and all(item.get('result') == 'UNAVAILABLE' for item in attempts[:-1])
                        and attempts[-1] == {key: item for key, item in value.items() if key != 'attempts'},
                        name + ': UIA value observation omitted or hid an API result.')
                method = methods[len(attempts) - 1]
            require(value.get('result') == 'OBSERVED' and value.get('complete') is True
                    and value.get('method') == method and type(value.get('value')) is str,
                    name + ': ' + layer + ' did not return its complete observed value.')
            actual_text = value['value']
            if target['value_pattern'] == 'multiline':
                actual_text = actual_text.replace('\r\n', '\n')
            require(actual_text == target['expected_value'],
                    name + ': ' + layer + ' changed or truncated the expected display value.')


def run(args, report):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted',
            'Use a disposable GitHub-hosted Windows acceptance runner.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use Python -I -B.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'This gate qualifies uninstalled source only.')
    head = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                   cwd=CHECKOUT, text=True, timeout=10).strip()
    require(head == args.source_commit, 'The checkout does not match the requested source.')
    sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT), str(Path(__file__).resolve().parent)]
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui import desktop_app, federated_search
    from probe_literature_matrix_providers import observe, ROLES

    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    deadline = monotonic() + args.timeout
    failures = []
    frame = view = temporary = None
    timers = []
    names = EXPECTED[args.language]

    def checked(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def pump(predicate):
        while monotonic() < deadline:
            gui.Yield()
            require(not failures, '\n'.join(failures))
            if predicate():
                return
            wx.MilliSleep(20)
        raise TimeoutError('The actual Search Center workflow exceeded its deadline.')

    def press(key, modifiers=wx.MOD_NONE):
        require(int(foreground() or 0) == int(view.window.GetHandle()),
                'Only the owned Search Center may receive a native key.')
        require(simulator.Char(key, modifiers), 'Windows refused the native keyboard event.')
        report['keyboard_events'].append(dict(key=key, modifiers=modifiers))

    def targets(focused, status):
        rows = []
        for key, control, role in (('query', view.query, 'text'),
                                   ('results', view.results, 'list'),
                                   ('status', view.status, 'text')):
            row = dict(control=key, hwnd=int(control.GetHandle()),
                       expected_name=names[key], expected_uia_role=ROLES[role][0],
                       expected_msaa_role=ROLES[role][1], expected_focus=key == focused)
            if key != 'results':
                row.update(value_pattern='multiline' if key == 'status' else 'value',
                           expected_value=status if key == 'status' else '',
                           expected_readonly=key == 'status')
            rows.append(row)
        return rows

    def observe_state(label, focused, status):
        observe_targets(label, targets(focused, status))

    def observe_targets(label, wanted):
        observation = dict(state=label, targets=wanted, rows=[], status='FAIL')
        report['native_providers'].append(observation)
        remaining = min(15, deadline - monotonic())
        require(remaining > 0, 'No time remains for an actual provider observation.')
        observation['rows'] = observe(gui, wanted, remaining)
        require(not failures, '\n'.join(failures))
        validate_rows(wanted, observation['rows'])
        observation['status'] = 'PASS'
        report['checks'].append(label + ': exact independent UIA and MSAA controls and values')

    def observe_ranking(label, retrieval, ranking, *, enabled, focused):
        # A noneditable Win32 choice has no editable ValuePattern contract.
        # Request UIA's documented legacy value explicitly, and also observe
        # MSAA independently. Expectations are fixed locale strings above.
        wanted = []
        for key, index, available in (('retrieval', retrieval, True),
                                      ('ranking', ranking, enabled)):
            control = getattr(view, key)
            wanted.append(dict(control=key, hwnd=int(control.GetHandle()),
                expected_name=names[key], expected_uia_role=ROLES['choice'][0],
                expected_msaa_role=ROLES['choice'][1], expected_focus=focused == key,
                expected_enabled=available, value_pattern='legacy',
                expected_value=names[key + '_values'][index]))
        observe_targets(label, wanted)

    def tab_to(control, *, reverse=False):
        for _ in range(32):
            if wx.Window.FindFocus() is control:
                return
            previous = wx.Window.FindFocus()
            press(wx.WXK_TAB, wx.MOD_SHIFT if reverse else wx.MOD_NONE)
            pump(lambda: wx.Window.FindFocus() is not previous)
        raise AssertionError('Native Tab navigation did not reach the requested search control.')

    def select_choice(control, index):
        require(wx.Window.FindFocus() is control, 'Only the focused choice receives native keys.')
        press(wx.WXK_HOME)
        pump(lambda: control.GetSelection() == 0)
        for step in range(1, index + 1):
            press(wx.WXK_DOWN)
            pump(lambda step=step: control.GetSelection() == step)

    try:
        temporary = TemporaryDirectory(prefix='resonance-federated-providers-',
                                       dir=os.environ['RUNNER_TEMP'])
        directory = temporary.name
        library = LibraryApp(Path(directory) / 'library')
        workspace = library.create_workspace('Native library — AT&T / Україна')
        book = library.add_text(workspace, 'Retained source & citation',
                                'Original source stays exact. Незмінний текст & citácia.')
        original = library.assets.resolve(book['asset'])
        digest = sha256(original.read_bytes()).hexdigest()
        ranking_texts = {'rank-a': 'railway railway railway',
                         'rank-b': 'railway railway',
                         'rank-c': 'railway ' + 'catalog ' * 20}
        ranking_sources = {}
        for edition, raw in ranking_texts.items():
            same_work = edition != 'rank-c'
            item = library.add_text(workspace, 'Shared railway work' if same_work else 'Other railway work',
                raw, work_id='shared-railway' if same_work else 'other-railway',
                edition_id=edition, edition=edition)
            path = library.assets.resolve(item['asset'])
            ranking_sources[edition] = (path, sha256(path.read_bytes()).hexdigest())
        frame = desktop_app.DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        pump(lambda: frame.active is not None and frame.active[0] == workspace and not frame.working)
        active = frame.active
        view = federated_search.NativeSearchCenter(frame, library.workspaces())

        def scenario():
            try:
                pump(lambda: wx.Window.FindFocus() is view.query
                     and int(foreground() or 0) == int(view.window.GetHandle()))
                observe_state('initial query focus', 'query', names['initial'])
                press(wx.WXK_RETURN)
                pump(lambda: wx.Window.FindFocus() is view.status)
                checked('empty native Enter focuses the actual query error',
                        view.status.GetValue() == names['error'] and not view.controller.running)
                observe_state('query error focus', 'status', names['error'])
                for key, modifiers, expected in (
                        (wx.WXK_TAB, wx.MOD_SHIFT, view.details),
                        (wx.WXK_TAB, wx.MOD_SHIFT, view.results),
                        (wx.WXK_TAB, wx.MOD_NONE, view.details),
                        (wx.WXK_TAB, wx.MOD_NONE, view.status),
                        (wx.WXK_TAB, wx.MOD_NONE, view.close_button)):
                    press(key, modifiers)
                    pump(lambda expected=expected: wx.Window.FindFocus() is expected)
                report['checks'].append('native Tab and Shift+Tab preserve results details status and close order')
                press(wx.WXK_ESCAPE)
                # On MSW, IsModal stays true until ShowModal unwinds after this
                # callback returns. The outer call and watchdog verify closure.
            except BaseException:
                failures.append(traceback.format_exc())
                if view._window_alive and view.window.IsModal():
                    view.window.EndModal(wx.ID_CANCEL)

        def watchdog():
            failures.append('The real Search Center modal exceeded its deadline.')
            if view._window_alive and view.window.IsModal():
                view.window.EndModal(wx.ID_CANCEL)

        timers.append(wx.CallLater(150, scenario))
        timers.append(wx.CallLater(max(1, int(1000 * (deadline - monotonic()))), watchdog))
        view.show()
        require(not failures, '\n'.join(failures))
        checked('native Escape releases the real modal owner', frame.IsEnabled())
        for timer in timers:
            timer.Stop()
        # Keep the original error/focus/modal regression above unchanged. The
        # separate real dialog exercises the additional ranking control.
        view = federated_search.NativeSearchCenter(frame, library.workspaces())

        def verify_search(ranking, expected):
            pump(lambda: not view.controller.running and not frame.working
                 and len(view.controller.rows) == 3 and wx.Window.FindFocus() is view.results)
            current = view.controller.service.current
            checked(ranking + ': native Enter reached the requested production ranking',
                    current is not None and current.ranking == ranking
                    and current.mode == 'thematic' and current.workspaces == (workspace,)
                    and tuple(hit.result.edition_id for hit in current.hits) == expected)
            checked(ranking + ': the native result list displays the requested edition order',
                    view.results.GetCount() == 3 and tuple(
                        view.results.GetString(index).split(' | ')[3]
                        for index in range(3)) == expected)
            records = []
            for hit in current.hits:
                row = hit.result
                raw = ranking_texts[row.edition_id]
                checked(ranking + ': ' + row.edition_id + ' retains its exact source and citation',
                        row.workspace == workspace and row.verified is True and row.quote == raw
                        and view.controller.service.copy(hit, 'quote') == raw
                        and view.controller.service.copy(hit, 'citation') == row.citation)
                records.append(dict(edition=row.edition_id, revision=row.revision,
                    quote_sha256=sha256(row.quote.encode('utf-8')).hexdigest(),
                    citation_sha256=sha256(row.citation.encode('utf-8')).hexdigest()))
            report.setdefault('ranking_searches', []).append(dict(
                ranking=ranking, mode='thematic', rows=records, model_inference='NOT_RUN'))

        def ranking_scenario():
            try:
                pump(lambda: wx.Window.FindFocus() is view.query
                     and int(foreground() or 0) == int(view.window.GetHandle()))
                observe_ranking('literal default leaves ranking disabled', 0, 0,
                                enabled=False, focused='query')
                press(wx.WXK_TAB)
                pump(lambda: wx.Window.FindFocus() is view.retrieval)
                select_choice(view.retrieval, 3)
                press(wx.WXK_TAB)
                pump(lambda: wx.Window.FindFocus() is view.ranking)
                observe_ranking('thematic enables the default diversity choice', 3, 0,
                                enabled=True, focused='ranking')
                tab_to(view.query, reverse=True)
                require(simulator.Text(b'railway'), 'Windows refused the native search query.')
                report['keyboard_events'].append(dict(text='railway'))
                pump(lambda: view.query.GetValue() == 'railway')
                press(wx.WXK_RETURN)
                verify_search('diverse', ('rank-a', 'rank-c', 'rank-b'))
                first = tuple(view.controller.rows)
                tab_to(view.ranking, reverse=True)
                select_choice(view.ranking, 1)
                pump(lambda: not view.controller.rows and view.controller.service.current is None)
                checked('native ranking change withdraws previous results and continuation',
                        view.controller.next_cursor is None and not view.next_button.IsEnabled())
                try:
                    view.controller.service.copy(first[0], 'quote')
                except ValueError:
                    report['checks'].append('previous source handle is rejected after native ranking change')
                else:
                    raise AssertionError('A previous source handle survived a native ranking change.')
                observe_ranking('native Down selects relevance with its independent provider value', 3, 1,
                                enabled=True, focused='ranking')
                tab_to(view.query, reverse=True)
                press(wx.WXK_RETURN)
                verify_search('relevance', ('rank-a', 'rank-b', 'rank-c'))
                before, after = report['ranking_searches']
                checked('ranking changes order while preserving every source quotation and citation',
                        {row['edition']: row for row in before['rows']} ==
                        {row['edition']: row for row in after['rows']})
                tab_to(view.retrieval, reverse=True)
                select_choice(view.retrieval, 4)
                observe_ranking('semantic enables the retained relevance choice without running a model', 4, 1,
                                enabled=True, focused='retrieval')
                select_choice(view.retrieval, 0)
                observe_ranking('literal disables the retained relevance choice', 0, 1,
                                enabled=False, focused='retrieval')
                press(wx.WXK_TAB)
                pump(lambda: wx.Window.FindFocus() is view.presentation)
                checked('native Tab skips the disabled ranking control for literal search',
                        not view.controller.rows and view.controller.service.current is None)
                press(wx.WXK_ESCAPE)
            except BaseException:
                failures.append(traceback.format_exc())
                if view._window_alive and view.window.IsModal():
                    view.window.EndModal(wx.ID_CANCEL)

        timers.append(wx.CallLater(150, ranking_scenario))
        timers.append(wx.CallLater(max(1, int(1000 * (deadline - monotonic()))), watchdog))
        view.show()
        require(not failures, '\n'.join(failures))
        checked('native ranking workflow releases the real modal owner', frame.IsEnabled())
        checked('original source and host library remain exact',
                sha256(original.read_bytes()).hexdigest() == digest and frame.active == active)
        checked('all ranking source assets remain byte exact', all(
            sha256(path.read_bytes()).hexdigest() == expected
            for path, expected in ranking_sources.values()))
        report['original_source_sha256'] = digest
        report['ranking_source_sha256'] = {key: value[1] for key, value in ranking_sources.items()}
        report['source_module_sha256'] = {}
        for module in (desktop_app, federated_search):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(CHECKOUT / 'src/carr_library'),
                    'A tested production module came from outside exact source.')
            report['source_module_sha256'][module.__name__] = sha256(path.read_bytes()).hexdigest()
        report['status'] = 'PASS'
    finally:
        try:
            for timer in timers:
                timer.Stop()
            if view is not None and view._window_alive:
                view.controller.dispose()
                view.window.Destroy()
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
            gui.Yield()
        finally:
            del activation
            if temporary is not None:
                temporary.cleanup()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', source_commit=args.source_commit, language=args.language,
                  checks=[], keyboard_events=[], native_providers=[], nvda='NOT_RUN',
                  manual_keyboard='NOT_RUN', application_install='NOT_RUN')
    try:
        require(20 <= args.timeout <= 180, 'Use a bounded 20–180 second timeout.')
        run(args, report)
    except BaseException:
        report['status'] = 'FAIL'
        report['error'] = traceback.format_exc()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
