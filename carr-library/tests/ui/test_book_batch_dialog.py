"""Review/row identity and worker-settlement policies; native controls have a separate gate."""
from pathlib import Path
from types import SimpleNamespace
from threading import Event, Thread

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService, select_books
from carr_library.ui.book_batch_dialog import BookWorkspace, BookBatchDialog, review_text
from tests.audio.test_book_plans import library, make_plan


def workspace(library):
    return BookWorkspace(BookBatchService(BookAudioService(library[0], library[1])))


def test_displayed_identity_survives_reorder_and_removal_never_retargets(library, tmp_path):
    state = workspace(library)
    a, b = make_plan(library), make_plan(library, item=library[3])
    state.add(a)
    state.add(b)
    displayed = (a.id, b.id)
    view = BookBatchDialog.__new__(BookBatchDialog)
    view.state, view.displayed = state, displayed
    view.selected = SimpleNamespace(GetSelection=lambda: 0)
    state.move(a.id, 1)
    assert view.selection() == a.id and state.index(a.id) == 1
    state.remove(a.id)
    with pytest.raises(ValueError, match='changed'):
        view.selection()
    assert [row['plan'].id for row in state.rows] == [b.id]


def test_prepared_review_is_invalidated_by_order_or_destination(library, tmp_path):
    state = workspace(library)
    a, b = make_plan(library), make_plan(library, item=library[3])
    state.add(a)
    state.add(b)
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    captured = state.snapshot()
    _, batch, plans, outputs = captured
    review = state.service.review(batch, outputs, plans=plans)
    state.accept_review(captured, review)
    assert state.reviewed is review
    state.move(a.id, 1)
    assert state.reviewed is None and state.batch is None
    with pytest.raises(ValueError, match='changed'):
        state.accept_review(captured, review)
    assert str(output) in review_text(batch, plans, review)


def test_selected_output_uses_the_same_checked_parent_as_the_real_review(library, tmp_path, monkeypatch):
    state = workspace(library)
    state.add(make_plan(library))
    output = tmp_path / 'output'
    output.mkdir()
    monkeypatch.chdir(tmp_path)
    state.output(Path('output'))
    snapshot = state.snapshot()
    _, batch, plans, outputs = snapshot
    reviewed = state.service.review(batch, outputs, plans=plans)
    state.accept_review(snapshot, reviewed)
    assert state.reviewed is reviewed
    assert outputs == (output.resolve(),)
    assert Path(reviewed.books[0].output_parent) == outputs[0]
    assert all(Path(name).parent == outputs[0] for name in reviewed.books[0].destinations)


@pytest.mark.parametrize('kind', ['symlink', 'reparse'])
def test_output_admission_rejects_links_before_resolution_without_losing_review(
        library, tmp_path, monkeypatch, kind):
    state = workspace(library)
    state.add(make_plan(library))
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    snapshot = state.snapshot()
    _, batch, plans, outputs = snapshot
    reviewed = state.service.review(batch, outputs, plans=plans)
    state.accept_review(snapshot, reviewed)
    candidate = tmp_path / 'linked-output'
    candidate.mkdir()
    if kind == 'symlink':
        original = Path.is_symlink
        monkeypatch.setattr(Path, 'is_symlink',
                            lambda path: path == candidate or original(path))
    else:
        original = Path.lstat
        def reparse_metadata(path, *args, **kwargs):
            info = original(path, *args, **kwargs)
            if path == candidate:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
            return info
        monkeypatch.setattr(Path, 'lstat', reparse_metadata)
    original_resolve = Path.resolve
    def resolve(path, *args, **kwargs):
        assert path != candidate, 'Reject the untrusted path before following its target.'
        return original_resolve(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'resolve', resolve)
    with pytest.raises(ValueError, match='symbolic links|reparse points'):
        state.output(candidate)
    assert state.snapshot() == snapshot and state.reviewed is reviewed


def test_saved_batch_does_not_restore_prior_output_permission(library, tmp_path):
    state = workspace(library)
    state.add(make_plan(library))
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    snapshot = state.snapshot()
    _, batch, plans, outputs = snapshot
    reviewed = state.service.review(batch, outputs, plans=plans)
    state.service.prepare(batch, outputs, plans=plans, approval=reviewed.fingerprint)
    state.load(batch.id)
    assert state.batch.id == batch.id and state.rows[0]['output'] is None and state.reviewed is None
    with pytest.raises(ValueError, match='output'):
        state.snapshot()


