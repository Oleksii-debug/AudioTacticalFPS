"""Real owned Python/TCP lifecycle with explicitly synthetic inference modules.

These cases qualify setup, identity, isolation, cleanup and durable application
resume. They do not execute neural weights or upgrade the known quality FAIL.
"""
from dataclasses import replace
import hashlib
import http.client
import io
import json
from pathlib import Path
import shutil
import socket
import stat
import sys
import threading
import time
from types import SimpleNamespace
import zipfile

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import translation_setup as setup
from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.audio.jobs import atomic_json
from carr_library.audio.model_manifest import LocalModelManifest, digest_file
from carr_library.operations import ResourceBroker, ResourceUnavailable
from carr_library.providers import ProviderError


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture
def installed(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    broker = ResourceBroker.for_app(app.root)
    broker.configure(replace(broker.limits, memory_bytes=8 * setup.GIB))
    model_root = tmp_path / 'owner-model'
    (model_root / 'model').mkdir(parents=True)
    (model_root / 'wheels').mkdir()
    model_bytes = b'Only a synthetic lifecycle fixture; not neural weights.'
    model_files = tuple((name, len(model_bytes), digest(model_bytes))
                        for name in ('model.bin', 'spiece.model', 'config.json', 'shared_vocabulary.json', 'README.md'))
    for name, _, _ in model_files:
        (model_root / 'model' / name).write_bytes(model_bytes)
    entered = tmp_path / 'entered-synthetic-inference'
    modules = {
        'ctranslate2.py': '''__version__ = '4.9.1'
from types import SimpleNamespace
import time
from pathlib import Path
class Translator:
    def __init__(self, path, **options):
        assert options['device'] == 'cpu' and options['compute_type'] == 'int8'
    def translate_batch(self, rows, **options):
        if 'SLOW' in rows[0]:
            Path(%r).write_text('entered', encoding='utf-8')
            time.sleep(30)
        return [SimpleNamespace(hypotheses=[['synthetic-result', '</s>']])]
''' % str(entered),
        'sentencepiece.py': '''__version__ = '0.2.3'
class SentencePieceProcessor:
    def __init__(self, **options): pass
    def unk_id(self): return 0
    def piece_to_id(self, value): return 1
    def encode(self, value, **options): return value.split()
    def decode(self, value): return ' '.join(value)
''',
    }
    wheel_name = 'synthetic_lifecycle-1-py3-none-any.whl'
    wheel_path = model_root / 'wheels' / wheel_name
    with zipfile.ZipFile(wheel_path, 'w') as archive:
        for name, body in modules.items():
            archive.writestr(name, body)
    key = setup.wheel_key()
    monkeypatch.setattr(setup, 'MODEL_FILES', model_files)
    monkeypatch.setattr(setup, 'WHEELS', {key: ((wheel_name, wheel_path.stat().st_size,
                        digest_file(wheel_path), 'https://files.pythonhosted.org/synthetic-lifecycle.whl'),)})
    setup.wheel_inventory(wheel_path, extract=model_root / 'site')
    for target, source in setup.PRODUCT_FILES.items():
        (model_root / target).write_bytes((Path(setup.__file__).parent / source).read_bytes())
    files = {path.relative_to(model_root).as_posix(): digest_file(path)
             for path in model_root.rglob('*') if path.is_file()}
    atomic_json(model_root / 'manifest.json', {
        'schema_version': 1, 'engine': setup.ENGINE, 'model_id': setup.MODEL_REPOSITORY,
        'revision': setup.MODEL_REVISION, 'license': 'Apache-2.0',
        'license_accepted': True, 'trusted_weights': True, 'personal_noncommercial': False,
        'files': files, 'settings': {'port': free_port(), 'wheel_profile': key,
            'interpreter': str(setup.interpreter_path()), 'interpreter_sha256': digest_file(setup.interpreter_path()),
            'worker_interpreter': str(setup.worker_interpreter_path()),
            'worker_interpreter_sha256': digest_file(setup.worker_interpreter_path()),
            'protocol': 'carr-managed-translator/1'}})
    manager = ManagedTranslation(app.root)
    profile = manager.register(model_root / 'manifest.json')
    yield SimpleNamespace(app=app, root=model_root, manager=manager, profile=profile,
                          manifest=LocalModelManifest.load(model_root / 'manifest.json'), entered=entered)
    manager.stop()
    assert ResourceBroker.for_app(app.root).snapshot()['leases'] == []



def _application_layout(tmp_path, monkeypatch, *, checkout=False):
    """Synthetic interpreter paths only; no installed/native-runtime claim."""
    bundle = tmp_path / 'application'
    environment = bundle / '.venv'
    runtime = bundle / 'runtime'
    runtime.mkdir(parents=True)
    environment.mkdir()
    marker = runtime / 'layout-fixture.txt'
    marker.write_bytes(b'Synthetic application layout, not a Python runtime.')
    atomic_json(bundle / 'bundle-manifest.json', {
        'schema': 1, 'target': 'Windows x64 / CPython 3.11',
        'bundled_native_runtime': False,
        'files': {'runtime/layout-fixture.txt': digest(marker.read_bytes())}})
    product = tmp_path / 'checkout' / 'src' if checkout else environment / 'Lib' / 'site-packages'
    module = product / 'carr_library' / 'assistant' / 'translation_setup.py'
    module.parent.mkdir(parents=True)
    module.write_text('# Synthetic package location only.\n', encoding='utf-8')
    monkeypatch.setattr(sys, 'prefix', str(environment))
    monkeypatch.setattr(sys, 'base_prefix', str(runtime))
    monkeypatch.setattr(setup, '__file__', str(module))
    return SimpleNamespace(bundle=bundle, environment=environment, product=product)


@pytest.mark.parametrize('placement', ['bundle', 'environment', 'source-with-bundle', 'source', 'library'])
def test_setup_refuses_program_and_library_overlap_before_download(tmp_path, monkeypatch, placement):
    approved = setup.plan()
    library = tmp_path / 'library'
    library.mkdir()
    layout = _application_layout(tmp_path, monkeypatch,
                                 checkout=placement in ('source-with-bundle', 'source'))
    if placement == 'source':
        # Genuine discovery sees no enclosing bundle in source mode. Retain the
        # pre-existing source boundary instead of widening it to the checkout.
        plain_python = tmp_path / 'unbundled-python'
        plain_python.mkdir()
        monkeypatch.setattr(sys, 'prefix', str(plain_python))
        monkeypatch.setattr(sys, 'base_prefix', str(plain_python))
    parents = {'bundle': layout.bundle, 'environment': layout.environment,
               'source-with-bundle': layout.product, 'source': layout.product, 'library': library}
    destination = parents[placement] / 'new-owner-runtime'
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('download before path admission'))
    monkeypatch.setattr(setup.os, 'add_dll_directory',
                        lambda *a, **k: pytest.fail('path admission must not activate DLLs'), raising=False)
    with pytest.raises(ValueError, match='outside the library and application'):
        setup.install(library, destination, approved, approved=True)
    assert not destination.exists()
    assert not list(destination.parent.glob('.translation-*'))
    assert not (library / 'runtime' / 'resources').exists()


