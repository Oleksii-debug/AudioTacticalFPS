"""Inert files, real local stores and real cooperative leases for Hy3 setup.

The finite fixture substitutes only the fixed large model/runtime bytes, the
installed desktop origin, HTTPS responses and inert GGUF inspection. It never
starts a native executable or treats those tiny bytes as a qualified model.
"""
from contextlib import contextmanager
from copy import deepcopy
from email.message import Message
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import zipfile

import pytest

from carr_library.assistant import translation_hymt3_setup as setup
from carr_library.assistant import translation_hymt3_assets as assets
from carr_library.assistant import translation_hymt3_runtime as runtime
from carr_library.operations.broker import ResourceBroker, ResourceLease
from carr_library.operations.models import ResourceLimits, ResourceStateError, ResourceUnavailable
from carr_library.providers import ProfileStore, ProviderProfile
from carr_library.runtime_settings import EngineProfileStore, EngineProfile


def row(raw, **extra):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), **extra)


def make_zip(files, *, mutation=None):
    stream = io.BytesIO()
    items = list(files.items())
    if mutation == 'missing':
        items = items[:-1]
    if mutation == 'extra':
        items += [('unlisted.exe', b'not allowed')]
    if mutation == 'duplicate':
        items += [items[0]]
    if mutation == 'casefold':
        items += [(items[0][0].upper(), items[0][1])]
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        for index, (name, raw) in enumerate(items):
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            if mutation == 'symlink' and index == 0:
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, raw + (b'x' if mutation == 'size' and index == 0 else b''))
    raw = stream.getvalue()
    if mutation == 'crc':
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.infolist()[0]
        offset = info.header_offset + 30 + len(info.filename.encode('utf-8')) + len(info.extra)
        raw = raw[:offset] + bytes((raw[offset] ^ 1,)) + raw[offset + 1:]
    return raw


class Response:
    def __init__(self, raw, *, url='https://huggingface.co/fixed', length=True,
                 chunk=4096, status=200, read_error=None, close_error=None,
                 on_read=None, on_close=None):
        self.raw, self.url, self.chunk = raw, url, chunk
        self.status, self.offset, self.read_calls, self.close_calls = status, 0, 0, 0
        self.read_error, self.close_error = read_error, close_error
        self.on_read, self.on_close = on_read, on_close
        self.headers = Message()
        if length:
            self.headers['Content-Length'] = str(len(raw))

    def geturl(self):
        return self.url

    def read1(self, maximum):
        self.read_calls += 1
        if self.read_error is not None and self.read_calls > 1:
            raise self.read_error
        value = self.raw[self.offset:self.offset + min(maximum, self.chunk)]
        self.offset += len(value)
        if self.on_read is not None:
            self.on_read(value)
        return value

    def close(self):
        self.close_calls += 1
        if self.on_close is not None:
            self.on_close()
        if self.close_error is not None:
            raise self.close_error


