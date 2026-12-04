"""Finite real files/HTTPResponse/child ownership; no model or socket server."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import base64
import http.client
import io
import json
import os
from pathlib import Path
import runpy
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_assets as assets
from carr_library.assistant import translation_hymt3_evidence as evidence
from carr_library.assistant import translation_hymt3_model as model
from carr_library.assistant import translation_hymt3_runtime as runtime
from carr_library.audio.cleanup import CleanupOwner
from carr_library.audio.capture_types import AudioCleanupPending
from carr_library.operations.models import ResourceLimits, ResourceCancelled, ResourceUnavailable
from carr_library.runtime_settings import EngineProfile

SUPPORT = runpy.run_path(str(Path(__file__).with_name('_hymt3_fixture.py')))


def session_folder(root, *, settled=False):
    session = runtime.RuntimeSession(root, SUPPORT['binding'](root), identity='b' * 32)
    session.planned_folder.mkdir(parents=True)
    session.folder, session.folder_identity = assets.directory_identity(session.planned_folder)
    session.settled = settled
    return session


def journal_for(session):
    return hy.new_journal(profile_sha256='1' * 64, request_sha256='2' * 64,
        binding=session.binding, metadata=SUPPORT['observation'](),
        text='Keep A-17.', source='en', target='uk')


def test_default_four_gib_refuses_before_manifest_hash_or_native_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime.LocalModelManifest, 'load',
        lambda *a, **k: pytest.fail('Insufficient policy reached a model declaration.'))
    monkeypatch.setattr(runtime.capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('Insufficient policy reached process creation.'))
    with pytest.raises(ResourceUnavailable, match='9 GiB'):
        runtime.registered_binding(tmp_path, 'a' * 32)
    broker = assets.ResourceBroker.for_app(tmp_path)
    assert broker.limits.memory_bytes == 4 * 1024**3
    assert broker.snapshot()['leases'] == []


def test_real_full_pool_lease_stop_and_policy_expansion_remain_distinct(tmp_path):
    broker = assets.ResourceBroker.for_app(tmp_path, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES))
    stopped = [False]
    with assets.reservation(tmp_path, cancelled=lambda: stopped[0]) as (check, receipt):
        snapshot = broker.snapshot()
        assert len(snapshot['leases']) == 1
        assert receipt['request']['memory_bytes'] == assets.MIN_MEMORY_BYTES
        assert receipt['request']['cpu_slots'] == 2
        assert receipt['request']['gpu_device'] is None
        stopped[0] = True
        with pytest.raises(ResourceCancelled):
            check()
        assert check(allow_stopped=True) is False
        broker.configure(ResourceLimits(cpu_slots=2, memory_bytes=10 * 1024**3))
        with pytest.raises(ResourceUnavailable):
            check(allow_stopped=True)
    assert broker.snapshot()['leases'] == []


def http_scene(monkeypatch, *, late=None, extra_length=0, read_error=None, close_error=None):
    clock, state = [0.0], {'stop': False, 'timeouts': [], 'response_closed': 0, 'connection_closed': 0}
    body = b'{"status":"ok"}'
    framed = b'HTTP/1.1 200 OK\r\nContent-Length: ' + str(len(body) + extra_length).encode() + b'\r\n\r\n' + body

    class Socket:
        def __init__(self):
            self.fp = None
        def makefile(self, *args, **kwargs):
            self.fp = io.BytesIO(framed)
            return self.fp
        def settimeout(self, value):
            if self.fp is not None and self.fp.closed:
                raise OSError(9, 'settimeout on an auto-closed response transport')
            assert 0 < value <= 1.0
            state['timeouts'].append(value)

    class Response(http.client.HTTPResponse):
        def read1(self, count=-1):
            if read_error is not None:
                raise read_error
            value = super().read1(count)
            if late == 'data' and value or late == 'eof' and not value:
                clock[0] = 1.001
            return value
        def close(self):
            state['response_closed'] += 1
            super().close()
            if late == 'response-close':
                clock[0] = 1.001
            if late == 'stop-close':
                state['stop'] = True
            if close_error is not None:
                raise close_error

    class Connection:
        def __init__(self, host, port, timeout):
            assert (host, port) == ('127.0.0.1', 18095)
            assert 0 < timeout <= 1
            self.sock = Socket()
        def connect(self):
            return None
        def request(self, method, route, headers):
            assert method == 'GET' and route == '/health'
            assert headers == {'Accept-Encoding': 'identity'}
        def getresponse(self):
            result = Response(self.sock, method='GET')
            result.begin()
            state['response'] = result
            return result
        def close(self):
            state['connection_closed'] += 1
            if late == 'connection-close':
                clock[0] = 1.001

    def check():
        if state['stop']:
            raise InterruptedError('real Stop boundary')
        return False

    monkeypatch.setattr(runtime, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(runtime.http.client, 'HTTPConnection', Connection)
    return body, state, check


def test_real_httpresponse_auto_close_at_exact_length_needs_no_dead_socket_call(monkeypatch):
    body, state, check = http_scene(monkeypatch)
    original, error = runtime._readiness('/health', check)
    assert error is None
    assert original['complete'] is True and evidence.bytes_from(original) == body
    assert state['response'].isclosed()
    assert state['response_closed'] == state['connection_closed'] == 1


@pytest.mark.parametrize('late', ['data', 'eof', 'response-close', 'connection-close', 'stop-close'])
def test_readiness_late_data_eof_close_or_stop_refuses_and_keeps_received_bytes(monkeypatch, late):
    body, state, check = http_scene(monkeypatch, late=late)
    original, error = runtime._readiness('/health', check)
    assert isinstance(error, InterruptedError if late == 'stop-close' else TimeoutError)
    assert evidence.bytes_from(original) == body
    assert original['complete'] is (late in ('response-close', 'connection-close', 'stop-close'))
    assert state['response_closed'] == state['connection_closed'] == 1


def test_real_read1_short_content_length_keeps_valid_json_but_refuses_complete(monkeypatch):
    body, state, check = http_scene(monkeypatch, extra_length=9)
    original, error = runtime._readiness('/health', check)
    assert isinstance(error, OSError) and 'declared body' in str(error)
    assert evidence.bytes_from(original) == body and original['complete'] is False
    assert state['response'].length == 9
    assert state['response_closed'] == state['connection_closed'] == 1


def test_original_read_failure_survives_close_and_original_deadline_failures(monkeypatch):
    first, later = ValueError('first read failure'), OSError('later close failure')
    _, state, check = http_scene(monkeypatch, late='connection-close',
        read_error=first, close_error=later)
    original, error = runtime._readiness('/health', check)
    assert error is first and evidence.bytes_from(original) == b''
    assert original['complete'] is False
    assert any('OSError' in note for note in first.__notes__)
    assert any('TimeoutError' in note for note in first.__notes__)
    assert state['response_closed'] == state['connection_closed'] == 1


@pytest.mark.parametrize('late', ['snapshot', 'loaded-observation'])
def test_original_startup_deadline_is_rechecked_after_final_admission(tmp_path, monkeypatch, late):
    session = runtime.RuntimeSession(tmp_path, SUPPORT['binding'](tmp_path))
    clock, calls = [0.0], [0]
    observed = SUPPORT['observation']()
    plan = model.effective_tokens(observed)
    raw = SUPPORT['loaded'](plan) + b'HTTP server is listening, hostname: 127.0.0.1, port: 18095,\n'
    snapshot = {'stderr': evidence.original(raw, complete=True),
                'stdout': evidence.original(b'', complete=True)}
    monkeypatch.setattr(runtime, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(session, 'checkpoint', lambda: False)

    def take():
        calls[0] += 1
        if calls[0] == 2 and late == 'snapshot':
            clock[0] = 600.001
        return deepcopy(snapshot), None

    original_loaded = model.loaded_tokens
    def admit(raw, expected):
        result = original_loaded(raw, expected)
        if late == 'loaded-observation':
            clock[0] = 600.001
        return result

    monkeypatch.setattr(session, '_snapshot', take)
    monkeypatch.setattr(model, 'loaded_tokens', admit)
    monkeypatch.setattr(runtime, '_readiness', lambda route, check:
        (evidence.original(b'{"status":"ok"}' if route == '/health' else SUPPORT['declared_models'](),
                           complete=True), None))
    with pytest.raises(TimeoutError, match='600-second'):
        session._await(plan)
    assert calls[0] == 2 and session._before == snapshot
    assert session._metadata['loaded_before']['roles'] == plan['effective_roles']


def test_one_wire_fallback_requires_exact_persisted_readback_before_removal(tmp_path):
    session = session_folder(tmp_path)
    value = journal_for(session)
    destination = tmp_path / 'saved-job-wire.json'
    def publish():
        path = session.folder / 'wire-pending.json'
        assert path.read_bytes() == hy.encoded_journal(value)
        destination.write_bytes(path.read_bytes())
        return json.loads(destination.read_bytes())
    session.retain_wire(value, publish)
    assert destination.read_bytes() == hy.encoded_journal(value)
    assert not (session.folder / 'wire-pending.json').exists()
    assert session._wire_fallback_identity is None


@pytest.mark.parametrize('mode', ['publication', 'wrong-readback', 'removal'])
def test_wire_failure_keeps_one_original_and_prevents_the_next_publication(tmp_path, monkeypatch, mode):
    session = session_folder(tmp_path)
    value, first = journal_for(session), OSError('original publication failure')
    calls = []
    original_unlink = Path.unlink
    def unlink(path, *args, **kwargs):
        if mode == 'removal' and path.name == 'wire-pending.json':
            raise first
        return original_unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', unlink)
    def publish():
        calls.append('publish')
        if mode == 'publication':
            raise first
        return {**value, 'phase': 'wrong'} if mode == 'wrong-readback' else deepcopy(value)
    with pytest.raises((OSError, ValueError)) as caught:
        session.retain_wire(value, publish)
    if mode != 'wrong-readback':
        assert caught.value is first
    fallback = session.folder / 'wire-pending.json'
    assert fallback.read_bytes() == hy.encoded_journal(value)
    assert session._wire_fallback_identity == assets.file_identity(fallback.stat())
    with pytest.raises(FileExistsError):
        session.retain_wire(value, lambda: pytest.fail('A second outstanding original was admitted.'))
    assert calls == ['publish']


def test_original_write_error_survives_failed_close_and_partial_file_is_retained(tmp_path, monkeypatch):
    first, second = OSError('first write failure'), RuntimeError('close failure')
    original_open, closed = Path.open, []
    class Writer:
        def __init__(self, stream):
            self.stream = stream
        def write(self, raw):
            self.stream.write(raw[:2])
            raise first
        def close(self):
            self.stream.close()
            closed.append(True)
            raise second
    def opening(path, mode='r', *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        return Writer(stream) if mode == 'xb' else stream
    monkeypatch.setattr(Path, 'open', opening)
    path = tmp_path / 'original.json'
    with pytest.raises(OSError) as caught:
        assets.write_original(path, b'complete-original', maximum=100)
    assert caught.value is first and closed == [True]
    assert path.read_bytes() == b'co'
    assert any('RuntimeError' in note for note in first.__notes__)


def adopted_files(tmp_path):
    session = session_folder(tmp_path, settled=True)
    session.originals = SUPPORT['closed_record'](tmp_path, source=session.binding)
    for kind in evidence.KINDS:
        path = session.folder / ('server.' + kind + '.log')
        path.write_bytes(evidence.bytes_from(session.originals['streams'][kind]))
        info = path.stat()
        session._output_identities[kind] = (info.st_dev, info.st_ino)
    return session


@pytest.mark.parametrize('moment', ['before-read', 'after-read'])
def test_same_bytes_replacement_is_never_deleted_as_owned_original(tmp_path, monkeypatch, moment):
    session = adopted_files(tmp_path)
    path = session.folder / 'server.stdout.log'
    raw = path.read_bytes()
    def replace():
        replacement = session.folder / 'replacement'
        replacement.write_bytes(raw)
        os.replace(replacement, path)
    if moment == 'before-read':
        replace()
    else:
        real_read = runtime.read_log
        def read(selected):
            result = real_read(selected)
            if selected == path:
                replace()
            return result
        monkeypatch.setattr(runtime, 'read_log', read)
    with pytest.raises(ValueError, match='captured'):
        session.adopt(adopted_originals=deepcopy(session.originals))
    assert path.read_bytes() == raw
    assert (session.folder / 'server.stderr.log').exists()
    assert session.adopted is False


def test_matching_adoption_removes_only_captured_files_after_record_readback(tmp_path):
    session = adopted_files(tmp_path)
    with pytest.raises(ValueError):
        session.adopt(adopted_originals={**session.originals, 'id': 'f' * 32})
    assert session.folder.is_dir()
    session.adopt(adopted_originals=deepcopy(session.originals))
    assert session.adopted is True and not session.folder.exists()


def test_pending_cleanup_predicate_interrupt_keeps_scope_until_positive_real_event(tmp_path, monkeypatch):
    path = tmp_path / 'held-original.bin'
    path.write_bytes(b'held')
    handle = path.open('rb')
    real_event, probes = threading.Event(), [0]
    class Event:
        def is_set(self):
            probes[0] += 1
            assert not handle.closed
            if probes[0] == 1:
                raise SystemExit('second interrupt before settlement')
            return real_event.is_set()
        def set(self):
            real_event.set()
        def wait(self, timeout=None):
            return real_event.wait(timeout)
    owner = CleanupOwner(lambda: True)
    owner.quiescent_event = Event()
    pending = AudioCleanupPending('original pending owner', cleanup_owner=owner)
    try:
        runtime.settle_pending(pending)
        assert real_event.is_set() and not handle.closed
        assert any('SystemExit' in note for note in pending.__notes__)
    finally:
        handle.close()
    assert handle.closed


@contextmanager
def ordinary_runtime_scene(tmp_path, monkeypatch, *, interrupt_cleanup=False):
    """Only the native/model/installation admission boundaries are inert.

    The Python child, standard streams, retained small input/source readers,
    ResourceBroker lease and actual stop_owned_process family API are real.
    """
    root = tmp_path / 'library'
    root.mkdir()
    inputs = tmp_path / 'input-originals'
    sources = tmp_path / 'source-originals'
    inputs.mkdir()
    sources.mkdir()
    (inputs / 'input.bin').write_bytes(b'fixed inert input')
    (sources / 'source.py').write_bytes(b'# retained source\n')
    broker = assets.ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES, min_free_disk_bytes=0))
    binding = SUPPORT['binding'](root)
    profile = EngineProfile(**binding)
    observed = SUPPORT['observation']()
    plan = model.effective_tokens(observed)
    metadata = {'references': {}, 'processes': [], 'stop_calls': 0, 'application_closed': False}
    session = runtime.RuntimeSession(root, binding)
    manifest = SimpleNamespace(root=inputs)
    python = str(Path(sys.executable).absolute())
    child = ("import os,base64,time; "
             "os.write(2,base64.b64decode(" + repr(base64.b64encode(SUPPORT['loaded'](plan)).decode()) + ")); "
             "os.write(1,b'ready\\n'); time.sleep(30)")

    @contextmanager
    def application(**kwargs):
        try:
            yield
        finally:
            assert all(getattr(p, '_carr_family_quiescent', False) is True for p in metadata['processes'])
            metadata['application_closed'] = True

    @contextmanager
    def source_scope(environment, *, cancelled):
        payload = (sources / 'source.py').read_bytes()
        rows = {'source.py': {'bytes': len(payload), 'sha256': sha256(payload).hexdigest()}}
        with assets.held_files(sources, rows, cancelled=cancelled) as streams:
            metadata['references']['source'] = streams['source.py']
            yield rows

    @contextmanager
    def input_scope(selected, library_root, check, progress):
        payload = (inputs / 'input.bin').read_bytes()
        rows = {'input.bin': {'bytes': len(payload), 'sha256': sha256(payload).hexdigest()}}
        with assets.held_files(inputs, rows, cancelled=check) as streams:
            metadata['references']['input'] = streams['input.bin']
            yield streams, deepcopy(observed), deepcopy(plan), rows

    original_start = runtime.capture_process.start_owned_process
    original_stop = runtime.capture_process.stop_owned_process

    def start(args, **kwargs):
        process = original_start(args, **kwargs)
        metadata['processes'].append(process)
        return process

    def stop(process):
        metadata['stop_calls'] += 1
        assert all(not stream.closed for stream in metadata['references'].values())
        assert len(broker.snapshot()['leases']) == 1
        assert metadata['application_closed'] is False
        if interrupt_cleanup and metadata['stop_calls'] == 1:
            raise SystemExit('finite cleanup boundary interrupt')
        return original_stop(process)

    def ready(expected):
        deadline = time.monotonic() + 10
        while True:
            session.checkpoint()
            snapshots, error = session._snapshot()
            if error is not None:
                raise error
            if evidence.bytes_from(snapshots['stdout']) == b'ready\n':
                raw = evidence.bytes_from(snapshots['stderr']) + b'\n' + evidence.bytes_from(snapshots['stdout'])
                session._metadata['loaded_before'] = model.loaded_tokens(raw, expected)
                session._before = snapshots
                session._readiness = {
                    'health': evidence.original(b'{"status":"ok"}', complete=True),
                    'models': evidence.original(SUPPORT['declared_models'](), complete=True)}
                return
            if time.monotonic() >= deadline:
                raise TimeoutError('The ordinary test child did not publish its finite marker.')
            time.sleep(.01)

    with monkeypatch.context() as patch:
        patch.setattr(runtime, 'installed_origin', lambda: (tmp_path / 'application', tmp_path / 'application/.venv'))
        patch.setattr(runtime, 'application_lease', application)
        patch.setattr(runtime, 'registered_binding', lambda root, identity: deepcopy(binding))
        patch.setattr(runtime, 'EngineProfileStore', lambda root:
            SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda identity: profile)))
        patch.setattr(runtime.LocalModelManifest, 'load', lambda *a, **k: manifest)
        patch.setattr(runtime, 'source_readers', source_scope)
        patch.setattr(runtime, '_manifest_inputs', input_scope)
        patch.setattr(runtime, 'server_command', lambda *a: [python, '-I', '-B', '-c', child])
        patch.setattr(runtime.capture_process, 'start_owned_process', start)
        patch.setattr(runtime.capture_process, 'stop_owned_process', stop)
        patch.setattr(session, '_await', ready)
        try:
            yield session, metadata, broker
        finally:
            # An assertion in the test cannot leave its ordinary finite child.
            for process in metadata['processes']:
                if getattr(process, '_carr_family_quiescent', False) is not True:
                    original_stop(process)


@pytest.mark.parametrize('failure', [None, 'InterruptedError', 'OSError'])
def test_real_ordinary_child_keeps_inputs_and_lease_until_positive_family_settlement(tmp_path, monkeypatch, failure):
    first = None if failure is None else (InterruptedError('ordinary Stop') if failure == 'InterruptedError'
                                         else OSError('first caller error'))
    with ordinary_runtime_scene(tmp_path, monkeypatch) as (session, facts, broker):
        try:
            with session as context:
                assert type(context) is hy.GatewayContext
                assert len(broker.snapshot()['leases']) == 1
                assert all(not stream.closed for stream in facts['references'].values())
                if first is not None:
                    raise first
        except BaseException as error:
            assert error is first
        else:
            assert first is None
        assert facts['stop_calls'] >= 1 and session.settled is True
        assert facts['application_closed'] is True
        assert all(stream.closed for stream in facts['references'].values())
        assert all(getattr(p, '_carr_family_quiescent', False) is True for p in facts['processes'])
        assert broker.snapshot()['leases'] == []
        assert session.originals['status'] == (('STOPPED' if failure == 'InterruptedError'
            else 'CLOSED_WITH_CALLER_FAILURE') if first is not None else 'COMPLETE')
        assert evidence.bytes_from(session.originals['streams']['stdout']) == b'ready\n'
        assert evidence.snapshot(session.originals, 'stderr')
        session.adopt(adopted_originals=deepcopy(session.originals))
        assert session.adopted and not session.folder.exists()


def test_later_cleanup_interrupt_never_replaces_original_or_releases_live_inputs(tmp_path, monkeypatch):
    first = OSError('original caller failure before cleanup')
    with ordinary_runtime_scene(tmp_path, monkeypatch, interrupt_cleanup=True) as (session, facts, broker):
        with pytest.raises(OSError) as caught:
            with session:
                raise first
        assert caught.value is first
        assert facts['stop_calls'] >= 2
        assert any('SystemExit' in note for note in first.__notes__)
        assert session.settled and facts['application_closed']
        assert all(stream.closed for stream in facts['references'].values())
        assert broker.snapshot()['leases'] == []
        assert session.originals['status'] == 'FAILED'
        assert session.originals['failure'] == 'OSError'
        assert 'SystemExit' in session.originals['metadata']['cleanup_errors']
        assert evidence.bytes_from(session.originals['streams']['stdout']) == b'ready\n'
        assert session.folder.is_dir()