def test_setup_rejects_invalid_discovered_bundle_before_download(tmp_path, monkeypatch):
    approved = setup.plan()
    library = tmp_path / 'library'
    library.mkdir()
    layout = _application_layout(tmp_path, monkeypatch)
    manifest = layout.bundle / 'bundle-manifest.json'
    invalid = json.loads(manifest.read_text(encoding='utf-8'))
    invalid['bundled_native_runtime'] = True
    atomic_json(manifest, invalid)
    destination = tmp_path / 'external-owner-runtime'
    monkeypatch.setattr(setup, '_download', lambda *a, **k: pytest.fail('download before bundle admission'))
    monkeypatch.setattr(setup.os, 'add_dll_directory',
                        lambda *a, **k: pytest.fail('path admission must not activate DLLs'), raising=False)
    with pytest.raises(ValueError, match='declared native runtime supplement is missing'):
        setup.install(library, destination, approved, approved=True)
    assert not destination.exists()
    assert not list(tmp_path.glob('.translation-*'))
    assert not (library / 'runtime' / 'resources').exists()


def test_owned_server_starts_health_checks_and_releases_actual_port_and_resources(installed):
    current = installed
    before = current.manager.providers.profiles()
    result = current.manager.start(current.profile.id)
    process = current.manager._process
    assert result['status'] == 'running' and process.poll() is None
    assert current.manager.health() == result
    assert current.manager.start(current.profile.id) == result
    assert current.manager._process is process
    lease = ResourceBroker.for_app(current.app.root).snapshot()['leases']
    assert len(lease) == 1
    assert lease[0]['request']['devices'] == ['tcp:127.0.0.1:' + str(current.manifest.settings['port'])]
    current.manager.stop()
    assert process.poll() is not None and current.manager.providers.profiles() == before
    with socket.socket() as sock:
        assert sock.connect_ex(('127.0.0.1', current.manifest.settings['port'])) != 0
    with pytest.raises(ValueError, match='stopped'):
        current.manager.health()