class Fixture:
    def __init__(self, root, monkeypatch):
        self.root, self.patch = root.resolve(strict=True), monkeypatch
        self.library = self.root / 'library'
        self.application = self.root / 'installed-app'
        self.environment = self.application / '.venv'
        self.package = self.environment / 'Lib/site-packages/carr_library'
        self.parent = self.root / 'models'
        for directory in (self.library, self.package / 'assistant', self.parent):
            directory.mkdir(parents=True)
        self.target = self.parent / 'prepared-hy3'
        self.source = self.package / 'assistant/translation_hymt3_setup.py'
        self.source.write_bytes(Path(setup.__file__).read_bytes())
        # Keep the real source metadata and seventeen complete originals. Only
        # the downloaded model and native member bodies become finite fixtures.
        with assets.bundled_inputs() as (lock, _, recipe, originals):
            self.lock, self.recipe, self.originals = deepcopy(lock), recipe, dict(originals)
        self.model_bytes = b'INERT MODEL FIXTURE: never loaded as a native model.\n'
        self.native_files = {name: ('inert runtime member ' + name + '\n').encode('ascii')
                             for name in self.lock['runtime']['files']}
        self.archive = make_zip(self.native_files)
        self.lock['runtime']['files'] = {name: row(raw) for name, raw in self.native_files.items()}
        self.lock['runtime']['archive'].update(row(self.archive))
        self.lock['model']['files'][assets.MODEL_NAME].update(row(self.model_bytes))
        self.lock_raw = (json.dumps(self.lock, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':')) + '\n').encode('utf-8')
        self.data = self.package / 'assistant/hymt3_data'
        self.data.mkdir()
        (self.data / 'source-lock.json').write_bytes(self.lock_raw)
        (self.data / 'evaluation-recipes.json').write_bytes(self.recipe)
        for name, raw in self.originals.items():
            target = self.data / 'originals' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        monkeypatch.setattr(assets, 'DATA', self.data)
        monkeypatch.setattr(assets, 'LOCK_SHA256', sha256(self.lock_raw).hexdigest())
        monkeypatch.setattr(setup, '__file__', str(self.source))
        monkeypatch.setattr(runtime, 'installed_origin', lambda: (self.application, self.environment))
        monkeypatch.setattr(setup.shutil, 'disk_usage',
                            lambda path: SimpleNamespace(total=2**50, used=0, free=2**50))
        self.broker = ResourceBroker.for_app(self.library, limits=ResourceLimits(
            cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES, disk_bytes=16 * 1024**3,
            min_free_disk_bytes=0))
        self.events, self.responses, self.requests = [], [], []
        self.application_active, self.native_starts = False, 0

        @contextmanager
        def application_scope(*, prefix):
            assert prefix == self.environment
            assert not self.application_active
            self.application_active = True
            self.events.append('application-enter')
            try:
                yield
            finally:
                self.events.append(('application-exit', self.broker.snapshot()['leases']))
                self.application_active = False
        monkeypatch.setattr(setup, 'application_lease', application_scope)

        def inspect(stream, count, *, cancelled):
            cancelled()
            assert self.application_active
            leases = self.broker.snapshot()['leases']
            assert len(leases) == 1
            assert leases[0]['operation_id'].startswith('hymt3-inspect-')
            assert leases[0]['request']['memory_bytes'] == assets.MIN_MEMORY_BYTES
            assert leases[0]['request']['cpu_slots'] == 2
            assert count == len(self.model_bytes)
            assert stream.read(count + 1) == self.model_bytes
            self.events.append(('inspect', leases[0]['id']))
            return {'fixture': 'explicit inert metadata observation'}
        monkeypatch.setattr(runtime.model, 'MODEL_BYTES', len(self.model_bytes))
        monkeypatch.setattr(runtime.model, 'inspect', inspect)
        monkeypatch.setattr(runtime.model, 'effective_tokens',
                            lambda observed: {'fixture': observed})

        def refuse_native(*args, **kwargs):
            self.native_starts += 1
            raise AssertionError('No setup test may start a native program.')
        monkeypatch.setattr(runtime.capture_process, 'start_owned_process', refuse_native)

        def open_response(request, *, timeout):
            assert self.application_active
            assert 0 < timeout <= setup.HTTP_SECONDS
            leases = self.broker.snapshot()['leases']
            assert len(leases) == 1
            assert leases[0]['operation_id'].startswith('hymt3-setup-')
            assert leases[0]['request']['memory_bytes'] == assets.MIN_MEMORY_BYTES
            assert leases[0]['request']['cpu_slots'] == 2
            assert 'authorization' not in {key.lower() for key in request.headers}
            assert request.headers.get('Accept-encoding') == 'identity'
            self.requests.append(request.full_url)
            self.events.append(('download', leases[0]['id'], leases[0]['request']))
            if request.full_url == self.lock['runtime']['archive']['url']:
                raw = self.archive
            else:
                assert request.full_url == self.lock['model']['files'][assets.MODEL_NAME]['url']
                raw = self.model_bytes
            response = Response(raw, url=request.full_url)
            self.responses.append(response)
            return response
        self.open_response = open_response
        monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=self.open_response))

    def arguments(self, **overrides):
        result = dict(library_root=self.library, name='Hy3 reviewed drafts',
                      accept_licenses=True)
        result.update(overrides)
        return result

    def prepare(self, **overrides):
        return setup.prepare(self.target, **self.arguments(**overrides))

    def recover(self, **overrides):
        return setup.register_prepared(self.target, **self.arguments(**overrides))

    def guard(self, *, started=0):
        return setup._Guard(self.library, self.application, self.environment, self.target,
            self.parent, assets.directory_identity(self.parent)[1], prepared=False,
            cancelled=lambda: False, started=started)

    def no_download(self):
        def reject():
            raise AssertionError('Explicit prepared registration must not download.')
        self.patch.setattr(setup, '_opener', reject)

    def assert_closed(self):
        assert not self.application_active
        assert not self.broker.snapshot()['leases']
        assert self.native_starts == 0
        assert all(response.close_calls == 1 for response in self.responses)


@pytest.fixture
def scene(tmp_path, monkeypatch):
    return Fixture(tmp_path, monkeypatch)


def test_real_bundled_plan_is_small_read_only_and_lists_exact_input_authority(tmp_path, monkeypatch):
    library = tmp_path.resolve(strict=True) / 'library'
    library.mkdir()
    before = tuple(library.parent.iterdir())
    def forbidden(*args, **kwargs):
        raise AssertionError('Plan must not reserve, register, download or execute.')
    monkeypatch.setattr(assets.ResourceBroker, 'for_app', forbidden)
    monkeypatch.setattr(setup, '_opener', forbidden)
    value = setup.plan(library)
    lock, raw = assets.fixed_lock()
    recipe = assets.read_small(assets.DATA / 'evaluation-recipes.json')
    assert value['download_bytes'] == 8740241227
    assert value['min_memory_bytes'] == 9 * 1024**3 and value['cpu_slots'] == 2
    assert len(lock['runtime']['files']) == 36 and len(lock['originals']) == 17
    assert len(assets.expected_files(lock, raw, recipe)) == 56
    assert Path(value['notice_directory']) == assets.DATA / 'originals'
    assert Path(value['default_output']).parent == library.parent
    assert tuple(library.parent.iterdir()) == before and not tuple(library.iterdir())


