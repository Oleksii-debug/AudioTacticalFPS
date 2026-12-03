"""Registry, TCP identity and actual owned-process tests; inference is separate."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import hashlib
import hmac
import json
import socket
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.assistant import translation_runtime as runtime
from carr_library.assistant import translation_worker as worker
from carr_library.assistant.translation import TranslationService
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.providers import LOCAL_TRANSLATION_PROVIDER, ProviderError, ProviderProfile
from carr_library.runtime_settings import EngineProfileStore


@pytest.fixture
def installation(tmp_path):
    library, root = tmp_path / 'library', tmp_path / 'engine'
    library.mkdir()
    root.mkdir()
    (root / 'python').write_bytes(b'synthetic interpreter; never execute')
    for pair in ('en-uk', 'uk-en'):
        directory = root / pair
        directory.mkdir()
        for name in ('model.bin', 'config.json', 'source.spm', 'target.spm', 'shared_vocabulary.json'):
            (directory / name).write_bytes(('synthetic ' + pair + '/' + name).encode())
    files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in root.rglob('*') if path.is_file()}
    value = dict(schema_version=1, engine='opus-mt', model_id='Synthetic OPUS test',
        revision='a' * 64, license='CC-BY-4.0', license_accepted=True,
        trusted_weights=True, personal_noncommercial=False, files=files,
        settings=dict(protocol=runtime.PROTOCOL, interpreter='python',
                      en_uk='en-uk', uk_en='uk-en', port=18509,
                      revisions=runtime.MODEL_REVISIONS))
    path = root / 'model-manifest.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    return SimpleNamespace(library=library, root=root, path=path, value=value)


def test_registration_lists_owned_translation_without_starting_a_server(installation, monkeypatch):
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('read started a process'))
    store = EngineProfileStore(installation.library)
    saved = store.register(installation.path)
    profile, = runtime.registered_profiles(installation.library)
    assert profile.id == runtime.PROFILE_PREFIX + saved.id
    assert profile.local and profile.credential_ref is None
    assert profile.model == 'opus-mt:' + saved.manifest_sha256
    service = TranslationService(installation.library)
    assert service.available_profiles() == (profile,)
    assert not (installation.library / 'api-connections.json').exists()
    store.set_enabled(saved.id, False)
    assert not runtime.registered_profiles(installation.library)


@pytest.mark.parametrize('field,value', [
    ('protocol', 'other'), ('port', True), ('port', 0), ('port', 65536),
    ('revisions', {}), ('interpreter', '../python'), ('en_uk', 'en-uk/model.bin'),
    ('uk_en', 'en-uk'), ('additional_command', 'shell'),
])
def test_unreviewed_runtime_shape_is_not_registered(installation, field, value):
    installation.value['settings'][field] = value
    installation.path.write_text(json.dumps(installation.value), encoding='utf-8')
    with pytest.raises((ModelManifestError, ValueError)):
        EngineProfileStore(installation.library).register(installation.path)


def test_changed_model_refuses_before_process_creation(installation, monkeypatch):
    store = EngineProfileStore(installation.library)
    store.register(installation.path)
    profile, = runtime.registered_profiles(installation.library)
    (installation.root / 'en-uk/model.bin').write_bytes(b'changed weights')
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('changed model executed'))
    transport = runtime.ManagedTranslationTransport(installation.library)
    with pytest.raises(ModelManifestError, match='Checksum mismatch'):
        transport.get(profile, '/languages', {})


def test_registration_change_cannot_borrow_old_profile(installation, monkeypatch):
    store = EngineProfileStore(installation.library)
    saved = store.register(installation.path)
    profile, = runtime.registered_profiles(installation.library)
    store.set_enabled(saved.id, False)
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('disabled model executed'))
    with pytest.raises(ModelManifestError, match='disabled'):
        runtime.ManagedTranslationTransport(installation.library).get(profile, '/languages', {})


def test_provider_fingerprint_cannot_select_different_runtime(installation, monkeypatch):
    store = EngineProfileStore(installation.library)
    store.register(installation.path)
    profile, = runtime.registered_profiles(installation.library)
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('modified profile executed'))
    with pytest.raises(ProviderError, match='changed'):
        runtime.ManagedTranslationTransport(installation.library).get(
            replace(profile, endpoint='http://127.0.0.1:18510'), '/languages', {})


def test_manual_transport_keeps_existing_profile_route_and_credentials(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    calls = []
    delegate = SimpleNamespace(post=lambda *a, **k: calls.append((a, k)) or b'original')
    transport = runtime.ManagedTranslationTransport(root, transport=delegate)
    profile = ProviderProfile('remote', 'Remote', 'openai-compatible',
                              'https://example.com/v1', 'model', ('llm',))
    assert transport.post(profile, '/chat/completions', b'payload', {'Authorization': 'synthetic'}) == b'original'
    assert calls[0][0] == (profile, '/chat/completions', b'payload', {'Authorization': 'synthetic'})


@pytest.fixture
def owned_listener(monkeypatch):
    servers, failures, sources = [], [], []
    ready = threading.Event()
    original = worker.OwnedHTTPServer
    class Server(original):
        connections = 0
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            servers.append(self)
            ready.set()
        def get_request(self):
            self.connections += 1
            return super().get_request()
    monkeypatch.setattr(worker, 'OwnedHTTPServer', Server)
    monkeypatch.setattr(worker, 'MarianDirection', lambda *a, **k: object())
    def translate(direction, source):
        sources.append(source)
        return 'Synthetic derivative', 2, 2
    monkeypatch.setattr(worker, 'infer', translate)
    with socket.socket() as candidate:
        candidate.bind(('127.0.0.1', 0))
        port = candidate.getsockname()[1]
    secret = uuid4().hex
    def run():
        try:
            worker.serve({('en', 'uk'): None, ('uk', 'en'): None}, port, ready_token=secret)
        except BaseException as error:
            failures.append(error)
            ready.set()
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert ready.wait(5) and servers and not failures
    profile = ProviderProfile('identity-test', 'Identity test', LOCAL_TRANSLATION_PROVIDER,
                              f'http://127.0.0.1:{port}', 'synthetic', ('translation',), local=True)
    try:
        yield SimpleNamespace(port=port, secret=secret, profile=profile,
                              sources=sources, server=servers[0])
    finally:
        servers[0].shutdown()
        servers[0].server_close()
        thread.join(5)
        assert not thread.is_alive() and not failures


def payload():
    return json.dumps(dict(q='Synthetic private input', source='en', target='uk', format='text')).encode()


def test_owned_identity_and_approved_text_use_one_tcp_connection(owned_listener):
    channel = runtime._AuthenticatedTransport(
        port=owned_listener.port, secret=owned_listener.secret, alive=lambda: None)
    result = channel.post(owned_listener.profile, '/translate', payload(), {})
    assert json.loads(result) == {'translatedText': 'Synthetic derivative'}
    assert owned_listener.sources == ['Synthetic private input']
    assert owned_listener.server.connections == 1


def test_unrelated_listener_receives_no_source_text(owned_listener):
    channel = runtime._AuthenticatedTransport(
        port=owned_listener.port, secret=uuid4().hex, alive=lambda: None)
    with pytest.raises(ProviderError, match='prove'):
        channel.post(owned_listener.profile, '/translate', payload(), {})
    assert not owned_listener.sources
    assert owned_listener.server.connections == 1


@pytest.mark.parametrize('fault', ('missing', 'wrong', 'extra', 'duplicate-length'))
def test_unapproved_client_proof_cannot_invoke_model_on_same_connection(owned_listener, fault):
    nonce = uuid4().hex
    proof = hmac.new(bytes.fromhex(owned_listener.secret),
                     b'client:' + nonce.encode('ascii'), hashlib.sha256).hexdigest()
    path = '/identity?challenge=' + nonce
    if fault != 'missing':
        path += '&proof=' + ('0' * 64 if fault == 'wrong' else proof)
    if fault == 'extra':
        path += '&extra=1'
    lengths = 'Content-Length: 0\r\n' * (2 if fault == 'duplicate-length' else 1)
    body = payload()
    # Pipeline a model invocation on exactly the rejected TCP connection.
    wire = (f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{owned_listener.port}\r\n'
            f'{lengths}Connection: keep-alive\r\n\r\n'
            f'POST /translate HTTP/1.1\r\nHost: 127.0.0.1:{owned_listener.port}\r\n'
            f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\n'
            'Connection: close\r\n\r\n').encode('ascii') + body
    with socket.create_connection(('127.0.0.1', owned_listener.port), timeout=5) as connection:
        connection.sendall(wire)
        response = bytearray()
        while True:
            try:
                data = connection.recv(4096)
            except ConnectionResetError:
                # Windows may reset after closing over the unread pipelined
                # request. The full bounded refusal is still required below.
                break
            if not data:
                break
            response.extend(data)
            assert len(response) < 8192
    assert response.startswith(b'HTTP/1.1 404 ')
    assert b'Connection: close' in response
    assert not owned_listener.sources
    assert owned_listener.server.connections == 1


def test_owned_mode_requires_identity_on_that_connection(owned_listener):
    from carr_library.providers import DirectTransport
    with pytest.raises(ProviderError, match='HTTP 404'):
        DirectTransport().post(owned_listener.profile, '/translate', payload(), {})
    assert not owned_listener.sources


@contextmanager
def broker_for_test(root, active, processes):
    class Broker:
        limits = SimpleNamespace(cpu_slots=2)
        def __init__(self):
            self.root = root / 'runtime/resources'
            self.policy_path = root / 'state/operations/resources.json'
            self.requests = []
        @contextmanager
        def reserve(self, request, **kwargs):
            self.requests.append(request)
            active.append(True)
            try:
                yield
            finally:
                assert all(process.poll() is not None for process in processes)
                active.pop()
    yield Broker()


def test_actual_worker_is_stopped_before_resource_lease_is_released(tmp_path, monkeypatch):
    # Native model admission is doubled here; the actual fixed Python worker,
    # private readiness pipe, HMAC/TCP exchange and family cleanup are exercised.
    root = tmp_path / 'library'
    root.mkdir()
    with socket.socket() as candidate:
        candidate.bind(('127.0.0.1', 0))
        port = candidate.getsockname()[1]
    profile = ProviderProfile(runtime.PROFILE_PREFIX + 'a' * 32, 'Owned worker',
        LOCAL_TRANSLATION_PROVIDER, f'http://127.0.0.1:{port}', 'synthetic', ('translation',), local=True)
    registration = object()
    reviewed = runtime.Runtime(None, Path(sys.executable), tmp_path, tmp_path, port)
    processes, active = [], []
    monkeypatch.setenv('HIP_PATH', str(tmp_path / 'ambient-rocm'))
    start = runtime.start_owned_process
    def capture(*args, **kwargs):
        assert active == [True]
        assert not any(key.upper() == 'HIP_PATH' for key in kwargs['env'])
        assert '--ready-token-stdin' in args[0] and '--ready-token' not in args[0]
        assert kwargs['stdin_file'].readable() and not kwargs['stdin_file'].writable()
        process = start(*args, **kwargs)
        processes.append(process)
        return process
    monkeypatch.setattr(runtime, 'start_owned_process', capture)
    with broker_for_test(root, active, processes) as broker:
        transport = runtime.ManagedTranslationTransport(root, broker=broker)
        monkeypatch.setattr(transport, '_registration', lambda *a, **k: (registration, reviewed))
        response = transport.get(profile, '/languages', {})
    assert json.loads(response) == worker.CATALOG
    assert len(processes) == 1 and processes[0].poll() is not None and not active
    assert len(broker.requests) == 1
    assert broker.requests[0].devices == (f'translation-loopback:127.0.0.1:{port}',)


def test_cancellation_stops_actual_worker_before_releasing_owner(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    with socket.socket() as candidate:
        candidate.bind(('127.0.0.1', 0))
        port = candidate.getsockname()[1]
    profile = ProviderProfile(runtime.PROFILE_PREFIX + 'a' * 32, 'Owned worker',
        LOCAL_TRANSLATION_PROVIDER, f'http://127.0.0.1:{port}', 'synthetic', ('translation',), local=True)
    reviewed = runtime.Runtime(None, Path(sys.executable), tmp_path, tmp_path, port)
    processes, active, stopped = [], [], threading.Event()
    start = runtime.start_owned_process
    def capture(*args, **kwargs):
        process = start(*args, **kwargs)
        processes.append(process)
        return process
    monkeypatch.setattr(runtime, 'start_owned_process', capture)
    with broker_for_test(root, active, processes) as broker:
        transport = runtime.ManagedTranslationTransport(root, broker=broker)
        registration = object()
        monkeypatch.setattr(transport, '_registration', lambda *a, **k: (registration, reviewed))
        with pytest.raises(InterruptedError, match='cancelled'):
            with transport._worker(profile, cancelled=stopped.is_set):
                stopped.set()
    assert len(processes) == 1 and processes[0].poll() is not None and not active


def test_missing_owned_model_does_not_disable_an_unrelated_manual_profile(installation):
    store = EngineProfileStore(installation.library)
    store.register(installation.path)
    installation.path.unlink()
    service = TranslationService(installation.library)
    manual = ProviderProfile('manual-local', 'Existing local translator',
        LOCAL_TRANSLATION_PROVIDER, 'http://127.0.0.1:5000', 'existing-model',
        ('translation',), local=True)
    service.profiles = SimpleNamespace(profiles=lambda: (manual,))
    assert service.available_profiles() == (manual,)
    assert len(store.snapshot().profiles) == 1


def test_post_wait_registration_change_never_launches_the_old_runtime(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    old, changed = object(), object()
    first_runtime = runtime.Runtime(None, Path(sys.executable), tmp_path / 'A', tmp_path / 'A', 18509)
    second_runtime = runtime.Runtime(None, Path(sys.executable), tmp_path / 'B', tmp_path / 'B', 18509)
    profile = ProviderProfile(runtime.PROFILE_PREFIX + 'a' * 32, 'Owned worker',
        LOCAL_TRANSLATION_PROVIDER, 'http://127.0.0.1:18509', 'synthetic', ('translation',), local=True)
    calls, active, processes = [], [], []
    monkeypatch.setattr(runtime, 'start_owned_process',
                        lambda *a, **k: pytest.fail('the pre-wait runtime executed'))
    def registration(*args, **kwargs):
        calls.append(bool(active))
        return (changed, second_runtime) if active else (old, first_runtime)
    with broker_for_test(root, active, processes) as broker:
        transport = runtime.ManagedTranslationTransport(root, broker=broker)
        monkeypatch.setattr(transport, '_registration', registration)
        with pytest.raises(ProviderError, match='changed while waiting'):
            with transport._worker(profile, cancelled=lambda: False):
                pytest.fail('source transport became available')
    assert calls == [False, True]
    assert not active
