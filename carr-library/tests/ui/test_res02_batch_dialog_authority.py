"""Ordered-book UI authority, receipts and reentrant callback contracts."""
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import pytest
from carr_library.audio.book_audio import BookReview
from carr_library.audio.book_batch import BookBatchReview
from carr_library.ui import book_batch_dialog as ui


@dataclass(frozen=True)
class Plan:
    id: str
    fingerprint: str
    parts: tuple
    @property
    def source(self):
        return {'title': self.id}
    @property
    def role(self):
        return SimpleNamespace(voice='fixture:local')
    format = 'wav'
    def job_id(self, index):
        if type(index) is not int or not 1 <= index <= len(self.parts):
            raise ValueError('part index')
        return self.id + str(index)


@dataclass(frozen=True)
class Batch:
    id: str
    title: str
    members: tuple
    @property
    def fingerprint(self):
        return repr((self.id, self.title, self.members))


def select(plans, *, title='Book audio batch'):
    return Batch('batch-id', title, tuple((p.id, p.fingerprint) for p in plans))


def validate(batch, plans):
    if tuple((p.id, p.fingerprint) for p in plans) != batch.members:
        raise ValueError('ordered plans differ')
    return tuple(plans)


@pytest.fixture
def make_state(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, 'select_books', select)
    monkeypatch.setattr(ui, 'validate_plans', validate)
    def make(count=2, parts=2):
        service = SimpleNamespace()
        state = ui.BookWorkspace(service)
        for i in range(count):
            state.add(Plan('book-'+str(i), 'digest-'+str(i), tuple(range(parts))))
            output = tmp_path / ('output-'+str(i))
            state.output(output, 'book-'+str(i))
        snapshot = state.snapshot()
        _, batch, plans, outputs = snapshot
        review = BookBatchReview(batch.fingerprint, tuple(
            BookReview(plan.fingerprint, str(output), ('fixture',),
                       tuple(str(output / (plan.id+'-'+str(i))) for i in range(parts)), True)
            for plan, output in zip(plans, outputs)))
        return state, snapshot, review
    return make


@pytest.mark.parametrize('count', [1, 2, 3])
@pytest.mark.parametrize('parts', [1, 2])
def test_exact_ordered_review_can_be_accepted(make_state, count, parts):
    state, snapshot, review = make_state(count, parts)
    state.accept_review(snapshot, review)
    assert state.reviewed is review


@pytest.mark.parametrize('fault', ['missing', 'extra', 'wrong-plan', 'wrong-parent',
    'missing-part', 'extra-part', 'foreign-destination', 'wrong-type', 'invalid-prepared',
    'non-text-destination', 'list-instead-of-tuple', 'duplicate-destination'])
@pytest.mark.parametrize('row', [0, 1])
def test_review_cannot_accept_wrong_book_receipt_or_output(make_state, fault, row):
    state, snapshot, review = make_state()
    books = list(review.books)
    book = books[row]
    if fault == 'missing':
        books.pop(row)
    elif fault == 'extra':
        books.append(book)
    elif fault == 'wrong-plan':
        books[row] = replace(book, plan_sha256='another')
    elif fault == 'wrong-parent':
        books[row] = replace(book, output_parent=str(Path(book.output_parent).parent/'foreign'))
    elif fault == 'missing-part':
        books[row] = replace(book, destinations=book.destinations[:-1])
    elif fault == 'extra-part':
        books[row] = replace(book, destinations=book.destinations + ('extra',))
    elif fault == 'foreign-destination':
        books[row] = replace(book, destinations=(str(Path(book.output_parent).parent/'foreign'), book.destinations[1]))
    elif fault == 'wrong-type':
        books[row] = SimpleNamespace(**book.__dict__)
    elif fault == 'invalid-prepared':
        books[row] = replace(book, prepared='yes')
    elif fault == 'non-text-destination':
        books[row] = replace(book, destinations=(None, book.destinations[1]))
    elif fault == 'list-instead-of-tuple':
        books[row] = replace(book, destinations=list(book.destinations))
    else:
        books[row] = replace(book, destinations=(book.destinations[0], book.destinations[0].upper()))
    forged = replace(review, books=tuple(books))
    with pytest.raises(ValueError, match='returned'):
        state.accept_review(snapshot, forged)
    assert state.reviewed is None and state.snapshot() == snapshot


def test_reordered_review_cannot_be_accepted(make_state):
    state, snapshot, review = make_state()
    with pytest.raises(ValueError, match='returned'):
        state.accept_review(snapshot, replace(review, books=review.books[::-1]))