def test_prepare_uses_real_stores_keeps_others_and_publishes_every_fixed_file(scene):
    other = ProviderProfile('other', 'Existing connection', 'openai-compatible',
                            'https://example.com', 'existing-model', ('llm',))
    providers = ProfileStore(scene.library / 'api-connections.json')
    providers.save(other)
    engines = EngineProfileStore(scene.library)
    previous = EngineProfile('a' * 32, 'Existing speech', 'piper',
        str(scene.parent / 'existing-piper.json'), 'b' * 64, False)
    with engines._writer():
        engines._save(engines.snapshot(), (previous,))
    preferences = scene.library / 'existing-selection.txt'
    preferences.write_text('Keep my selected voice and provider.', encoding='utf-8')
    result = scene.prepare()
    profile = engines.snapshot().profile(result['runtime_profile_id'])
    assert profile.engine == 'hymt3-draft' and profile.enabled is True
    assert result['runtime_profile_id'] == result['provider_profile_id']
    assert result['quality'] == 'MACHINE_DRAFT_REQUIRES_REVIEW'
    assert engines.snapshot().profile(previous.id) == previous
    saved = {item.id: item for item in providers.profiles()}
    assert saved[other.id] == other
    assert saved[profile.id].provider == 'hymt3-local-draft'
    assert saved[profile.id].local is True and saved[profile.id].credential_ref is None
    assert saved[profile.id].capabilities == ('translation',)
    manifest = setup.LocalModelManifest.load(result['manifest_path'],
        engine='hymt3-draft', expected_sha256=result['manifest_sha256'])
    rows = assets.expected_files(scene.lock, scene.lock_raw, scene.recipe)
    assets.inventory(scene.target, rows, extra=('runtime.json',))
    assert len(rows) == 56 and len(manifest.files) == 56
    for name, raw in scene.originals.items():
        assert (scene.target / 'originals' / name).read_bytes() == raw
    assert (scene.target / 'models' / assets.MODEL_NAME).read_bytes() == scene.model_bytes
    assert preferences.read_text(encoding='utf-8') == 'Keep my selected voice and provider.'
    assert not list(scene.parent.glob('.hymt3-prepare-*'))
    scene.assert_closed()


def test_real_full_pool_leases_are_sequential_and_input_readers_close_before_publish(scene, monkeypatch):
    held = []
    real_reader, real_publish = assets.verified_reader, setup.publish_directory_no_replace
    @contextmanager
    def reader(path, *args, **kwargs):
        with real_reader(path, *args, **kwargs) as stream:
            held.append(Path(path))
            try:
                yield stream
            finally:
                held.remove(Path(path))
    def publish(stage, target):
        assert not any(path.is_relative_to(stage) for path in held)
        leases = scene.broker.snapshot()['leases']
        assert len(leases) == 1 and leases[0]['operation_id'].startswith('hymt3-setup-')
        return real_publish(stage, target)
    monkeypatch.setattr(assets, 'verified_reader', reader)
    monkeypatch.setattr(setup, 'publish_directory_no_replace', publish)
    scene.prepare()
    downloads = [event for event in scene.events if isinstance(event, tuple) and event[0] == 'download']
    inspections = [event for event in scene.events if isinstance(event, tuple) and event[0] == 'inspect']
    assert len(downloads) == 2 and len(inspections) == 1
    assert downloads[0][1] == downloads[1][1] != inspections[0][1]
    expected_disk = sum(item['bytes'] for item in assets.expected_files(
        scene.lock, scene.lock_raw, scene.recipe).values()) + len(scene.archive) + assets.MAX_SMALL + setup.RESERVE_BYTES
    assert downloads[0][2]['disk_bytes'] == expected_disk
    assert scene.events[-1] == ('application-exit', [])
    assert held == []
    scene.assert_closed()


def test_explicit_prepared_recovery_reuses_actual_pair_without_network(scene):
    first = scene.prepare()
    scene.no_download()
    before = (scene.library / 'api-connections.json').read_bytes()
    second = scene.recover()
    assert second == first
    assert (scene.library / 'api-connections.json').read_bytes() == before
    assert len(EngineProfileStore(scene.library).snapshot().profiles) == 1
    assert len(scene.requests) == 2
    scene.assert_closed()


