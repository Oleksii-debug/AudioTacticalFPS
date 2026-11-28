"""Actual Studio callbacks/executor with modeled native widgets; real PCM integration."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import queue
from threading import Event, get_ident
from time import monotonic
from types import SimpleNamespace
import wave
import struct

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import ffmpeg as audio
from carr_library.audio.production import render_project
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations import ResourceBroker
from carr_library.ui import audio_silence
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController


class EventId:
    def __init__(self, identity):
        self.identity, self.skipped = identity, False
    def GetId(self):
        return self.identity
    def Skip(self):
        self.skipped = True


class Control:
    def __init__(self, value='', owner=None):
        self.value, self.owner, self.name = value, owner, ''
        self.thread = get_ident()
        self.reads, self.writes, self.focus = 0, 0, 0
        self.enabled = True
    def check(self):
        assert get_ident() == self.thread, 'A native widget was touched on the worker.'
        assert self.owner is None or self.owner.live, 'A deleted native widget was accessed.'
    def GetValue(self):
        self.check(); self.reads += 1
        return self.value
    def ChangeValue(self, value):
        self.check(); self.writes += 1; self.value = value
    def GetSelection(self):
        self.check()
        return int(self.value)
    def SetName(self, value):
        self.check(); self.name = value
    def SetMaxLength(self, value):
        self.check(); self.maximum = value
    def SetFocus(self):
        self.check(); self.focus += 1
    def SetInsertionPoint(self, value):
        self.check()
    def Enable(self, value=True):
        self.check(); self.enabled = value
    def Disable(self):
        self.Enable(False)


class Window:
    def __init__(self, identity=100):
        self.live, self.identity, self.callbacks = True, identity, {}
        self.destroyed, self.path_reads = 0, 0
    def __bool__(self):
        return self.live
    def GetId(self):
        return self.identity
    def IsBeingDeleted(self):
        return not self.live
    def Bind(self, event, callback):
        self.callbacks[event] = callback
    def Destroy(self):
        assert self.live
        self.destroyed += 1
        self.live = False
        callback = self.callbacks.get('destroy')
        if callback:
            callback(EventId(self.identity))
    def SetSizerAndFit(self, value):
        pass
    def SetEscapeId(self, value):
        pass
    def CreateButtonSizer(self, flags):
        return object()


class ModalWx:
    VERTICAL = 1; ALL = 2; LEFT = 4; RIGHT = 8; TOP = 16; EXPAND = 32
    OK = 64; CANCEL = 128; FD_SAVE = 256; ID_OK = 1; ID_CANCEL = 2
    EVT_WINDOW_DESTROY = 'destroy'
    def __init__(self, action, output):
        self.action, self.output, self.windows, self.fields = action, output, [], []
    def Dialog(self, *args, **kwargs):
        window = Window(700 + len(self.windows))
        window.ShowModal = lambda: self.action(window, self)
        self.windows.append(window)
        return window
    def FileDialog(self, *args, **kwargs):
        window = self.Dialog()
        def path():
            assert window.live
            window.path_reads += 1
            return str(self.output)
        window.GetPath = path
        return window
    def BoxSizer(self, *args):
        return SimpleNamespace(Add=lambda *args, **kwargs: None)
    def StaticText(self, *args, **kwargs):
        return object()
    def TextCtrl(self, parent, *, value):
        item = Control(value, parent)
        self.fields.append(item)
        return item


@pytest.mark.parametrize('kind', ['criteria', 'report'])
@pytest.mark.parametrize('change', ['none', 'child-event', 'owner-changed', 'dialog-destroyed', 'cancel'])
def test_native_choice_reads_only_the_same_live_peer_and_current_owner(tmp_path, kind, change):
    owner = [True]
    def action(window, wx):
        if change == 'owner-changed':
            owner[0] = False
        elif change == 'dialog-destroyed':
            window.Destroy()
        elif change == 'child-event':
            event = EventId(window.identity + 1)
            window.callbacks['destroy'](event)
            assert event.skipped and window.live
        return wx.ID_CANCEL if change == 'cancel' else wx.ID_OK
    toolkit = ModalWx(action, tmp_path / 'report.json')
    choose = audio_silence.choose_criteria if kind == 'criteria' else audio_silence.choose_report_path
    result = choose(Window(), current=lambda: owner[0], wx=toolkit)
    expected = change in ('none', 'child-event')
    assert (result is not None) == expected
    assert toolkit.windows[0].destroyed == 1
    assert toolkit.windows[0].path_reads == (1 if kind == 'report' and expected else 0)
    assert sum(field.reads for field in toolkit.fields) == (2 if kind == 'criteria' and expected else 0)
    if kind == 'criteria' and expected:
        assert result == audio.SilenceCriteria(-50, 2)
        assert all(field.maximum == 64 for field in toolkit.fields)


@pytest.mark.parametrize('value', ['nan', 'inf', '-193', '1'])
def test_native_criteria_do_not_dispatch_unbounded_sample_threshold(tmp_path, value):
    def action(window, wx):
        wx.fields[0].value = value
        return wx.ID_OK
    toolkit = ModalWx(action, tmp_path / 'report.json')
    with pytest.raises(ValueError):
        audio_silence.choose_criteria(Window(), current=lambda: True, wx=toolkit)
    assert toolkit.windows[0].destroyed == 1


def report():
    """Only a UI delivery fixture; actual PCM is exercised separately below."""
    return {'schema': 'resonance-silence-review/1', 'status': 'complete',
        'assessment': 'review-findings-only', 'notice': 'Measurements require human review; pause context only.',
        'audio': {'frames': 8000, 'sample_rate': 8000, 'channels': 2,
                  'duration_seconds': 1.0, 'peak': .5, 'clipped': False},
        'source': {'job_id': 'a' * 64}, 'master': {'sha256': 'b' * 64},
        'pcm_sha256': 'c' * 64, 'review_sha256': 'd' * 64,
        'criteria': audio.SilenceCriteria(-50, .1).to_dict(8000),
        'interval_count': 1, 'retained_count': 1, 'omitted_count': 0,
        'intervals': [{'start_frame': 1000, 'end_frame': 2000, 'start_seconds': .125,
            'end_seconds': .25, 'duration_seconds': .125,
            'scripted_pause_overlap_frames': 1000, 'context': 'within-scripted-pause'}]}


def gui_for(controller, monkeypatch):
    """Keep the real _capture, _run, callbacks and controller identity."""
    dialog = AudioStudioDialog.__new__(AudioStudioDialog)
    dialog.controller, dialog.parent = controller, SimpleNamespace(library=object(), _closing=False)
    dialog.dialog, dialog.cancelled = Window(), Event()
    dialog.busy = dialog.closed = dialog.close_pending = False
    dialog._silence_request = dialog._silence_review = None
    dialog._silence_native_identity = dialog.dialog.identity
    dialog.dialog.Bind('destroy', dialog._native_destroyed)
    dialog._script_dirty, dialog._loading, dialog.editing_dirty = False, False, False
    dialog.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='actual-studio-test')
    dialog.pending = queue.Queue()
    dialog.wx = SimpleNamespace(CallAfter=lambda callback, *args: dialog.pending.put((callback, args)))
    dialog.operation_progress = None
    dialog.queue_state = None
    dialog._cancel_content_request = lambda: None
    dialog.playback = SimpleNamespace(native=None, stop=lambda: None)
    dialog.controls = [Control('ordinary-action', dialog.dialog)]
    dialog.windows_playback_controls = []
    dialog.cancel_button, dialog.status, dialog.plan_text = (Control(owner=dialog.dialog) for _ in range(3))
    dialog.voice_rows = [{'id': controller.voice}]
    dialog.voice = Control(0, dialog.dialog)
    dialog.output = Control(str(controller.output_dir or ''), dialog.dialog)
    dialog.title = Control(controller.title, dialog.dialog)
    dialog.language = Control(controller.language, dialog.dialog)
    dialog.input_kind = Control(0 if controller.input_kind == 'narration' else 1, dialog.dialog)
    dialog.script = Control(controller.script, dialog.dialog)
    dialog.differences = Control(owner=dialog.dialog)
    monkeypatch.setattr(audio_silence, 'choose_criteria', lambda *args, **kwargs: audio.SilenceCriteria(-50, .1))
    return dialog


def pump(dialog, predicate, timeout=10):
    deadline = monotonic() + timeout
    while not predicate():
        assert monotonic() < deadline, 'The actual Studio Future/GUI delivery did not settle.'
        try:
            callback, args = dialog.pending.get(timeout=.02)
        except queue.Empty:
            continue
        callback(*args)


def wait_queued(dialog):
    deadline = monotonic() + 5
    while dialog.pending.empty():
        assert monotonic() < deadline, 'The actual worker did not queue its completion.'
        Event().wait(.01)


@pytest.fixture
def controller(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    folder = tmp_path / 'output'
    folder.mkdir()
    value = StudioController(private_root=root)
    value.new('Actual current source.')
    value.configure(voice='fixture:local', output_dir=folder)
    return value


def test_existing_worker_delivers_readable_findings_on_owner_thread(controller, monkeypatch):
    dialog = gui_for(controller, monkeypatch)
    workers = []
    def inspect(criteria, **kwargs):
        workers.append(get_ident())
        assert kwargs['current']() and not kwargs['cancelled']()
        kwargs['on_status']('Reviewing the real worker fixture.')
        return report()
    monkeypatch.setattr(controller, 'inspect_silence', inspect)
    try:
        dialog.inspect_silence()
        pump(dialog, lambda: not dialog.busy)
        assert workers and workers[0] != get_ident()
        assert dialog._silence_review[-1]['review_sha256'] == 'd' * 64
        assert '0.125000–0.250000 s' in dialog.plan_text.value
        assert 'frames [1000, 2000)' in dialog.plan_text.value and 'b' * 64 in dialog.plan_text.value
        assert 'findings' in dialog.plan_text.value and dialog.plan_text.focus == 1
        assert not dialog.cancel_button.enabled
    finally:
        dialog.cancelled.set()
        dialog.executor.shutdown(wait=True, cancel_futures=True)


@pytest.mark.parametrize('change', ['library', 'controller', 'request', 'binding', 'destroy', 'newer-job'])
@pytest.mark.parametrize('failure', [False, True], ids=['successful-worker', 'failed-worker'])
def test_deferred_real_future_suppresses_both_success_and_error_for_stale_owner(
        controller, monkeypatch, change, failure):
    dialog = gui_for(controller, monkeypatch)
    progress = []
    class Progress:
        def start(self, *args, **kwargs):
            progress.append('start')
            return SimpleNamespace(token=object())
        @contextmanager
        def bind(self, token):
            yield
        def finish_result(self, *args, **kwargs):
            progress.append('finish')
        def fail(self, *args, **kwargs):
            progress.append('fail')
        def cancel(self, *args, **kwargs):
            progress.append('cancel')
        def tick(self):
            progress.append('tick')
    dialog.operation_progress = Progress()
    def inspect(criteria, **kwargs):
        if failure:
            raise ValueError('Old owner failure must not focus the replacement owner.')
        return report()
    monkeypatch.setattr(controller, 'inspect_silence', inspect)
    try:
        dialog.inspect_silence()
        wait_queued(dialog)
        status, focus = dialog.status.value, dialog.status.focus
        if change == 'library':
            dialog.parent.library = object()
        elif change == 'controller':
            dialog.controller = StudioController(private_root=controller.private_root)
        elif change == 'request':
            dialog._silence_request = object()
        elif change == 'binding':
            controller.edit_script('Another source.')
        elif change == 'newer-job':
            dialog._job_token = object()
        else:
            dialog.dialog.Destroy()
        if change == 'newer-job':
            callback, args = dialog.pending.get(timeout=5)
            callback(*args)
            assert dialog.busy and not dialog.controls[0].enabled and dialog.cancel_button.enabled
        else:
            pump(dialog, lambda: not dialog.busy)
            if change != 'destroy':
                assert dialog.controls[0].enabled and not dialog.cancel_button.enabled
        assert dialog._silence_review is None and dialog.plan_text.value == ''
        assert dialog.status.value == status and dialog.status.focus == focus
        assert progress == ['start']
    finally:
        dialog.cancelled.set()
        dialog.executor.shutdown(wait=True, cancel_futures=True)


def test_cancel_existing_real_worker_keeps_no_review_and_settles_busy(controller, monkeypatch):
    dialog = gui_for(controller, monkeypatch)
    entered, stop = Event(), Event()
    def inspect(criteria, **kwargs):
        entered.set()
        assert stop.wait(5)
        assert kwargs['cancelled']()
        raise InterruptedError('Silence review cancelled; completed audio is unchanged.')
    monkeypatch.setattr(controller, 'inspect_silence', inspect)
    try:
        dialog.inspect_silence()
        assert entered.wait(5)
        dialog.cancel()
        stop.set()
        pump(dialog, lambda: not dialog.busy)
        assert dialog._silence_review is None
        assert 'cancelled' in dialog.status.value and 'unchanged' in dialog.status.value
    finally:
        stop.set()
        dialog.cancelled.set()
        dialog.executor.shutdown(wait=True, cancel_futures=True)


def test_child_destroy_event_cannot_revoke_the_studio_request(controller, monkeypatch):
    dialog = gui_for(controller, monkeypatch)
    request = dialog._silence_request = object()
    event = EventId(dialog.dialog.identity + 1)
    try:
        dialog._native_destroyed(event)
        assert event.skipped and not dialog.closed and not dialog.cancelled.is_set()
        assert dialog._silence_request is request
    finally:
        dialog.executor.shutdown(wait=True, cancel_futures=True)


@pytest.mark.parametrize('change', ['library', 'controller', 'binding', 'destroy'])
def test_criteria_modal_owner_change_never_starts_existing_worker(controller, monkeypatch, change):
    dialog = gui_for(controller, monkeypatch)
    called = []
    monkeypatch.setattr(controller, 'inspect_silence', lambda *args, **kwargs: called.append(True))
    def choose(*args, **kwargs):
        if change == 'library':
            dialog.parent.library = object()
        elif change == 'controller':
            dialog.controller = StudioController(private_root=controller.private_root)
        elif change == 'binding':
            controller.edit_script('Another current source.')
        else:
            dialog.dialog.Destroy()
        return audio.SilenceCriteria()
    monkeypatch.setattr(audio_silence, 'choose_criteria', choose)
    try:
        dialog.inspect_silence()
        assert called == [] and not dialog.busy and dialog._silence_review is None
    finally:
        dialog.executor.shutdown(wait=True, cancel_futures=True)


def test_result_omission_text_cannot_claim_full_interval_list():
    value = report()
    value.update(interval_count=10, retained_count=1, omitted_count=9)
    text = audio_silence.format_report(value)
    assert 'Matching intervals: 10; shown: 1; omitted: 9.' in text
    assert 'counted but are not shown' in text
    value.update(interval_count=0, retained_count=0, omitted_count=0, intervals=[])
    assert 'No interval met these criteria. This is not a listening-quality assessment.' in audio_silence.format_report(value)


class Tone:
    def cache_identity(self, voice, **kwargs):
        return {'fixture': 'ui-silence-constant-pcm', 'voice': voice}
    def synthesize(self, text, output, **kwargs):
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 2000) * 400)
        return output


def test_actual_completed_pcm_flows_through_current_studio_worker_and_saved_report(tmp_path, monkeypatch):
    executable = resolve_ffmpeg()
    assert executable is not None and executable.is_file(), 'The strict suite requires actual FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Native-owner API fixture')
    controller = StudioController(private_root=app.root, ffmpeg=executable)
    controller.new('[output sample_rate=8000 stems=false]\n# Exact source\n'
                   'Voice: First.\n[pause 0.125]\nVoice: Last.',
                   title='Actual PCM review', input_kind='script')
    controller.configure(voice='fixture:constant')
    controller.save_in_library()
    controller.result = render_project(controller.plan(), controller.output_dir, engine=Tone(), ffmpeg=executable)
    original = {path: path.read_bytes() for path in controller.output_dir.rglob('*') if path.is_file()}
    dialog = gui_for(controller, monkeypatch)
    destination = tmp_path / 'inspection.json'
    monkeypatch.setattr(audio_silence, 'choose_criteria', lambda *a, **k: audio.SilenceCriteria(-192, .1))
    monkeypatch.setattr(audio_silence, 'choose_report_path', lambda *a, **k: destination)
    try:
        dialog.inspect_silence()
        pump(dialog, lambda: not dialog.busy)
        assert dialog._silence_review is not None, dialog.status.value
        document = dialog._silence_review[-1]
        assert [(row['start_frame'], row['end_frame']) for row in document['intervals']] == [(400, 1400)]
        assert 'frames [400, 1400)' in dialog.plan_text.value
        dialog.save_silence_report()
        pump(dialog, lambda: not dialog.busy)
        raw = destination.read_bytes()
        assert sha256(raw).hexdigest() == document['review_sha256']
        assert json.loads(raw.decode('utf-8'))['master']['sha256'] == document['master']['sha256']
        assert 'report saved' in dialog.status.value
        assert all(path.read_bytes() == value for path, value in original.items())
        assert ResourceBroker.for_app(app.root).snapshot()['leases'] == []
    finally:
        dialog.cancelled.set()
        dialog.executor.shutdown(wait=True, cancel_futures=True)
