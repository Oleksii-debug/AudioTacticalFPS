"""Actual current modal handlers and shared executor; native widgets are inert.

The one positive upload case runs the real owned Gateway child with synthetic
credential/transport boundaries. Native wx keyboard and paid inference are
separate qualification; these tests preserve their pending status.
"""
import ast
from collections import deque
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from importlib.util import find_spec
import json
from pathlib import Path
from threading import Event
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library import transcription_remote as remote
from carr_library.ui import transcription_remote as ui
from carr_library.ui.transcription_dialog import TranscriptionSession
from tests.remote_transcription_fixture import environment, passive_completed, AUDIO, RESPONSE
from tests.test_remote_transcription_worker import instrument, assert_settled


class Control:
    def __init__(self, value=''):
        self.value, self.items, self.selection, self.enabled = value, [], -1, True
    def GetValue(self):
        return self.value
    def SetValue(self, value):
        self.value = value
    ChangeValue = SetValue
    def SetItems(self, values):
        self.items, self.selection = list(values), -1
    def GetSelection(self):
        return self.selection
    def SetSelection(self, value):
        self.selection = value
    def Enable(self, value=True):
        self.enabled = bool(value)
    def Disable(self):
        self.enabled = False
    def SetInsertionPoint(self, value):
        pass


def actual_frame_methods(dispatch):
    # Select the active package in both source and isolated installed modes.
    # Reading its AST avoids importing wx or substituting the execution owner.
    origin = Path(find_spec('carr_library.ui.desktop_app').origin)
    tree = ast.parse(origin.read_text(encoding='utf-8'), filename=str(origin))
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopFrame')
    names = ('run_job', '_finish_job_controls')
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in methods} == set(names)
    namespace = {'wx': SimpleNamespace(CallAfter=dispatch)}
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(origin), 'exec'), namespace)
    return namespace


@contextmanager
def view_fixture(tmp_path):
    prepared, queue, reports = environment(tmp_path), deque(), []
    dispatch = lambda callback, *args: queue.append((callback, args))
    methods = actual_frame_methods(dispatch)
    frame = SimpleNamespace(library=SimpleNamespace(root=prepared.root),
        cancel_event=Event(), working=False, busy=False, _closing=False,
        operation_progress=None, cancel_button=Control(), choice=Control(), book=None,
        menu_bar=SimpleNamespace(GetMenuCount=lambda: 0), status=Control())
    frame.executor = ThreadPoolExecutor(max_workers=1)
    frame.report = lambda value: (reports.append(str(value)), frame.status.SetValue(str(value)))
    frame.run_job = MethodType(methods['run_job'], frame)
    frame._finish_job_controls = MethodType(methods['_finish_job_controls'], frame)
    view = object.__new__(ui.RemoteTranscriptionDialog)
    view.frame, view.root, view.service = frame, prepared.root, prepared.service
    view.wx = SimpleNamespace(CallAfter=dispatch, YES_NO=1, NO_DEFAULT=2,
        ICON_WARNING=4, ID_YES=8, ID_NO=16, ID_CANCEL=32, ID_CLOSE=64, ID_OK=128)
    view.dialog = SimpleNamespace(IsModal=lambda: True, EndModal=Mock())
    view.current_job = view.definition = view.review = view.summary = None
    view.source, view.profiles, view.rows = '', (prepared.profile,), ()
    view.review_details = remote.RETENTION
    for name in ('title', 'source_text', 'profile_choice', 'language', 'estimate',
                 'jobs_list', 'details', 'consent', 'outputs', 'status'):
        setattr(view, name, Control())
    view.title.SetValue('Synthetic explicit remote UI job')
    view.language.SetValue('uk')
    view.consent.SetValue(False)
    view.profile_choice.SetItems([prepared.profile.name])
    view.profile_choice.SetSelection(0)
    view.buttons = {name: Control() for name in (
        'new', 'source', 'refresh', 'load', 'prepare', 'review', 'send',
        'recover', 'verify', 'reading', 'stop', 'close')}
    view.session = TranscriptionSession(frame, dispatch=dispatch, changed=view.controls,
        report=view.report, close=view._finish_close, request_stop=view._request_stop)
    view.controls()

    def pump():
        while queue:
            callback, args = queue.popleft()
            callback(*args)

    def settle():
        # The same single executor drains original Future callbacks before this
        # barrier; a future.result() alone would not establish that ordering.
        frame.executor.submit(lambda: None).result(timeout=40)
        pump()

    try:
        yield prepared, view, settle, pump, reports
    finally:
        frame.cancel_event.set()
        view.session.cancel.set()
        frame.executor.shutdown(wait=True)
        pump()


def prepare_review(prepared, view, settle):
    view.source = str(prepared.source)
    view.prepare()
    settle()
    assert view.current_job is not None and not view.session.busy
    view.estimate.SetValue('0.012500')
    view.review_upload()
    settle()
    assert view.review is not None and view.review.estimate_micros == 12500
    assert not view.consent.GetValue() and not view.buttons['send'].enabled
    return view.review