def test_second_store_failure_retains_first_registration_and_explicit_recovery(scene, monkeypatch):
    primary = OSError('actual second-store failure')
    original = ProfileStore._save_locked
    def fail(self, profile, **kwargs):
        if profile.provider == 'hymt3-local-draft':
            raise primary
        return original(self, profile, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(ProfileStore, '_save_locked', fail)
        with pytest.raises(OSError) as caught:
            scene.prepare()
    assert caught.value is primary
    profile, = EngineProfileStore(scene.library).snapshot().profiles
    assert primary.hymt3_prepared_output == str(scene.target)
    assert primary.hymt3_runtime_profile_id == profile.id
    assert ProfileStore(scene.library / 'api-connections.json').profiles() == ()
    assert (scene.target / 'runtime.json').is_file()
    assert any('Register prepared folder' in note for note in primary.__notes__)
    scene.no_download()
    result = scene.recover()
    assert result['runtime_profile_id'] == profile.id
    assert len(EngineProfileStore(scene.library).snapshot().profiles) == 1
    scene.assert_closed()


def test_second_store_after_commit_error_is_not_false_success_or_destructive_rollback(scene, monkeypatch):
    original, primary = ProfileStore._save_locked, OSError('after connection commit')
    def commit_then_fail(self, profile, **kwargs):
        original(self, profile, **kwargs)
        raise primary
    with monkeypatch.context() as patch:
        patch.setattr(ProfileStore, '_save_locked', commit_then_fail)
        with pytest.raises(OSError) as caught:
            scene.prepare()
    assert caught.value is primary
    engine, = EngineProfileStore(scene.library).snapshot().profiles
    provider, = ProfileStore(scene.library / 'api-connections.json').profiles()
    assert engine.id == provider.id == primary.hymt3_runtime_profile_id
    scene.no_download()
    assert scene.recover()['runtime_profile_id'] == engine.id
    scene.assert_closed()


def test_recovery_refuses_foreign_connection_id_without_overwriting_it(scene, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(ProfileStore, '_save_locked', lambda *args, **kwargs:
                      (_ for _ in ()).throw(OSError('stop before second store')))
        with pytest.raises(OSError):
            scene.prepare()
    engine, = EngineProfileStore(scene.library).snapshot().profiles
    foreign = ProviderProfile(engine.id, 'Another adapter', 'openai-compatible',
                              'https://example.com', 'other', ('llm',))
    store = ProfileStore(scene.library / 'api-connections.json')
    store.save(foreign)
    before = store.path.read_bytes()
    scene.no_download()
    with pytest.raises(ValueError, match='already used'):
        scene.recover()
    assert store.path.read_bytes() == before
    assert store.profiles() == (foreign,)
    assert EngineProfileStore(scene.library).snapshot().profile(engine.id) == engine
    scene.assert_closed()


@pytest.mark.parametrize('changed', ('model', 'runtime', 'notice', 'manifest', 'missing', 'extra'))
def test_prepared_recovery_rejects_changed_complete_inputs_before_pair_save(scene, changed):
    first = scene.prepare()
    store_path = scene.library / 'api-connections.json'
    before = store_path.read_bytes()
    paths = {
        'model': scene.target / 'models' / assets.MODEL_NAME,
        'runtime': scene.target / 'native/llama-server.exe',
        'notice': scene.target / 'originals/hf/base/LICENSE.txt',
        'manifest': scene.target / 'runtime.json',
    }
    if changed == 'missing':
        (scene.target / 'native/llama-server.exe').unlink()
    elif changed == 'extra':
        (scene.target / 'native/unlisted.dll').write_bytes(b'foreign')
    else:
        path = paths[changed]
        raw = path.read_bytes()
        path.write_bytes(bytes((raw[0] ^ 1,)) + raw[1:])
    scene.no_download()
    with pytest.raises((OSError, ValueError)):
        scene.recover()
    assert store_path.read_bytes() == before
    assert EngineProfileStore(scene.library).snapshot().profile(
        first['runtime_profile_id']).manifest_sha256 == first['manifest_sha256']
    scene.assert_closed()


@pytest.mark.parametrize('memory,cpu', ((4 * 1024**3, 2), (9 * 1024**3, 1)))
def test_low_configured_pool_refuses_before_model_io_without_auto_raise(scene, memory, cpu):
    policy = ResourceLimits(memory_bytes=memory, cpu_slots=cpu, disk_bytes=16 * 1024**3,
                            min_free_disk_bytes=0)
    scene.broker.configure(policy)
    before = scene.broker.policy_path.read_bytes()
    with pytest.raises(ResourceUnavailable, match='Tasks and resources'):
        scene.prepare()
    assert scene.broker.policy_path.read_bytes() == before
    assert not scene.requests and not scene.target.exists()
    assert not list(scene.parent.glob('.hymt3-prepare-*'))
    scene.assert_closed()


@pytest.mark.parametrize('consent', (False, 1, None))
def test_consent_is_explicit_and_precedes_installation_or_network(scene, monkeypatch, consent):
    def forbidden():
        raise AssertionError('Consent must precede installed admission.')
    monkeypatch.setattr(runtime, 'installed_origin', forbidden)
    with pytest.raises(ValueError, match='accept the licences'):
        scene.prepare(accept_licenses=consent)
    assert not scene.requests and not scene.target.exists()
    scene.assert_closed()


@pytest.mark.parametrize('kind', ('library', 'application', 'existing', 'traversal', 'relative'))
def test_new_target_is_external_canonical_and_never_replaces_existing_files(scene, kind):
    if kind == 'library':
        target = scene.library / 'model'
    elif kind == 'application':
        target = scene.application / 'model'
    elif kind == 'existing':
        scene.target.mkdir()
        (scene.target / 'keep.txt').write_bytes(b'foreign original')
        target = scene.target
    elif kind == 'traversal':
        target = scene.parent / '..' / 'other'
    else:
        target = Path('relative-model')
    with pytest.raises((ValueError, FileExistsError)):
        setup.prepare(target, **scene.arguments())
    if kind == 'existing':
        assert (scene.target / 'keep.txt').read_bytes() == b'foreign original'
    assert not scene.requests
    scene.assert_closed()


def test_stop_retains_actual_partial_folder_and_closes_every_owned_lease(scene):
    stop = [False]
    def progress(done, total, message):
        assert type(done) is int and type(total) is int and 0 <= done <= total
        stop[0] = True
    with pytest.raises(InterruptedError) as caught:
        scene.prepare(cancelled=lambda: stop[0], progress=progress)
    stage = Path(caught.value.hymt3_retained_stage)
    assert stage.is_dir() and stage.parent == scene.parent
    assert (stage / 'runtime-download.zip').is_file()
    assert not scene.target.exists()
    assert EngineProfileStore(scene.library).snapshot().profiles == ()
    assert not (scene.library / 'api-connections.json').exists()
    scene.assert_closed()


@pytest.mark.parametrize('moment', ('headers', 'eof', 'close'))
def test_actual_guard_refuses_late_final_header_eof_or_close(scene, monkeypatch, moment):
    clock = [0.0]
    monkeypatch.setattr(setup, 'monotonic', lambda: clock[0])
    guard = scene.guard()
    raw = b'bounded data'
    def read(value):
        if moment == 'eof' and not value:
            clock[0] = setup.TOTAL_SECONDS
    def close():
        if moment == 'close':
            clock[0] = setup.TOTAL_SECONDS
    response = Response(raw, on_read=read, on_close=close)
    def opening(request, *, timeout):
        if moment == 'headers':
            clock[0] = setup.TOTAL_SECONDS
        return response
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=opening))
    target = scene.parent / 'download.bin'
    with pytest.raises(TimeoutError, match='four-hour'):
        setup._download(row(raw, url=response.url), target, guard,
                        progress=lambda *args: None, base=0, total=len(raw))
    assert response.close_calls == 1
    assert setup.TOTAL_SECONDS == 14400 and setup.HTTP_SECONDS == 30
    assert scene.broker.snapshot()['leases'] == []