@pytest.mark.parametrize('offset', [True, False, 1.0, -1.0, 0, '1', None, 2])
def test_move_requires_exact_integer_direction(make_state, offset):
    state, snapshot, _ = make_state()
    with pytest.raises(ValueError, match='up or down'):
        state.move('book-0', offset)
    assert state.snapshot() == snapshot


def test_all_outputs_convert_once_before_mutation(make_state, tmp_path):
    state, _, _ = make_state(3)
    class PathOnce:
        calls = 0
        def __fspath__(self):
            self.calls += 1
            if self.calls != 1:
                raise ValueError('converted twice')
            return str(tmp_path/'new-parent')
    destination = PathOnce()
    state.output(destination)
    assert destination.calls == 1
    assert all(row['output'] == tmp_path/'new-parent' for row in state.rows)


class Control:
    focused = None

    def __init__(self, value=None):
        self.value = value
        self.enabled = True
        self.focus_count = 0
        self.selection = 0
    def Enable(self, value):
        self.enabled = bool(value)
    def GetValue(self):
        return self.value
    def ChangeValue(self, value):
        self.value = value
    def GetSelection(self):
        return self.selection
    def SetSelection(self, value):
        self.selection = value
    def SetItems(self, items):
        self.items = items
    def HasFocus(self):
        return Control.focused is self
    def SetFocus(self):
        Control.focused = self
        self.focus_count += 1


def shell(state, *, controls=False):
    view = ui.BookBatchDialog.__new__(ui.BookBatchDialog)
    library = object()
    view.library, view.scope = library, ('workspace', None)
    view.frame = SimpleNamespace(library=library, active=view.scope, _closing=False,
        cancel_event=Event(), working=False, busy=False)
    view.alive, view.busy, view.closing = True, False, False
    view.cancel, view.action, view.operation_token = Event(), 'pause', 0
    view.operation_finished = False
    view.state, view.groups = state, state.service
    view.measured, view.duration_generation = None, 0
    view.messages, view.closed_count, view.destroyed_count = [], 0, 0
    view.report_box = Control()
    view.report_box.ChangeValue = view.messages.append
    view.wx = SimpleNamespace(NOT_FOUND=-1, CallAfter=lambda callback, *args: callback(*args))
    def close_books():
        view.closed_count += 1
    view.books = SimpleNamespace(close=close_books)
    view.dialog_id = 123
    def destroy():
        view.destroyed_count += 1
        view.destroyed(SimpleNamespace(GetId=lambda:123, Skip=lambda:None))
    view.dialog = SimpleNamespace(Destroy=destroy)
    view.buttons = {key: Control() for key in ('preview','prepare','run','pause','cancel','close','duration_publish')}
    for key in ('title','selected','voice','language','voice_rate','pitch','volume','pan',
        'effect_preset','effect_preset_preview','mode','characters',
        'pattern','ignore_case','template','format','rate','first','last','duration_index','duration_ms',
        'duration_template','duration_output'):
        setattr(view, key, Control())
    view.builtin_effect_presets = ui.builtin_effect_presets()
    view.effect_presets = view.builtin_effect_presets
    view.effect_preset.SetItems(['No effect preset', *(preset.name for preset in view.effect_presets)])
    view.effect_preset_preview.value = ui.preset_text('', ())
    view.title.value = state.title
    view.duration_index.value = '1'
    view.duration_ms.value = '60000'
    view.duration_template.value = '{index:04d} - {book} - {part}'
    view.duration_output.value = '/external/result.zip'
    view.displayed = tuple(row['plan'].id for row in state.rows)
    if not controls:
        view.controls = lambda: None
    view.pending = []
    def submit(label, operation, done, failed):
        view.pending.append((operation, done, failed))
        return True
    view.frame.run_job = submit
    return view


@pytest.mark.parametrize('first', ['done','failed'])
@pytest.mark.parametrize('second', ['done','failed'])
@pytest.mark.parametrize('stopped', [False, True])
@pytest.mark.parametrize('accept_after_stop', [False, True])
def test_result_acknowledged_at_most_once(make_state, first, second, stopped, accept_after_stop):
    state, _, _ = make_state()
    view = shell(state)
    received = []
    view.begin('test', lambda: 'receipt', received.append, accept_after_stop=accept_after_stop)
    work, done, failed = view.pending.pop()
    work()
    if stopped:
        view.cancel.set()
    actions = {'done': lambda: done('receipt'), 'failed': lambda: failed(RuntimeError('failure'))}
    actions[first]()
    snapshot = (list(view.messages), list(received), view.report_box.focus_count)
    actions[second]()
    assert (view.messages, received, view.report_box.focus_count) == snapshot
    assert received == (['receipt'] if first=='done' and (not stopped or accept_after_stop) else [])
    assert not view.busy