def shell():
    view = BookBatchDialog.__new__(BookBatchDialog)
    library = object()
    view.library, view.scope = library, ('workspace', None)
    view.frame = SimpleNamespace(library=library, active=view.scope, _closing=False,
        cancel_event=Event(), working=False, busy=False)
    view.alive, view.busy, view.closing = True, False, False
    view.cancel, view.action, view.operation_token = Event(), 'pause', 0
    view.messages, view.destroyed_count = [], 0
    view.report_box = SimpleNamespace(ChangeValue=view.messages.append, SetFocus=lambda: None)
    view.controls = lambda: None
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: callback(*args))
    view.books = SimpleNamespace(close=lambda: None)
    def destroy():
        view.destroyed_count += 1
    view.dialog = SimpleNamespace(Destroy=destroy)
    return view


def test_close_waits_for_actual_worker_and_ignores_late_progress():
    view = shell()
    entered, release = Event(), Event()
    callbacks, done = [], []
    def run_job(label, operation, done=None, failed=None):
        def worker():
            entered.set()
            release.wait(5)
            try:
                value = operation()
                callbacks.append(lambda: done(value))
            except Exception as error:
                callbacks.append(lambda error=error: failed(error))
        thread = Thread(target=worker)
        thread.start()
        view.thread = thread
        return True
    view.frame.run_job = run_job
    view.begin('held work', lambda: 'result', done.append)
    assert entered.wait(2)
    veto = []
    event = SimpleNamespace(CanVeto=lambda: True, Veto=lambda: veto.append(True))
    view.close(event)
    assert veto and view.busy and view.alive and view.destroyed_count == 0
    release.set()
    view.thread.join(5)
    assert not view.thread.is_alive() and len(callbacks) == 1
    callbacks.pop()()
    assert not view.alive and view.destroyed_count == 1 and not done
    previous = tuple(view.messages)
    view._progress(view.operation_token, 'late result')
    assert tuple(view.messages) == previous


def test_failed_submission_resets_busy_and_complete_result_survives_stop():
    view = shell()
    view.frame.run_job = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('submit refused'))
    with pytest.raises(RuntimeError, match='submit refused'):
        view.begin('work', lambda: None, lambda result: None)
    assert not view.busy
    captured, completed = [], []
    view.frame.run_job = lambda label, work, done, failed: (captured.append(done), True)[1]
    view.begin('published', lambda: None, completed.append, accept_after_stop=True)
    view.cancel.set()
    captured.pop()({'status': 'complete', 'destination': 'accepted'})
    assert completed == [{'status': 'complete', 'destination': 'accepted'}]


def test_late_progress_from_previous_operation_or_changed_library_is_ignored():
    view = shell()
    view.busy, view.operation_token = True, 4
    view._progress(3, 'old')
    assert not view.messages
    view._progress(4, 'current')
    assert view.messages == ['current']
    view.frame.library = object()
    view._progress(4, 'foreign context')
    assert view.messages == ['current']


def test_suppressed_main_frame_callbacks_still_settle_changed_library_close():
    view = shell()
    entered, release = Event(), Event()
    posted, completed = [], []
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: posted.append((callback, args)))
    def run_job(label, operation, done=None, failed=None):
        def worker():
            try:
                operation()
            except Exception:
                pass
            # Mirrors the current main frame's deliberate scope-revocation
            # behavior: neither the result nor failure callback is delivered.
        thread = Thread(target=worker)
        thread.start()
        view.thread = thread
        return True
    view.frame.run_job = run_job
    def operation():
        entered.set()
        assert release.wait(5)
        return 'work released all ownership'
    view.begin('held native ownership', operation, completed.append)
    assert entered.wait(2)
    view.frame.library = object()
    vetoes = []
    view.close(SimpleNamespace(CanVeto=lambda: True, Veto=lambda: vetoes.append(True)))
    assert vetoes and view.alive and view.busy and view.destroyed_count == 0
    release.set()
    view.thread.join(5)
    assert not view.thread.is_alive() and view.alive and view.busy
    assert len(posted) == 1
    callback, args = posted.pop()
    callback(*args)
    assert not view.alive and not view.busy and view.destroyed_count == 1 and not completed
    callback(*args)
    assert view.destroyed_count == 1


def test_old_settlement_does_not_close_a_new_operation_or_accept_a_late_result():
    view = shell()
    view.busy, view.operation_token, view.operation_finished = True, 7, False
    view._worker_settled(6)
    assert view.busy and not view.operation_finished and view.alive
    view._worker_settled(7)
    assert view.operation_finished and view.busy and view.alive
    # Main result is still the only successful current-scope acknowledgement.
    view.close()
    assert not view.alive and not view.busy