@pytest.mark.parametrize('mode', ('write', 'flush', 'fsync'))
def test_download_first_write_error_survives_writer_and_https_close(scene, monkeypatch, mode):
    primary, writer_later, response_later = OSError(mode + '-first'), OSError('writer-close'), OSError('https-close')
    raw = b'finite exact bytes'
    response = Response(raw, close_error=response_later)
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    target = scene.parent / 'write.bin'
    original_open = Path.open
    closed = []
    class Writer:
        def __init__(self, stream):
            self.stream = stream
        def write(self, value):
            if mode == 'write':
                raise primary
            return self.stream.write(value)
        def flush(self):
            if mode == 'flush':
                raise primary
            return self.stream.flush()
        def fileno(self):
            return self.stream.fileno()
        def close(self):
            self.stream.close()
            closed.append(True)
            raise writer_later
    def opening(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        return Writer(stream) if path == target and args == ('xb',) else stream
    monkeypatch.setattr(Path, 'open', opening)
    if mode == 'fsync':
        monkeypatch.setattr(setup.os, 'fsync', lambda fd: (_ for _ in ()).throw(primary))
    with pytest.raises(OSError) as caught:
        setup._download(row(raw, url=response.url), target,
            SimpleNamespace(remaining=lambda: 1),
            progress=lambda *args: None, base=0, total=len(raw), check=lambda: False)
    assert caught.value is primary
    assert closed == [True] and response.close_calls == 1
    assert any('writer close' in note for note in primary.__notes__)
    assert any('HTTPS response close' in note for note in primary.__notes__)


def test_download_read_error_retains_partial_bytes_and_first_error(scene, monkeypatch):
    primary, later = OSError('read-first'), OSError('response-close')
    raw = b'123456789'
    response = Response(raw, chunk=3, read_error=primary, close_error=later)
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    target = scene.parent / 'partial.bin'
    guard = SimpleNamespace(remaining=lambda: 1)
    with pytest.raises(OSError) as caught:
        setup._download(row(raw, url=response.url), target, guard,
                        progress=lambda *args: None, base=0, total=len(raw), check=lambda: False)
    assert caught.value is primary
    assert target.read_bytes() == b'123' and response.close_calls == 1
    assert any('HTTPS response close' in note for note in primary.__notes__)


def test_download_rejects_cap_plus_one_without_publishing_bad_bytes(scene, monkeypatch):
    expected = b'12345'
    response = Response(expected + b'X', length=False, chunk=2)
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    target = scene.parent / 'over.bin'
    with pytest.raises(ValueError, match='exceeded'):
        setup._download(row(expected, url=response.url), target,
            SimpleNamespace(remaining=lambda: 1), progress=lambda *args: None,
            base=0, total=len(expected), check=lambda: False)
    assert response.offset == len(expected) + 1
    assert target.read_bytes() == expected[:4]
    assert response.close_calls == 1


@pytest.mark.parametrize('url', (
    'http://huggingface.co/fixed', 'https://example.com/fixed',
    'https://user@huggingface.co/fixed', 'https://huggingface.co/fixed#fragment',
    'https://huggingface.co:444/fixed', 'https://huggingface.co/a\\b',
    'https://huggingface.co/a b', '//huggingface.co/fixed',
))
def test_fixed_transport_refuses_unreviewed_redirect_authorities(url):
    with pytest.raises(ValueError):
        setup._url(url)
    with pytest.raises(ValueError):
        setup._Redirects().redirect_request(None, None, 302, '', {}, url)


@pytest.mark.parametrize('bad', ('duplicate', 'encoded', 'length', 'partial', 'ambiguous'))
def test_fixed_download_headers_cannot_relax_exact_body_identity(bad):
    response = Response(b'abc')
    if bad == 'duplicate':
        response.headers['Content-Length'] = '3'
    elif bad == 'encoded':
        response.headers['Content-Encoding'] = 'gzip'
    elif bad == 'length':
        response.headers.replace_header('Content-Length', '4')
    elif bad == 'partial':
        response.status = 206
    else:
        response.headers['Transfer-Encoding'] = 'chunked'
    with pytest.raises(ValueError):
        setup._headers(response, row(b'abc'))


@pytest.mark.parametrize('mutation', ('extra', 'missing', 'duplicate', 'casefold', 'symlink', 'size', 'crc'))
def test_runtime_zip_requires_complete_flat_regular_crc_checked_inventory(scene, mutation):
    raw = make_zip(scene.native_files, mutation=mutation)
    archive = scene.parent / 'bad.zip'
    archive.write_bytes(raw)
    destination = scene.parent / 'unpack'
    destination.mkdir()
    lock = deepcopy(scene.lock)
    lock['runtime']['archive'].update(row(raw))
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        setup._unpack(archive, destination, lock, lambda: False)
    assert archive.read_bytes() == raw
    assert scene.native_starts == 0


def test_changed_bundled_notice_refuses_before_download_or_registration(scene):
    notice = scene.data / 'originals/hf/base/LICENSE.txt'
    raw = notice.read_bytes()
    notice.write_bytes(raw[:-1] + bytes((raw[-1] ^ 1,)))
    with pytest.raises(ValueError, match='digest'):
        scene.prepare()
    assert not scene.requests and not scene.target.exists()
    assert not list(scene.parent.glob('.hymt3-prepare-*'))
    assert EngineProfileStore(scene.library).snapshot().profiles == ()
    scene.assert_closed()


def test_real_release_failure_after_publication_is_explicitly_recoverable(scene, monkeypatch):
    real_release, primary = ResourceLease.release, ResourceStateError('release-after-close')
    hits = []
    def release(lease):
        real_release(lease)
        if lease.operation_id.startswith('hymt3-setup-'):
            hits.append(lease.id)
            raise primary
    with monkeypatch.context() as patch:
        patch.setattr(ResourceLease, 'release', release)
        with pytest.raises(ResourceStateError) as caught:
            scene.prepare()
    assert caught.value is primary and len(hits) == 1
    assert primary.hymt3_prepared_output == str(scene.target)
    assert (scene.target / 'runtime.json').is_file()
    assert EngineProfileStore(scene.library).snapshot().profiles == ()
    scene.assert_closed()
    scene.no_download()
    assert scene.recover()['quality'] == 'MACHINE_DRAFT_REQUIRES_REVIEW'
    scene.assert_closed()


def test_original_download_failure_survives_actual_broker_release_failure(scene, monkeypatch):
    primary, later = OSError('download-first'), ResourceStateError('release-later')
    real_release = ResourceLease.release
    def release(lease):
        real_release(lease)
        if lease.operation_id.startswith('hymt3-setup-'):
            raise later
    def fail(*args, **kwargs):
        raise primary
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=fail))
    monkeypatch.setattr(ResourceLease, 'release', release)
    with pytest.raises(OSError) as caught:
        scene.prepare()
    assert caught.value is primary
    assert any('reservation close' in note.lower() for note in primary.__notes__)
    assert Path(primary.hymt3_retained_stage).is_dir()
    assert not scene.target.exists()
    scene.assert_closed()


