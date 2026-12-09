"""Regressions for late stop, reviewed destinations and exact journal identity."""
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.audio import book_audio as mod
from carr_library import operations
from carr_library.audio import publishing


class Plan:
    id = 'book'
    fingerprint = 'plan-fingerprint'
    parts = (1, 2)

    def job_id(self, index):
        return f'part-{index}'

    def document(self, index):
        return {'index': index, 'title': 'Розділ'}

    def project(self, index):
        return SimpleNamespace(source_sha256='a'*64, to_dict=lambda: {'index': index})


@pytest.fixture
def context(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    dest = tmp_path / 'Експорт'
    dest.mkdir()
    plan = Plan()
    service = object.__new__(mod.BookAudioService)
    service.library = SimpleNamespace(root=root)
    service._closed = Event()
    service.load = lambda _: plan
    stop = Event()
    calls = []
    def validate(_plan, cancelled, guard):
        mod._check(lambda: service._stopping(cancelled), guard)
        calls.append('validate')
    service._validate = validate
    service._document = lambda *_: {'existing': True}
    service.managed = SimpleNamespace(paths=lambda _: (root, root/'project.json', root))
    monkeypatch.setattr(mod, 'BookPlan', Plan)
    monkeypatch.setattr(mod, 'output_name', lambda p, i: p.job_id(i))
    return SimpleNamespace(service=service, plan=plan, root=root, dest=dest, stop=stop, calls=calls)


@pytest.mark.parametrize('point', ['first', 'last', 'last-name'])
@pytest.mark.parametrize('reason', ['cancel', 'close'])
def test_review_stops_at_boundary(context, monkeypatch, point, reason):
    c = context
    touched = []
    stop = c.stop.set if reason == 'cancel' else c.service._closed.set
    def document(_plan, i):
        touched.append(i)
        if (point, i) in [('first', 1), ('last', 2)]:
            stop()
        return {}
    def name(p, i):
        if point == 'last-name' and i == 2:
            stop()
        return p.job_id(i)
    c.service._document = document
    monkeypatch.setattr(mod, 'output_name', name)
    with pytest.raises(InterruptedError):
        c.service.review(c.plan, c.dest, cancelled=c.stop.is_set)
    if point == 'first':
        assert touched == [1]


def test_review_rejects_replaced_export_parent(context):
    c = context
    def document(_plan, i):
        if i == 2:
            c.dest.rename(c.dest.with_name('old'))
            c.dest.mkdir()
        return {}
    c.service._document = document
    with pytest.raises(ValueError, match='parent changed'):
        c.service.review(c.plan, c.dest)


def test_review_revalidates_source_after_last_part(context):
    c = context
    revoked = Event()
    def document(_plan, i):
        if i == 2:
            revoked.set()
        return {}
    def guard():
        if revoked.is_set():
            raise ValueError('source revoked')
    c.service._document = document
    with pytest.raises(ValueError, match='source revoked'):
        c.service.review(c.plan, c.dest, guard=guard)


def test_review_normal(context):
    c = context
    r = c.service.review(c.plan, c.dest)
    assert r.prepared and r.plan_sha256 == c.plan.fingerprint
    assert r.destinations == tuple(str(c.dest / c.plan.job_id(i)) for i in (1, 2))


def test_save_forwards_service_close(context):
    c = context
    def save(plan, *, cancelled, guard):
        c.service._closed.set()
        if not cancelled():
            pytest.fail('closed service not forwarded to store cancellation')
        raise InterruptedError('store stopped')
    c.service.store = SimpleNamespace(save=save)
    with pytest.raises(InterruptedError):
        c.service.save(c.plan)


@pytest.mark.parametrize('reason', ['cancel', 'close'])
@pytest.mark.parametrize('point', ['document', 'serialize'])
def test_prepare_stops_before_managed_write(context, reason, point):
    c = context
    stop = c.stop.set if reason == 'cancel' else c.service._closed.set
    c.service.review = lambda *a, **k: SimpleNamespace(fingerprint='approved')
    c.service.save = lambda *a, **k: None
    def document(*_):
        if point == 'document':
            stop()
        return None
    def payload(i):
        if point == 'serialize':
            stop()
        return {'index': i}
    c.service._document = document
    c.plan.document = payload
    def write(*a, **k):
        pytest.fail('managed write dispatched after cancellation')
    c.service.managed.write = write
    with pytest.raises(InterruptedError):
        c.service.prepare(c.plan, c.dest, approval='approved', cancelled=c.stop.is_set)
    assert not (c.root/'project.json').exists()


def test_prepare_propagates_close_to_write(context):
    c = context
    c.service.review = lambda *a, **k: SimpleNamespace(fingerprint='approved')
    c.service.save = lambda *a, **k: None
    c.service._document = lambda *_: None
    def write(*a, cancelled):
        c.service._closed.set()
        if not cancelled():
            pytest.fail('closed service not forwarded to managed write')
        raise TimeoutError('managed write stopped')
    c.service.managed.write = write
    with pytest.raises(TimeoutError):
        c.service.prepare(c.plan, c.dest, approval='approved')


@pytest.fixture
def measured(context, monkeypatch):
    c = context
    c.state = {'schema_version': 1, 'state': 'complete', 'run_key': 'b'*64,
               'source_sha256': 'a'*64, 'counter': 1}
    c.journal = c.root/'render-journal.json'
    def write():
        c.journal.write_text(json.dumps(c.state), encoding='utf-8')
    c.write = write
    write()
    c.brokers = []
    class Broker:
        @classmethod
        def for_app(cls, *a, **k):
            c.brokers.append(1)
            return object()
    monkeypatch.setattr(operations, 'ResourceBroker', Broker)
    monkeypatch.setattr(publishing, 'PublicationService', lambda *a, **k: SimpleNamespace(**k))
    c.invoke = lambda: c.service._measured_service(c.plan.id, 1, cancelled=c.stop.is_set, guard=lambda: None)
    return c


@pytest.mark.parametrize('bad', [True, 1.0, False, 2, '1', None])
def test_measured_requires_integer_schema(measured, bad):
    c = measured
    c.state['schema_version'] = bad
    c.write()
    with pytest.raises(ValueError, match='recorded complete'):
        c.invoke()
    assert c.brokers == []


@pytest.mark.parametrize('point', ['document', 'journal'])
def test_measured_late_stop(measured, monkeypatch, point):
    c = measured
    old = mod.read_json
    def read(*a, **k):
        v = old(*a, **k)
        if point == 'journal':
            c.stop.set()
        return v
    def document(*_):
        if point == 'document':
            c.stop.set()
        return {}
    monkeypatch.setattr(mod, 'read_json', read)
    c.service._document = document
    with pytest.raises(InterruptedError):
        c.invoke()
    assert c.brokers == []


@pytest.mark.parametrize('field,value', [('schema_version', True), ('counter', 1.0), ('counter', True)])
def test_measured_rejects_numeric_equivalent_journal_change(measured, field, value):
    c = measured
    _, _, _, current, _ = c.invoke()
    c.state[field] = value
    c.write()
    with pytest.raises(ValueError, match='production changed'):
        current()


def test_measured_unchanged_journal(measured):
    c = measured
    plan, key, _, current, stopping = c.invoke()
    assert plan is c.plan and key == 'b'*64 and not stopping()
    current()


def test_measured_current_late_stop(measured, monkeypatch):
    c = measured
    _, _, _, current, _ = c.invoke()
    old = mod.read_json
    def read(*a, **k):
        v = old(*a, **k)
        c.stop.set()
        return v
    monkeypatch.setattr(mod, 'read_json', read)
    with pytest.raises(InterruptedError):
        current()
