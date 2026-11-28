"""Current provider-review handlers and actual DesktopFrame worker delivery.

Native widgets are modeled; the actual source parser, broker, gateway, ledger,
result writer and ThreadPoolExecutor execute. Real Windows is a separate probe.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Event, Lock, get_ident
from types import SimpleNamespace
import wave

import pytest
import carr_library
from carr_library import provider_speech as service_module
from carr_library.providers import ProviderProfile
from carr_library.ui.api_connections import ConnectionsController
from carr_library.ui.provider_speech import show_remote_transcription


@pytest.fixture
def native(tmp_path, monkeypatch):
    state = SimpleNamespace(widgets=[], dialogs=[], picks=[], confirmations=[], queue=[],
        on_dialog=None, on_pick=None, on_approve=None, ready=[], lock=Lock(),
        ui_thread=get_ident(), transport_calls=[])
    class EventObject:
        def __init__(self, identity):
            self.identity = identity
        def GetId(self):
            return self.identity
        def Skip(self):
            pass
    class Control:
        counter = 5000
        def __init__(self, parent=None, identity=None, **kwargs):
            Control.counter += 1
            self.id = Control.counter if identity is None else identity
            self.parent, self.children = parent, []
            if isinstance(parent, Control):
                parent.children.append(self)
            self.value, self.label = kwargs.get('value', ''), kwargs.get('label', '')
            self.title, self.options = kwargs.get('title', ''), kwargs
            self.bindings, self.dead, self.enabled = {}, False, True
            self.name, self.reads, self.destroy_count = '', 0, 0
            state.widgets.append(self)
        def check(self):
            assert get_ident() == state.ui_thread, 'Native controls cannot be read on the worker.'
            assert not self.dead, 'No deleted native peer access.'
        def GetId(self):
            self.check()
            return self.id
        def Bind(self, event, callback):
            self.check()
            self.bindings.setdefault(event, []).append(callback)
        def Unbind(self, event, *, handler):
            self.check()
            self.bindings[event].remove(handler)
        def SetName(self, value):
            self.check()
            self.name = value
        def SetValue(self, value):
            self.check()
            self.value = value
        def GetValue(self):
            self.check()
            self.reads += 1
            return self.value
        def SetFocus(self):
            self.check()
        def SetSizer(self, value):
            self.check()
        def Enable(self, enable=True):
            self.check()
            self.enabled = enable
        def Disable(self):
            self.Enable(False)
        def Add(self, *args):
            self.check()
        def emit(self, event, identity=None):
            for callback in tuple(self.bindings.get(event, ())):
                callback(EventObject(self.id if identity is None else identity))
        def Destroy(self):
            self.check()
            for child in self.children:
                if not child.dead:
                    child.Destroy()
            self.emit(wx.EVT_WINDOW_DESTROY)
            self.destroy_count += 1
            self.dead = True
    class Dialog(Control):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            state.dialogs.append(self)
            self.modal = None
        def EndModal(self, value):
            self.check()
            self.modal = value
        def ShowModal(self):
            self.check()
            if state.on_dialog:
                state.on_dialog(self)
            return self.modal if self.modal is not None else wx.ID_CANCEL
    class Picker(Dialog):
        def __init__(self, parent, message, **kwargs):
            super().__init__(parent, title=message, **kwargs)
        def ShowModal(self):
            self.check()
            state.picks.append(self)
            if state.on_pick:
                return state.on_pick(self)
            return wx.ID_CANCEL
        def GetPath(self):
            self.check()
            self.reads += 1
            return str(state.source if 'PCM WAV' in self.title else state.output)
    def call_after(callback, *args):
        with state.lock:
            state.queue.append((callback, args))
    def message_box(text, title, style, parent):
        assert get_ident() == state.ui_thread and parent is frame
        state.confirmations.append((text, title))
        return state.on_approve() if state.on_approve else wx.YES
    wx = SimpleNamespace(Dialog=Dialog, FileDialog=Picker, TextCtrl=Control,
        StaticText=Control, Button=Control, BoxSizer=Control,
        EVT_WINDOW_DESTROY='destroy', EVT_CLOSE='close', EVT_BUTTON='button',
        ID_OK=1, ID_CANCEL=2, YES=3, YES_NO=4, NO_DEFAULT=8, ICON_QUESTION=16,
        TE_READONLY=32, TE_MULTILINE=64, FD_SAVE=128, FD_OPEN=256,
        FD_FILE_MUST_EXIST=512, VERTICAL=1024, HORIZONTAL=2048,
        ALL=1, LEFT=2, TOP=4, RIGHT=8, EXPAND=16, ALIGN_RIGHT=32,
        MessageBox=message_box, CallAfter=call_after)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    root = tmp_path / 'private'
    root.mkdir()
    class Vault:
        def __init__(self):
            self.values = {}
        def put(self, reference, binding, secret):
            self.values[reference, binding] = secret
        def get(self, reference, binding):
            return self.values[reference, binding]
    class Transport:
        def post(self, profile, route, payload, headers, **kwargs):
            state.transport_calls.append((profile, route, payload))
            return json.dumps({'language_code': 'en', 'language_probability': .9,
                'text': 'test', 'words': [
                    {'text': 'test', 'type': 'word', 'start': 0, 'end': .5, 'logprob': -.1}]}).encode()
    controller = ConnectionsController(root, vault=Vault(), transport=Transport())
    profile = controller.store.save(ProviderProfile('native', 'Synthetic reviewed account',
        'elevenlabs', 'https://api.elevenlabs.io/v1', 'scribe_v2', ('stt',)),
        secret='synthetic_ui_key_0123456789')
    out = BytesIO()
    with wave.open(out, 'wb') as writer:
        writer.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        writer.writeframes(b'\x01\x00' * 8000)
    state.source, state.output = tmp_path / 'source.wav', tmp_path / 'transcript.json'
    state.source.write_bytes(out.getvalue())
    class Executor(ThreadPoolExecutor):
        def __init__(self):
            super().__init__(max_workers=1)
            self.futures = []
        def submit(self, *args, **kwargs):
            future = super().submit(*args, **kwargs)
            class Delivered:
                def __init__(self):
                    self.delivery_ready = Event()
                def __getattr__(self, name):
                    return getattr(future, name)
                def add_done_callback(self, callback):
                    def deliver(completed):
                        try:
                            callback(completed)
                        finally:
                            self.delivery_ready.set()
                    future.add_done_callback(deliver)
            observed = Delivered()
            self.futures.append(observed)
            return observed
    class Frame(Control):
        def __init__(self):
            super().__init__()
            self.library = SimpleNamespace(root=root)
            self._closing = self.working = self.busy = False
            self.cancel_event = Event()
            self.cancel_button, self.choice = Control(self), Control(self)
            self.book, self.operation_progress = None, None
            self.menu_bar = SimpleNamespace(GetMenuCount=lambda: 0)
            self.status = Control(self)
            self.reports, self.executor = [], Executor()
        def report(self, text):
            self.check()
            self.reports.append(text)
            self.status.SetValue(text)
    # Execute the real current host methods, not a fixture copy of their delivery.
    source_path = Path(carr_library.__file__).parent / 'ui' / 'desktop_app.py'
    tree = ast.parse(source_path.read_text(encoding='utf-8'))
    wanted = {'run_job', '_finish_job_controls'}
    methods = [node for cls in tree.body if isinstance(cls, ast.ClassDef)
               for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    assert {node.name for node in methods} == wanted
    scope = {'wx': wx}
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(source_path), 'exec'), scope)
    for name in wanted:
        setattr(Frame, name, scope[name])
    frame = Frame()
    state.frame, state.controller, state.profile, state.wx = frame, controller, profile, wx
    def filled(form):
        form.source.SetValue(str(state.source))
        form.output.SetValue(str(state.output))
        form.language.SetValue('en')
        form.estimate.SetValue('0.000001')
        form.review()
    state.on_dialog = filled
    def finish():
        index = 0
        while index < len(frame.executor.futures):
            future = frame.executor.futures[index]
            try:
                future.result(timeout=5)
            except Exception:
                pass
            # A Future's result event precedes its callbacks. Wait for the
            # actual host callback wrapper to finish scheduling (or decline).
            assert future.delivery_ready.wait(5)
            with state.lock:
                queued, state.queue = state.queue, []
            for callback, args in queued:
                callback(*args)
            index += 1
    state.finish = finish
    try:
        yield state
    finally:
        for event in state.ready:
            event.set()
        frame.cancel_event.set()
        frame.executor.shutdown(wait=True, cancel_futures=True)
        assert all(future.done() for future in frame.executor.futures)


def test_native_review_is_passive_until_explicit_hash_and_cost_confirmation(native):
    native.on_approve = lambda: native.wx.ID_CANCEL
    show_remote_transcription(native.frame, native.controller, native.profile)
    assert not native.confirmations and not native.transport_calls
    native.finish()
    assert len(native.confirmations) == 1
    notice, title = native.confirmations[0]
    assert sha256(native.source.read_bytes()).hexdigest() in notice
    assert str(native.source.stat().st_size) in notice and 'scribe_v2' in notice
    assert 'USD 0.000001' in notice and 'Language requested: en' in notice
    assert 'retain audio' in notice and 'One' not in title
    assert not native.transport_calls and not native.output.exists()
    assert not native.frame.working and not native.frame.cancel_button.enabled


def test_actual_host_worker_and_service_export_only_after_review(native):
    show_remote_transcription(native.frame, native.controller, native.profile)
    native.finish()
    assert len(native.frame.executor.futures) == 2
    assert len(native.confirmations) == 1 and len(native.transport_calls) == 1
    saved = json.loads(native.output.read_text(encoding='utf-8'))
    assert saved['schema'] == 'carr-provider-transcription/1'
    assert saved['source']['sha256'] == sha256(native.source.read_bytes()).hexdigest()
    assert saved['requested_model'] == 'scribe_v2' and saved['requested_language'] == 'en'
    assert any('Transcript JSON saved:' in report for report in native.frame.reports)
    assert not native.frame.working and native.frame.choice.enabled
    assert native.frame._remote_transcription_token is None


@pytest.mark.parametrize('boundary', ['cancel', 'root', 'token', 'destroy'])
def test_actual_worker_completion_cannot_revive_stale_transcription_approval(native, monkeypatch, boundary):
    entered, release = Event(), Event()
    native.ready.append(release)
    original = service_module.TranscriptionService._capture
    def capture(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)
    monkeypatch.setattr(service_module.TranscriptionService, '_capture', staticmethod(capture))
    show_remote_transcription(native.frame, native.controller, native.profile)
    assert entered.wait(3)
    if boundary == 'cancel':
        native.frame.cancel_event.set()
    elif boundary == 'root':
        native.frame.library = SimpleNamespace(root=native.frame.library.root)
    elif boundary == 'token':
        native.frame._remote_transcription_token = object()
        native.frame._host_job_owner = object()
    else:
        native.frame.Destroy()
    reports = list(native.frame.reports)
    release.set()
    native.finish()
    assert not native.confirmations and not native.transport_calls
    assert not native.output.exists()
    if boundary in ('root', 'token', 'destroy'):
        assert native.frame.reports == reports
    if boundary in ('root', 'cancel'):
        assert not native.frame.working and not native.frame.busy
        assert native.frame.choice.enabled and not native.frame.cancel_button.enabled
        assert native.frame._remote_transcription_token is None
        assert native.frame.bindings[native.wx.EVT_WINDOW_DESTROY] == []
    elif boundary == 'token':
        assert native.frame.working and native.frame.busy
        assert not native.frame.choice.enabled and native.frame.cancel_button.enabled
        assert native.frame._remote_transcription_token is not None
    if boundary == 'destroy':
        assert native.frame._closing


@pytest.mark.parametrize('output', [False, True])
@pytest.mark.parametrize('boundary', ['picker-destroy', 'parent-destroy', 'root-change', 'child-destroy'])
def test_each_file_picker_checks_its_actual_native_peer_before_reading(native, output, boundary):
    def picker(picker):
        if boundary == 'picker-destroy':
            picker.Destroy()
        elif boundary == 'parent-destroy':
            native.frame.Destroy()
        elif boundary == 'root-change':
            native.frame.library = SimpleNamespace(root=native.frame.library.root)
        else:
            picker.emit(native.wx.EVT_WINDOW_DESTROY, picker.id + 100000)
        return native.wx.ID_OK
    native.on_pick = picker
    fields = []
    def modal(form):
        field = form.output if output else form.source
        fields.append(field)
        (form.choose_output if output else form.choose_source)()
        if form.alive:
            form.close()
    native.on_dialog = modal
    show_remote_transcription(native.frame, native.controller, native.profile)
    selected = native.picks[0]
    if boundary == 'child-destroy':
        assert selected.reads == 1
        assert fields[0].value == str(native.output if output else native.source)
    else:
        assert selected.reads == 0 and fields[0].value == ''
    assert selected.destroy_count == 1
    assert not native.frame.executor.futures and not native.transport_calls


@pytest.mark.parametrize('boundary', ['cancel', 'root', 'profile'])
def test_final_confirmation_rechecks_owner_and_saved_profile_before_credentials(native, boundary):
    def approve():
        if boundary == 'cancel':
            native.frame.cancel_event.set()
        elif boundary == 'root':
            native.frame.library = SimpleNamespace(root=native.frame.library.root)
        else:
            from dataclasses import replace
            native.controller.store.save(replace(native.profile, name='Changed saved account'))
        return native.wx.YES
    native.on_approve = approve
    show_remote_transcription(native.frame, native.controller, native.profile)
    native.finish()
    assert len(native.confirmations) == 1
    assert not native.transport_calls and not native.output.exists()


def test_native_field_names_and_cancel_do_not_start_any_worker(native):
    def cancel(form):
        names = [control.name for control in native.widgets if control.parent is form]
        assert len([name for name in names if name]) == len(set(name for name in names if name))
        assert {'Selected PCM WAV file', 'New transcript JSON output',
                'Requested transcription language code', 'Approved transcription estimate in USD',
                'Review selected audio', 'Cancel remote transcription review'} <= set(names)
        form.close()
    native.on_dialog = cancel
    show_remote_transcription(native.frame, native.controller, native.profile)
    assert not native.frame.executor.futures and not native.transport_calls


def test_actual_host_submission_failure_restores_controls_without_provider_call(native, monkeypatch):
    def refused(*args, **kwargs):
        raise RuntimeError('synthetic executor refusal')
    monkeypatch.setattr(native.frame.executor, 'submit', refused)
    show_remote_transcription(native.frame, native.controller, native.profile)
    assert not native.transport_calls and not native.output.exists()
    assert not native.frame.working and native.frame.choice.enabled
    assert not native.frame.cancel_button.enabled
    assert native.frame._remote_transcription_token is None
    assert any('could not start' in text for text in native.frame.reports)


def test_paid_phase_stale_library_settles_actual_host_without_delivering_old_result(native):
    def change_root():
        native.frame.library = SimpleNamespace(root=native.frame.library.root)
    original = native.controller.transport.post
    def completed(*args, **kwargs):
        reply = original(*args, **kwargs)
        change_root()
        return reply
    native.controller.transport.post = completed
    show_remote_transcription(native.frame, native.controller, native.profile)
    native.finish()
    assert len(native.confirmations) == 1 and len(native.transport_calls) == 1
    assert not native.output.exists()
    assert not native.frame.working and not native.frame.busy
    assert native.frame.choice.enabled and not native.frame.cancel_button.enabled
    assert native.frame._remote_transcription_token is None
    assert native.frame.bindings[native.wx.EVT_WINDOW_DESTROY] == []
    assert not any('Transcript JSON saved:' in report for report in native.frame.reports)
    assert not any('Transcribing approved audio:' in report for report in native.frame.reports)
