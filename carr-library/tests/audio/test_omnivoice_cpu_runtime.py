"""CPU profile admission contracts; no native DLL or model executes in this module."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import wave

import pytest

from carr_library.audio import kx47_omnivoice as omni
from carr_library.audio import omnivoice_cpu_runtime as cpu
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.audio.models import digest
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry


def _raw(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode()


def _wave(path, *, seconds=3):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 24000 * seconds)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    root = tmp_path / 'CPU голос'
    root.mkdir()
    contents = {
        cpu.PYTHON: b'fixed physical interpreter fixture',
        cpu.CATALOG: b'language_id\tname\nen\tEnglish\nuk\tUkrainian\n',
        cpu.LOADER: b'reviewed unchanged-loader fixture',
        cpu.NATIVE + '/libomnivoice.dll': b'fixed CPU native fixture',
        cpu.NATIVE + '/libc++.dll': b'fixed C++ dependency fixture',
        cpu.NATIVE + '/libunwind.dll': b'fixed unwind dependency fixture',
        cpu.MODELS + '/omnivoice-base-Q4_K_M.gguf': b'fixed base weights fixture',
        cpu.MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf': b'fixed tokenizer weights fixture',
        'runtime/Lib/site-packages/reviewed.py': b'FIXED = True\n',
    }
    for name, raw in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    value = {'schema': 1, 'profile': 'omnivoice-cpu-avx2-fma-v1',
             'minimum_cpu': list(cpu.MINIMUM_CPU),
             'files': {name: {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
                       for name, raw in contents.items()}}
    raw = _raw(value)
    marker_sha = sha256(raw).hexdigest()
    monkeypatch.setattr(cpu, 'MANIFEST_SHA256', marker_sha)
    monkeypatch.setattr(cpu, 'RUNTIME_ID', digest({'profile': value['profile'], 'manifest_sha256': marker_sha}))
    (root / cpu.MANIFEST_NAME).write_bytes(raw)
    return root, value, contents


def test_complete_cpu_runtime_holds_the_declared_interpreter_and_catalog(runtime):
    root, value, _ = runtime
    with cpu.verified_runtime(root) as (actual, python, python_sha, catalog):
        assert actual == root.resolve()
        assert python == root / cpu.PYTHON
        assert python_sha == value['files'][cpu.PYTHON]['sha256']
        assert catalog.read() == (root / cpu.CATALOG).read_bytes()


@pytest.mark.parametrize('name', [cpu.PYTHON, cpu.LOADER, cpu.CATALOG,
                                  cpu.NATIVE + '/libomnivoice.dll',
                                  cpu.NATIVE + '/libc++.dll',
                                  cpu.MODELS + '/omnivoice-base-Q4_K_M.gguf',
                                  cpu.MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf',
                                  'runtime/Lib/site-packages/reviewed.py'])
def test_each_executable_and_source_boundary_refuses_same_length_mutation(runtime, name):
    root, _, _ = runtime
    path = root / name
    before = path.read_bytes()
    path.write_bytes(bytes([before[0] ^ 1]) + before[1:])
    with pytest.raises(ModelManifestError, match='changed'):
        with cpu.verified_runtime(root):
            pytest.fail('Modified code must never be yielded for execution.')


@pytest.mark.parametrize('change', ['extra-pth', 'same-count-pth', 'empty-directory'])
def test_complete_inventory_refuses_import_hooks_and_unlisted_directories(runtime, change):
    root, _, _ = runtime
    if change == 'empty-directory':
        (root / 'unexpected').mkdir()
    else:
        if change == 'same-count-pth':
            (root / 'runtime/Lib/site-packages/reviewed.py').unlink()
        (root / 'runtime/Lib/site-packages/unexpected.pth').write_text('import unexpected\n', encoding='utf-8')
    with pytest.raises(ModelManifestError, match='inventory'):
        with cpu.verified_runtime(root):
            pytest.fail('An extra import hook or directory must not be admitted.')


def test_rehashed_foreign_manifest_cannot_authorize_modified_code(runtime):
    root, value, _ = runtime
    name = cpu.PYTHON
    (root / name).write_bytes(b'foreign executable')
    value['files'][name] = {'bytes': 18, 'sha256': sha256(b'foreign executable').hexdigest()}
    (root / cpu.MANIFEST_NAME).write_bytes(_raw(value))
    with pytest.raises(ModelManifestError, match='manifest changed'):
        with cpu.verified_runtime(root):
            pytest.fail('Self-rehashed metadata must not replace the fixed runtime identity.')


def test_complete_runtime_refuses_hardlinked_code(runtime, tmp_path):
    root, _, _ = runtime
    name = root / 'runtime/Lib/site-packages/reviewed.py'
    original = tmp_path / 'external.py'
    name.rename(original)
    os.link(original, name)
    with pytest.raises((OSError, ValueError, RuntimeError)):
        with cpu.verified_runtime(root):
            pytest.fail('A hardlinked importable file must not be admitted.')


def test_cancelled_runtime_never_opens_an_input(runtime, monkeypatch):
    root, _, _ = runtime
    monkeypatch.setattr(cpu, 'verified_reader', lambda *a, **k: pytest.fail('No file should be opened after cancellation.'))
    with pytest.raises(InterruptedError):
        with cpu.verified_runtime(root, lambda: True):
            pytest.fail('Cancellation must be honored before admission.')


def test_long_file_hash_remains_cancellable_between_chunks():
    stream = io.BytesIO(b'x' * (2 * 1024**2))
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        return checks == 2

    with pytest.raises(InterruptedError):
        cpu._stream_digest(stream, {'bytes': 2 * 1024**2, 'sha256': '0' * 64}, cancelled)
    assert stream.tell() == 1024**2


@pytest.mark.parametrize('name,value', [('AVX', False), ('AVX2', False), ('FMA3', False), ('FMA3', 1)])
def test_cpu_probe_refuses_missing_features_and_truthy_integer_aliases(tmp_path, name, value):
    observed = {'python': [3, 11, 18], 'numpy': '1.26.4',
                'features': {'AVX': True, 'AVX2': True, 'FMA3': True}}
    observed['features'][name] = value
    with pytest.raises(ModelManifestError, match='AVX2 and FMA'):
        cpu.check_cpu(tmp_path / 'python.exe', run=lambda *a, **k: _raw(observed), env={})


def test_cpu_probe_uses_fixed_isolated_prefix_and_existing_owned_run(tmp_path):
    python = tmp_path / 'python.exe'
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return _raw({'python': [3, 11, 18], 'numpy': '1.26.4',
                     'features': {'AVX': True, 'AVX2': True, 'FMA3': True}})

    cpu.check_cpu(python, run=run, env={'HF_HUB_OFFLINE': '1'})
    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command == [python, '-I', '-B', '-X', 'utf8', '-c', cpu._CPU_PROBE, python.parent]
    assert kwargs['cwd'] == python.parent and kwargs['timeout'] == 30
    assert kwargs['env']['HF_HUB_OFFLINE'] == '1'
    assert kwargs['env']['OMP_NUM_THREADS'] == kwargs['env']['OPENBLAS_NUM_THREADS'] == '1'


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'runtime//python.exe',
                                  'runtime\\python.exe', 'runtime/CON.txt', 'runtime/file\x00tail'])
def test_manifest_path_rules_reject_aliases_before_file_admission(name):
    with pytest.raises(ModelManifestError):
        cpu.relative_name(name)


def test_explicit_unknown_runtime_never_falls_back_to_a_local_interpreter(runtime):
    root, _, _ = runtime
    with pytest.raises(ModelManifestError, match='exact reviewed'):
        with omni._runtime(root, lambda: False, runtime='0' * 64):
            pytest.fail('Unknown runtime identity must be refused.')


def test_saved_runtime_keyword_aliases_cannot_select_different_inventories(runtime):
    root, _, _ = runtime
    with pytest.raises(ModelManifestError, match='identities disagree'):
        with omni._runtime(root, lambda: False, device='CPU', runtime=cpu.RUNTIME_ID,
                           runtime_sha=digest(omni._ASSETS)):
            pytest.fail('Conflicting saved identities must not select either inventory.')


def test_cpu_preparation_cannot_ignore_an_explicit_legacy_runtime_binding(runtime, tmp_path):
    root, _, _ = runtime
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    before = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    with pytest.raises(ModelManifestError, match='differs from the selected runtime identity'):
        omni.prepare_profile(recording, 'Exact text.', root, tmp_path / 'voice',
            name='fixture', languages=('en',), device='CPU', authorized=True,
            runtime_sha=digest(omni._ASSETS))
    assert not (tmp_path / 'voice').exists()
    assert {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()} == before


def test_sealed_cpu_worker_uses_its_own_contract_for_the_shared_native_basename(runtime, tmp_path):
    import subprocess
    import sys
    from tests.audio.test_omnivoice_output_signal import LOADER

    root, _, _ = runtime
    native = root / cpu.NATIVE
    assert native.name == Path(omni._AVX2_NATIVE).name
    assert not (native / 'capability.exe').exists()
    assert omni._PORTABLE_CPU_WORKER != omni._WORKER
    script = tmp_path / 'synthetic-loader.py'
    script.write_text(LOADER + '\nSAMPLES = np.array([.25, -.25], dtype=np.float32)\nRATE = 24000\n',
                      encoding='utf-8')
    target = tmp_path / 'portable-speech.wav'
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', omni._PORTABLE_CPU_WORKER,
        str(script), sha256(script.read_bytes()).hexdigest(), str(root / cpu.MODELS), str(native),
        'CPU', 'ja', '1', str(target)], input='日本語の文章。'.encode('utf-8'), cwd=tmp_path,
        capture_output=True, timeout=30, env=omni._worker_environment(tmp_path))
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert (tmp_path / 'closed').is_file()
    with wave.open(str(target), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (2, 24000, 1)
        assert stream.readframes(2) == b'\x00\x20\x00\xe0'


@pytest.fixture
def enrolled(runtime, tmp_path, monkeypatch):
    root, _, _ = runtime
    calls = []

    def owned_run(command, **kwargs):
        calls.append((command, kwargs))
        if command[6] == cpu._CPU_PROBE:
            return _raw({'python': [3, 11, 18], 'numpy': '1.26.4',
                         'features': {'AVX': True, 'AVX2': True, 'FMA3': True}})
        assert command[6] == omni._PORTABLE_CPU_WORKER
        _wave(kwargs['output'], seconds=1)
        return b''

    monkeypatch.setattr(omni, '_run', owned_run)
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    manifest_path = omni.prepare_profile(recording, 'An authorized synthetic fixture.', root,
        tmp_path / 'voice', name='CPU fixture', languages=('en', 'uk'), device='CPU', authorized=True)
    library = tmp_path / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    profile = store.register(manifest_path)
    return root, manifest_path, library, profile, calls


def test_cpu_profile_uses_existing_registration_and_ordinary_voice_registry(enrolled, tmp_path):
    root, manifest_path, library, profile, calls = enrolled
    manifest = LocalModelManifest.load(manifest_path, engine=omni.ENGINE)
    assert manifest.settings['profile_format'] == 2
    assert manifest.settings['runtime'] == cpu.RUNTIME_ID != digest(omni._ASSETS)
    assert manifest.settings['device'] == 'CPU'
    registry = configured_voice_registry(library)
    voice = 'local-' + profile.id + ':voice'
    output = tmp_path / 'uk.wav'
    registry.synthesize('Локальний голос.', output, voice=voice, language='uk')
    assert output.is_file()
    rendered = [item for item in calls if item[0][6] == omni._PORTABLE_CPU_WORKER]
    assert len(rendered) == 1
    command, arguments = rendered[0]
    assert command[:6] == [root / cpu.PYTHON, '-I', '-B', '-X', 'utf8', '-c']
    assert command[7:14] == [root / omni._SCRIPT, omni._ASSETS[omni._SCRIPT],
        root / omni._MODELS, root / cpu.NATIVE, 'CPU', 'uk', '1']
    assert arguments['data'] == 'Локальний голос.'.encode('utf-8')
    assert arguments['timeout'] == 600
    assert registry.cache_identity(voice)['adapter'] == 'kx47-omnivoice-cpu-avx2-5'
    assert len([item for item in calls if item[0][6] == cpu._CPU_PROBE]) == 2


@pytest.mark.parametrize('device', ['Vulkan0', 'Vulkan1'])
def test_cpu_runtime_cannot_be_relabelled_as_a_vulkan_profile(runtime, tmp_path, device):
    root, _, _ = runtime
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    with pytest.raises(ValueError, match='CPU with AVX2 and FMA'):
        omni.prepare_profile(recording, 'Exact text.', root, tmp_path / 'voice',
            name='fixture', languages=('en',), device=device, authorized=True)
    assert not (tmp_path / 'voice').exists()


def test_profile_cannot_be_created_inside_the_immutable_runtime(runtime, tmp_path):
    root, _, _ = runtime
    recording = tmp_path / 'reference.wav'
    _wave(recording)
    before = {p.relative_to(root).as_posix() for p in root.rglob('*')}
    with pytest.raises(ValueError, match='outside the prepared CPU runtime'):
        omni.prepare_profile(recording, 'Exact text.', root, root / 'voice',
            name='fixture', languages=('en',), device='CPU', authorized=True)
    assert {p.relative_to(root).as_posix() for p in root.rglob('*')} == before


def test_cpu_profile_rechecks_extra_import_hook_before_any_owned_process(enrolled, monkeypatch, tmp_path):
    root, _, library, profile, calls = enrolled
    calls.clear()
    (root / 'runtime/Lib/site-packages/unexpected.pth').write_text('import foreign\n', encoding='utf-8')
    registry = configured_voice_registry(library)
    output = tmp_path / 'speech.wav'
    with pytest.raises((ValueError, RuntimeError)):
        registry.synthesize('Hello.', output, voice='local-' + profile.id + ':voice', language='en')
    assert not calls and not output.exists()


def test_full_runtime_revalidation_is_sequential_and_keeps_output_readers(enrolled, monkeypatch, tmp_path):
    from contextlib import contextmanager

    _, _, library, profile, calls = enrolled
    registry = configured_voice_registry(library)
    active, maximum = 0, 0
    output_readers = {}
    final_admissions = []
    worker_finished = False
    actual_runtime = cpu.verified_runtime
    actual_reader = omni.verified_reader
    owned_run = omni._run

    @contextmanager
    def finite_runtime(*args, **kwargs):
        nonlocal active, maximum
        if active:
            raise OSError(24, 'A second complete runtime descriptor set must not be opened.')
        active += 1
        maximum = max(maximum, active)
        try:
            if worker_finished:
                # Registry admission and every final publisher admission must
                # retain both original PCM and its adjusted result.
                assert {path.name for path in output_readers} == {'speech.wav', 'gain.wav'}
                assert all(not stream.closed for stream in output_readers.values())
                final_admissions.append('complete runtime rechecked with outputs held')
            with actual_runtime(*args, **kwargs) as admitted:
                yield admitted
        finally:
            active -= 1

    @contextmanager
    def retained_output(path, **kwargs):
        path = Path(path)
        selected = path.name in {'speech.wav', 'gain.wav'} and path.parent.name.startswith('.omnivoice-render-')
        try:
            with actual_reader(path, **kwargs) as stream:
                if selected:
                    output_readers[path] = stream
                yield stream
        finally:
            if selected:
                output_readers.pop(path, None)

    def worker(command, **kwargs):
        nonlocal worker_finished
        assert active == 1, 'The ordinary child must remain inside one complete retained runtime.'
        result = owned_run(command, **kwargs)
        if command[6] == omni._PORTABLE_CPU_WORKER:
            worker_finished = True
        return result

    monkeypatch.setattr(cpu, 'verified_runtime', finite_runtime)
    monkeypatch.setattr(omni, 'verified_reader', retained_output)
    monkeypatch.setattr(omni, '_run', worker)
    output = tmp_path / 'registered-result.wav'
    registry.synthesize('The same registered CPU voice.', output,
                        voice='local-' + profile.id + ':voice', language='en', volume=0.5)
    assert output.is_file() and maximum == 1 and active == 0 and not output_readers
    # Registry re-admission, explicit publisher preflight, and both actual
    # publisher callbacks (before and after its writable flush).
    assert final_admissions == ['complete runtime rechecked with outputs held'] * 4
    assert len([call for call in calls if call[0][6] == omni._PORTABLE_CPU_WORKER]) == 1
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (24000, 24000, 1)


def test_registration_disabled_after_worker_still_refuses_output_publication(enrolled, monkeypatch, tmp_path):
    _, _, library, profile, calls = enrolled
    registry = configured_voice_registry(library)
    owned_run = omni._run

    def worker(command, **kwargs):
        result = owned_run(command, **kwargs)
        if command[6] == omni._PORTABLE_CPU_WORKER:
            EngineProfileStore(library).set_enabled(profile.id, False)
        return result

    monkeypatch.setattr(omni, '_run', worker)
    output = tmp_path / 'must-not-publish.wav'
    with pytest.raises(ModelManifestError, match='disabled'):
        registry.synthesize('The profile will be disabled.', output,
                            voice='local-' + profile.id + ':voice', language='en')
    assert len([call for call in calls if call[0][6] == omni._PORTABLE_CPU_WORKER]) == 1
    assert not output.exists()
    assert not EngineProfileStore(library).snapshot().profile(profile.id).enabled
    assert not list(tmp_path.glob('.omnivoice-render-*'))


@pytest.mark.parametrize('slots,before,after,expected,error', [
    ('1', (10, 15), (2, 15), [2], None),
    ('2', (8, 15), (8, 15), [], 'requested CPU budget'),
    ('1', (2, 1), (2, 1), [], 'requested CPU budget'),
    ('1', (10, 15), None, [2], 'verify the applied worker CPU budget'),
    ('1', (10, 15), (8, 15), [2], 'verify the applied worker CPU budget'),
    ('1', (10, 15), (2, 1), [2], 'verify the applied worker CPU budget'),
], ids=['one-sparse', 'undersubscribed', 'invalid-system', 'readback-fails',
        'readback-changed', 'readback-invalid-system'])
def test_portable_cpu_worker_retains_verified_affinity_budget(
        monkeypatch, slots, before, after, expected, error):
    # Execute this worker's real Windows affinity block using the same finite
    # API fixture as the toolkit worker. This is portable simulation, not a
    # claim that native Windows inference has run.
    from tests.audio import test_omnivoice_worker_admission as admission

    admission.test_windows_worker_cpu_affinity_contract(
        monkeypatch, omni._PORTABLE_CPU_WORKER, 'CPU', slots, before, after, True, expected, error)