@pytest.mark.parametrize('replaced', ('parent', 'library', 'application'))
def test_captured_directory_replacement_refuses_followup_work(scene, monkeypatch, replaced):
    monkeypatch.setattr(setup, 'monotonic', lambda: 0)
    guard = scene.guard()
    original = getattr(scene, replaced)
    moved = original.with_name(original.name + '-owned-original')
    original.rename(moved)
    original.mkdir()
    with pytest.raises(ValueError, match='replaced'):
        guard()
    assert moved.is_dir() and original.is_dir()
    assert not scene.requests


def test_final_connection_warning_retains_visible_pair_but_never_returns_success(scene, monkeypatch):
    original = ProfileStore._save_locked
    def warned(self, profile, **kwargs):
        result = original(self, profile, **kwargs)
        self.warning = 'The directory synchronization did not complete.'
        return result
    with monkeypatch.context() as patch:
        patch.setattr(ProfileStore, '_save_locked', warned)
        with pytest.raises(OSError, match='synchronization') as caught:
            scene.prepare()
    engine, = EngineProfileStore(scene.library).snapshot().profiles
    provider, = ProfileStore(scene.library / 'api-connections.json').profiles()
    assert engine.id == provider.id == caught.value.hymt3_runtime_profile_id
    scene.assert_closed()
    scene.no_download()
    assert scene.recover()['runtime_profile_id'] == engine.id


