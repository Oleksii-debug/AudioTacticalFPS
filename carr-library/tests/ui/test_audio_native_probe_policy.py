"""Probe event-turn and failure policy; this is not native Windows acceptance."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio.production import parse_script
from carr_library.ui.audio_clips import clip_values


def _probe(name):
    path = Path(__file__).resolve().parents[2] / 'scripts' / name
    spec = spec_from_file_location(name.removesuffix('.py'), path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Timer:
    def __init__(self, callback):
        self.callback, self.stopped = callback, False

    def Stop(self):
        self.stopped = True


class Control:
    def __init__(self, harness, *, name='', value='', selection=0):
        self.harness, self.name, self.value, self.selection = harness, name, value, selection

    def live(self):
        assert not self.harness.destroyed, 'A late probe callback accessed a destroyed native control.'

    def GetName(self):
        self.live()
        return self.name

    def GetValue(self):
        self.live()
        return self.value

    def SetValue(self, value):
        self.live()
        assert self.harness.shown, 'The probe edited controls before the owned modal was shown.'
        self.value = value

    def GetSelection(self):
        self.live()
        return self.selection

    def SetSelection(self, value):
        self.live()
        self.selection = value

    def SetFocus(self):
        self.live()
        # Focus becomes observable only on a subsequent native event turn.
        self.harness.CallLater(1, lambda: setattr(self.harness, 'focus', self))


class Button(Control):
    def __init__(self, harness, action):
        super().__init__(harness)
        self.action = action

    def IsEnabled(self):
        self.live()
        return True

    def GetId(self):
        return self.action

    def GetEventHandler(self):
        return self

    def ProcessEvent(self, event):
        self.live()
        assert self.harness.shown
        assert event.event_object is self
        if self.harness.reject_dispatch:
            return False
        self.harness.accept(self.action)
        return True


class Event:
    def __init__(self, event_type, identifier):
        self.identifier = identifier

    def SetEventObject(self, item):
        self.event_object = item


class ModalHarness:
    """Only the native-boundary contract, with an intentionally early ready hook."""
    def __init__(self, *, kind='clip', action='edit', book_format='epub', reject_dispatch=False,
                 reject_acceptance=False):
        self.kind, self.action, self.book_format = kind, action, book_format
        self.reject_dispatch, self.reject_acceptance = reject_dispatch, reject_acceptance
        self.frame, self.queue, self.timers = object(), [], []
        self.shown = self.modal = self.destroyed = False
        self.focus = self.result = None
        self.end_code = None
        self.status = Control(self)
        self.fields = {}
        self.buttons = {}
        self.wx = SimpleNamespace(Button=Button, CallLater=self.CallLater, CommandEvent=Event,
            EVT_BUTTON=SimpleNamespace(typeId=1), ID_OK='ok', ID_CANCEL='cancel',
            Window=SimpleNamespace(FindFocus=lambda: self.focus))
        if kind == 'clip':
            for key, value in dict(start='0', trim_start='0', duration='.5', gain_db='0',
                                   pan='0', fade_in='0', fade_out='0').items():
                self.fields[key] = Control(self, value=value)
            for key, name in dict(scene='Chapter', track='Track role', clip='Clip', title='Clip name',
                                   destination='Move to chapter', minimum='Minimum duration').items():
                self.fields[key] = Control(self, name=name)
            self.buttons = {key: Button(self, key) for key in ('edit', 'move', 'duration', 'remove', 'preview')}
        else:
            for key, name in dict(language='Publication language code', creator='Creator name (optional)',
                                  publisher='Publisher (required for DAISY)').items():
                self.fields[key] = Control(self, name=name)
        self.standard = {key: Button(self, key) for key in ('ok', 'cancel')}

    def CallLater(self, delay, callback):
        timer = Timer(callback)
        self.queue.append(timer)
        self.timers.append(timer)
        return timer

    def IsModal(self):
        return self.modal

    def IsShown(self):
        return self.shown

    def GetParent(self):
        return self.frame

    def FindWindowById(self, identifier, parent=None):
        # wx exposes this as a static lookup: omitting parent may select a
        # preceding modal whose deferred destruction has not run yet.
        assert parent is self, 'Standard button lookup escaped the owning modal.'
        return self.standard[identifier]

    def EndModal(self, code):
        self.shown, self.end_code = False, code

    def accept(self, action):
        if action == 'cancel':
            self.EndModal('cancel')
            return
        if self.kind == 'clip':
            result = dict(action=action, scene_id='scene-000001')
            if action in ('edit', 'remove', 'preview', 'move'):
                result['clip_id'] = 'clip-one'
            if action == 'edit':
                try:
                    result['values'] = clip_values({key: self.fields[key].value for key in
                        ('start', 'trim_start', 'duration', 'gain_db', 'pan', 'fade_in', 'fade_out')},
                        title=self.fields['title'].value,
                        track=('sfx', 'ambience', 'music', 'microphone')[self.fields['track'].selection])
                except ValueError as error:
                    self.status.value = str(error)
                    return
            elif action == 'move':
                assert self.fields['destination'].selection == 1
                result['scene_id'] = 'scene-000002'
            elif action == 'duration':
                result['minimum_duration'] = float(self.fields['minimum'].value)
        else:
            from carr_library.audio.publishing import language_tag, _text
            try:
                result = dict(language=language_tag(self.fields['language'].value),
                              creator=_text(self.fields['creator'].value, 'Creator', empty=True))
                if self.book_format == 'daisy-2.02':
                    result['publisher'] = _text(self.fields['publisher'].value, 'Publisher')
            except ValueError as error:
                self.status.value = str(error)
                return
        if self.reject_acceptance:
            self.status.value = 'Synthetic native validation refused the final request.'
            return
        self.result = result
        self.EndModal('ok')

    def show(self, frame, value, *, on_ready, **kwargs):
        assert frame is self.frame
        if self.kind == 'clip':
            on_ready(self, self.fields, self.buttons, self.status)
        else:
            on_ready(self, self.fields, self.status)
        # Process one queued turn while the dialog is still initializing. The
        # probe must wait, rather than dispatch a button from the ready hook.
        self.queue.pop(0).callback()
        assert self.result is None
        self.shown = self.modal = True
        for _ in range(20):
            if not self.shown:
                break
            assert self.queue, 'The native probe left an open modal without a queued next step.'
            timer = self.queue.pop(0)
            if not timer.stopped:
                timer.callback()
        assert not self.shown, 'The native probe did not settle the bounded modal.'
        self.modal, self.destroyed = False, True
        return self.result if self.end_code == 'ok' else None

    def replay_late_callbacks(self):
        # A callback already delivered by the native queue may run after Stop.
        for timer in self.timers:
            timer.callback()


PLAN = '# First\n[clip retained.wav id=clip-one duration=.5 title="Голос"]\n# Second\n[duration 1]'


@pytest.mark.parametrize('action', ('edit', 'move', 'duration', 'remove', 'preview', 'cancel'))
def test_clip_probe_waits_for_modal_and_focus_without_reentrant_yield(action):
    probe = _probe('windows_clip_editor_smoke.py')
    harness, checks = ModalHarness(action=action), []
    probe.drive_editor(harness.wx, harness.show, harness.frame, parse_script(PLAN), action, checks.append)
    assert checks
    harness.replay_late_callbacks()


@pytest.mark.parametrize(('book_format', 'cancel'), [('epub', False), ('daisy-2.02', False), ('epub', True)])
def test_metadata_probe_waits_for_modal_and_focus_without_reentrant_yield(book_format, cancel):
    probe = _probe('windows_publication_smoke.py')
    harness, checks = ModalHarness(kind='metadata', book_format=book_format), []
    probe.drive_metadata(harness.wx, harness.show, harness.frame, book_format, checks.append, cancel=cancel)
    assert checks
    harness.replay_late_callbacks()


@pytest.mark.parametrize('kind', ['clip', 'metadata'])
@pytest.mark.parametrize(('refusal', 'message'), [('reject_dispatch', 'event was not handled'),
                                                 ('reject_acceptance', 'Synthetic native validation')])
def test_native_probe_rejects_unhandled_or_refused_action_and_stops_late_callbacks(kind, refusal, message):
    harness = ModalHarness(kind=kind, **{refusal: True})
    with pytest.raises(AssertionError, match=message):
        if kind == 'clip':
            probe = _probe('windows_clip_editor_smoke.py')
            probe.drive_editor(harness.wx, harness.show, harness.frame, parse_script(PLAN), 'edit', lambda x: None)
        else:
            probe = _probe('windows_publication_smoke.py')
            probe.drive_metadata(harness.wx, harness.show, harness.frame, 'epub', lambda x: None)
    harness.replay_late_callbacks()


def _provider_observations():
    """Synthetic response contracts; no Windows provider or keyboard is executed."""
    import os
    path = Path(__file__).with_name('probe_catalog_quality_providers.py')
    spec = spec_from_file_location('native_provider_observation_contract', path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    target = dict(control='outputs', hwnd=43210, app_pid=os.getpid(), dialog_hwnd=43100,
                  expected_wx_name='Outputs accepted after receipt and byte verification',
                  expected_native_name='Verified outputs')
    child_pid = os.getpid() + 10000
    response = dict(client_pid=child_pid, initialization_errors={}, rows=[dict(target,
        uia=dict(result='OBSERVED', name='Verified outputs', enabled=True,
                 role=50008, focusable=True, has_focus=True),
        msaa=dict(result='OBSERVED', name='Verified outputs', role=33, state=0x100004))])
    return module, [target], child_pid, response


def test_native_provider_contract_accepts_static_caption_instead_of_wx_name():
    module, targets, child_pid, response = _provider_observations()
    module.require_provider_observations(response, targets, child_pid)
    response['rows'][0]['msaa']['name'] = targets[0]['expected_wx_name']
    with pytest.raises(AssertionError, match='caption'):
        module.require_provider_observations(response, targets, child_pid)


@pytest.mark.parametrize('fault', (
    'initialization', 'uia_error', 'msaa_error', 'other_pid', 'other_hwnd',
    'other_caption', 'missing_target', 'extra_target', 'disabled_uia',
    'disabled_msaa', 'untyped_state', 'forged_expected_caption',
))
def test_native_provider_contract_rejects_diagnostic_or_unbound_observation(fault):
    from copy import deepcopy
    module, targets, child_pid, response = _provider_observations()
    row = response['rows'][0]
    if fault == 'initialization':
        response['initialization_errors']['msaa'] = 'Synthetic provider initialization error'
    elif fault in ('uia_error', 'msaa_error'):
        row[fault.split('_')[0]] = dict(result='ERROR', error='Synthetic provider read error')
    elif fault == 'other_pid':
        response['client_pid'] += 1
    elif fault == 'other_hwnd':
        row['hwnd'] += 1
    elif fault == 'other_caption':
        row['uia']['name'] = 'Unrelated native control'
    elif fault == 'missing_target':
        response['rows'].clear()
    elif fault == 'extra_target':
        response['rows'].append(deepcopy(row))
    elif fault == 'disabled_uia':
        row['uia']['enabled'] = False
    elif fault == 'disabled_msaa':
        row['msaa']['state'] |= 1
    elif fault == 'untyped_state':
        row['msaa']['state'] = str(row['msaa']['state'])
    else:
        row['expected_native_name'] = 'Forged caption'
        row['uia']['name'] = row['msaa']['name'] = 'Forged caption'
    with pytest.raises(AssertionError):
        module.require_provider_observations(response, targets, child_pid)


def test_provider_launch_uses_physical_python_with_the_existing_venv(monkeypatch, tmp_path):
    import json
    import os

    module, targets, _, _ = _provider_observations()
    base, wrapper = tmp_path / 'base-python.exe', tmp_path / 'venv-python.exe'
    base.write_bytes(b'base fixture')
    wrapper.write_bytes(b'redirector fixture')
    monkeypatch.setattr(module, 'sys', SimpleNamespace(
        executable=str(wrapper), _base_executable=str(base),
        prefix=str(tmp_path / 'venv'), base_prefix=str(tmp_path)))
    monkeypatch.setenv('PYTHONEXECUTABLE', str(tmp_path / 'unrelated-python.exe'))
    original = dict(os.environ)
    command, environment, expected = module._provider_client_command(targets)
    assert command[:5] == [str(base), '-I', '-B', '-X', 'utf8']
    assert command[5:7] == [str(Path(module.__file__).resolve()), '--client']
    assert json.loads(command[7]) == targets
    assert environment['__PYVENV_LAUNCHER__'] == str(wrapper)
    assert 'PYTHONEXECUTABLE' not in environment and dict(os.environ) == original
    assert expected == module._interpreter_identity()
    assert expected['prefix'] == os.path.normcase(str(tmp_path / 'venv'))
    base.unlink()
    with pytest.raises(RuntimeError, match='unavailable'):
        module._provider_client_command(targets)


@pytest.mark.parametrize('field', ('executable', 'base_executable', 'prefix', 'base_prefix', 'missing'))
def test_provider_rejects_another_or_unreported_installed_interpreter(field):
    module, _, _, _ = _provider_observations()
    expected = module._interpreter_identity()
    response = {'interpreter': dict(expected)}
    module._require_client_interpreter(response, expected)
    if field == 'missing':
        del response['interpreter']
    else:
        response['interpreter'][field] += '-another'
    with pytest.raises(AssertionError, match='another installed interpreter'):
        module._require_client_interpreter(response, expected)


def test_actual_direct_provider_interpreter_preserves_environment_and_owned_pid():
    import json
    import os
    from tempfile import TemporaryFile
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process

    module, targets, _, _ = _provider_observations()
    command, environment, expected = module._provider_client_command(targets)
    # Exercise the exact interpreter/flags/venv handoff without requiring a
    # Windows desktop or substituting a synthetic native provider result.
    body = ("import json,os,runpy,sys; m=runpy.run_path(sys.argv[1]); "
            "print(json.dumps({'client_pid':os.getpid(), "
            "'interpreter':m['_interpreter_identity']()}))")
    invocation = [*command[:5], '-c', body, str(Path(module.__file__).resolve())]
    with TemporaryFile('w+b') as output, TemporaryFile('w+b') as errors:
        process = start_owned_process(invocation, env=environment, stdout=output, stderr=errors)
        try:
            assert process.wait(timeout=8) == 0
        finally:
            stop_owned_process(process)
        output.seek(0)
        errors.seek(0)
        assert errors.read() == b''
        response = json.loads(output.read())
    assert response['client_pid'] == process.pid and process.pid != os.getpid()
    module._require_client_interpreter(response, expected)


def _native_window_owner_contract(*, modal=True, actual_modal=True):
    """Owned HWND/focus doubles only; no Windows provider or keyboard is executed."""
    import os
    module, _, _, _ = _provider_observations()
    observer = module.NativeControlObservation.__new__(module.NativeControlObservation)
    dialog = SimpleNamespace(IsModal=lambda: actual_modal, GetHandle=lambda: 101)
    control = SimpleNamespace(GetHandle=lambda: 102, GetName=lambda: 'Exact caption',
        IsEnabled=lambda: True, IsShownOnScreen=lambda: True)
    observer.closed, observer.modal = False, modal
    observer.dialog, observer.dialog_hwnd = dialog, 101
    observer.controls = [('review', control, 'Exact caption')]
    observer.targets = [dict(hwnd=102, expected_wx_name='Exact caption')]
    observer.api = SimpleNamespace(GetForegroundWindow=lambda: 101)
    observer._pid = lambda handle: os.getpid()
    observer.wx = SimpleNamespace(
        GetTopLevelParent=lambda window: dialog,
        Window=SimpleNamespace(FindFocus=lambda: control),
    )
    return module, observer, dialog, control


@pytest.mark.parametrize(('requested', 'actual', 'accepted'), [
    (True, True, True), (True, False, False), (False, False, True), (False, True, False),
])
def test_native_observation_requires_the_exact_modal_or_explicit_modeless_mode(requested, actual, accepted):
    import inspect
    module, observer, _, control = _native_window_owner_contract(modal=requested, actual_modal=actual)
    assert inspect.signature(module.NativeControlObservation).parameters['modal'].default is True
    if accepted:
        assert observer._live() is control
    else:
        with pytest.raises(AssertionError, match='foreground window'):
            observer._live()


@pytest.mark.parametrize('fault', [
    'closed_observer', 'foreign_foreground', 'changed_window', 'foreign_process',
    'changed_target', 'changed_caption', 'disabled_target', 'hidden_target',
    'foreign_parent', 'absent_focus', 'foreign_focus',
])
def test_explicit_modeless_observation_preserves_all_existing_owner_and_target_guards(fault):
    import os
    _, observer, dialog, control = _native_window_owner_contract(modal=False, actual_modal=False)
    assert observer._live() is control
    if fault == 'closed_observer':
        observer.closed = True
    elif fault == 'foreign_foreground':
        observer.api.GetForegroundWindow = lambda: 201
    elif fault == 'changed_window':
        dialog.GetHandle = lambda: 201
    elif fault == 'foreign_process':
        observer._pid = lambda handle: os.getpid() + 10000
    elif fault == 'changed_target':
        control.GetHandle = lambda: 202
    elif fault == 'changed_caption':
        control.GetName = lambda: 'Another caption'
    elif fault == 'disabled_target':
        control.IsEnabled = lambda: False
    elif fault == 'hidden_target':
        control.IsShownOnScreen = lambda: False
    elif fault == 'foreign_parent':
        observer.wx.GetTopLevelParent = lambda window: object()
    elif fault == 'absent_focus':
        observer.wx.Window.FindFocus = lambda: None
    else:
        foreign = SimpleNamespace(GetHandle=lambda: 203)
        observer.wx.Window.FindFocus = lambda: foreign
        observer.wx.GetTopLevelParent = lambda window: object() if window is foreign else dialog
    with pytest.raises(AssertionError):
        observer._live()



def _research_failure_cleanup():
    import runpy
    return runpy.run_path(str(Path(__file__).with_name(
        'native_nvda_research_smoke.py')))['_stop_native_probe']


@pytest.mark.parametrize('outer_active', [False, True])
@pytest.mark.parametrize('deleted_dialog', [False, True])
def test_research_failure_exits_inactive_outer_loop_and_stops_all_pending_timers(outer_active, deleted_dialog):
    """A modal failure must not wait for the unrelated overall watchdog."""
    calls = []
    timers = [Timer(lambda: pytest.fail('late probe step')),
              Timer(lambda: pytest.fail('late watchdog'))]

    class Dialog:
        def __init__(self, *, modal=True, deleted=False):
            self.modal, self.deleted = modal, deleted

        def IsModal(self):
            if self.deleted:
                raise RuntimeError('native dialog already destroyed')
            return self.modal

        def EndModal(self, code):
            assert all(timer.stopped for timer in timers)
            calls.append(('EndModal', code))
            self.modal = False

    modal, modeless = Dialog(), Dialog(modal=False)
    windows = [modal, modeless, object()]
    if deleted_dialog:
        windows.insert(0, Dialog(deleted=True))

    def schedule_exit(code):
        assert not modal.modal
        assert all(timer.stopped for timer in timers)
        calls.append(('ScheduleExit', code))

    loop = SimpleNamespace(IsRunning=lambda: outer_active, ScheduleExit=schedule_exit)
    gui = SimpleNamespace(
        GetMainLoop=lambda: loop,
        ExitMainLoop=lambda: pytest.fail('ExitMainLoop does not stop an inactive outer loop'),
    )
    wx = SimpleNamespace(Dialog=Dialog, ID_CANCEL=7, GetTopLevelWindows=lambda: windows)
    _research_failure_cleanup()(wx, gui, timers)
    assert calls == [('EndModal', 7), ('ScheduleExit', 1)]
    assert not modeless.modal


def test_research_failure_stops_timers_before_a_main_loop_exists():
    timer = Timer(lambda: pytest.fail('late callback after setup failure'))
    wx = SimpleNamespace(Dialog=type('Dialog', (), {}), ID_CANCEL=7,
                         GetTopLevelWindows=lambda: [])
    gui = SimpleNamespace(GetMainLoop=lambda: None)
    _research_failure_cleanup()(wx, gui, [timer])
    assert timer.stopped


def _live_reader_probe_window(*, saved=True):
    """Model native lifecycle states; no voice or Windows execution is claimed."""
    from dataclasses import asdict
    from carr_library.audio.engines import Voice
    from carr_library.audio.playback_processing import PlaybackControls
    from carr_library.reader.live_speech import SpeechSettings

    speech = SpeechSettings('sapi5:retained', 'en-US', rate=0, volume=.8)
    playback = PlaybackControls(speed=1.5, pitch_semitones=3, volume=.6, pan=-.25)
    values = {'selection': 0 if saved else -1, 'intrinsic': True, 'effective': True,
              'speech': speech, 'playback': playback}
    button = SimpleNamespace(IsThisEnabled=lambda: values['intrinsic'],
                             IsEnabled=lambda: values['effective'])
    window = SimpleNamespace(
        future=None, closed=False, close_pending=False, session=None, playing=False,
        controls={'voices': button}, player=SimpleNamespace(path=None),
        voice=SimpleNamespace(GetSelection=lambda: values['selection']),
        voice_rows=[Voice('sapi5:retained', 'Retained voice', ('en-US',), 'sapi5',
                          controls=('rate', 'volume'))],
        _saved_choice=({'speech': asdict(speech), 'playback': asdict(playback)} if saved else None),
        _settings=lambda: values['speech'], _playback_settings=lambda: (values['playback'], object()),
    )
    return _probe('windows_live_reading_smoke.py'), window, values


def test_live_reader_probe_waits_for_saved_choice_worker_before_testing_buttons():
    probe, window, values = _live_reader_probe_window()
    window.future = object()
    values.update(intrinsic=False, effective=False)
    assert probe._ready_for_initial_refresh(window) is False
    window.future = None
    values.update(intrinsic=True, effective=True)
    assert probe._ready_for_initial_refresh(window) is True
    assert probe._voice_choice_state(window, -1) == 'restored'


def test_live_reader_probe_rejects_an_intrinsically_disabled_idle_button():
    probe, window, values = _live_reader_probe_window()
    values.update(intrinsic=False, effective=False)
    with pytest.raises(AssertionError, match='intrinsically disabled'):
        probe._ready_for_initial_refresh(window)


def test_live_reader_probe_waits_for_effective_native_enablement_without_changing_it():
    probe, window, values = _live_reader_probe_window()
    values['effective'] = False
    assert probe._ready_for_initial_refresh(window) is False
    assert values['intrinsic'] is True and values['effective'] is False
    values['effective'] = True
    assert probe._ready_for_initial_refresh(window) is True


@pytest.mark.parametrize('field', ['closed', 'close_pending', 'session', 'playing'])
def test_live_reader_probe_rejects_nonidle_startup_after_worker_settles(field):
    probe, window, _ = _live_reader_probe_window()
    setattr(window, field, object() if field == 'session' else True)
    with pytest.raises(AssertionError, match='idle startup'):
        probe._ready_for_initial_refresh(window)


def test_live_reader_probe_keeps_fresh_catalogue_unselected():
    probe, window, values = _live_reader_probe_window(saved=False)
    assert probe._voice_choice_state(window, -1) == 'fresh'
    values['selection'] = 0
    with pytest.raises(AssertionError, match='implicit voice'):
        probe._voice_choice_state(window, -1)


@pytest.mark.parametrize('field', ['voice', 'language', 'speed'])
def test_live_reader_probe_rejects_changed_saved_voice_or_playback_settings(field):
    from dataclasses import replace
    probe, window, values = _live_reader_probe_window()
    assert probe._voice_choice_state(window, -1) == 'restored'
    if field == 'speed':
        values['playback'] = replace(values['playback'], speed=1.25)
    else:
        values['speech'] = replace(values['speech'],
                                   **{field: 'sapi5:other' if field == 'voice' else 'en-GB'})
    with pytest.raises(AssertionError, match='prior explicit settings'):
        probe._voice_choice_state(window, -1)


def test_live_reader_probe_rejects_a_substitute_for_an_unavailable_saved_voice():
    probe, window, values = _live_reader_probe_window()
    window._saved_choice['speech']['voice'] = 'sapi5:missing'
    values['selection'] = -1
    assert probe._voice_choice_state(window, -1) == 'unavailable'
    values['selection'] = 0
    with pytest.raises(AssertionError, match='replaced implicitly'):
        probe._voice_choice_state(window, -1)


def test_live_reader_probe_rejects_implicit_selection_when_saved_capabilities_changed():
    probe, window, values = _live_reader_probe_window()
    window._saved_choice['speech']['language'] = 'uk-UA'
    values['selection'] = -1
    assert probe._voice_choice_state(window, -1) == 'unavailable'
    values['selection'] = 0
    with pytest.raises(AssertionError, match='replaced implicitly'):
        probe._voice_choice_state(window, -1)


@pytest.mark.parametrize('field', ['session', 'playing', 'player'])
def test_live_reader_probe_rejects_implicit_speech_during_discovery(field):
    probe, window, _ = _live_reader_probe_window()
    if field == 'player':
        window.player.path = Path('unexpected.wav')
    else:
        setattr(window, field, object() if field == 'session' else True)
    with pytest.raises(AssertionError, match='implicit speech or playback'):
        probe._voice_choice_state(window, -1)
