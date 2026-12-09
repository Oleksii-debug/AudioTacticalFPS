"""Actual native research dialog and one approved request to an owned local Qwen.

Run only on a disposable GitHub-hosted Windows runner. The parent qualification
owns the real server, pinned model identity and process egress restrictions.
This child never starts a service, installs an app, or substitutes a model backend.
"""
import argparse
import ctypes
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[2]
ENDPOINT = 'http://127.0.0.1:18089/v1'
MODEL = 'qwen2.5-7b-instruct-q4_k_m'
PRIVATE_NOTE = 'PRIVATE-NATIVE-RESEARCH-NOTE-DO-NOT-SEND'
TEXTS = {
    'native-1924': 'The 1924 harbor survey recorded exactly 17 sealed parcels.',
    'native-1976': 'The 1976 harbor survey recorded exactly 29 sealed parcels.',
}
EXPECTED = {
    'en': {
        'title': 'Answers from saved sources',
        'instruction': 'According to each edition, how many sealed parcels were recorded? Include each edition year and count as digits.',
        'none': 'Abstained: no saved, verified evidence was selected.',
        'result': 'Generated analysis and cited evidence',
        'source': 'Selected source excerpt and exact reference',
        'model': 'Local model connection',
        'review': 'Exact request preview',
        'approve': 'Approve one local request',
        'cancel': 'Cancel',
        'consent': 'Reviewed local request',
    },
    'uk': {
        'title': 'Відповіді за збереженими джерелами',
        'instruction': 'Підсумуй кількість запечатаних пакунків у кожному виданні. Наведи роки видань і кількості цифрами.',
        'none': 'Відповідь не сформовано: не вибрано збережених перевірених цитат.',
        'result': 'Згенерований аналіз і цитовані матеріали',
        'source': 'Вибраний уривок джерела й точне посилання',
        'model': 'Підключення локальної моделі',
        'review': 'Точний попередній перегляд запиту',
        'approve': 'Дозволити один локальний запит',
        'cancel': 'Скасувати',
        'consent': 'Переглянутий локальний запит',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run(args, report):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted',
            'Use a disposable GitHub-hosted Windows runner.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use Python -I -B -X utf8 for the uninstalled source probe.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'This probe qualifies uninstalled source only.')
    head = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                   cwd=CHECKOUT, text=True, timeout=10).strip()
    require(head == args.source_commit, 'The checkout does not match the requested source.')
    sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT), str(Path(__file__).resolve().parent)]
    import wx
    from carr_library.application import LibraryApp
    from carr_library.providers import ProfileStore, ProviderProfile
    from carr_library.ui import desktop_app, grounded_research
    from native_federated_provider_smoke import validate_rows
    from probe_literature_matrix_providers import ROLES, observe

    names = EXPECTED[args.language]
    app = LibraryApp(args.output / 'library')
    workspace = app.create_workspace('Native grounded research')
    topic = app.create_topic(workspace, 'Selected two editions')
    originals = {}
    for edition, raw in TEXTS.items():
        book = app.add_text(workspace, 'Harbor survey', raw, work_id='native-survey',
            edition_id=edition, edition=edition.removeprefix('native-'), authors=('Synthetic Survey Office',))
        hit, = app.search(workspace, raw, mode='phrase')
        app.save_hit(workspace, topic, hit.ref, hit.revision, PRIVATE_NOTE)
        path = app.assets.resolve(book['asset'])
        originals[edition] = (path, sha256(path.read_bytes()).hexdigest())
    saved = app.evidence(workspace, topic)
    profile = ProviderProfile('native-qwen', 'Owned local Qwen qualification', 'openai-compatible',
                              ENDPOINT, MODEL, ('llm',), local=True)
    ProfileStore(app.root / 'api-connections.json').save(profile)
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    deadline = monotonic() + 600
    timers, failures = [], []
    frame = view = None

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
        raise TimeoutError('The actual local-model research workflow exceeded 600 seconds.')

    def press(key, modifiers=wx.MOD_NONE, *, owner=None):
        owner = owner or view.window
        require(int(foreground() or 0) == int(owner.GetHandle()),
                'Only the owned research dialog or its exact consent may receive a native key.')
        require(simulator.Char(key, modifiers), 'Windows refused a native keyboard event.')
        report['keyboard_events'].append(dict(key=key, modifiers=modifiers))

    def tab_to(control, *, reverse=False):
        for _ in range(40):
            if wx.Window.FindFocus() is control:
                return
            previous = wx.Window.FindFocus()
            press(wx.WXK_TAB, wx.MOD_SHIFT if reverse else wx.MOD_NONE)
            pump(lambda: wx.Window.FindFocus() is not previous)
        raise AssertionError('Native Tab navigation did not reach the requested research control.')

    def click_by_key(button):
        tab_to(button)
        press(wx.WXK_SPACE)

    def ledger_rows():
        path = app.root / 'api-operations.sqlite'
        if not path.exists():
            return ()
        with sqlite3.connect(path) as db:
            return tuple(db.execute('SELECT request_hash,state,output_sha256 FROM operation ORDER BY rowid'))

    def observe_text(label, control, name, value, *, focus, readonly=True):
        wanted = [dict(control=label, hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=ROLES['text'][0], expected_msaa_role=ROLES['text'][1],
            expected_focus=focus, expected_readonly=readonly, value_pattern='multiline', expected_value=value)]
        entry = dict(state=label, status='FAIL', targets=wanted, rows=[])
        report['native_providers'].append(entry)
        entry['rows'] = observe(gui, wanted, min(15, max(.1, deadline - monotonic())))
        require(not failures, '\n'.join(failures))
        validate_rows(wanted, entry['rows'])
        entry['status'] = 'PASS'

    def consent(approve):
        stop = monotonic() + 20
        outcome = {'handled': False}

        def act():
            try:
                current = getattr(view, 'confirmation', None)
                if current is None or not current[0].IsModal():
                    require(monotonic() < stop, 'The native one-call confirmation did not open.')
                    timers.append(wx.CallLater(50, act))
                    return
                dialog, details, yes, no = current
                require(int(foreground() or 0) == int(dialog.GetHandle()),
                        'The owned consent dialog must have native foreground.')
                require(wx.Window.FindFocus() is no, 'One-call consent must initially focus Cancel.')
                checked('native consent identifies the exact local endpoint and model',
                        ENDPOINT in details.GetValue() and MODEL in details.GetValue())
                if approve:
                    press(wx.WXK_TAB, wx.MOD_SHIFT, owner=dialog)
                    pump(lambda: wx.Window.FindFocus() is yes)
                    require(yes.GetName() == names['approve'], 'The native approval has the wrong localized name.')
                    press(wx.WXK_SPACE, owner=dialog)
                else:
                    require(no.GetName() == names['cancel'], 'The native cancellation has the wrong localized name.')
                    press(wx.WXK_SPACE, owner=dialog)
                outcome['handled'] = True
            except BaseException:
                failures.append(traceback.format_exc())
                current = getattr(view, 'confirmation', None)
                if current is not None and current[0].IsModal():
                    current[0].EndModal(wx.ID_CANCEL)
        timers.append(wx.CallLater(100, act))
        click_by_key(view.buttons['run'])
        pump(lambda: outcome['handled'] and getattr(view, 'confirmation', None) is None)

    try:
        frame = desktop_app.DesktopFrame(app, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        pump(lambda: frame.active is not None and not frame.working)
        frame._open_workspace(workspace, topic)
        pump(lambda: frame.active == (workspace, topic) and not frame.working)
        view = grounded_research.NativeGroundedResearch(frame)

        def scenario():
            try:
                pump(lambda: not frame.working and not view.controller.busy
                     and len(view.controller.records) == 2
                     and int(foreground() or 0) == int(view.window.GetHandle()))
                checked('native controls start with no implicit source or model selection',
                        view.model.GetSelection() == -1
                        and not any(view.evidence.IsChecked(i) for i in range(2))
                        and not ledger_rows())
                # Exercise a separate declared task in the Ukrainian run.
                tab_to(view.task)
                press(wx.WXK_HOME)
                pump(lambda: view.task.GetSelection() == 0)
                if args.language == 'uk':
                    press(wx.WXK_DOWN)
                    pump(lambda: view.task.GetSelection() == 1)
                tab_to(view.instruction)
                require(wx.TheClipboard.Open(), 'The disposable Windows clipboard is unavailable.')
                try:
                    require(wx.TheClipboard.SetData(wx.TextDataObject(names['instruction'])),
                            'The synthetic instruction could not be placed on the owned clipboard.')
                finally:
                    wx.TheClipboard.Close()
                press(ord('A'), wx.MOD_CONTROL)
                press(ord('V'), wx.MOD_CONTROL)
                pump(lambda: view.instruction.GetValue() == names['instruction'])
                report['keyboard_events'].append(dict(paste_sha256=sha256(names['instruction'].encode('utf-8')).hexdigest()))
                click_by_key(view.buttons['preview'])
                pump(lambda: not view.controller.busy and view.result.GetValue() == names['none'])
                checked('empty selected evidence abstains locally without a model operation', not ledger_rows())
                tab_to(view.result)
                observe_text('no-evidence abstention', view.result, names['result'], names['none'], focus=True)
                tab_to(view.evidence, reverse=True)
                press(wx.WXK_HOME)
                pump(lambda: view.evidence.GetSelection() == 0)
                press(wx.WXK_SPACE)
                pump(lambda: view.evidence.IsChecked(0))
                press(wx.WXK_DOWN)
                pump(lambda: view.evidence.GetSelection() == 1)
                press(wx.WXK_SPACE)
                pump(lambda: view.evidence.IsChecked(1))
                click_by_key(view.buttons['preview'])
                pump(lambda: not view.controller.busy and view.controller.prepared is not None)
                checked('an unselected model never contacts a service or enables approval',
                        not view.buttons['run'].IsEnabled() and not ledger_rows())
                tab_to(view.model, reverse=True)
                press(wx.WXK_HOME)
                pump(lambda: view.model.GetSelection() == 0 and view.controller.prepared is None)
                click_by_key(view.buttons['preview'])
                pump(lambda: not view.controller.busy and view.buttons['run'].IsEnabled())
                prepared = view.controller.prepared
                request_hash = prepared.request.fingerprint(profile)
                checked('the reviewed prompt includes both exact sources and excludes private notes',
                        len(prepared.sources) == 2 and PRIVATE_NOTE not in prepared.request.text
                        and all(raw in prepared.request.text for raw in TEXTS.values()))
                consent(False)
                checked('native Cancel withdraws consent without creating a model operation',
                        not ledger_rows() and view.controller.prepared is prepared)
                consent(True)
                pump(lambda: not view.controller.busy and not frame.working)
                result = view.controller.last_result
                checked('the actual local model returned a cited draft in the selected mode and language',
                        result is not None and result.status == 'draft' and result.language == args.language
                        and result.mode == ('summary' if args.language == 'uk' else 'answer'))
                support_editions = {support.anchor.identity.edition_id for claim in result.claims
                                    for support in claim.supports}
                checked('both source editions remain independently cited in the real response',
                        support_editions == set(TEXTS) and all(
                            support.anchor.quote in TEXTS[support.anchor.identity.edition_id]
                            for claim in result.claims for support in claim.supports))
                joined = ' '.join(claim.text for claim in result.claims)
                numbers = set(re.findall(r'(?<!\d)\d+(?!\d)', joined))
                checked('the actual draft includes both edition years and parcel counts as complete digit tokens',
                        {'1924', '1976', '17', '29'} <= numbers)
                if args.language == 'uk':
                    checked('the actual Ukrainian draft contains Ukrainian-script reasoning',
                            any('\u0400' <= character <= '\u04ff' for character in joined))
                checked('the result preserves explicit reasoning-versus-quotation status',
                        result.factual_support == 'NOT_ASSESSED' and PRIVATE_NOTE not in result.render_text())
                operations = ledger_rows()
                checked('exactly one approved local operation completed with a response digest',
                        len(operations) == 1 and operations[0][0] == request_hash
                        and operations[0][1] == 'complete' and len(operations[0][2] or '') == 64)
                tab_to(view.result)
                observe_text('actual model cited output', view.result, names['result'], result.render_text(), focus=True)
                tab_to(view.citations)
                press(wx.WXK_END)
                pump(lambda: not view.controller.busy and wx.Window.FindFocus() is view.source)
                source = view.controller.cited_sources[-1]
                checked('native End selected the second cited edition and its exact original quotation',
                        view.citations.GetSelection() == 1 and source == prepared.sources[1]
                        and source.anchor.quote == TEXTS[source.anchor.identity.edition_id])
                observe_text('freshly verified cited source', view.source, names['source'],
                             source.citation + '\n\n' + source.anchor.quote, focus=True)
                checked('citation navigation creates no second model operation', ledger_rows() == operations)
                report['model_calls'] = 1
                report['request_sha256'] = request_hash
                report['response_sha256'] = operations[0][2]
                report['snapshot_sha256'] = result.snapshot_sha256
                report['claims'] = [dict(text=claim.text, supports=[dict(source_id=s.source_id,
                    edition=s.anchor.identity.edition_id, revision=s.anchor.identity.revision,
                    quote=s.anchor.quote, quote_sha256=s.quote_sha256, citation=s.citation)
                    for s in claim.supports]) for claim in result.claims]
                report['factual_support'] = result.factual_support
                press(wx.WXK_ESCAPE)
            except BaseException:
                failures.append(traceback.format_exc())
                view.controller.stop()
                current = getattr(view, 'confirmation', None)
                if current is not None and current[0].IsModal():
                    current[0].EndModal(wx.ID_CANCEL)
                if view.controller.alive and view.window.IsModal():
                    view.close()

        def watchdog():
            failures.append('The actual grounded research UI exceeded its bounded deadline.')
            view.controller.stop()
            current = getattr(view, 'confirmation', None)
            if current is not None and current[0].IsModal():
                current[0].EndModal(wx.ID_CANCEL)
            if view.controller.alive and view.window.IsModal():
                view.close()

        timers.append(wx.CallLater(150, scenario))
        timers.append(wx.CallLater(max(1, int(1000 * (deadline - monotonic()))), watchdog))
        view.show()
        require(not failures, '\n'.join(failures))
        checked('native Escape releases the owner and preserves the exact selected research scope',
                frame.IsEnabled() and frame.active == (workspace, topic))
        checked('all original assets and private saved notes remain unchanged',
                all(sha256(path.read_bytes()).hexdigest() == digest for path, digest in originals.values())
                and app.evidence(workspace, topic) == saved)
        report['source_asset_sha256'] = {key: value[1] for key, value in originals.items()}
        report['source_module_sha256'] = {}
        for module in (desktop_app, grounded_research):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(CHECKOUT / 'src/carr_library'), 'A production module came from outside source.')
            report['source_module_sha256'][module.__name__] = sha256(path.read_bytes()).hexdigest()
        report['status'] = 'PASS'
    finally:
        for timer in timers:
            timer.Stop()
        if view is not None:
            view.controller.dispose()
        if frame is not None:
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
        # A later UI assertion may fail after the model has already replied.
        # Audit settled ledger state independently of the success-only checks.
        # An audit failure must never replace the original workflow exception.
        try:
            operations = ledger_rows()
            report['operation_count'] = len(operations)
            report['operations'] = [dict(request_sha256=request, state=state, response_sha256=digest)
                                    for request, state, digest in operations]
            established = all(state == 'cancelled_before_send' or (
                state == 'complete' and type(digest) is str
                and re.fullmatch(r'[0-9a-f]{64}', digest)) for _, state, digest in operations)
            report['model_calls'] = sum(state == 'complete' for _, state, _ in operations) if established else None
            report['model_call_count_status'] = 'ESTABLISHED' if established else 'NOT_ESTABLISHED'
            if not established:
                report['status'] = 'FAIL'
        except Exception:
            report['model_calls'] = None
            report['model_call_count_status'] = 'NOT_ESTABLISHED'
            report['ledger_audit_error'] = traceback.format_exc()
            report['status'] = 'FAIL'
        gui.Yield()
        del activation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', required=True, choices=('en', 'uk'))
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    # Never reuse, replace, or delete an earlier qualification artifact.
    args.output = args.output.absolute()
    args.output.mkdir(parents=False, exist_ok=False)
    report = dict(status='FAIL', source_commit=args.source_commit, language=args.language,
        endpoint=ENDPOINT, model=MODEL, model_calls=0, checks=[], keyboard_events=[], native_providers=[],
        application_install='NOT_RUN', manual_keyboard='NOT_RUN', nvda='NOT_RUN')
    try:
        run(args, report)
    except BaseException:
        report['error'] = traceback.format_exc()
    (args.output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
