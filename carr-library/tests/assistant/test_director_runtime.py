"""Managed director API contracts without downloads, native execution or model inference."""
import ctypes
import json
from pathlib import Path
import socket
import struct
from types import SimpleNamespace

import pytest

from carr_library.assistant import director_runtime as runtime


def tcp_table(rows):
    """Documented MIB_TCPROW_OWNER_PID DWORD layout, not host-sized C longs."""
    data = [struct.pack('<I', len(rows))]
    for address, port, pid, state in rows:
        data.append(struct.pack('<6I', state, int.from_bytes(socket.inet_aton(address), 'little'),
                                socket.htons(port), 0, 0, pid))
    return b''.join(data)


def test_native_environment_rejects_ambient_loader_and_argument_overrides(monkeypatch):
    original = {'SystemRoot': r'C:\Windows', 'LOCALAPPDATA': r'C:\Users\Owner\AppData\Local',
                'PATH': r'C:\Windows\System32', 'LLAMA_ARG_MODEL_URL': 'https://invalid.example/other',
                'llama_arg_hf_repo': 'another/model', 'LLAMA_CACHE': r'C:\other',
                'GGML_BACKEND_PATH': r'C:\unreviewed\backend.dll', 'ggml_device': 'other',
                'OMP_NUM_THREADS': '99', 'OPENBLAS_NUM_THREADS': '99', 'MKL_NUM_THREADS': '99'}
    before = dict(original)
    monkeypatch.setattr(runtime, 'offline_environment', lambda: dict(original))
    actual = runtime.runtime_environment(2)
    assert not any(key.upper().startswith(('LLAMA_', 'GGML_')) for key in actual)
    assert {key: actual[key] for key in ('SystemRoot', 'LOCALAPPDATA', 'PATH')} == {
        key: original[key] for key in ('SystemRoot', 'LOCALAPPDATA', 'PATH')}
    assert (actual['OMP_NUM_THREADS'], actual['OPENBLAS_NUM_THREADS'], actual['MKL_NUM_THREADS']) == ('2', '1', '2')
    assert original == before


def test_listener_decoder_preserves_ipv4_port_pid_and_filters_nonlisteners():
    rows = [('127.0.0.1', 18089, 7311, 2), ('0.0.0.0', 18089, 7312, 2),
            ('127.0.0.1', 18090, 7313, 2), ('127.0.0.1', 18089, 7314, 5)]
    assert runtime.listener_owners(tcp_table(rows), 18089) == (('127.0.0.1', 7311), ('0.0.0.0', 7312))
    assert runtime.listener_owners(tcp_table([]), 18089) == ()


@pytest.mark.parametrize('raw', [b'', b'\0' * 3, struct.pack('<I', 1),
                               struct.pack('<I', 100001), 'not bytes'])
def test_listener_decoder_rejects_incomplete_or_unbounded_geometry(raw):
    with pytest.raises(ValueError):
        runtime.listener_owners(raw, 18089)


@pytest.mark.parametrize('rows, expected', [
    ([('127.0.0.1', 18089, 7311, 2)], True),
    ([('127.0.0.1', 18089, 9999, 2)], False),
    ([('0.0.0.0', 18089, 7311, 2)], False),
    ([('127.0.0.1', 18089, 7311, 2), ('0.0.0.0', 18089, 9999, 2)], False),
    ([('127.0.0.1', 18090, 7311, 2)], False),
    ([], False),
])
def test_owner_query_requires_exact_single_loopback_owner(monkeypatch, rows, expected):
    raw = tcp_table(rows)
    calls = []
    def query(buffer, size, ordered, family, table_class, reserved):
        calls.append((ordered, family, table_class, reserved))
        size._obj.value = len(raw)
        if buffer is None:
            return 122
        ctypes.memmove(buffer, raw, len(raw))
        return 0
    monkeypatch.setattr(runtime, '_table_api', lambda: (query, object(), object()))
    assert runtime._owned_listener(18089, 7311) is expected
    assert calls == [(False, 2, 3, 0), (False, 2, 3, 0)]