def test_no_replace_publication_keeps_foreign_target_and_retains_owned_stage(scene, monkeypatch):
    original = setup.publish_directory_no_replace
    def race(stage, target):
        target.mkdir()
        (target / 'foreign.txt').write_bytes(b'keep this exact original')
        return original(stage, target)
    monkeypatch.setattr(setup, 'publish_directory_no_replace', race)
    with pytest.raises(FileExistsError) as caught:
        scene.prepare()
    assert (scene.target / 'foreign.txt').read_bytes() == b'keep this exact original'
    assert not (scene.target / 'runtime.json').exists()
    stage = Path(caught.value.hymt3_retained_stage)
    assert (stage / 'runtime.json').is_file()
    assert EngineProfileStore(scene.library).snapshot().profiles == ()
    scene.assert_closed()


def test_late_application_close_failure_retains_exact_pair_and_recovery_path(scene, monkeypatch):
    original, primary = setup.application_lease, OSError('application-close-later')
    @contextmanager
    def fail_close(*, prefix):
        with original(prefix=prefix):
            yield
        raise primary
    with monkeypatch.context() as patch:
        patch.setattr(setup, 'application_lease', fail_close)
        with pytest.raises(OSError) as caught:
            scene.prepare()
    assert caught.value is primary
    engine, = EngineProfileStore(scene.library).snapshot().profiles
    provider, = ProfileStore(scene.library / 'api-connections.json').profiles()
    assert engine.id == provider.id == primary.hymt3_runtime_profile_id
    assert primary.hymt3_prepared_output == str(scene.target)
    scene.assert_closed()
    scene.no_download()
    assert scene.recover()['runtime_profile_id'] == engine.id


def _reservation_policy_fixture(tmp_path):
    library = tmp_path / 'reservation-library'
    library.mkdir()
    broker = ResourceBroker.for_app(library, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES, disk_bytes=16 * 1024**3,
        min_free_disk_bytes=0))
    return library, broker


