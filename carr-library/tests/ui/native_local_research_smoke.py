"""Actual wx menu/dialog/focus/Stop route; model transport is explicitly synthetic.

Run the separately frozen actual-Qwen probe for model answer/abstention quality.
This program makes no physical keyboard, screen-reader or model-inference claim.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback

import wx

from carr_library.application import LibraryApp
from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile
from carr_library.research import local_answers
from carr_library.ui import research_answers
from carr_library.ui.desktop_app import DesktopFrame


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--require-windows', action='store_true')
    parser.add_argument('--language', choices=('uk', 'en'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.require_windows and sys.platform != 'win32':
        raise RuntimeError('This probe requires actual Windows.')
    uk = args.language == 'uk'
    labels = dict(
        title='Відповідь або підсумок за збереженими доказами' if uk else 'Answer or summarize saved evidence',
        question='Запитання або тема підсумку' if uk else 'Question or summary focus',
        task='Дослідницьке завдання' if uk else 'Research task',
        profile='Локальна модель для дослідження' if uk else 'Local research model',
        consent='Перегляньте точний локальний дослідницький запит' if uk else 'Review the exact local research request',
        request='Точні уривки, дозволені для цього локального запиту' if uk else 'Exact excerpts approved for this local request',
        result='Згенерована дослідницька чернетка та оригінальні докази' if uk else 'Generated research draft and original evidence',
        generated='згенероване судження, не перевірена цитата' if uk else 'generated reasoning, not a verified quotation',
        saving='Збереження згенерованої дослідницької нотатки' if uk else 'Saving generated research note',
    )
    checks, failures, timers, calls = [], [], [], []
    state = dict(phase='consent-cancel', stopped=False, complete=False)

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)

    def fail(message):
        failures.append(message)
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        gui.ExitMainLoop()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False
    gui = ProbeApp(False)

    def later(callback, milliseconds=25):
        def guarded():
            if failures:
                return
            try:
                callback()
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(milliseconds, guarded))

    def wait_for(predicate, action, description, seconds=15):
        deadline = monotonic() + seconds
        def poll():
            value = predicate()
            if value:
                action(value)
            elif monotonic() >= deadline:
                raise TimeoutError('Waiting for ' + description)
            else:
                later(poll)
        later(poll)

    def dialog(title, field=None):
        return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
            and w.IsShown() and w.GetTitle() == title and (field is None or hasattr(w, field))), None)

    def click(control):
        check('native enabled button: ' + control.GetLabel(), control.IsEnabled())
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, control.GetId())
        event.SetEventObject(control)
        check('native button event handled', control.GetEventHandler().ProcessEvent(event))

    with TemporaryDirectory(prefix='carr-native-research-draft-') as tmp:
        app = LibraryApp(Path(tmp) / 'library')
        workspace = app.create_workspace('Synthetic research')
        topic = app.create_topic(workspace, 'Selected evidence')
        raw = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
        app.add_text(workspace, 'Original edition', raw, edition='First')
        hit, = app.search(workspace, raw)
        evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Existing independent note')
        original = app.evidence(workspace, topic)[0]
        assets = {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}
        profile = ProviderProfile('native-fixture', 'Synthetic local transport', 'openai-compatible',
            'http://127.0.0.1:18089/v1', 'explicit-native-fixture', ('llm',), local=True)
        ProfileStore(app.root / 'api-connections.json').save(profile)

        class Transport:
            def post(self, selected, route, body, headers, *, cancelled, **options):
                calls.append(json.loads(body))
                if state['phase'] == 'stop':
                    while not cancelled():
                        sleep(.02)
                    state['stopped'] = True
                    raise InterruptedError('Synthetic model transport cooperatively stopped.')
                claim = 'Спостереження тривало 37 хвилин.' if uk else 'The observation lasted 37 minutes.'
                output = dict(schema=local_answers.SCHEMA, status='answer',
                    claims=[dict(text=claim, evidence=['E1'])], reason='')
                return json.dumps(dict(model=selected.model, choices=[dict(index=0, finish_reason='stop',
                    message=dict(role='assistant', content=json.dumps(output, ensure_ascii=False)))]),
                    ensure_ascii=False).encode('utf-8')

        frame = DesktopFrame(app, ui_language=args.language)
        frame.SetSize((1180, 900))
        frame.research_answer_actions.gateway_factory = lambda path: ProviderGateway(BudgetLedger(path), transport=Transport())
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()

        def ready():
            return not frame.working and not frame.busy

        def invoke():
            binding = frame.keyboard_commands.bindings[research_answers.COMMAND_ID]
            check('shared command registry owns localized menu',
                binding.item.GetItemLabelText() == labels['title'] + '...')
            wait_for(lambda: dialog(labels['title'], 'question'), question_dialog, 'question dialog')
            event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(frame)
            check('ordinary native research command handled', frame.GetEventHandler().ProcessEvent(event))

        def question_dialog(value):
            check('native question and task accessible names', value.question.GetName() == labels['question']
                  and value.mode.GetName() == labels['task'])
            check('native question receives keyboard focus', wx.Window.FindFocus() is value.question)
            value.question.SetValue('Скільки хвилин тривало спостереження?' if uk else
                                    'How many minutes did the observation last?')
            wait_for(lambda: dialog(labels['profile']), profile_dialog, 'profile selection')
            click(value.FindWindow(wx.ID_OK))

        def profile_dialog(value):
            check('native local profile accessible name', value.GetName() == labels['profile'])
            value.SetSelection(0)
            wait_for(lambda: dialog(labels['consent'], 'text'), consent_dialog, 'exact consent')
            click(value.FindWindow(wx.ID_OK))

        def consent_dialog(value):
            check('exact consent is native readonly text', value.text.GetName() == labels['request']
                  and not value.text.IsEditable() and wx.Window.FindFocus() is value.text)
            check('consent includes exact source but excludes notes', raw in value.text.GetValue()
                  and original.note not in value.text.GetValue())
            if state['phase'] == 'consent-cancel':
                click(value.FindWindow(wx.ID_CANCEL))
                check('consent Cancel sent no request', calls == [] and app.evidence(workspace, topic) == (original,))
                state['phase'] = 'save'
                wait_for(ready, lambda _: invoke(), 'idle after consent Cancel')
            elif state['phase'] == 'save':
                wait_for(lambda: dialog(labels['title'], 'text'), result_dialog, 'generated draft review')
                click(value.accept)
            else:
                wait_for(lambda: len(calls) == 2 and frame.working, stop_request, 'running model request')
                click(value.accept)

        def result_dialog(value):
            check('generated draft has native accessible name and readonly focus',
                value.text.GetName() == labels['result'] and not value.text.IsEditable()
                and wx.Window.FindFocus() is value.text)
            check('generated judgment and authentic originals remain distinct',
                labels['generated'] in value.text.GetValue()
                and json.dumps(raw, ensure_ascii=False) in value.text.GetValue()
                and original.anchor.identity.revision in value.text.GetValue())
            check('preview has not changed existing notebook', app.evidence(workspace, topic) == (original,))
            click(value.accept)
            wait_for(lambda: ready() and len(app.evidence(workspace, topic)) == 2,
                     saved, 'ordinary notebook save')

        def saved(_):
            rows = app.evidence(workspace, topic)
            check('new saved draft preserves original note and exact source',
                  original in rows and len(calls) == 1 and any(labels['generated'] in r.note for r in rows))
            check('saved note reopens without another model request',
                  LibraryApp(app.root).evidence(workspace, topic) == rows and len(calls) == 1)
            state['phase'] = 'stop'
            invoke()

        def stop_request(_):
            check('existing native Stop control is enabled', frame.cancel_button.IsEnabled())
            click(frame.cancel_button)
            wait_for(lambda: ready() and state['stopped'], stopped, 'cooperative Stop')

        def stopped(_):
            check('Stop publishes no additional draft and performs no retry',
                  len(app.evidence(workspace, topic)) == 2 and len(calls) == 2)
            check('all original bytes remain unchanged', assets ==
                  {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()})
            check('ordinary frame restores scope and current operation controls',
                  ready() and frame.choice.IsEnabled() and not frame.cancel_button.IsEnabled())
            state['complete'] = True
            frame.Close()

        def open_topic(_):
            frame._open_workspace(workspace, topic)
            wait_for(lambda: ready() and frame.evidence is not None
                and frame.evidence.displayed is not None
                and frame.evidence.displayed.evidence_id == evidence,
                lambda _: invoke(), 'active saved evidence topic')

        timeout = wx.CallLater(90000, lambda: fail('Native research route exceeded 90 seconds.'))
        wait_for(ready, open_topic, 'initial desktop')
        try:
            gui.MainLoop()
        finally:
            timeout.Stop()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if frame:
                frame.Destroy()
                gui.ProcessPendingEvents()
    if not failures and not state['complete']:
        failures.append('The native route did not finish all phases.')
    report = dict(status='FAIL' if failures else 'PASS', language=args.language,
        platform=platform.system(), wx_version=wx.version(), checks=checks, errors=failures,
        model_transport='SYNTHETIC_NO_NETWORK', actual_model='NOT_RUN_BY_THIS_PROBE',
        windows_native='PASS' if not failures and sys.platform == 'win32' else 'NOT_RUN',
        physical_keyboard='NOT_RUN', nvda='NOT_RUN', source_sha256={
            m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (local_answers, research_answers)})
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