def test_owner_query_accepts_one_bounded_table_growth(monkeypatch):
    raw = tcp_table([('127.0.0.1', 18089, 7311, 2)])
    calls = []
    def query(buffer, size, *_):
        calls.append(buffer is None)
        if buffer is None:
            size._obj.value = 4
            return 122
        if len(calls) == 2:
            size._obj.value = len(raw)
            return 122
        size._obj.value = len(raw)
        ctypes.memmove(buffer, raw, len(raw))
        return 0
    monkeypatch.setattr(runtime, '_table_api', lambda: (query, None, None))
    assert runtime._owned_listener(18089, 7311)
    assert calls == [True, False, False]


def test_owner_query_does_not_treat_repeated_resize_as_ownership(monkeypatch):
    calls = []
    def query(buffer, size, *_):
        calls.append(buffer)
        size._obj.value = 28
        return 122
    monkeypatch.setattr(runtime, '_table_api', lambda: (query, None, None))
    with pytest.raises(RuntimeError, match='changed repeatedly'):
        runtime._owned_listener(18089, 7311)
    assert len(calls) == 4


@pytest.mark.parametrize('error', [5, 87])
def test_owner_query_refuses_api_error_without_http_fallback(monkeypatch, error):
    def query(*_):
        return error
    monkeypatch.setattr(runtime, '_table_api', lambda: (query, None, None))
    with pytest.raises(OSError):
        runtime._owned_listener(18089, 7311)