@pytest.mark.parametrize('outcome', ['false','none','exception'])
@pytest.mark.parametrize('callback', ['done','failed'])
def test_refused_submission_cannot_later_accept_result(make_state, outcome, callback):
    state, _, _ = make_state()
    view = shell(state)
    captured = []
    def refuse(label, operation, done, failed):
        captured.extend((done, failed))
        if outcome == 'exception':
            raise RuntimeError('submission refused')
        return None if outcome == 'none' else False
    view.frame.run_job = refuse
    received = []
    if outcome == 'exception':
        with pytest.raises(RuntimeError, match='refused'):
            view.begin('test', lambda: None, received.append)
    else:
        view.begin('test', lambda: None, received.append)
    snapshot = (list(view.messages), view.report_box.focus_count)
    if callback == 'done':
        captured[0]('late')
    else:
        captured[1](RuntimeError('late'))
    assert not received and not view.busy
    assert (view.messages, view.report_box.focus_count) == snapshot


@pytest.mark.parametrize('scope_change', ['library','workspace','frame-close','dialog-close'])
@pytest.mark.parametrize('outcome', ['done','failed'])
def test_revoked_scope_never_accepts_or_focuses_late_result(make_state, scope_change, outcome):
    state, _, _ = make_state()
    view = shell(state)
    received = []
    view.begin('test', lambda: 'value', received.append)
    _, done, failed = view.pending.pop()
    if scope_change == 'library':
        view.frame.library = object()
    elif scope_change == 'workspace':
        view.frame.active = ('other',None)
    elif scope_change == 'frame-close':
        view.frame._closing = True
    else:
        view.closing = True
    if outcome == 'done':
        done('late')
    else:
        failed(RuntimeError('late'))
    assert not received and not view.alive and not view.busy
    assert view.report_box.focus_count == 0 and view.destroyed_count == 1
    assert view.closed_count == 1


@pytest.mark.parametrize('old_result', ['return','raise'])
def test_reentrant_result_does_not_steal_new_worker_focus(make_state, old_result):
    state, _, _ = make_state()
    view = shell(state)
    def next_job(value):
        view.begin('next', lambda: 'next', lambda value: None)
        if old_result == 'raise':
            raise ValueError('old callback')
    view.begin('first', lambda: 'first', next_job)
    _, done, _ = view.pending.pop()
    done('first')
    assert view.busy and view.operation_token == 2
    assert view.report_box.focus_count == 0 and not view.messages
    assert len(view.pending) == 1


@pytest.mark.parametrize('condition', ['stop','settled','closing','frame-stop','frame-close'])
def test_progress_cannot_overwrite_terminal_stop_status(make_state, condition):
    state, _, _ = make_state()
    view = shell(state)
    view.begin('first', lambda: 'first', lambda value: None)
    view.report('current authoritative status')
    if condition == 'stop':
        view.cancel.set()
    elif condition == 'settled':
        view._worker_settled(view.operation_token)
    elif condition == 'closing':
        view.closing = True
    elif condition == 'frame-stop':
        view.frame.cancel_event.set()
    else:
        view.frame._closing = True
    view._progress(view.operation_token, 'queued obsolete progress')
    assert view.messages == ['current authoritative status']


@pytest.mark.parametrize('key', ['pause','cancel'])
@pytest.mark.parametrize('state_name', ['idle','closing','destroyed'])
def test_stale_stop_commands_do_not_cancel_idle_or_disposed_view(make_state, key, state_name):
    state, _, _ = make_state()
    view = shell(state)
    if state_name == 'closing':
        view.busy, view.closing = True, True
    elif state_name == 'destroyed':
        view.alive = False
    view.dispatch(key)
    assert not view.cancel.is_set() and view.action == 'pause' and not view.messages


@pytest.mark.parametrize('phase', ['before','load','plans','validate','none'])
def test_load_selection_is_single_exact_read_and_honors_cancel(make_state, monkeypatch, phase):
    state, snapshot, _ = make_state()
    _, batch, plans, _ = snapshot
    calls, stop = [], Event()
    def load(identity):
        calls.append(('load', identity))
        if phase == 'load':
            stop.set()
        return batch
    def get_plans(value, *, cancelled=lambda:False):
        calls.append(('plans', value))
        assert not cancelled()
        if phase == 'plans':
            stop.set()
        return plans
    state.service.load, state.service.plans = load, get_plans
    if phase == 'validate':
        def cancelling_validation(value, selected):
            result = validate(value, selected)
            stop.set()
            return result
        monkeypatch.setattr(ui, 'validate_plans', cancelling_validation)
    if phase == 'before':
        stop.set()
    if phase == 'none':
        state.load(batch.id, cancelled=stop.is_set)
        assert all(row['output'] is None for row in state.rows)
    else:
        with pytest.raises(InterruptedError):
            state.load(batch.id, cancelled=stop.is_set)
        assert state.snapshot() == snapshot
    expected = [] if phase=='before' else [('load', batch.id)] if phase=='load' else [('load',batch.id),('plans',batch)]
    assert calls == expected


