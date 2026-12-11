"""Synthetic boundary tests for ordered Book batches; no audio/GUI claim."""
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.audio import book_batch, jobs
from carr_library import operations
from carr_library.operations import ResourceCancelled


@dataclass(frozen=True)
class Review:
    output_parent: str
    destinations: tuple
    fingerprint: str = 'book-review'
    prepared: bool = True


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    events, stop, close, saved = [], set(), Event(), []
    plans = tuple(SimpleNamespace(id=str(i), parts=(1,), source={'title': str(i)}) for i in range(2))
    batch = SimpleNamespace(id='batch', fingerprint='batch-fingerprint',
        items=tuple(SimpleNamespace(plan_id=p.id) for p in plans))
    outputs = ('out-0', 'out-1')
    def observe(name, value=None):
        events.append(name)
        return value
    def load(identity):
        return observe('load-' + identity, plans[int(identity)])
    def review(plan, output, **kwargs):
        return observe('review-' + plan.id, Review(output, (output,)))
    def save(plan, **kwargs):
        saved.append(plan.id)
        return observe('save-' + plan.id)
    def prepare(plan, output, **kwargs):
        return observe('prepare-' + plan.id)
    def run(identity, output, **kwargs):
        return observe('run-' + identity, ({'status': 'complete', 'destination': output},))
    def cancelled():
        return bool(stop.intersection(events))
    def stopping(callback):
        return close.is_set() or bool(callback())
    service = object.__new__(book_batch.BookBatchService)
    service.books = SimpleNamespace(load=load, review=review, save=save, prepare=prepare, run=run,
        _closed=close, _stopping=stopping, _validate=lambda p,*a: observe('source-' + p.id),
        library=SimpleNamespace(root=tmp_path), store=SimpleNamespace(save=save))
    service._scope = lambda batch: observe('scope')
    service.load = lambda identity: observe('batch', batch)
    def status(identity, *, cancelled=lambda: False):
        observe('status')
        if cancelled():
            raise InterruptedError('status stop')
        return {'batch': identity, 'books': ['recorded'], 'verified_outputs': False}
    service.status = status
    def validate(batch, plans):
        return observe('validate', plans)
    monkeypatch.setattr(book_batch, 'validate_plans', validate)
    monkeypatch.setattr(operations, 'ResourceBroker', SimpleNamespace(
        for_app=lambda *a, **k: SimpleNamespace(limits=operations.ResourceLimits())))
    monkeypatch.setattr(jobs, 'checked_directory', lambda p, **kw: observe('directory', p))
    @contextmanager
    def lock(p):
        observe('lock')
        yield
    monkeypatch.setattr(jobs, 'project_lock', lock)
    def approval():
        value = service.review(batch, outputs, plans=plans).fingerprint
        events.clear()
        return value
    return SimpleNamespace(service=service, batch=batch, plans=plans, outputs=outputs, events=events,
                           stop=stop, close=close, cancelled=cancelled, approval=approval, saved=saved)


@pytest.mark.parametrize('operation', ['review', 'prepare', 'run'])
@pytest.mark.parametrize('closed', [False, True])
def test_pre_stop_no_reads_or_writes(scenario, operation, closed):
    s = scenario
    approval = s.approval()
    if closed:
        s.close.set()
    callback = (lambda: False) if closed else (lambda: True)
    args = (s.batch.id if operation == 'run' else s.batch, s.outputs)
    kwargs = {} if operation == 'review' else {'approval': approval}
    with pytest.raises(InterruptedError):
        getattr(s.service, operation)(*args, cancelled=callback, **kwargs)
    assert s.events == [] and s.saved == []


@pytest.mark.parametrize('point', ['load-0', 'load-1', 'validate', 'review-0', 'review-1', 'source-0', 'source-1'])
def test_review_stops_at_boundary(scenario, point):
    s = scenario
    s.stop.add(point)
    with pytest.raises(InterruptedError):
        s.service.review(s.batch, s.outputs, cancelled=s.cancelled)
    assert s.events[-1] == point


@pytest.mark.parametrize('point', ['save-0', 'save-1', 'save-batch', 'prepare-0', 'prepare-1'])
def test_prepare_stops_without_next_write(scenario, point):
    s = scenario
    approval = s.approval()
    s.stop.add(point)
    with pytest.raises(InterruptedError):
        s.service.prepare(s.batch, s.outputs, approval=approval, cancelled=s.cancelled)
    assert s.events[-1] == point
    expected = ['0', '1', 'batch']
    assert s.saved == expected[:1] if point == 'save-0' else s.saved == expected[:2] if point == 'save-1' else s.saved == expected


def test_run_stops_before_output_directory(scenario):
    s = scenario
    approval = s.approval()
    s.stop.add('source-1')
    with pytest.raises(InterruptedError):
        s.service.run(s.batch.id, s.outputs, approval=approval, cancelled=s.cancelled)
    assert 'directory' not in s.events and 'run-0' not in s.events


def test_guard_revocation_prevents_first_read(scenario):
    s = scenario
    def revoked():
        raise ValueError('revoked')
    with pytest.raises(ValueError, match='revoked'):
        s.service.review(s.batch, s.outputs, guard=revoked)
    assert s.events == []


@pytest.mark.parametrize('action,expected', [('pause', 'paused'), ('cancel', 'cancelled')])
def test_stop_after_first_publication_keeps_row_without_status_scan(scenario, action, expected):
    s = scenario
    approval = s.approval()
    s.stop.add('run-0')
    result = s.service.run(s.batch.id, s.outputs, approval=approval, cancelled=s.cancelled,
                           cancel_action=lambda: action)
    assert result['status'] == expected
    assert [row['plan'] for row in result['books']] == ['0']
    assert result['books'][0]['items'][0]['status'] == 'complete'
    assert result['stored']['scan_completed'] is False
    assert result['stored']['verified_outputs'] is False
    assert 'run-1' not in s.events and 'status' not in s.events