@pytest.mark.parametrize('policy_gib', [4, 6, 8])
def test_runtime_reserves_six_gib_without_raising_the_saved_policy(installed, monkeypatch, policy_gib):
    import carr_library.assistant.translation_runtime as runtime
    current = installed
    broker = ResourceBroker.for_app(current.app.root)
    broker.configure(replace(broker.limits, memory_bytes=policy_gib * setup.GIB))
    saved_policy = broker.policy_path.read_bytes()
    assert setup.plan()['memory_allowance_bytes'] == 6 * setup.GIB
    if policy_gib == 4:
        monkeypatch.setattr(runtime, 'start_owned_process',
                            lambda *a, **k: pytest.fail('An insufficient policy must refuse before process creation'))
        with pytest.raises(ResourceUnavailable, match='memory_bytes'):
            current.manager.start(current.profile.id)
        assert not current.manager.running and current.manager._process is None
    else:
        result = current.manager.start(current.profile.id)
        process = current.manager._process
        try:
            assert result['status'] == 'running' and process.poll() is None
            leases = broker.snapshot()['leases']
            assert len(leases) == 1
            assert leases[0]['request']['memory_bytes'] == 6 * setup.GIB
        finally:
            current.manager.stop()
        assert process.poll() is not None
    assert broker.snapshot()['leases'] == []
    assert broker.policy_path.read_bytes() == saved_policy


def test_owned_worker_pid_is_the_verified_base_interpreter_even_from_a_venv(installed, monkeypatch):
    import carr_library.assistant.translation_runtime as runtime
    original = runtime.start_owned_process
    launches = []
    def capture(arguments, **options):
        launches.append(arguments)
        return original(arguments, **options)
    monkeypatch.setattr(runtime, 'start_owned_process', capture)
    result = installed.manager.start(installed.profile.id)
    assert result['status'] == 'running'
    assert len(launches) == 1
    assert launches[0][:4] == [str(setup.worker_interpreter_path()), '-I', '-S', '-B']
    assert installed.manager._process.pid == installed.manager._identity['pid']
    if sys.platform == 'win32' and sys.prefix != sys.base_prefix:
        assert setup.worker_interpreter_path() != setup.interpreter_path()


@pytest.mark.parametrize('field', ['worker_interpreter', 'worker_interpreter_sha256'])
def test_resealed_base_interpreter_binding_cannot_choose_another_process(installed, monkeypatch, field):
    path = installed.root / 'manifest.json'
    value = json.loads(path.read_text(encoding='utf-8'))
    value['settings'][field] = str(installed.root / 'unreviewed-python.exe') if field == 'worker_interpreter' else '0' * 64
    atomic_json(path, value)
    import carr_library.assistant.translation_runtime as runtime
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('changed interpreter must not run'))
    with pytest.raises(ValueError, match='another Python installation'):
        installed.manager.register(path)