def confirmation(view, answer, during=lambda: None):
    dialog = SimpleNamespace(ShowModal=lambda: (during(), answer)[1], Destroy=Mock())
    factory = Mock(return_value=dialog)
    view.wx.MessageDialog = factory
    return factory, dialog


def test_prepare_review_and_new_job_use_real_retained_owner_without_implicit_upload(tmp_path, monkeypatch):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        from carr_library.audio import capture_process
        runner = Mock(side_effect=AssertionError('Preparing or reviewing must not upload.'))
        monkeypatch.setattr(capture_process, 'run_process', runner)
        assert view.estimate.GetValue() == '' and view.consent.GetValue() is False
        review = prepare_review(prepared, view, settle)
        identity = view.current_job
        definition = prepared.service.definition(identity)
        retained = prepared.service._job(identity) / definition['inputs'][0]['path']
        assert retained.read_bytes() == AUDIO and prepared.vault.reads == []
        assert view.title.enabled is False and view.language.enabled is False
        assert review.request_sha256 in view.details.GetValue()
        assert definition['inputs'][0]['sha256'] in view.details.GetValue()
        assert remote.RETENTION in view.details.GetValue()
        assert not runner.called and not (prepared.root / 'api-operations.sqlite').exists()
        view.new()
        assert view.current_job is view.review is view.summary is None
        assert view.title.enabled and view.language.enabled and not view.consent.GetValue()
        assert retained.read_bytes() == AUDIO and prepared.service.definition(identity) == definition


@pytest.mark.parametrize('estimate', ('', '-1', 'NaN', '10001', '0.0000001'))
def test_invalid_explicit_estimate_never_enqueues_a_review_or_uses_key(tmp_path, estimate):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        identity = prepared.prepare()
        view._selected(identity, prepared.service.definition(identity))
        view.estimate.SetValue(estimate)
        view.review_upload()
        assert not view.session.busy and view.review is None
        assert not view.consent.GetValue() and not prepared.vault.reads
        assert 'USD' in view.status.GetValue()
        assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()


@pytest.mark.parametrize('answer_name', ('ID_NO', 'ID_CANCEL'))
def test_native_confirmation_defaults_to_no_and_refusal_never_launches(tmp_path, monkeypatch, answer_name):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        prepare_review(prepared, view, settle)
        run = Mock(side_effect=AssertionError('No or Cancel cannot submit.'))
        monkeypatch.setattr(prepared.service, 'run_remote', run)
        view.consent.SetValue(True)
        factory, dialog = confirmation(view, getattr(view.wx, answer_name))
        view.send()
        assert factory.call_args.args[3] & view.wx.NO_DEFAULT
        assert 'SHA-256' in factory.call_args.args[1]
        dialog.Destroy.assert_called_once()
        assert not run.called and not view.session.busy and not view.consent.GetValue()
        assert view.status.GetValue() == 'No recording was sent.'


@pytest.mark.parametrize('change', ('same-path-library', 'different-library', 'job',
    'review', 'consent', 'expired', 'frame-closing'))
def test_confirmation_rechecks_current_scope_and_exact_review_before_shared_worker(tmp_path, monkeypatch, change):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        review = prepare_review(prepared, view, settle)
        run = Mock(side_effect=AssertionError('A revoked review cannot submit.'))
        monkeypatch.setattr(prepared.service, 'run_remote', run)
        view.consent.SetValue(True)
        def mutate():
            if change == 'same-path-library':
                view.frame.library = SimpleNamespace(root=prepared.root)
            elif change == 'different-library':
                view.frame.library = SimpleNamespace(root=tmp_path / 'different')
            elif change == 'job':
                view.current_job = 'f' * 32
            elif change == 'review':
                view.review = replace(review, operation_id='e' * 32)
            elif change == 'consent':
                view.consent.SetValue(False)
            elif change == 'expired':
                monkeypatch.setattr(remote, 'time', lambda: review.expires_at + 1)
            else:
                view.frame._closing = True
        factory, dialog = confirmation(view, view.wx.ID_YES, mutate)
        view.send()
        assert not run.called and not view.session.busy
        assert not (prepared.service._job(review.job_id) / 'remote-attempt.json').exists()
        dialog.Destroy.assert_called_once()


def test_yes_delivers_one_actual_owned_gateway_child_through_current_desktop_worker(tmp_path, monkeypatch):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        review = prepare_review(prepared, view, settle)
        marker = tmp_path / 'submitted-from-ui.json'
        processes, calls = instrument(monkeypatch, prepared, marker)
        view.consent.SetValue(True)
        confirmation(view, view.wx.ID_YES)
        view.send()
        assert view.review is None and view.consent.GetValue() is False
        settle()
        assert len(calls) == 1 and marker.is_file()
        assert_settled(prepared, processes, complete=True)
        assert view.summary['request_sha256'] == review.request_sha256
        assert view.summary['output_count'] == 4 and view.buttons['reading'].enabled
        assert view.summary['quality'] == 'NOT_QUALIFIED'
        assert view.service.completed(review.job_id) == view.summary
        assert (prepared.service._job(review.job_id) / 'remote-call/response.json').read_bytes() == RESPONSE
        assert not view.frame.working and not view.session.busy


