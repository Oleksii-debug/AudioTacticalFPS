"""Source-only native Windows assistant controls -> ordinary StudioController.

The model response is synthetic; button command events are programmatic.
The Studio factory observes the actual detached controller instead of displaying
the Studio window. No neural speech, physical keyboard, NVDA or installed build
claim follows from this probe.
"""
import json
import sys
import time

import pytest

from tests.assistant.test_res06_local_director_piper import case, response
from tests.assistant.test_res06_registered_profile_handoff import VOICE


@pytest.mark.parametrize('scenario', ['approve', 'decline', 'invalid-json', 'missing-source',
    'unknown-voice-draft', 'unknown-voice-render'])
def test_native_assistant_review_handoff(case, monkeypatch, scenario):
    assert sys.platform == 'win32', 'Run this explicit native probe on Windows.'
    import wx
    from carr_library.assistant.proposal_review import format_model_proposal_review
    from carr_library.providers import DirectTransport
    from carr_library.ui.assistant_dialog import show_assistant
    from carr_library.ui.audio_studio import AudioStudioActions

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
    frame = wx.Frame(None, title='RES-06 isolated native source probe')
    frame.library = service.app
    frame.active = ()
    frame.ui_language = 'uk'
    frame.Show()
    failures, observations = [], []
    phase = 'start'
    controls = {}
    deadline = time.monotonic() + 90

    class CapturedStudio:
        def __init__(self, parent, controller):
            assert parent is frame
            self.controller = controller

        def show(self):
            # Real AudioStudioActions.open_plan reconstructed this controller.
            probe.check_plan(self.controller.plan(), script, VOICE)
            observations.append(self.controller)
            if len(observations) == 1:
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

    def tick():
        nonlocal phase
        try:
            assert time.monotonic() < deadline, 'Native state timed out: ' + phase
            if phase == 'previewed' and controls['preview'].IsEnabled():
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
                phase = 'second-open'
                fire('studio')
            elif phase == 'second-open' and len(observations) == 2:
                assert observations[0].script != script and observations[1].script == script
                phase = 'done'
                fire('close')
                return
            wx.CallLater(30, tick)
        except BaseException as exc:
            failures.append(exc)
            fire('close')

    def ready(dialog, rows):
        nonlocal phase
        try:
            controls.update(rows)
            assert isinstance(dialog, wx.Dialog)
            assert isinstance(rows['instruction'], wx.TextCtrl)
            assert isinstance(rows['review'], wx.TextCtrl) and not rows['review'].IsEditable()
            assert not rows['run'].IsEnabled() and not rows['studio'].IsEnabled()
            rows['output'].SetValue(str(scope.output_root))
            rows['budget'].SetValue(str(probe.BUDGET // (1024 ** 2)))
            rows['instruction'].SetValue(draft)
            phase = 'previewed'
            fire('preview')
            wx.CallLater(30, tick)
        except BaseException as exc:
            failures.append(exc)
            fire('close')

    try:
        show_assistant(frame, production=service.production, on_ready=ready)
        if failures:
            raise failures[0]
        assert phase == 'done'
        assert len(model_calls) == 1
        assert not engine.calls and not list(scope.output_root.iterdir())
        if scenario == 'approve':
            assert len(observations) == 2 and len(service.store.identities()) == 1
        else:
            assert not observations
            no_dispatch()
    finally:
        frame.Destroy()
        app.Yield()