def test_restart_preserves_original_profile_approval_receipts_and_completed_no_replay(installed):
    current = installed
    current.manager.start(current.profile.id)
    selected = provider_profile(current.profile, current.manifest)
    service = TranslationService(current.app.root)
    assert service.list() == ()
    service.refresh_languages(selected, approval=language_approval(selected))
    text = 'First exact paragraph.\n\nSecond exact paragraph.'
    approval = translation_approval(selected, text, 'en', 'uk', 0)
    identity = service.submit(selected, text, 'en', 'uk', approval=approval)
    original_approval = service.jobs.load(identity)['approval']
    stop = threading.Event()
    first = service.resume(identity, cancelled=stop.is_set, progress=lambda *_: stop.set())
    assert first['status'] == 'paused'
    accepted = service.jobs.load(identity)['receipts']
    assert len(accepted) == 1
    current.manager.stop()
    replacement = ManagedTranslation(current.app.root)
    try:
        same = replacement.profiles()[0]
        assert same.id == current.profile.id
        replacement.start(same.id)
        service = TranslationService(current.app.root)
        assert service.resume(identity)['status'] == 'complete'
        job = service.jobs.load(identity)
        assert job['approval'] == original_approval and job['receipts'][:1] == accepted
        assert job['source_text'] == text
        ledger = service.gateway.ledger.report(identity)
        assert len(ledger) == 2 and all(item['state'] == 'complete' for item in ledger)
        replacement.health()
        assert service.resume(identity)['status'] == 'complete'
        assert service.gateway.ledger.report(identity) == ledger
        assert replacement.providers.profiles()[0].fingerprint == selected.fingerprint
    finally:
        replacement.stop()


def test_stop_during_owned_inference_is_bounded_and_keeps_uncertain_no_replay(installed):
    current = installed
    current.manager.start(current.profile.id)
    selected = provider_profile(current.profile, current.manifest)
    service = TranslationService(current.app.root)
    service.refresh_languages(selected, approval=language_approval(selected))
    text = 'SLOW synthetic native-inference stand-in.'
    identity = service.submit(selected, text, 'en', 'uk', approval=translation_approval(selected, text, 'en', 'uk', 0))
    errors = []
    def run():
        try:
            service.resume(identity)
        except Exception as exc:
            errors.append(exc)
    thread = threading.Thread(target=run)
    thread.start()
    deadline = time.monotonic() + 5
    while not current.entered.exists() and time.monotonic() < deadline:
        time.sleep(.02)
    assert current.entered.read_text() == 'entered'
    started = time.monotonic()
    current.manager.stop()
    thread.join(5)
    assert not thread.is_alive() and time.monotonic() - started < 5 and len(errors) == 1
    pending = service.jobs.load(identity)
    assert pending['status'] == 'attention' and pending['pending'] is not None and not pending['receipts']
    before = service.gateway.ledger.report(identity)
    current.manager.start(current.profile.id)
    with pytest.raises(ProviderError, match='not retried'):
        service.resume(identity)
    assert service.gateway.ledger.report(identity) == before


def test_occupied_real_port_never_attaches_to_foreign_listener(installed):
    current = installed
    with socket.socket() as blocker:
        blocker.bind(('127.0.0.1', current.manifest.settings['port']))
        blocker.listen(1)
        with pytest.raises(RuntimeError, match='owned startup identity|could not start'):
            current.manager.start(current.profile.id)
        assert blocker.fileno() >= 0 and not current.manager.running
    assert ResourceBroker.for_app(current.app.root).snapshot()['leases'] == []


@pytest.mark.parametrize('relative', ['model/model.bin', 'site/ctranslate2.py', 'worker.py', 'madlad_core.py',
                                      'native_runtime.py', 'native_file_metadata.py'])
def test_changed_runtime_fails_before_process_creation(installed, monkeypatch, relative):
    path = installed.root / relative
    path.write_bytes(path.read_bytes() + b'changed')
    import carr_library.assistant.translation_runtime as runtime
    monkeypatch.setattr(runtime, 'start_owned_process', lambda *a, **k: pytest.fail('changed code must not run'))
    with pytest.raises(ValueError):
        installed.manager.start(installed.profile.id)


def test_manifest_cannot_redeclare_unreviewed_site_bytes_as_trusted(installed):
    path = installed.root / 'site/ctranslate2.py'
    path.write_bytes(path.read_bytes() + b'\nUNREVIEWED=True\n')
    manifest_path = installed.root / 'manifest.json'
    value = json.loads(manifest_path.read_text())
    value['files']['site/ctranslate2.py'] = digest_file(path)
    atomic_json(manifest_path, value)
    with pytest.raises(ValueError, match='wheel contents'):
        installed.manager.register(manifest_path)