@pytest.fixture
def managed(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    state = SimpleNamespace(events=[], processes=[], leases=[], owner=True, documents={},
                            cancelled=False, spawn_error=None)
    profile = SimpleNamespace(id='a' * 32, name='Qwen local director', engine=runtime.ENGINE,
                              enabled=True)
    manifest = SimpleNamespace(path=tmp_path / 'models/manifest.json',
                               manifest_sha256='b' * 64, settings={'port': 18089})
    class Engines:
        library_root = root
        def snapshot(self):
            return SimpleNamespace(profiles=(profile,), profile=lambda identity: profile)
        def admit(self, identity, *, engine, cancelled):
            state.events.append(('admit', identity, engine))
            if cancelled():
                raise InterruptedError('Admission cancelled.')
            return SimpleNamespace(manifest=manifest)
    class Providers:
        path = root / 'api-connections.json'
        def profiles(self):
            return (runtime.provider_profile(profile, manifest),)
    class Lease:
        def __init__(self, request):
            self.request = request
            self.exits = 0
        def __enter__(self):
            state.events.append(('reserve-enter',))
            return self
        def __exit__(self, *error):
            self.exits += 1
            state.events.append(('reserve-exit',))
    class Broker:
        def __init__(self):
            self.root = root / 'runtime/resources'
            self.policy_path = root / 'state/operations/resources.json'
            self.limits = SimpleNamespace(cpu_slots=3, memory_bytes=runtime.MEMORY_BYTES)
        def reserve(self, request, **options):
            state.events.append(('reserve', request, options))
            lease = Lease(request)
            state.leases.append(lease)
            return lease
    broker = Broker()
    class Process:
        stdin = stdout = stderr = None
        def __init__(self):
            self.pid = 7311 + len(state.processes)
            self.code = None
        def poll(self):
            return self.code
    def spawn(arguments, **options):
        state.events.append(('spawn', arguments, options))
        if state.spawn_error:
            raise state.spawn_error
        process = Process()
        state.processes.append(process)
        return process
    def stop(process):
        state.events.append(('stop', process.pid))
        process.code = 0
    def owned(port, pid):
        state.events.append(('owner', port, pid))
        return state.owner
    class Connection:
        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ('127.0.0.1', 18089, 2)
            self.path = None
        def request(self, method, path):
            assert method == 'GET'
            self.path = path
            state.events.append(('http', path))
        def getresponse(self):
            document = state.documents.get(self.path)
            if document is None:
                document = {'status': 'ok'} if self.path == '/health' else {
                    'data': [{'id': runtime.MODEL_ID}]}
            return SimpleNamespace(status=200, read=lambda _: json.dumps(document).encode())
        def close(self):
            state.events.append(('http-close', self.path))
    monkeypatch.setattr(runtime, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(runtime, 'review_parameters',
        lambda current, **_: {'port': 18089, 'server': str(tmp_path / 'native/llama-server.exe'),
                             'model': str(tmp_path / 'models/pinned-00001-of-00002.gguf')})
    monkeypatch.setattr(runtime, 'start_owned_process', spawn)
    monkeypatch.setattr(runtime, 'stop_owned_process', stop)
    monkeypatch.setattr(runtime, '_owned_listener', owned)
    monkeypatch.setattr(runtime.http.client, 'HTTPConnection', Connection)
    manager = runtime.ManagedDirector(root, engines=Engines(), providers=Providers(), broker=broker)
    state.manager, state.profile, state.manifest, state.broker = manager, profile, manifest, broker
    state.stop = stop
    yield state
    monkeypatch.setattr(runtime, 'stop_owned_process', stop)
    manager.stop()
    if manager._cleanup_thread is not None:
        manager._cleanup_thread.join(timeout=3)
        assert not manager._cleanup_thread.is_alive()


def test_start_binds_the_owned_process_fixed_flags_and_full_reservation(managed):
    state, manager = managed, managed.manager
    result = manager.start(state.profile.id)
    assert result['status'] == 'running'
    assert result['profile_id'] == state.profile.id
    assert result['manifest_sha256'] == state.manifest.manifest_sha256
    lease = state.leases[0]
    assert lease.request.cpu_slots == 2
    assert lease.request.memory_bytes == runtime.MEMORY_BYTES
    assert lease.request.devices == ('tcp:127.0.0.1:18089',)
    spawn = next(row for row in state.events if row[0] == 'spawn')
    arguments = spawn[1]
    assert Path(arguments[0]).is_absolute()
    assert arguments[arguments.index('--host') + 1] == '127.0.0.1'
    assert arguments[arguments.index('--port') + 1] == '18089'
    assert arguments[arguments.index('--alias') + 1] == runtime.MODEL_ID
    assert arguments[arguments.index('--n-gpu-layers') + 1] == '0'
    assert arguments[arguments.index('--parallel') + 1] == '1'
    assert arguments[arguments.index('--n-predict') + 1] == '512'
    assert spawn[2]['cwd'] == Path(arguments[0]).parent
    first_owner = next(index for index, row in enumerate(state.events) if row[0] == 'owner')
    first_http = next(index for index, row in enumerate(state.events) if row[0] == 'http')
    assert first_owner < first_http
    assert [row[1] for row in state.events if row[0] == 'http'] == ['/health', '/v1/models']
    assert manager.start(state.profile.id)['status'] == 'running'
    assert len(state.processes) == 1


def test_stop_releases_lease_only_after_owned_family_cleanup_and_is_idempotent(managed):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    state.events.clear()
    assert manager.stop() == {'status': 'stopped'}
    assert state.events == [('stop', state.processes[0].pid), ('reserve-exit',)]
    assert not manager.running
    assert state.leases[0].exits == 1
    manager.stop()
    assert state.leases[0].exits == 1


def test_failed_cleanup_retains_process_and_lease_until_retry(managed, monkeypatch):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    def fail(process):
        raise RuntimeError('Cleanup pending.')
    monkeypatch.setattr(runtime, 'stop_owned_process', fail)
    with pytest.raises(RuntimeError, match='Cleanup pending'):
        manager.stop()
    assert manager._process is state.processes[0]
    assert manager._reservation is state.leases[0]
    assert state.leases[0].exits == 0
    monkeypatch.setattr(runtime, 'stop_owned_process', state.stop)
    manager.stop()
    assert state.leases[0].exits == 1


def test_failed_spawn_releases_reservation_without_contacting_foreign_service(managed):
    state, manager = managed, managed.manager
    state.spawn_error = OSError('Native start failed.')
    with pytest.raises(OSError, match='Native start failed'):
        manager.start(state.profile.id)
    assert state.processes == []
    assert state.leases[0].exits == 1
    assert not any(row[0] in ('http', 'stop') for row in state.events)


def test_cancel_after_owned_spawn_closes_owner_before_releasing_budget(managed, monkeypatch):
    state, manager = managed, managed.manager
    original = runtime.start_owned_process
    def spawn(*args, **kwargs):
        result = original(*args, **kwargs)
        state.cancelled = True
        return result
    monkeypatch.setattr(runtime, 'start_owned_process', spawn)
    with pytest.raises(InterruptedError, match='startup was cancelled'):
        manager.start(state.profile.id, cancelled=lambda: state.cancelled)
    assert not manager.running
    assert state.leases[0].exits == 1
    stop_index = next(i for i, row in enumerate(state.events) if row[0] == 'stop')
    exit_index = next(i for i, row in enumerate(state.events) if row[0] == 'reserve-exit')
    assert stop_index < exit_index
    assert not any(row[0] == 'http' for row in state.events)


def test_cancel_before_admission_spawns_nothing(managed):
    state = managed
    with pytest.raises(InterruptedError, match='Admission cancelled'):
        state.manager.start(state.profile.id, cancelled=lambda: True)
    assert state.processes == [] and state.leases == []


def test_health_never_contacts_a_listener_that_lost_process_ownership(managed):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    state.owner = False
    state.events.clear()
    with pytest.raises(ValueError, match='does not belong'):
        manager.health()
    assert not any(row[0] in ('http', 'stop') for row in state.events)
    assert manager.running


def test_health_refuses_changed_model_identity_without_adopting_it(managed):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    state.documents['/v1/models'] = {'data': [{'id': 'another-model'}]}
    with pytest.raises(ValueError, match='identity changed'):
        manager.health()
    assert len(state.processes) == 1 and manager.running


def test_memory_below_declared_allowance_is_not_silently_downscaled(managed):
    state = managed
    state.broker.limits = SimpleNamespace(cpu_slots=3, memory_bytes=runtime.MEMORY_BYTES - 1)
    with pytest.raises(ValueError, match='8 GiB'):
        state.manager.start(state.profile.id)
    assert state.processes == [] and state.leases == []


def test_queued_close_cannot_stop_a_newly_restarted_process(managed):
    state, manager = managed, managed.manager
    # Real thread handoff while the original native lifecycle lock is occupied.
    # Old code clears the stop flag and starts, then the queued old stop kills it.
    with manager._lock:
        closer = manager.close()
        assert closer.is_alive()
        assert manager.close() is closer
        with pytest.raises(ValueError, match='finish stopping'):
            manager.start(state.profile.id)
        assert state.processes == [] and state.leases == []
    closer.join(timeout=3)
    assert not closer.is_alive()
    assert manager.start(state.profile.id)['status'] == 'running'
    assert len(state.processes) == 1


def test_start_another_profile_does_not_stop_the_current_owner(managed):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    state.events.clear()
    with pytest.raises(ValueError, match='Stop the active local director'):
        manager.start('c' * 32)
    assert state.events == []
    assert manager.running and len(state.processes) == 1


def test_health_rechecks_listener_owner_after_both_http_responses(managed, monkeypatch):
    state, manager = managed, managed.manager
    manager.start(state.profile.id)
    ownership = iter([True, False])
    monkeypatch.setattr(runtime, '_owned_listener', lambda *_: next(ownership))
    with pytest.raises(ValueError, match='identity changed'):
        manager.health()
    assert manager.running and len(state.processes) == 1


def test_exited_startup_process_is_cleaned_without_contacting_a_foreign_port(managed, monkeypatch):
    state, manager = managed, managed.manager
    original = runtime.start_owned_process
    def exited(*args, **kwargs):
        process = original(*args, **kwargs)
        process.code = 7
        return process
    monkeypatch.setattr(runtime, 'start_owned_process', exited)
    with pytest.raises(RuntimeError, match='could not start'):
        manager.start(state.profile.id)
    assert not manager.running and state.leases[0].exits == 1
    assert not any(row[0] == 'http' for row in state.events)
