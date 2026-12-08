"""Source-only native Windows assistant controls -> ordinary StudioController.

The model response is synthetic; button command events are programmatic.
Opt-in keyboard cases additionally test OS-injected Tab/Shift+Tab and Ctrl+Enter.
The first six cases observe the detached controller; two additional cases open
the actual Studio dialog and edit through native controls. No neural speech, physical keyboard, NVDA or installed build
claim follows from this probe.
"""
import faulthandler
import json
import os
import sys
import time

import pytest

from tests.assistant.test_res06_local_director_piper import case, response
from tests.assistant.test_res06_registered_profile_handoff import VOICE


@pytest.fixture(autouse=True)
def native_watchdog():
    # A nested native modal or a driver call can block the wx event loop:
    # in that case wx.CallLater deadlines cannot fire. Never report success.
    faulthandler.dump_traceback_later(120, repeat=False, exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


_SCENARIOS = ['approve', 'decline', 'invalid-json', 'missing-source',
    'unknown-voice-draft', 'unknown-voice-render', 'full-studio-uk', 'full-studio-en']
if os.environ.get('RES06_NATIVE_KEYBOARD') == '1':
    _SCENARIOS += ['keyboard-full-studio-uk', 'keyboard-full-studio-en']


@pytest.mark.parametrize('scenario', _SCENARIOS)
def test_native_assistant_review_handoff(case, monkeypatch, scenario):
    keyboard = scenario.startswith('keyboard-')
    scenario = scenario.removeprefix('keyboard-')
    assert sys.platform == 'win32', 'Run this explicit native probe on Windows.'
    import wx
    from carr_library.assistant.proposal_review import format_model_proposal_review
    from carr_library.providers import DirectTransport
    from carr_library.ui.assistant_dialog import show_assistant
    from carr_library.ui.audio_studio import AudioStudioActions, AudioStudioDialog, _studio_text

    probe, service, scope, profile, engine = case
    script = probe.script_for(VOICE)
    model_calls = []

    def fixture_post(*args, **kwargs):
        model_calls.append(True)
        return response(probe, probe.exact_arguments(script))

    monkeypatch.setattr(DirectTransport, 'post', fixture_post)
    reviewed, _ = probe.propose_fixture(service, scope, script, profile.id,
                                      selected_voice=VOICE)
    document = {key: value for key, value in reviewed.to_dict().items() if key != 'scope'}
    # Distinguish an inert editable placeholder from permission to render.
    if scenario in ('unknown-voice-draft', 'unknown-voice-render'):
        step = document['steps'][0]
        assert step['tool'] == 'audio.plan' and VOICE in step['arguments']['text']
        step['arguments']['text'] = step['arguments']['text'].replace(VOICE, 'unselected:voice')
        if scenario == 'unknown-voice-render':
            step['tool'] = 'audio.produce'
    elif scenario == 'missing-source':
        del document['steps'][0]['arguments']['text']
    draft, _ = format_model_proposal_review('Synthetic authorized scene', document, language='uk')
    assert len(model_calls) == 1
    assert service.store.identities() == () and engine.calls == []

    if scenario == 'invalid-json':
        draft = '{invalid'

    app = wx.GetApp() or wx.App(False)
    # Turn wx debug assertions into observable exceptions instead of a native
    # assertion message box that would block an unattended test indefinitely.
    app.SetAssertMode(wx.APP_ASSERT_EXCEPTION)

    def trace(stage):
        print(f'RES06 native {scenario} keyboard={keyboard}: {stage}', file=sys.stderr, flush=True)

    def send_key(target, key, modifiers=0):
        # UIActionSimulator generates OS keyboard input. Never send it to an
        # unrelated foreground window. This is only an opt-in isolated desktop
        # probe, not physical keyboard or screen-reader acceptance.
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetAncestor.restype = wintypes.HWND
        root = user32.GetAncestor(target.GetHandle(), 2)  # GA_ROOT
        assert root and user32.GetForegroundWindow() == root, 'No isolated foreground test dialog'
        assert wx.Window.FindFocus() == target, 'Expected keyboard focus before input'
        assert wx.UIActionSimulator().Char(key, modifiers), 'OS keyboard injection failed'

    trace('creating frame')
    frame = wx.Frame(None, title='RES-06 isolated native source probe')
    frame.library = service.app
    frame.active = ()
    frame.ui_language = 'en' if scenario == 'full-studio-en' else 'uk'
    frame.Show()
    failures, observations = [], []
    phase = 'start'
    controls = {}
    deadline = time.monotonic() + 90

    full_studio = scenario.startswith('full-studio-')
    approvals = ('approve', 'full-studio-uk', 'full-studio-en')
    native_observations = []
    studio_active = False
    assistant_dialog = None

    def native_studio(controller, *, first):
        # The existing synthetic registry is the only voice authority in this probe.
        controller.registry = service.production._registry()
        trace(f'constructing Studio first={first}')
        studio = AudioStudioDialog(frame, controller)
        trace('Studio constructed')
        state = []
        errors = []
        until = time.monotonic() + 30
        preview_sent = False

        def normalize(value):
            return value.replace('\r\n', '\n')

        def inspect():
            nonlocal preview_sent
            try:
                assert time.monotonic() < until, 'Studio voice discovery timed out'
                if studio.busy:
                    wx.CallLater(30, inspect)
                    return
                if not preview_sent:
                    trace('Studio voice discovery settled; checking modal controls')
                    assert studio.dialog.IsModal() and studio.dialog.IsShown()
                    assert studio.notebook.GetPageCount() == 4
                    assert isinstance(studio.script, wx.TextCtrl) and studio.script.IsEditable()
                    assert isinstance(studio.plan_text, wx.TextCtrl) and not studio.plan_text.IsEditable()
                    assert studio.script.GetName() and studio.plan_text.GetName()
                    assert normalize(studio.script.GetValue()) == normalize(script)
                    assert controller.script == script
                    if first:
                        studio.script.SetValue(probe.script_for(VOICE, edited=True))
                    button = next(control for control in studio.controls
                        if isinstance(control, wx.Button) and control.GetName() == _studio_text(studio, 'Preview plan'))
                    assert button.IsEnabled()
                    preview_sent = True
                    if keyboard:
                        studio.script.SetFocus()
                        trace('sending native Ctrl+Enter from Script')
                        send_key(studio.script, wx.WXK_RETURN, wx.MOD_CONTROL)
                        wx.CallLater(30, inspect)
                        return
                    else:
                        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
                        event.SetEventObject(button)
                        trace('dispatching Studio Preview')
                        assert button.GetEventHandler().ProcessEvent(event)
                        trace('Studio Preview returned')
                if keyboard and studio.notebook.GetSelection() != 2:
                    wx.CallLater(30, inspect)
                    return
                expected = probe.script_for(VOICE, edited=True) if first else script
                assert controller.script == expected
                probe.check_plan(controller.plan(), expected, VOICE, edited=first)
                assert studio.notebook.GetSelection() == 2
                assert normalize(studio.plan_text.GetValue()) == normalize(controller.preview())
                assert controller.project_path is None and not engine.calls
                state.append(True)
            except BaseException as exc:
                errors.append(exc)
                trace(f'Studio inspection failed: {exc!r}')
            finally:
                if state or errors:
                    # Test-only discard: do not exercise Save or authorize rendering.
                    if studio.dialog.IsModal():
                        studio.dialog.EndModal(wx.ID_CANCEL)

        wx.CallLater(30, inspect)
        trace('entering Studio modal')
        studio.show()
        trace('Studio modal returned')
        if errors:
            raise errors[0]
        assert state == [True]
        native_observations.append(first)

    class CapturedStudio:
        def __init__(self, parent, controller):
            assert parent is frame
            self.controller = controller

        def show(self):
            nonlocal studio_active
            # Real AudioStudioActions.open_plan reconstructed this controller.
            probe.check_plan(self.controller.plan(), script, VOICE)
            observations.append(self.controller)
            if full_studio:
                studio_active = True
                try:
                    native_studio(self.controller, first=len(observations) == 1)
                except BaseException as exc:
                    # Production reports open failures in its status field; keep
                    # the original test exception as evidence rather than losing it.
                    failures.append(exc)
                    trace(f'Studio open failed: {exc!r}')
                    raise
                finally:
                    studio_active = False
            elif len(observations) == 1:
                assert self.controller.edit_script(probe.script_for(VOICE, edited=True))
                probe.check_plan(self.controller.plan(), probe.script_for(VOICE, edited=True),
                                 VOICE, edited=True)
            else:
                assert self.controller is not observations[0]
                assert self.controller.script == script

    frame.audio_studio_actions = AudioStudioActions(frame, studio_factory=CapturedStudio)

    def fire(key):
        button = controls[key]
        assert isinstance(button, wx.Button) and button.IsEnabled(), key
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event), key

    def no_dispatch():
        assert service.store.identities() == ()
        assert engine.calls == [] and not list(scope.output_root.iterdir())

    def abort():
        # A failed assertion must not generate a second assertion by clicking a
        # disabled parent button. Let the active child modal finish first, then
        # use the normal EVT_CLOSE handler; keep the original failure.
        if studio_active:
            wx.CallLater(30, abort)
            return
        assert assistant_dialog is not None
        assistant_dialog.Close()

    def tick():
        nonlocal phase
        try:
            if failures:
                abort()
                return
            assert time.monotonic() < deadline, 'Native state timed out: ' + phase
            # ShowModal pumps timers. Observations are appended on entry, not
            # return, so neither the second Open nor Close may run while the
            # child owns the native modal loop.
            if studio_active:
                wx.CallLater(30, tick)
                return
            if phase == 'keyboard-start':
                if wx.Window.FindFocus() == controls['preview']:
                    phase = 'keyboard-forward'
                    send_key(controls['preview'], wx.WXK_TAB)
            elif phase == 'keyboard-forward':
                if wx.Window.FindFocus() == controls['model']:
                    phase = 'keyboard-backward'
                    send_key(controls['model'], wx.WXK_TAB, wx.MOD_SHIFT)
            elif phase == 'keyboard-backward':
                if wx.Window.FindFocus() == controls['preview']:
                    no_dispatch()
                    trace('native Tab and Shift+Tab reached expected controls')
                    phase = 'previewed'
                    fire('preview')
            elif phase == 'previewed' and controls['preview'].IsEnabled():
                no_dispatch()
                if scenario in ('invalid-json', 'missing-source', 'unknown-voice-render'):
                    assert not controls['run'].IsEnabled()
                    assert not controls['studio'].IsEnabled()
                    phase = 'done'
                    fire('close')
                    return
                assert controls['run'].IsEnabled()
                assert not controls['studio'].IsEnabled()
                if scenario in ('decline', 'unknown-voice-draft'):
                    phase = 'done'
                    fire('close')
                    return
                controls['instruction'].SetValue(draft + ' ')
                phase = 'invalidated'
            elif phase == 'invalidated' and not controls['run'].IsEnabled():
                no_dispatch()
                phase = 'repreviewed'
                fire('preview')
            elif phase == 'repreviewed' and controls['run'].IsEnabled():
                no_dispatch()
                phase = 'executed'
                fire('run')
            elif phase == 'executed' and controls['studio'].IsEnabled():
                assert len(service.store.identities()) == 1
                assert not engine.calls and not list(scope.output_root.iterdir())
                phase = 'first-open'
                fire('studio')
            elif phase == 'first-open' and observations and controls['studio'].IsEnabled():
                if full_studio:
                    assert native_observations == [True]
                phase = 'second-open'
                fire('studio')
            elif (phase == 'second-open' and len(observations) == 2
                    and controls['close'].IsEnabled()):
                if full_studio:
                    assert native_observations == [True, False]
                assert observations[0].script != script and observations[1].script == script
                phase = 'done'
                fire('close')
                return
            wx.CallLater(30, tick)
        except BaseException as exc:
            failures.append(exc)
            abort()

    def ready(dialog, rows):
        nonlocal phase, assistant_dialog
        assistant_dialog = dialog
        try:
            controls.update(rows)
            assert isinstance(dialog, wx.Dialog)
            assert isinstance(rows['instruction'], wx.TextCtrl)
            assert isinstance(rows['review'], wx.TextCtrl) and not rows['review'].IsEditable()
            assert not rows['run'].IsEnabled() and not rows['studio'].IsEnabled()
            rows['output'].SetValue(str(scope.output_root))
            rows['budget'].SetValue(str(probe.BUDGET // (1024 ** 2)))
            rows['instruction'].SetValue(draft)
            if keyboard:
                phase = 'keyboard-start'
                controls['preview'].SetFocus()
            else:
                phase = 'previewed'
                fire('preview')
            wx.CallLater(30, tick)
        except BaseException as exc:
            failures.append(exc)
            abort()

    try:
        trace('entering assistant modal')
        show_assistant(frame, production=service.production, on_ready=ready)
        trace(f'assistant modal returned: {phase}')
        if failures:
            raise failures[0]
        assert phase == 'done'
        assert len(model_calls) == 1
        assert not engine.calls and not list(scope.output_root.iterdir())
        if scenario in approvals:
            assert len(observations) == 2 and len(service.store.identities()) == 1
            if full_studio:
                assert native_observations == [True, False]
        else:
            assert not observations
            no_dispatch()
    finally:
        frame.Destroy()
        app.Yield()