def test_changed_provider_is_not_overwritten_or_used_by_start(installed):
    current = installed.manager.providers.profiles()[0]
    changed = replace(current, endpoint='http://127.0.0.1:54999')
    installed.manager.providers.save(changed)
    with pytest.raises(ValueError, match='connection changed'):
        installed.manager.start(installed.profile.id)
    assert installed.manager.providers.profiles()[0] == changed and not installed.manager.running


def test_second_runtime_registration_keeps_both_profiles_and_exact_re_registration(installed):
    first = installed.profile
    original_connection = installed.manager.providers.profiles()[0]
    second_root = installed.root.with_name('second-reviewed-runtime')
    shutil.copytree(installed.root, second_root)
    second = installed.manager.register(second_root / 'manifest.json')
    assert second.id != first.id and second.name != first.name
    assert installed.manager.engines.snapshot().profile(first.id) == first
    assert original_connection in installed.manager.providers.profiles()
    assert installed.manager.register(second_root / 'manifest.json') == second
    assert installed.manager.register(installed.root / 'manifest.json') == first
    assert len(installed.manager.providers.profiles()) == 2
    installed.manager.start(second.id)
    assert installed.manager.health()['profile_id'] == second.id


@pytest.mark.parametrize('layout', ['ordinary', 'installed'])
def test_explicit_setup_publishes_complete_pinned_runtime_and_registers_it(installed, monkeypatch, layout):
    if layout == 'installed':
        _application_layout(installed.root.parent, monkeypatch)
    # The download transport supplies only the existing synthetic fixture's
    # exact pinned bytes. Publication, wheel admission and registration are real.
    observed = []
    def download(record, destination, *, cancelled, progress):
        assert not cancelled()
        raw = (installed.root / record['path']).read_bytes()
        assert len(raw) == record['bytes'] and digest(raw) == record['sha256']
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as stream:
            stream.write(raw)
        observed.append(record['path'])
        progress(record['path'], len(raw), len(raw))
    monkeypatch.setattr(setup, '_download', download)
    destination = installed.root.with_name('downloaded-runtime')
    approved = setup.plan(free_port())
    profile = installed.manager.setup(destination, approved, approved=True)
    assert observed == [item['path'] for item in approved['files']]
    assert not list(destination.parent.glob('.translation-*'))
    manifest = LocalModelManifest.load(destination / 'manifest.json')
    assert manifest.verify(require_complete=True, require_unlinked=True)['files'] == len(manifest.files)
    assert setup.review_parameters(manifest)['port'] == approved['port']
    installed.manager.start(profile.id)
    assert installed.manager.health()['profile_id'] == profile.id


def test_close_during_startup_never_blocks_the_caller_and_cleans_owned_process(installed, monkeypatch):
    import carr_library.assistant.translation_runtime as runtime
    original = runtime.start_owned_process
    entered, release = threading.Event(), threading.Event()
    processes, errors = [], []
    def held(*args, **kwargs):
        process = original(*args, **kwargs)
        processes.append(process)
        entered.set()
        assert release.wait(5)
        return process
    monkeypatch.setattr(runtime, 'start_owned_process', held)
    def start():
        try:
            installed.manager.start(installed.profile.id)
        except Exception as exc:
            errors.append(exc)
    thread = threading.Thread(target=start)
    thread.start()
    assert entered.wait(5)
    began = time.monotonic()
    cleanup = installed.manager.close()
    assert time.monotonic() - began < .5
    release.set()
    thread.join(5)
    cleanup.join(5)
    assert not thread.is_alive() and not cleanup.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], InterruptedError)
    assert processes[0].poll() is not None and not installed.manager.running


@pytest.mark.parametrize('approval', [False, None, 1, 'yes', {}, []])
def test_setup_requires_exact_explicit_consent_before_any_io(tmp_path, monkeypatch, approval):
    monkeypatch.setattr(setup, '_opener', lambda: pytest.fail('network before consent'))
    destination = tmp_path / 'never-created'
    with pytest.raises(PermissionError):
        setup.install(tmp_path, destination, setup.plan(), approved=approval)
    assert not destination.exists()


