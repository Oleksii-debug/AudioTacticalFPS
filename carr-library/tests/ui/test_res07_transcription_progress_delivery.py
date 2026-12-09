"""RES-07: late ASR observations cannot overwrite stop/settlement status."""
from collections import deque
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.transcription_dialog import TranscriptionDialog, TranscriptionSession


def make_view(tmp_path, language='en'):
    queue = deque()
    token = object()
    presenter = SimpleNamespace(event=SimpleNamespace(token=token), update=Mock(), request_cancel=Mock())
    frame = SimpleNamespace(library=SimpleNamespace(root=tmp_path), ui_language=language,
                            working=False, cancel_event=Event(), operation_progress=presenter)
    view = object.__new__(TranscriptionDialog)
    view.frame = frame
    view.report = Mock()
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: queue.append((callback, args)))
    view.session = TranscriptionSession(frame, dispatch=view.wx.CallAfter, changed=Mock(),
                                        report=view.report, close=Mock())
    return view, queue, presenter, token


def start_fixture(view, observation=(0, 1, 'running')):
    # The fake worker produces a single observation; the real session enqueues
    # its settlement callback. Delivery is controlled by the test event pump.
    view.current_job = 'a' * 32
    view.manifest_path = 'synthetic-runtime.json'
    view.runtime_profile = None
    view.definition = {'inputs': [{} for _ in range(observation[1])]}
    view.outputs = Mock()
    view._runtime_for = Mock(return_value=view.manifest_path)
    view._verified = Mock()
    def run(identity, manifest, *, cancelled, progress, controls_ready):
        controls_ready()
        progress(*observation)
    view.service = SimpleNamespace(run=run)
    submitted = []
    def run_job(title, operation, **kwargs):
        view.frame.working = True
        submitted.append(operation)
        return True
    view.frame.run_job = run_job
    view.start()
    assert len(submitted) == 1 and view.session.busy
    submitted[0]()


def dispatch_one(queue):
    callback, args = queue.popleft()
    callback(*args)


@pytest.mark.parametrize('reason', ['session_stop', 'frame_stop', 'settled', 'wrong_kind',
                                    'old_generation', 'closed', 'changed_root', 'idle'])
def test_queued_progress_does_not_replace_noncurrent_status(tmp_path, reason):
    view, queue, presenter, token = make_view(tmp_path)
    start_fixture(view)
    if reason == 'session_stop':
        view.session.stop()
    elif reason == 'frame_stop':
        view.frame.cancel_event.set()
    elif reason == 'settled':
        view.session.operation_finished = True
    elif reason == 'wrong_kind':
        view.session.kind = 'prepare'
    elif reason == 'old_generation':
        view.session.generation += 1
    elif reason == 'closed':
        view.session.closed = True
    elif reason == 'changed_root':
        view.frame.library = SimpleNamespace(root=tmp_path / 'other')
    else:
        view.session.busy = False
    view.report.reset_mock()
    dispatch_one(queue)
    view.report.assert_not_called()
    presenter.update.assert_not_called()


@pytest.mark.parametrize('language, phase, expected', [
    ('en', 'running', 'running'), ('en', 'processing', 'processing'),
    ('en', 'paused', 'paused'), ('en', 'verifying', 'verifying'),
    ('en', 'completed', 'verifying'), ('en', 'завершено', 'verifying'),
    ('uk', 'running', 'Розпізнавання триває'), ('uk', 'processing', 'Розпізнавання триває'),
    ('uk', 'paused', 'Призупинено'), ('uk', 'verifying', 'Перевірка результатів'),
    ('uk', 'completed', 'Перевірка результатів'), ('uk', 'завершено', 'Перевірка результатів'),
])
def test_live_progress_uses_localized_observation_not_completion(tmp_path, language, phase, expected):
    view, queue, presenter, token = make_view(tmp_path, language)
    start_fixture(view, (2, 2, phase))
    dispatch_one(queue)
    prefix = '2/2 files: ' if language == 'en' else 'Файлів: 2/2. '
    view.report.assert_called_once_with(prefix + expected)
    presenter.update.assert_called_once_with(2, 2, expected, token=token)


def test_worker_progress_delivered_only_by_native_event_pump(tmp_path):
    view, queue, presenter, token = make_view(tmp_path)
    start_fixture(view)
    presenter.update.assert_not_called()
    view.report.assert_not_called()
    dispatch_one(queue)
    presenter.update.assert_called_once_with(0, 1, 'running', token=token)
    view.report.assert_called_once_with('0/1 files: running')
    dispatch_one(queue)
    assert view.session.operation_finished


def test_missing_presenter_token_never_updates_unbound_shared_operation(tmp_path):
    view, queue, presenter, token = make_view(tmp_path)
    presenter.event = None
    start_fixture(view)
    dispatch_one(queue)
    presenter.update.assert_not_called()
    view.report.assert_called_once_with('0/1 files: running')


def test_optional_presenter_failure_does_not_hide_dialog_progress(tmp_path):
    view, queue, presenter, token = make_view(tmp_path)
    presenter.update.side_effect = RuntimeError('synthetic presenter failure')
    start_fixture(view)
    dispatch_one(queue)
    view.report.assert_called_once_with('0/1 files: running')


def test_native_delivery_keeps_original_presenter_token(tmp_path):
    view, queue, presenter, token = make_view(tmp_path)
    start_fixture(view)
    presenter.event = SimpleNamespace(token=object())
    dispatch_one(queue)
    presenter.update.assert_called_once_with(0, 1, 'running', token=token)
