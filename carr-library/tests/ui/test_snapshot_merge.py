"""Controller authority, stale preview and real worker persistence; not NVDA."""
from concurrent.futures import Future
from pathlib import Path
from queue import Queue, Empty
from threading import get_ident
from time import monotonic
from types import SimpleNamespace as N

import pytest

from carr_library.application import LibraryApp
from carr_library.sync.collection import (CollectionPublishedError, LibraryConflict, LibrarySummary,
                                         MergeReview, SnapshotSource, SnapshotSummary, open_collection)
from carr_library.sync.service import SyncService
from carr_library.ui.snapshot_merge import InputError, SnapshotMergeController, preview_text, _UK


class View:
    def __init__(self):
        self.messages, self.calls = [], []
        self.review, self.result, self.busy, self.closed = None, None, False, False
    def report(self, text, *, focus=False):
        self.calls.append(get_ident())
        self.messages.append(text)
    def show_review(self, value):
        self.calls.append(get_ident())
        self.review = value
    def show_result(self, value):
        self.calls.append(get_ident())
        self.result = value
    def set_busy(self, value):
        self.calls.append(get_ident())
        self.busy = value
    def close_window(self):
        self.closed = True


class Deferred:
    def __init__(self):
        self.pending = []
    def submit(self, operation):
        future = Future()
        self.pending.append((operation, future))
        return future
    def run(self):
        operation, future = self.pending.pop(0)
        try:
            future.set_result(operation())
        except BaseException as error:
            future.set_exception(error)
    def shutdown(self, **kwargs):
        pass


def review(tmp_path, *, conflicts=True):
    library = LibrarySummary('workspace', 'Shared', False, 'c' * 64, 1, 1)
    other = LibrarySummary('workspace', 'Other edit', False, 'd' * 64, 1, 2)
    return MergeReview((SnapshotSource(tmp_path / 'a', 'a' * 64), SnapshotSource(tmp_path / 'b', 'b' * 64)),
        (SnapshotSummary('a' * 64, 'e' * 64, 'First', False, 6, (), (library,)),
         SnapshotSummary('b' * 64, 'f' * 64, 'Second', False, 6, (), (other,))),
        (LibraryConflict('workspace', 'Shared', 'Other edit', True),) if conflicts else ())


def state(tmp_path, service=None):
    value = N(root=tmp_path / 'current', database=tmp_path / 'current/library.sqlite')
    frame = N(library=value, _closing=False, dirty_note='Preserve this unsaved draft')
    view, executor = View(), Deferred()
    service = service or N()
    controller = SnapshotMergeController(frame, view, service=service, executor=executor,
                                         dispatch=lambda callback, *args: callback(*args))
    return frame, view, executor, controller


def test_preview_is_inert_and_conflicts_require_fresh_explicit_confirmation(tmp_path):
    result = review(tmp_path)
    calls = []
    service = N(preview_merge=lambda *args, **kwargs: result,
                merge_snapshots=lambda *args, **kwargs: calls.append((args, kwargs)))
    frame, view, executor, controller = state(tmp_path, service)
    try:
        controller.verify(result.sources)
        executor.run()
        assert controller.review == result and view.review == result
        with pytest.raises(InputError, match='Keep both'):
            controller.merge(tmp_path / 'result', confirmed=True)
        with pytest.raises(InputError, match='Confirm'):
            controller.merge(tmp_path / 'result', keep_both=True)
        controller.inputs_changed()
        with pytest.raises(InputError, match='Verify both'):
            controller.merge(tmp_path / 'result', confirmed=True, keep_both=True)
        assert not calls and frame.dirty_note == 'Preserve this unsaved draft'
    finally:
        controller.dispose()


def test_input_change_before_worker_refuses_old_credentials_and_review(tmp_path):
    result, calls = review(tmp_path), []
    service = N(preview_merge=lambda *args, **kwargs: calls.append(kwargs))
    frame, view, executor, controller = state(tmp_path, service)
    try:
        controller.verify(result.sources, passwords=('secret one', 'secret two'))
        controller.inputs_changed()
        executor.run()
        assert calls == [] and controller.review is None
        assert 'secret' not in '\n'.join(view.messages)
    finally:
        controller.dispose()


def test_changed_host_or_disposed_view_never_accepts_delayed_result(tmp_path):
    result = review(tmp_path)
    frame, view, executor, controller = state(tmp_path, N(preview_merge=lambda *a, **k: result))
    controller.verify(result.sources)
    frame.library = N(root=tmp_path / 'other', database=tmp_path / 'other/library.sqlite')
    executor.run()
    assert controller.review is None
    controller.dispose()
    before = len(view.calls)
    controller._complete(controller.epoch, 'preview', result, None)
    controller.inputs_changed()
    assert len(view.calls) == before


def test_worker_exception_redacts_both_operation_passwords(tmp_path):
    def fail(*args, **kwargs):
        raise ValueError('secret one / secret two')
    frame, view, executor, controller = state(tmp_path, N(preview_merge=fail))
    try:
        controller.verify(review(tmp_path).sources, passwords=('secret one', 'secret two'))
        executor.run()
        assert 'secret' not in '\n'.join(view.messages)
        assert controller.review is None
    finally:
        controller.dispose()


def test_close_cancels_pending_operation_before_publishing(tmp_path):
    calls = []
    frame, view, executor, controller = state(tmp_path, N(merge_snapshots=lambda *a, **k: calls.append(a)))
    controller.review = review(tmp_path)
    controller.merge(tmp_path / 'new', keep_both=True, confirmed=True)
    assert controller.request_close() is False
    executor.run()
    assert not calls and view.closed
    controller.dispose()