@pytest.mark.parametrize('damage', ['url', 'hash', 'count', 'port', 'quality'])
def test_changed_download_plan_is_rejected_before_network(tmp_path, monkeypatch, damage):
    expected = setup.plan()
    if damage == 'url': expected['files'][0]['url'] = 'https://example.org/model.bin'
    elif damage == 'hash': expected['files'][0]['sha256'] = '0' * 64
    elif damage == 'count': expected['files'][0]['bytes'] += 1
    elif damage == 'port': expected['port'] = False
    else: expected['quality'] = 'passed'
    monkeypatch.setattr(setup, '_opener', lambda: pytest.fail('network before exact plan admission'))
    with pytest.raises(ValueError):
        setup.install(tmp_path, tmp_path / 'absent', expected, approved=True)


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'C:/escape', 'a\\escape', 'a/../escape',
                                  'a//b', 'NUL', 'x.data/purelib/a.py'])
def test_wheel_paths_are_refused_without_writing_outside_stage(tmp_path, name):
    archive = tmp_path / 'invalid.whl'
    with zipfile.ZipFile(archive, 'w') as writer:
        item = zipfile.ZipInfo(name)
        item.filename = name
        writer.writestr(item, b'bad')
    with zipfile.ZipFile(archive) as reader:
        assert reader.infolist()[0].orig_filename == name
    with pytest.raises(ValueError):
        setup.wheel_inventory(archive, extract=tmp_path / 'stage')
    assert not (tmp_path / 'escape').exists()


@pytest.mark.parametrize('kind', ['case-alias', 'symlink', 'oversize'])
def test_wheel_alias_links_and_extraction_budgets_are_refused(tmp_path, monkeypatch, kind):
    archive = tmp_path / 'invalid.whl'
    with zipfile.ZipFile(archive, 'w') as writer:
        if kind == 'case-alias':
            writer.writestr('Module.py', b'a')
            writer.writestr('module.py', b'b')
        elif kind == 'symlink':
            item = zipfile.ZipInfo('linked')
            item.external_attr = (stat.S_IFLNK | 0o777) << 16
            writer.writestr(item, b'../outside')
        else:
            writer.writestr('large.py', b'1234')
    if kind == 'oversize': monkeypatch.setattr(setup, 'MAX_UNPACKED', 3)
    with pytest.raises(ValueError):
        setup.wheel_inventory(archive, extract=tmp_path / 'stage')


class Response(io.BytesIO):
    status = 200
    headers = {}
    def geturl(self): return 'https://files.pythonhosted.org/fixed.whl'


@pytest.mark.parametrize('damage', ['none', 'oversize', 'truncated', 'hash', 'redirect', 'cancel'])
def test_download_checks_exact_bytes_hash_redirect_and_stop(tmp_path, monkeypatch, damage):
    expected = b'fixed file'
    raw = expected + b'!' if damage == 'oversize' else expected[:-1] if damage == 'truncated' else expected
    response = Response(raw)
    if damage == 'redirect': response.geturl = lambda: 'https://unreviewed.example/elsewhere'
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    monkeypatch.setattr(setup.shutil, 'disk_usage', lambda _: SimpleNamespace(free=8 * setup.GIB))
    record = {'url': 'https://files.pythonhosted.org/fixed.whl', 'bytes': len(expected),
              'sha256': '0' * 64 if damage == 'hash' else digest(expected), 'path': 'wheels/fixed.whl'}
    destination = tmp_path / 'download'
    stop = threading.Event()
    operation = lambda: setup._download(record, destination, cancelled=stop.is_set,
        progress=lambda *_: stop.set() if damage == 'cancel' else None)
    if damage == 'none':
        operation()
        assert destination.read_bytes() == expected
    else:
        with pytest.raises((ValueError, InterruptedError)):
            operation()


def test_new_browser_origin_cannot_submit_model_work(installed):
    installed.manager.start(installed.profile.id)
    connection = http.client.HTTPConnection('127.0.0.1', installed.manifest.settings['port'], timeout=2)
    try:
        connection.request('POST', '/translate', b'{}', headers={
            'Content-Type': 'application/json', 'Origin': 'https://unreviewed.example'})
        response = connection.getresponse()
        assert response.status == 403 and b'translatedText' not in response.read()
    finally:
        connection.close()