@pytest.mark.parametrize('kind', [InterruptedError, ResourceCancelled])
def test_interruption_of_second_book_keeps_first(scenario, kind):
    s = scenario
    approval = s.approval()
    original = s.service.books.run
    def run(identity, *args, **kwargs):
        if identity == '1':
            s.events.append('stop')
            s.stop.add('stop')
            raise kind('stopped')
        return original(identity, *args, **kwargs)
    s.service.books.run = run
    result = s.service.run(s.batch.id, s.outputs, approval=approval, cancelled=s.cancelled)
    assert result['status'] == 'paused' and len(result['books']) == 1
    assert result['stored']['scan_completed'] is False and 'status' not in s.events


@pytest.mark.parametrize('kind', [InterruptedError, ResourceCancelled])
def test_unrelated_interruption_not_mislabeled_as_user_stop(scenario, kind):
    s = scenario
    approval = s.approval()
    def failed(*args, **kwargs):
        raise kind('unexpected')
    s.service.books.run = failed
    with pytest.raises(kind, match='unexpected'):
        s.service.run(s.batch.id, s.outputs, approval=approval)


@pytest.mark.parametrize('point', ['run-1', 'status'])
def test_late_stop_does_not_retract_completed_exports(scenario, point):
    s = scenario
    approval = s.approval()
    s.stop.add(point)
    result = s.service.run(s.batch.id, s.outputs, approval=approval, cancelled=s.cancelled)
    assert result['status'] == 'complete' and len(result['books']) == 2
    assert result['stored']['scan_completed'] is False
    assert 'status' in s.events if point == 'status' else 'status' not in s.events


def test_normal_run_loads_plans_once_and_scans_recorded_status(scenario):
    s = scenario
    approval = s.approval()
    result = s.service.run(s.batch.id, s.outputs, approval=approval)
    assert result['status'] == 'complete'
    assert result['stored']['scan_completed'] is True
    assert result['stored']['verified_outputs'] is False
    assert s.events.count('load-0') == s.events.count('load-1') == 1


def test_review_rejects_casefold_collision(scenario):
    s = scenario
    with pytest.raises(ValueError, match='collide'):
        s.service.review(s.batch, ('Output', 'OUTPUT'))


def test_unapproved_run_never_allocates_output(scenario):
    s = scenario
    with pytest.raises(ValueError, match='review'):
        s.service.run(s.batch.id, s.outputs, approval='wrong')
    assert 'directory' not in s.events and 'run-0' not in s.events


@pytest.mark.parametrize('kind', [ValueError, OSError, PermissionError])
def test_failed_passive_status_scan_retains_accepted_receipts(scenario, kind):
    s = scenario
    approval = s.approval()
    def failed(*args, **kwargs):
        raise kind('injected recorded-state read failure')
    s.service.status = failed
    result = s.service.run(s.batch.id, s.outputs, approval=approval)
    assert result['status'] == 'complete' and len(result['books']) == 2
    assert all(row['items'][0]['status'] == 'complete' for row in result['books'])
    assert result['stored']['scan_completed'] is False
    assert result['stored']['verified_outputs'] is False
    assert result['stored']['scan_error'] == kind.__name__
    assert 'injected recorded-state read failure' in result['stored']['notice']
    # The explicitly requested passive scan still fails closed.
    with pytest.raises(kind):
        s.service.status(s.batch.id)


def test_unexpected_status_programming_error_is_not_suppressed(scenario):
    s = scenario
    approval = s.approval()
    def failed(*args, **kwargs):
        raise AssertionError('unexpected implementation failure')
    s.service.status = failed
    with pytest.raises(AssertionError, match='implementation failure'):
        s.service.run(s.batch.id, s.outputs, approval=approval)


@pytest.mark.parametrize('batches', [False, True])
@pytest.mark.parametrize('point', ['before', 'scope-enter', 'scope-exit', 'store', 'store-return', 'none'])
@pytest.mark.parametrize('closed', [False, True])
def test_saved_book_inventory_stop_boundaries(batches, point, closed):
    from carr_library.audio.book_audio import BookAudioService
    events = []
    stop = Event()
    books = object.__new__(BookAudioService)
    books._closed = Event()
    books.workspace = 'selected-workspace'
    signal = books._closed if closed else stop
    values = (object(), object())

    def observe(name):
        events.append(name)
        if point == name:
            signal.set()

    @contextmanager
    def read(workspace):
        assert workspace == books.workspace
        observe('scope-enter')
        try:
            yield
        finally:
            observe('scope-exit')

    def saved(*, workspace, cancelled, batches=False):
        assert workspace == books.workspace
        assert batches is expected_batches
        observe('store')
        if cancelled():
            raise InterruptedError('store stop')
        observe('store-return')
        return values

    expected_batches = batches
    books.library = SimpleNamespace(read=read)
    books.store = SimpleNamespace(saved=saved)
    service = books
    if batches:
        service = object.__new__(book_batch.BookBatchService)
        service.books = books
    if point == 'before':
        signal.set()
    if point == 'none':
        assert service.saved(cancelled=stop.is_set) is values
        assert events == ['scope-enter', 'scope-exit', 'store', 'store-return']
    else:
        with pytest.raises(InterruptedError):
            service.saved(cancelled=stop.is_set)
        expected = {'before': [], 'scope-enter': ['scope-enter', 'scope-exit'],
                    'scope-exit': ['scope-enter', 'scope-exit'],
                    'store': ['scope-enter', 'scope-exit', 'store'],
                    'store-return': ['scope-enter', 'scope-exit', 'store', 'store-return']}
        assert events == expected[point]