def test_reservation_uses_one_fresh_actual_policy_read_for_each_checkpoint(tmp_path, monkeypatch):
    library, broker = _reservation_policy_fixture(tmp_path)
    cancellations = []

    def cancelled():
        cancellations.append(None)
        return False

    with assets.reservation(library, cancelled=cancelled) as (check, receipt):
        original, reads = ResourceBroker.limits.fget, []

        def observed(current):
            value = original(current)
            reads.append((current.policy_path, value))
            return value

        with monkeypatch.context() as patch:
            patch.setattr(ResourceBroker, 'limits', property(observed))
            for _ in range(2):
                reads.clear()
                before = len(cancellations)
                assert check() is False
                assert len(cancellations) == before + 1
                assert len(reads) == 1
                assert reads[0][0] == broker.policy_path
                assert reads[0][1].memory_bytes == receipt['request']['memory_bytes']
                assert reads[0][1].cpu_slots >= assets.CPU_SLOTS
        assert len(broker.snapshot()['leases']) == 1
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('change', ('memory', 'cpu', 'malformed'))
def test_reservation_reloads_changed_complete_policy_before_further_work(tmp_path, change):
    from dataclasses import replace
    from carr_library.operations._state import atomic_json
    library, broker = _reservation_policy_fixture(tmp_path)
    original = broker.limits
    saved = {'schema': 'carr-resource-policy/1', 'limits': original.to_dict()}
    with assets.reservation(library) as (check, receipt):
        assert check() is False
        try:
            if change == 'memory':
                # A real allowed policy increase no longer matches the exact
                # full configured pool already retained by this reservation.
                broker.configure(replace(original, memory_bytes=original.memory_bytes + 1024))
            else:
                # Simulate a complete external policy publication; do not
                # patch the reader or weaken the real snapshot/lease paths.
                limits = replace(original, cpu_slots=1).to_dict() if change == 'cpu' else True
                atomic_json(broker.policy_path, {'schema': 'carr-resource-policy/1', 'limits': limits},
                            replace=True)
            error = ResourceStateError if change == 'malformed' else ResourceUnavailable
            with pytest.raises(error):
                check()
        finally:
            atomic_json(broker.policy_path, saved, replace=True)
        assert check() is False
        assert len(broker.snapshot()['leases']) == 1
    assert broker.snapshot()['leases'] == []


def test_reservation_stop_allowance_still_rechecks_retained_policy(tmp_path, monkeypatch):
    from dataclasses import replace
    library, broker = _reservation_policy_fixture(tmp_path)
    saved = broker.limits
    stopped, checkpoints, reads = [False], [], []
    original_checkpoint, original_limits = ResourceLease.checkpoint, ResourceBroker.limits.fget

    def checkpoint(lease):
        checkpoints.append(lease)
        return original_checkpoint(lease)

    def limits(current):
        value = original_limits(current)
        reads.append(value)
        return value

    monkeypatch.setattr(ResourceLease, 'checkpoint', checkpoint)
    with assets.reservation(library, cancelled=lambda: stopped[0]) as (check, receipt):
        with monkeypatch.context() as patch:
            patch.setattr(ResourceBroker, 'limits', property(limits))
            stopped[0] = True
            checkpoints.clear()
            reads.clear()
            with pytest.raises(assets.ResourceCancelled):
                check()
            assert len(checkpoints) == 1 and reads == []
            assert checkpoints[0]._lock.held
            checkpoints.clear()
            assert check(allow_stopped=True) is False
            assert len(checkpoints) == 1 and len(reads) == 1
            assert checkpoints[0]._lock.held
        try:
            broker.configure(replace(saved, memory_bytes=saved.memory_bytes + 1024))
            with pytest.raises(ResourceUnavailable):
                check(allow_stopped=True)
        finally:
            broker.configure(saved)
        assert len(broker.snapshot()['leases']) == 1
    assert broker.snapshot()['leases'] == []


def test_reservation_allow_stopped_never_swallows_actual_lease_deadline(tmp_path, monkeypatch):
    from carr_library.operations.models import ResourceTimeout
    library, broker = _reservation_policy_fixture(tmp_path)
    original, leases = ResourceLease.checkpoint, []

    def checkpoint(lease):
        leases.append(lease)
        return original(lease)

    monkeypatch.setattr(ResourceLease, 'checkpoint', checkpoint)
    with assets.reservation(library) as (check, receipt):
        lease = leases[-1]
        started = lease._started
        lease._started -= assets.TOTAL_SECONDS + 1
        try:
            with pytest.raises(ResourceTimeout):
                check(allow_stopped=True)
            assert lease._lock.held
        finally:
            lease._started = started
        assert check() is False
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('changed', ('record', 'request'))
def test_reservation_identity_refusal_precedes_later_policy_io(tmp_path, monkeypatch, changed):
    from dataclasses import replace
    library, broker = _reservation_policy_fixture(tmp_path)
    original_checkpoint, leases = ResourceLease.checkpoint, []

    def checkpoint(lease):
        leases.append(lease)
        return original_checkpoint(lease)

    monkeypatch.setattr(ResourceLease, 'checkpoint', checkpoint)
    with assets.reservation(library) as (check, receipt):
        lease = leases[-1]
        record, request = deepcopy(lease.record), lease.request
        if changed == 'record':
            lease.record['operation_id'] += '-changed'
        else:
            lease.request = replace(request, cpu_slots=1)
        reads = []

        def forbidden(current):
            reads.append(current)
            raise OSError('A later policy read must not replace the earlier identity refusal.')

        try:
            with monkeypatch.context() as patch:
                patch.setattr(ResourceBroker, 'limits', property(forbidden))
                with pytest.raises(ResourceUnavailable, match='reservation or policy changed'):
                    check()
                assert reads == []
                assert lease._lock.held
        finally:
            lease.record.clear()
            lease.record.update(record)
            lease.request = request
        assert check() is False
    assert broker.snapshot()['leases'] == []
