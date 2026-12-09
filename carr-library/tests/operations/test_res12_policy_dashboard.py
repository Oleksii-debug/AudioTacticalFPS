"""Portable policy and dashboard cancellation/metadata regression tests."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import tracemalloc

import pytest
from carr_library.operations import policy_backup as policy, facade
from carr_library.operations.models import ResourceLimits, ResourceStateError


def payload():
    return json.dumps({'schema': 'carr-resource-policy/1', 'limits': ResourceLimits(cpu_slots=2).to_dict()}).encode()


def policy_file(root):
    path = root / policy.FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload())
    return path


@pytest.mark.parametrize('which', ['absent', 'empty', 'transient', 'policy'])
def test_policy_inventory_late_stop(tmp_path, monkeypatch, which):
    stop = Event()
    directory = tmp_path / 'state/operations'
    if which != 'absent':
        directory.mkdir(parents=True)
    if which == 'transient':
        (directory / '.pending-123').write_bytes(b'')
    elif which == 'policy':
        policy_file(tmp_path)
    if which == 'absent':
        original = policy.optional_present
        def lookup(path):
            value = original(path)
            if path == directory:
                stop.set()
            return value
        monkeypatch.setattr(policy, 'optional_present', lookup)
    else:
        original = policy.os.scandir
        @contextmanager
        def scan(path):
            with original(path) as entries:
                yield entries
            if path == directory:
                stop.set()
        monkeypatch.setattr(policy.os, 'scandir', scan)
    with pytest.raises(InterruptedError):
        policy.state_paths(tmp_path, cancelled=stop.is_set)
    assert not (tmp_path / 'runtime').exists()


@pytest.mark.parametrize('method', ['validate', 'guard'])
def test_empty_policy_handoff_stops(tmp_path, monkeypatch, method):
    stop = Event()
    def inventory(*args, **kwargs):
        stop.set()
        return ()
    monkeypatch.setattr(policy, 'state_paths', inventory)
    with pytest.raises(InterruptedError):
        if method == 'validate':
            policy.validate_state_tree(None, tmp_path, cancelled=stop.is_set)
        else:
            with policy.snapshot_guard(tmp_path, cancelled=stop.is_set):
                pytest.fail('cancelled guard yielded')
    assert not list(tmp_path.iterdir())


def test_policy_cancel_before_read(tmp_path, monkeypatch):
    path = policy_file(tmp_path)
    stop = Event()
    def inventory(*args, **kwargs):
        stop.set()
        return (path,)
    monkeypatch.setattr(policy, 'state_paths', inventory)
    from carr_library.audio import jobs
    @contextmanager
    def no_read(*args, **kwargs):
        pytest.fail('cancelled policy reader entered')
        yield
    monkeypatch.setattr(jobs, 'verified_reader', no_read)
    with pytest.raises(InterruptedError):
        policy.validate_state_tree(None, tmp_path, cancelled=stop.is_set)


def test_oversize_policy_text_does_not_allocate_encoded_copy():
    text = 'я' * (policy.MAX_BYTES * 64)
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        baseline, _ = tracemalloc.get_traced_memory()
        with pytest.raises(ValueError, match='byte budget'):
            policy.decode_policy(text)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak - baseline < 256 * 1024


@pytest.mark.parametrize('raw', ['\ud800', '\udfff'])
def test_malformed_unicode_has_policy_error(raw):
    with pytest.raises(ValueError, match='Invalid resource policy JSON'):
        policy.decode_policy(raw)


@pytest.mark.parametrize('raw', ['я' * policy.MAX_BYTES, b'x' * (policy.MAX_BYTES+1)],
                         ids=['utf8-expansion', 'raw-overflow'])
def test_actual_byte_budget(raw):
    with pytest.raises(ValueError, match='byte budget'):
        policy.decode_policy(raw)


def test_portable_policy_roundtrip_is_readonly(tmp_path):
    path = policy_file(tmp_path)
    digest = hashlib.sha256(path.read_bytes()).digest()
    (path.parent / '.pending-123').write_bytes(b'not exported')
    runtime = tmp_path / 'runtime/resources/leases'
    runtime.mkdir(parents=True)
    (runtime / 'private.json').write_text('synthetic runtime token')
    assert policy.state_paths(tmp_path) == (path,)
    policy.validate_state_tree(None, tmp_path)
    assert hashlib.sha256(path.read_bytes()).digest() == digest
    target = tmp_path / 'separate'
    target.mkdir()
    restored = target / policy.FILENAME
    restored.parent.mkdir(parents=True)
    restored.write_bytes(path.read_bytes())
    assert policy.decode_policy(restored.read_bytes()) == policy.decode_policy(path.read_bytes())
    assert not (target / 'runtime').exists()
    policy.validate_state_tree(None, target)


@pytest.mark.parametrize('invalid', ['duplicate', 'extra', 'bool', 'nan'])
def test_inert_policy_rejects_malformed_records(tmp_path, invalid):
    path = policy_file(tmp_path)
    data = json.loads(path.read_bytes())
    if invalid == 'duplicate':
        raw = '{"schema":"carr-resource-policy/1","schema":"carr-resource-policy/1","limits":{}}'
    else:
        if invalid == 'extra': data['lease'] = 'synthetic secret'
        elif invalid == 'bool': data['limits']['cpu_slots'] = True
        else: data['limits']['memory_bytes'] = float('nan')
        raw = json.dumps(data)
    path.write_text(raw)
    with pytest.raises(ValueError):
        policy.validate_state_tree(None, tmp_path)
    assert not (tmp_path / 'runtime').exists()
    assert path.read_text() == raw


@pytest.mark.parametrize('new_size', [16, 64, 128])
def test_dashboard_charged_size_binds_actual_reader(tmp_path, monkeypatch, new_size):
    path = tmp_path / 'checkpoint.json'
    path.write_bytes(b'{}')
    original = facade.read_json
    def replace_before_open(path, *, limit):
        stage = path.with_suffix('.tmp')
        stage.write_bytes(b'{}' + b' ' * (new_size-2))
        stage.replace(path)
        return original(path, limit=limit)
    monkeypatch.setattr(facade, 'read_json', replace_before_open)
    budget = facade._Budget(lambda: False)
    with pytest.raises(ValueError):
        budget.read(path, 256)
    assert budget.bytes == 2
    assert path.stat().st_size == new_size


def test_dashboard_zero_size_not_read(tmp_path, monkeypatch):
    path = tmp_path / 'checkpoint.json'
    path.touch()
    def no_read(*args, **kwargs):
        pytest.fail('empty checkpoint reached JSON reader')
    monkeypatch.setattr(facade, 'read_json', no_read)
    with pytest.raises(ValueError):
        facade._Budget(lambda: False).read(path, 100)


@pytest.mark.parametrize('new_bytes', [b'{}', b'{"a":2}'])
def test_dashboard_accepts_same_or_smaller_atomic_record(tmp_path, monkeypatch, new_bytes):
    path = tmp_path / 'checkpoint.json'
    path.write_bytes(b'{"a":1}')
    original = facade.read_json
    def replace_before_open(path, *, limit):
        stage = path.with_suffix('.tmp')
        stage.write_bytes(new_bytes)
        stage.replace(path)
        return original(path, limit=limit)
    monkeypatch.setattr(facade, 'read_json', replace_before_open)
    budget = facade._Budget(lambda: False)
    assert budget.read(path, 100) == json.loads(new_bytes)
    assert budget.bytes == 7


def test_dashboard_aggregate_budget_still_applies(tmp_path, monkeypatch):
    path = tmp_path / 'checkpoint.json'
    path.write_bytes(b'{}')
    monkeypatch.setattr(facade, '_MAX_METADATA_BYTES', 3)
    budget = facade._Budget(lambda: False)
    assert budget.read(path, 100) == {}
    with pytest.raises(ResourceStateError, match='read budget'):
        budget.read(path, 100)


def make_facade(monkeypatch, tmp_path, *, broker=None):
    # Avoid real job stores: exercise the exact public orchestration methods.
    obj = object.__new__(facade.OperationFacade)
    obj.broker = broker
    obj.root = tmp_path
    obj.services = {}
    obj.app = SimpleNamespace(root=tmp_path)
    monkeypatch.setattr(obj, '_validate_scope', lambda: None, raising=False)
    monkeypatch.setattr(obj, '_authorize', lambda _: None, raising=False)
    value = facade.OperationView('media', '1'*32, None, 'running', 0, 1, '', '', ('cancel',), 'job.json')
    monkeypatch.setattr(obj, '_read_view', lambda *args: value, raising=False)
    return obj, value


def test_get_cancelled_before_workspace_access(tmp_path, monkeypatch):
    obj, value = make_facade(monkeypatch, tmp_path)
    monkeypatch.setattr(obj, '_authorize', lambda _: pytest.fail('cancelled read accessed workspace'))
    with pytest.raises(InterruptedError):
        obj.get(value.kind, value.id, cancelled=lambda: True)


def test_get_cancelled_during_authorization(tmp_path, monkeypatch):
    obj, value = make_facade(monkeypatch, tmp_path)
    stop = Event()
    monkeypatch.setattr(obj, '_authorize', lambda _: stop.set())
    monkeypatch.setattr(obj, '_read_view', lambda *args: pytest.fail('cancelled read opened checkpoint'))
    with pytest.raises(InterruptedError):
        obj.get(value.kind, value.id, cancelled=stop.is_set)


@pytest.mark.parametrize('method', ['get', 'resources'])
def test_late_broker_cancellation(tmp_path, monkeypatch, method):
    stop = Event()
    def snapshot(*, cancelled):
        stop.set()
        return {'leases': []}
    obj, value = make_facade(monkeypatch, tmp_path, broker=SimpleNamespace(snapshot=snapshot))
    monkeypatch.setattr(facade, 'resource_view', lambda raw: raw)
    with pytest.raises(InterruptedError):
        if method == 'get':
            obj.get(value.kind, value.id, cancelled=stop.is_set)
        else:
            obj.resources(cancelled=stop.is_set)


def test_cancelled_without_broker(tmp_path, monkeypatch):
    obj, value = make_facade(monkeypatch, tmp_path)
    with pytest.raises(InterruptedError):
        obj._live((value,), cancelled=lambda: True)


def test_control_cancellation_during_final_scope_validation(tmp_path, monkeypatch):
    obj, value = make_facade(monkeypatch, tmp_path)
    stop = Event()
    monkeypatch.setattr(obj, 'get', lambda *args, **kwargs: value)
    obj.services['media'] = SimpleNamespace(control=lambda *args: pytest.fail('cancelled control was dispatched'))
    monkeypatch.setattr(obj, '_validate_scope', stop.set)
    with pytest.raises(InterruptedError):
        obj.control(value.kind, value.id, 'cancel', cancelled=stop.is_set)


def test_control_after_dispatch_remains_requested_not_acknowledged(tmp_path, monkeypatch):
    obj, value = make_facade(monkeypatch, tmp_path)
    stop = Event()
    calls = []
    def dispatch(*args):
        calls.append(args)
        stop.set()
    obj.services['media'] = SimpleNamespace(control=dispatch)
    result = obj.control(value.kind, value.id, 'cancel', cancelled=stop.is_set)
    assert calls == [(value.id, 'cancel')]
    assert result == {'operation_id': value.key, 'action': 'cancel', 'requested': True, 'acknowledged': False}
