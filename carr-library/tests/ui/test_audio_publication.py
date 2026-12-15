"""Publication integration uses the existing controller and captured destination."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from carr_library.audio.models import digest
from carr_library.audio.publishing import PublicationService
from carr_library.ui.audio_studio import StudioController


def test_controller_binds_the_current_plan_and_existing_managed_project(tmp_path):
    from carr_library.application import LibraryApp
    app = LibraryApp(tmp_path / 'library')
    studio = StudioController(private_root=app.root)
    studio.new('Exact literal [source].', title='Current title')
    studio.save_in_library()
    service = studio._publication_service(bind_plan=True)
    assert isinstance(service, PublicationService)
    assert service.root == studio.output_dir
    assert service.expected_plan_sha256 == digest(studio.plan().to_dict())
    assert service.ffmpeg is None and service.broker is None


def test_publication_controller_forwards_captured_approval_and_does_not_render(tmp_path, monkeypatch):
    studio = StudioController(private_root=tmp_path / 'private')
    studio.new('Exact source.')
    studio.result = {'run_key': 'a' * 64}
    recorded, approval = [], object()
    service = SimpleNamespace(export_epub=lambda *a, **k: recorded.append((a, k)) or {'status': 'complete'})
    monkeypatch.setattr(studio, '_publication_service', lambda **kw: service)
    monkeypatch.setattr(studio, 'render', lambda **kw: pytest.fail('Publication launched inference'))
    stop, update = lambda: False, lambda value: None
    result = studio.publish_book(tmp_path / 'book.epub', book_format='epub', language='uk',
                                 approval=approval, cancelled=stop, on_status=update)
    assert result['status'] == 'complete'
    assert recorded == [(('a' * 64, tmp_path / 'book.epub'),
        {'language': 'uk', 'creator': '', 'approval': approval, 'cancelled': stop, 'progress': update})]
    assert studio._render_lock.acquire(blocking=False)
    studio._render_lock.release()


def test_busy_studio_cannot_start_a_second_publication(tmp_path, monkeypatch):
    studio = StudioController(private_root=tmp_path / 'private')
    studio._render_lock.acquire()
    monkeypatch.setattr(studio, '_publication_service', lambda **kw: pytest.fail('Concurrent service opened'))
    try:
        with pytest.raises(RuntimeError, match='current Studio'):
            studio.publish_book(tmp_path / 'book.epub', book_format='epub', language='uk')
    finally:
        studio._render_lock.release()


def test_publication_failure_releases_existing_controller_worker_guard(tmp_path, monkeypatch):
    studio = StudioController(private_root=tmp_path / 'private')
    studio.result = {'run_key': 'a' * 64}
    def failed(*a, **k):
        raise ValueError('No valid completed render')
    monkeypatch.setattr(studio, '_publication_service', lambda **kw: SimpleNamespace(export_epub=failed))
    with pytest.raises(ValueError, match='valid completed'):
        studio.publish_book(tmp_path / 'book.epub', book_format='epub', language='uk')
    assert studio._render_lock.acquire(blocking=False)
    studio._render_lock.release()


def test_publication_receipt_discovery_can_stop_before_any_filesystem_work(tmp_path, monkeypatch):
    studio = StudioController(private_root=tmp_path / 'private')
    monkeypatch.setattr(studio, '_publication_service', lambda **kw: pytest.fail('Cancelled discovery opened storage'))
    with pytest.raises(InterruptedError):
        studio.publication_receipts(cancelled=lambda: True)


def test_verify_uses_explicit_existing_output_and_never_reinterprets_current_script(tmp_path, monkeypatch):
    studio = StudioController(private_root=tmp_path / 'private')
    verify = Mock(return_value={'status': 'complete'})
    monkeypatch.setattr(studio, '_publication_service', lambda **kw: SimpleNamespace(verify=verify))
    monkeypatch.setattr(studio, 'plan', lambda: pytest.fail('Offline verification parsed a new plan'))
    path, stop = tmp_path / 'restored.epub', lambda: False
    studio.verify_publication('1' * 32, path, cancelled=stop)
    verify.assert_called_once_with('1' * 32, output=path, cancelled=stop)


@pytest.fixture
def publication_dialog(tmp_path, monkeypatch):
    """Real Studio handler/worker admission; controlled native and exporter seams."""
    from concurrent.futures import Future
    from threading import Event
    from carr_library.research import export_file
    from carr_library.ui import audio_publication
    from carr_library.ui.audio_studio import AudioStudioDialog

    events, pending, posted, published, errors = [], [], [], [], []
    hooks = {}
    controller = StudioController(private_root=tmp_path / 'library')
    controller.new('Exact original book.\nДругий рядок.', title='Reviewed book')
    controller.result = {'run_key': 'a' * 64}
    dialog = AudioStudioDialog.__new__(AudioStudioDialog)
    dialog.parent = SimpleNamespace(ui_language='en', library=SimpleNamespace(root=controller.private_root),
                                    active='workspace', _closing=False)
    dialog.dialog = SimpleNamespace(IsBeingDeleted=lambda: False)
    dialog.controller = controller
    dialog.busy = dialog.closed = dialog.close_pending = False
    dialog.cancelled = Event()
    dialog._job_token = object()
    dialog._save_edit_generation = 0
    dialog._script_dirty = False
    dialog.editing_dirty = False
    dialog.controls = []
    dialog.windows_playback_controls = []
    dialog.cancel_button = SimpleNamespace(Enable=lambda: None, Disable=lambda: None)
    dialog.playback = SimpleNamespace(stop=lambda: None, native=None)
    dialog.operation_progress = None
    dialog._cancel_content_request = lambda: None
    dialog._capture = lambda: events.append('capture')
    dialog._message = lambda text, **kw: events.append(('message', text, kw))
    dialog._error = errors.append

    def fire(phase):
        events.append(phase)
        hook = hooks.pop(phase, None)
        if hook is not None:
            hook()

    class Picker:
        def __init__(self, *args, **kwargs):
            fire('create')

        def ShowModal(self):
            fire('show')
            return 1

        def GetPath(self):
            fire('read')
            return str(tmp_path / 'approved-book.epub')

        def Destroy(self):
            fire('destroy')

    dialog.wx = SimpleNamespace(FileDialog=Picker, ID_OK=1, FD_SAVE=2, CallAfter=posted.append)

    def submit(action):
        future = Future()
        pending.append((action, future))
        return future

    dialog.executor = SimpleNamespace(submit=submit)

    def options(*args, **kwargs):
        fire('metadata')
        return {'language': 'uk', 'creator': 'Exact {author}&'}

    monkeypatch.setattr(audio_publication, 'show_publication_options', options)
    capture = export_file.capture_export_destination

    def approve(*args, **kwargs):
        result = capture(*args, **kwargs)
        fire('approval')
        return result

    monkeypatch.setattr(export_file, 'capture_export_destination', approve)

    def publish(path, **kwargs):
        published.append((controller.project_id, controller.script, path, kwargs))
        fire('publish')
        return {'output': str(path), 'id': 'exact-receipt'}

    monkeypatch.setattr(controller, 'publish_book', publish)

    def complete():
        action, future = pending.pop(0)
        try:
            future.set_result(action())
        except BaseException as exc:
            future.set_exception(exc)
        return future

    def drain():
        while posted:
            posted.pop(0)()

    return SimpleNamespace(**locals())


@pytest.mark.parametrize('phase', ['metadata', 'create', 'show', 'read', 'destroy', 'approval'])
def test_publication_stale_project_is_refused_at_each_modal_boundary(publication_dialog, phase):
    h = publication_dialog
    h.hooks[phase] = lambda: h.controller.new('Replacement book', title='New current book')
    h.dialog.export_book('epub')
    assert not h.pending and not h.published and not h.errors
    assert not any(isinstance(event, tuple) and event[0] == 'message' for event in h.events)
    assert getattr(h.dialog, '_publication_request', None) is None
    if phase == 'metadata':
        assert 'create' not in h.events
    elif phase == 'create':
        assert 'show' not in h.events and 'read' not in h.events and h.events.count('destroy') == 1
    elif phase == 'show':
        assert 'read' not in h.events and h.events.count('destroy') == 1
    if phase in ('metadata', 'create', 'show', 'read', 'destroy'):
        assert 'approval' not in h.events


def _revoke_publication(h, change):
    if change == 'controller':
        other = StudioController(private_root=h.controller.private_root)
        other.new('Other controller')
        other.publish_book = lambda *args, **kwargs: h.published.append(('wrong-controller',))
        h.dialog.controller = other
    elif change == 'draft':
        h.controller.edit_script('Changed reviewed words')
    elif change == 'settings':
        h.controller.output_settings['sample_rate'] = 48000
    elif change == 'source-reference':
        h.controller.source_reference = {'kind': 'local-text', 'original_path': 'another.txt'}
    elif change == 'render':
        h.controller.result['run_key'] = 'b' * 64
    elif change == 'private-root':
        h.controller.private_root = h.tmp_path / 'other-library'
    elif change == 'library':
        h.dialog.parent.library = SimpleNamespace(root=h.controller.private_root)
    elif change == 'library-root':
        h.dialog.parent.library.root = h.tmp_path / 'other-library'
    elif change == 'scope':
        h.dialog.parent.active = 'other-workspace'
    elif change == 'frame':
        h.dialog.parent = SimpleNamespace(ui_language='uk')
    elif change == 'window':
        h.dialog.dialog = object()
    elif change == 'closed':
        h.dialog.closed = True
    elif change == 'close-pending':
        h.dialog.close_pending = True
    elif change == 'frame-closing':
        h.dialog.parent._closing = True
    elif change == 'native-destroy':
        h.dialog.dialog.IsBeingDeleted = lambda: True
    elif change == 'edit-generation':
        h.dialog._save_edit_generation += 1
    elif change == 'new-job':
        h.dialog._job_token = object()
    elif change == 'stop':
        h.dialog.cancelled.set()
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', [
    'controller', 'draft', 'settings', 'source-reference', 'render', 'private-root',
    'library', 'library-root', 'scope', 'frame', 'window', 'closed', 'close-pending',
    'frame-closing', 'native-destroy', 'edit-generation', 'new-job', 'stop',
])
def test_publication_does_not_retarget_reviewed_source_or_owner(publication_dialog, change):
    h = publication_dialog
    h.hooks['show'] = lambda: _revoke_publication(h, change)
    h.dialog.export_book('epub')
    assert not h.pending and not h.published and not h.errors
    assert getattr(h.dialog, '_publication_request', None) is None


@pytest.mark.parametrize('phase', ['metadata', 'create', 'show', 'read', 'destroy', 'approval'])
def test_publication_reentry_keeps_one_request_and_destination(publication_dialog, phase):
    h = publication_dialog
    h.hooks[phase] = lambda: h.dialog.export_book('daisy-2.02')
    h.dialog.export_book('epub')
    assert len(h.pending) == 1 and h.events.count('metadata') == 1
    h.complete()
    h.drain()
    assert len(h.published) == 1 and h.published[0][3]['book_format'] == 'epub'
    assert not h.errors and not h.dialog.busy
    assert getattr(h.dialog, '_publication_request', None) is None


@pytest.mark.parametrize('change', ['library', 'draft', 'settings', 'render', 'new-job'])
def test_publication_worker_rechecks_owner_before_any_export(publication_dialog, change):
    h = publication_dialog
    h.dialog.export_book('epub')
    assert len(h.pending) == 1
    messages = list(h.events)
    _revoke_publication(h, change)
    h.complete()
    h.drain()
    assert not h.published and not h.errors and h.events == messages
    assert getattr(h.dialog, '_publication_request', None) is None
    assert h.dialog.busy is (change == 'new-job')


@pytest.mark.parametrize('outcome', ['success', 'failure'])
@pytest.mark.parametrize('change', ['library', 'draft', 'new-job'])
def test_late_publication_settlement_never_reports_into_newer_work(publication_dialog, outcome, change):
    h = publication_dialog
    if outcome == 'failure':
        def fail():
            raise RuntimeError('Original publication failure')
        h.hooks['publish'] = fail
    h.dialog.export_book('epub')
    h.complete()
    assert len(h.published) == 1
    _revoke_publication(h, change)
    sentinel = object()
    h.dialog._publication_request = sentinel
    before = list(h.events)
    h.drain()
    assert h.events == before and not h.errors
    assert h.dialog._publication_request is sentinel
    assert h.dialog.busy is (change == 'new-job')


def test_queued_publication_progress_cannot_adopt_new_job_token(publication_dialog):
    h = publication_dialog
    def stale_progress():
        _revoke_publication(h, 'new-job')
        h.published[0][3]['on_status']('Original publication progress')
    h.hooks['publish'] = stale_progress
    h.dialog.export_book('epub')
    h.complete()
    before = list(h.events)
    h.drain()
    assert h.events == before and not h.errors


def test_current_publication_failure_is_reported_once_and_allows_retry(publication_dialog):
    h = publication_dialog
    def fail():
        raise RuntimeError('Original publication failure')
    h.hooks['publish'] = fail
    h.dialog.export_book('epub')
    h.complete()
    h.drain()
    assert [str(error) for error in h.errors] == ['Original publication failure']
    assert not h.dialog.busy and getattr(h.dialog, '_publication_request', None) is None
    h.dialog.export_book('epub')
    h.complete()
    h.drain()
    assert len(h.published) == 2 and len(h.errors) == 1
    assert any(isinstance(event, tuple) and 'saved and verified' in event[1] for event in h.events)


@pytest.mark.parametrize('phase', ['metadata', 'create', 'show', 'read', 'destroy', 'approval'])
def test_late_native_publication_error_is_silent_after_owner_change(publication_dialog, phase):
    h = publication_dialog
    def fail_after_change():
        h.dialog.parent.library = object()
        raise RuntimeError('A stale native boundary failed')
    h.hooks[phase] = fail_after_change
    h.dialog.export_book('epub')
    assert not h.pending and not h.published and not h.errors
    assert getattr(h.dialog, '_publication_request', None) is None


@pytest.mark.parametrize('phase', ['metadata', 'create', 'show', 'read', 'destroy', 'approval'])
def test_current_native_publication_error_remains_visible_and_releases_request(publication_dialog, phase):
    h = publication_dialog
    def fail():
        raise RuntimeError('Current native publication failure')
    h.hooks[phase] = fail
    h.dialog.export_book('epub')
    assert not h.pending and not h.published
    assert [str(error) for error in h.errors] == ['Current native publication failure']
    assert getattr(h.dialog, '_publication_request', None) is None


def test_publication_binds_the_current_capture_before_opening_metadata(publication_dialog):
    h = publication_dialog
    def capture():
        h.controller.configure(title='Current explicitly entered title', language='uk')
        h.controller.edit_script('Current explicitly edited book')
    h.dialog._capture = capture
    h.dialog.export_book('epub')
    assert len(h.pending) == 1 and h.controller.result is None
    h.complete()
    h.drain()
    assert len(h.published) == 1 and h.published[0][1] == 'Current explicitly edited book'
    assert not h.errors and not h.dialog.busy


def test_metadata_cancel_releases_request_and_keeps_source(publication_dialog):
    h = publication_dialog
    before = h.controller.to_dict()
    h.monkeypatch.setattr(h.audio_publication, 'show_publication_options', lambda *args, **kwargs: None)
    h.dialog.export_book('epub')
    assert h.controller.to_dict() == before and not h.pending and not h.published
    assert not h.errors and getattr(h.dialog, '_publication_request', None) is None
    h.monkeypatch.setattr(h.audio_publication, 'show_publication_options', h.options)
    h.dialog.export_book('epub')
    h.complete()
    h.drain()
    assert len(h.published) == 1 and not h.errors


def _native_close_boundary(h):
    h.dialog._unsaved = lambda: True
    h.dialog.playback.close = lambda: h.events.append('playback-close')
    h.dialog.timer = SimpleNamespace(Stop=lambda: h.events.append('timer-stop'))
    h.dialog.playback_timer = SimpleNamespace(Stop=lambda: h.events.append('playback-timer-stop'))
    h.dialog.executor.shutdown = lambda **kwargs: h.events.append('executor-shutdown')
    h.dialog.dialog.IsModal = lambda: False
    h.dialog.dialog.Hide = lambda: h.events.append('window-hide')


@pytest.mark.parametrize('phase', ['before-worker', 'after-worker'])
def test_publication_close_waits_for_worker_then_finishes_native_close(publication_dialog, phase):
    h = publication_dialog
    _native_close_boundary(h)
    h.dialog.export_book('epub')
    if phase == 'after-worker':
        h.complete()
    h.dialog.close()
    assert h.dialog.close_pending and h.dialog.busy and not h.dialog.closed
    if phase == 'before-worker':
        h.complete()
    h.drain()
    assert h.dialog.closed and not h.dialog.busy and not h.dialog.close_pending
    assert h.events.count('window-hide') == h.events.count('executor-shutdown') == 1
    assert getattr(h.dialog, '_publication_request', None) is None
    assert len(h.published) == (phase == 'after-worker')
    assert all(isinstance(error, InterruptedError) for error in h.errors)


def test_pending_publication_close_does_not_touch_a_lost_library_owner(publication_dialog):
    h = publication_dialog
    _native_close_boundary(h)
    h.dialog.export_book('epub')
    h.dialog.close()
    _revoke_publication(h, 'library')
    before = list(h.events)
    h.complete()
    h.drain()
    assert h.events == before and not h.errors and not h.published
    assert not h.dialog.busy and not h.dialog.closed
    assert getattr(h.dialog, '_publication_request', None) is None