def test_saved_dialog_loads_same_batch_once_and_passes_cancel(make_state):
    state, snapshot, _ = make_state()
    _, batch, plans, _ = snapshot
    view = shell(state)
    calls = []
    state.service.saved = lambda *, cancelled: (batch,)
    def load(identity):
        calls.append(identity)
        return batch
    def get_plans(value, *, cancelled=lambda:False):
        assert value is batch
        assert getattr(cancelled,'__self__',None) is view
        return plans
    state.service.load, state.service.plans = load, get_plans
    view._choices = lambda *a: 0
    view.dispatch('saved')
    operation, done, _ = view.pending.pop()
    done(operation())
    operation, done, _ = view.pending.pop()
    done(operation())
    assert calls == [batch.id]
    assert all(row['output'] is None for row in state.rows)


def test_invalid_saved_pair_never_changes_current_rows(make_state):
    state, snapshot, review = make_state()
    state.accept_review(snapshot, review)
    view = shell(state)
    _, batch, plans, _ = snapshot
    with pytest.raises(ValueError, match='ordered plans'):
        view._opened((batch, plans[::-1]))
    assert state.snapshot() == snapshot and state.reviewed is review


@pytest.mark.parametrize('change', ['selection','part','duration','template','destination','new','opened'])
def test_measured_approval_requires_full_current_selection(make_state, change):
    state, snapshot, _ = make_state()
    view = shell(state, controls=True)
    reviewed = view._duration_snapshot()
    view.measured = (reviewed, 'approval', 'review')
    view.controls()
    assert view.buttons['duration_publish'].enabled
    view.buttons['duration_publish'].SetFocus()
    if change == 'selection':
        view.selected.selection = 1
    elif change == 'part':
        view.duration_index.value = '2'
    elif change == 'duration':
        view.duration_ms.value = '30000'
    elif change == 'template':
        view.duration_template.value = '{index:04d}'
    elif change == 'destination':
        view.duration_output.value = '/external/another.zip'
    elif change == 'new':
        view.dispatch('new')
        assert view.measured is None
    else:
        view._opened((snapshot[1], snapshot[2]))
        assert view.measured is None
    view.controls()
    assert not view.buttons['duration_publish'].enabled
    assert view.report_box.HasFocus()


def test_unprepared_preview_cannot_invoke_run(make_state):
    state, snapshot, review = make_state()
    state.accept_review(snapshot, replace(review, books=tuple(replace(b, prepared=False) for b in review.books)))
    view = shell(state)
    with pytest.raises(ValueError, match='Prepare'):
        view.preview(run=True)
    assert not view.pending and not view.busy


def test_new_preview_revokes_previous_approval_until_result(make_state):
    state, snapshot, review = make_state()
    state.accept_review(snapshot, review)
    view = shell(state)
    view.preview()
    assert state.reviewed is None and view.busy and len(view.pending)==1


def test_dispose_and_native_destroy_signal_close_once(make_state):
    state, _, _ = make_state()
    view = shell(state)
    view.dispose()
    assert view.closed_count == 1 and view.destroyed_count == 1
    view.destroyed(SimpleNamespace(GetId=lambda:123, Skip=lambda:None))
    assert view.closed_count == 1 and not view.alive


@pytest.mark.parametrize('rejected', [False, None])
def test_refused_submission_cannot_execute_late_worker(make_state, rejected):
    state, _, _ = make_state()
    view = shell(state)
    captured, performed = [], []
    def refuse(label, operation, done, failed):
        captured.append(operation)
        return rejected
    view.frame.run_job = refuse
    view.begin('test', lambda: performed.append('work'), lambda value: None)
    with pytest.raises(InterruptedError, match='not accepted'):
        captured[0]()
    assert performed == [] and not view.busy


def test_failed_control_admission_does_not_leave_busy_latched(make_state):
    state, _, _ = make_state()
    view = shell(state)
    def failure():
        raise RuntimeError('controls unavailable')
    view.controls = failure
    with pytest.raises(RuntimeError, match='controls unavailable'):
        view.begin('test', lambda: None, lambda value: None)
    assert not view.busy and view.operation_finished and not view.pending