@pytest.mark.parametrize('action', ('close', 'changed-library'))
def test_current_shared_worker_settlement_precedes_modal_close_even_if_result_delivery_is_suppressed(tmp_path, monkeypatch, action):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        review = prepare_review(prepared, view, settle)
        entered, release, finished = Event(), Event(), Event()
        def waiting(identity, captured, *, approved, cancelled):
            assert identity == review.job_id and captured is review and approved is True
            entered.set()
            assert release.wait(30)
            try:
                assert cancelled()
                raise InterruptedError('Actual shared worker observed cancellation.')
            finally:
                finished.set()
        monkeypatch.setattr(prepared.service, 'run_remote', waiting)
        control = Mock(wraps=prepared.service.control)
        monkeypatch.setattr(prepared.service, 'control', control)
        view.consent.SetValue(True)
        confirmation(view, view.wx.ID_YES)
        view.send()
        assert entered.wait(30)
        try:
            if action == 'close':
                event = SimpleNamespace(CanVeto=lambda: True, Veto=Mock())
                view.close(event)
                event.Veto.assert_called_once()
                control.assert_called_once_with(review.job_id, 'stop')
                assert (prepared.service._job(review.job_id) / 'stop.flag').is_file()
            else:
                view.frame.library = SimpleNamespace(root=prepared.root)
            pump()
            assert not finished.is_set() and view.session.busy
            view.dialog.EndModal.assert_not_called()
        finally:
            release.set()
        settle()
        assert finished.is_set() and view.session.closed
        assert view.summary is None
        view.dialog.EndModal.assert_called_once_with(view.wx.ID_CLOSE)


def test_saved_job_load_and_review_invalidation_never_restore_upload_consent(tmp_path):
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        identity = prepared.prepare()
        view.rows = prepared.service.jobs(remote=True)
        view.jobs_list.SetItems([identity])
        view.jobs_list.SetSelection(0)
        view.load()
        settle()
        assert view.current_job == identity and view.review is None
        assert not view.consent.GetValue() and not view.buttons['send'].enabled
        view.estimate.SetValue('0.012500')
        view.review_upload()
        settle()
        view.consent.SetValue(True)
        view.controls()
        assert view.buttons['send'].enabled
        view.estimate.SetValue('0.020000')
        view.invalidate_review()
        assert view.review is None and not view.consent.GetValue() and not view.buttons['send'].enabled
        assert not (prepared.service._job(identity) / 'remote-attempt.json').exists()


@pytest.mark.parametrize('changed', (False, True))
def test_verify_and_reading_copy_reuse_actual_saved_outputs_and_current_editor_guard(tmp_path, monkeypatch, changed):
    from carr_library.reader import narration
    from carr_library.ui import narration_editor
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        identity = prepared.prepare()
        summary, transport, review = passive_completed(prepared, identity)
        view._selected(identity, prepared.service.definition(identity))
        view.verify()
        settle()
        assert view.summary == summary and len(transport.calls) == 1
        output = prepared.service._job(identity) / 'results/remote-v1/transcript.txt'
        original = output.read_bytes()
        if changed:
            output.write_bytes(b'Changed retained output')
        editor = Mock()
        monkeypatch.setattr(narration_editor, 'open_narration_editor', editor)
        view.outputs.SetSelection(next(index for index, row in enumerate(summary['outputs'])
                                       if row['path'].endswith('.txt')))
        view.reading()
        settle()
        if changed:
            editor.assert_not_called()
            assert output.read_bytes() == b'Changed retained output'
        else:
            assert editor.call_count == 1
            parent, store, project = editor.call_args.args
            assert parent is view.dialog and isinstance(store, narration.NarrationStore)
            assert project.original_text == 'Вітаю, світе!\n'
            assert editor.call_args.kwargs['guard'] == view.session.guard
            assert output.read_bytes() == original
        assert len(transport.calls) == 1 and view.review is None


def test_remote_entry_reuses_local_modal_service_and_refuses_shared_busy_or_changed_scope(tmp_path, monkeypatch):
    from carr_library.ui.transcription_dialog import TranscriptionDialog
    with view_fixture(tmp_path) as (prepared, view, settle, pump, reports):
        parent = SimpleNamespace(frame=view.frame, service=prepared.service,
            session=view.session, dialog=object(), report=Mock(), controls=Mock())
        open_remote = Mock()
        monkeypatch.setattr(ui, 'show_remote_transcription', open_remote)
        view.frame.working = True
        TranscriptionDialog.remote(parent)
        open_remote.assert_not_called()
        view.frame.working = False
        TranscriptionDialog.remote(parent)
        open_remote.assert_called_once_with(view.frame, parent=parent.dialog, service=prepared.service)
        parent.controls.assert_called_once()
        view.frame.library = SimpleNamespace(root=prepared.root)
        with pytest.raises(InterruptedError):
            TranscriptionDialog.remote(parent)
        assert open_remote.call_count == 1