def test_postcommit_attention_preserves_explicit_destination(tmp_path):
    receipt = dict(destination=str(tmp_path / 'already-published'), verified=True, status='attention',
                   durability_confirmed=False, members=2, conflicts=1, review_sha256='0' * 64)
    def fail(*args, **kwargs):
        raise CollectionPublishedError(receipt)
    frame, view, executor, controller = state(tmp_path, N(merge_snapshots=fail))
    try:
        controller.review = review(tmp_path)
        controller.merge(tmp_path / 'already-published', keep_both=True, confirmed=True)
        executor.run()
        assert controller.result == receipt and view.result == receipt
        assert 'exists' in view.messages[-1] and 'cleanup' in view.messages[-1]
    finally:
        controller.dispose()


def test_bilingual_preview_identifies_divergence_and_does_not_claim_record_merge(tmp_path):
    result = review(tmp_path)
    english = preview_text(result)
    ukrainian = preview_text(result, lambda value: _UK.get(value, value))
    assert 'Different saved library content' in english
    assert 'does not combine individual records' in english
    assert 'Різний збережений вміст' in ukrainian and 'Окремі записи не зливаються' in ukrainian
    for token in ('a' * 64, 'b' * 64, 'workspace', 'Shared', 'Other edit'):
        assert token in english and token in ukrainian


def test_real_worker_creates_openable_members_without_changing_live_frame(tmp_path):
    app = LibraryApp(tmp_path / 'live')
    workspace = app.create_workspace('Current')
    app.add_text(workspace, 'First', 'One real retained source.')
    other = LibraryApp(tmp_path / 'other')
    second = other.create_workspace('Second')
    other.add_text(second, 'Other', 'Two real retained sources.')
    service = SyncService(app)
    a, b = tmp_path / 'vault-a', tmp_path / 'vault-b'
    first = service.publish(a, 'A', None)
    final = SyncService(other).publish(b, 'B', None)
    values = (SnapshotSource(a, first['token']), SnapshotSource(b, final['token']))
    frame = N(library=app, _closing=False, dirty_note='Uncommitted original note')
    view, queue = View(), Queue()
    controller = SnapshotMergeController(frame, view, service=service,
        dispatch=lambda callback, *args: queue.put((callback, args)))
    def pump():
        deadline = monotonic() + 40
        while controller.running or not queue.empty():
            assert monotonic() < deadline
            try:
                callback, args = queue.get(timeout=.1)
            except Empty:
                continue
            callback(*args)
    try:
        controller.verify(values)
        pump()
        assert controller.review is not None, view.messages
        controller.merge(tmp_path / 'collection', confirmed=True)
        pump()
        assert controller.result is not None, view.messages
        members = open_collection(tmp_path / 'collection').members
        assert LibraryApp(members[0].root).search(workspace, 'real retained')
        assert LibraryApp(members[1].root).search(second, 'real retained')
        assert frame.library is app and frame.dirty_note == 'Uncommitted original note'
        assert set(view.calls) == {get_ident()}
    finally:
        controller.dispose()


from tests.ui.test_desktop_handlers import classes, frame as desktop_frame
from unittest.mock import Mock


@pytest.mark.parametrize('cancelled', [False, True])
def test_collection_selection_uses_existing_guarded_desktop_open(classes, tmp_path, monkeypatch, cancelled):
    from carr_library.ui import snapshot_merge
    root = tmp_path / 'collection'
    root.mkdir()
    (root / 'snapshot-collection.json').write_bytes(b'selection fixture')
    member = tmp_path / 'member'
    member.mkdir()
    (member / 'library.sqlite').write_bytes(b'existing-catalog')
    host = desktop_frame(classes)
    previous = host.library = N(root=tmp_path / 'old', semantic_ranker=None)
    host._confirm = Mock(return_value=True)
    host._drop, host.refresh_scopes, host.remember_data_dir = Mock(), Mock(), Mock()
    host._return_library_focus = Mock()
    host.scopes = []
    candidate = N(root=member, list_scopes=Mock(return_value=()))
    classes[0]['LibraryApp'].return_value = candidate
    future = Future()
    host.executor.submit.return_value = future
    chosen = Mock(return_value=None if cancelled else member)
    monkeypatch.setattr(snapshot_merge, 'select_collection_member', chosen)
    accepted = host._open_data_root(root)
    chosen.assert_called_once_with(host, root)
    if cancelled:
        assert accepted is False and host.library is previous
        host._confirm.assert_not_called()
        host.executor.submit.assert_not_called()
    else:
        assert accepted
        future.set_result(host.executor.submit.call_args.args[0]())
        classes[1].pop(0)()
        assert host.library is candidate
        classes[0]['LibraryApp'].assert_called_once_with(member, semantic_ranker=None)
        host.remember_data_dir.assert_called_once_with(member)


def test_collection_modal_cannot_retarget_a_changed_current_library(classes, tmp_path, monkeypatch):
    from carr_library.ui import snapshot_merge
    root = tmp_path / 'collection'
    root.mkdir()
    (root / 'snapshot-collection.json').write_bytes(b'selection fixture')
    host = desktop_frame(classes)
    host.library = N(root=tmp_path / 'old', semantic_ranker=None)
    host._confirm = Mock(return_value=True)
    def switched(*args):
        host.library = N(root=tmp_path / 'different', semantic_ranker=None)
        return tmp_path / 'member'
    monkeypatch.setattr(snapshot_merge, 'select_collection_member', switched)
    with pytest.raises(ValueError, match='changed'):
        host._open_data_root(root)
    host.executor.submit.assert_not_called()
    host._confirm.assert_not_called()
