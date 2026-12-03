"""Setup behavior; actual pinned model/native execution has a separate Windows gate."""
import hashlib
from io import BytesIO
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.packaging.test_install_system_runtime import installation

PACKAGING = Path(__file__).resolve().parents[2] / 'packaging'


def load(name):
    spec = importlib.util.spec_from_file_location('test_' + name, PACKAGING / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def setup():
    return load('setup_ukrainian_voices')


@pytest.fixture
def library(tmp_path):
    from carr_library.application import LibraryApp
    return LibraryApp(tmp_path / 'selected-library').root


def test_source_lock_is_exact_and_describes_all_three_voices():
    module = load('prepare_piper_voice')
    raw = (PACKAGING / 'piper-windows.lock.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == module.LOCK_SHA256
    plan = module.inputs()
    assert sum(row['bytes'] for row in plan['downloads']) == 99_216_238
    assert plan['model']['speakers'] == {'lada': 0, 'mykyta': 1, 'tetiana': 2}
    assert plan['model']['language'] == 'uk-UA'
    assert plan['archive']['regular_files'] == 361
    assert plan['rights']['public_redistribution_cleared'] is False


def test_changed_lock_is_rejected_before_preparation(tmp_path, monkeypatch):
    module = load('prepare_piper_voice')
    changed = json.loads((PACKAGING / 'piper-windows.lock.json').read_text(encoding='utf-8'))
    changed['downloads'][0]['url'] = 'https://example.invalid/unreviewed.zip'
    (tmp_path / 'piper-windows.lock.json').write_text(json.dumps(changed), encoding='utf-8')
    monkeypatch.setattr(module, 'HERE', tmp_path)
    with pytest.raises(ValueError, match='reviewed inputs'):
        module.inputs()


def test_explicit_terms_and_exact_archive_are_required(tmp_path):
    module = load('prepare_piper_voice')
    cache = tmp_path / 'cache'
    cache.mkdir()
    target = tmp_path / 'runtime'
    with pytest.raises(ValueError, match='terms'):
        module.prepare(cache, target)
    (cache / 'piper_windows_amd64.zip').write_bytes(b'wrong input')
    with pytest.raises(ValueError, match='size mismatch'):
        module.prepare(cache, target, accept_local_terms=True)
    assert not target.exists()


@pytest.mark.parametrize('reply', ['NO', 'yes', ''])
def test_nonaffirmative_consent_never_downloads_or_registers(setup, library, tmp_path, monkeypatch, reply):
    output = tmp_path / 'voices'
    monkeypatch.setattr('builtins.input', lambda _: reply)
    monkeypatch.setattr(setup, 'install', lambda *a, **k: pytest.fail('unconfirmed setup'))
    assert setup.main.__wrapped__(['--interactive', '--library', str(library),
                                  '--output', str(output)]) == 0
    assert not output.exists()
    assert not (library / 'state/audio/engines.json').exists()


def test_plan_only_does_not_prompt_or_create_files(setup, library, tmp_path, monkeypatch):
    output = tmp_path / 'voices'
    monkeypatch.setattr('builtins.input', lambda _: pytest.fail('plan prompted'))
    monkeypatch.setattr(setup, 'install', lambda *a, **k: pytest.fail('plan installed'))
    assert setup.main.__wrapped__(['--library', str(library), '--output', str(output)]) == 0
    assert not output.exists()


@pytest.mark.parametrize('exception', [EOFError, KeyboardInterrupt])
def test_pause_can_close_when_no_console_input(setup, monkeypatch, exception):
    def interrupted(_):
        raise exception()
    monkeypatch.setattr('builtins.input', interrupted)
    setup._pause()


def test_explicit_library_wins_over_saved_library(setup, library, monkeypatch):
    import carr_library.preferences
    monkeypatch.setattr(carr_library.preferences, 'selected_directory',
                        lambda: pytest.fail('explicit library replaced by saved preference'))
    assert setup._library(library) == library


def test_saved_active_library_is_used_without_override(setup, library, monkeypatch):
    import carr_library.preferences
    monkeypatch.setattr(carr_library.preferences, 'selected_directory', lambda: library)
    assert setup._library() == library


def test_existing_destination_and_library_containment_are_preserved(setup, library, tmp_path):
    destination = tmp_path / 'existing'
    destination.mkdir()
    retained = destination / 'retained.txt'
    retained.write_text('keep')
    with pytest.raises(FileExistsError):
        setup._output(destination, library)
    with pytest.raises(ValueError, match='outside'):
        setup._output(library / 'voices', library)
    assert retained.read_text() == 'keep'


def test_wrong_platform_refuses_before_mutation(setup, library, tmp_path, monkeypatch):
    monkeypatch.setattr(setup.sys, 'platform', 'linux')
    destination = tmp_path / 'voices'
    with pytest.raises(ValueError, match='Windows x64'):
        setup.install(destination, library)
    assert not destination.exists()


@pytest.mark.parametrize('url', [
    'http://huggingface.co/public',
    'https://unreviewed.example/model.onnx',
    'https://user:password@github.com/public',
    'https://github.com:444/public',
    'https://github.com/public#fragment',
])
def test_download_rejects_unreviewed_transport(setup, url):
    with pytest.raises(ValueError, match='reviewed HTTPS'):
        setup._remote_url(url)


def test_failed_download_keeps_destination_absent(setup, tmp_path, monkeypatch):
    record = {'name': 'synthetic.bin', 'bytes': 3, 'sha256': hashlib.sha256(b'yes').hexdigest(),
              'url': 'https://github.com/synthetic'}
    response = BytesIO(b'bad')
    response.geturl = lambda: record['url']
    response.status = 200
    monkeypatch.setattr(setup, '_preparer',
                        lambda: SimpleNamespace(inputs=lambda: {'downloads': [record]}))
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    with pytest.raises(ValueError, match='SHA-256'):
        setup._download(record, tmp_path)
    assert not (tmp_path / record['name']).exists()
    assert not list(tmp_path.iterdir())


def test_complete_download_publishes_only_exact_bytes(setup, tmp_path, monkeypatch):
    raw = b'synthetic fixed input'
    record = {'name': 'synthetic.bin', 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
              'url': 'https://github.com/synthetic'}
    response = BytesIO(raw)
    response.geturl = lambda: record['url']
    response.status = 200
    monkeypatch.setattr(setup, '_preparer',
                        lambda: SimpleNamespace(inputs=lambda: {'downloads': [record]}))
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    assert setup._download(record, tmp_path).read_bytes() == raw
    assert sorted(p.name for p in tmp_path.iterdir()) == [record['name']]


def test_existing_verified_native_runtime_is_copied_with_original_notices(tmp_path, monkeypatch):
    from carr_library import native_runtime

    module = load('prepare_piper_voice')
    bundle = tmp_path / 'bundle'
    native = bundle / 'native-runtime'
    host = bundle / 'runtime'
    stage = tmp_path / 'voice'
    native.mkdir(parents=True)
    host.mkdir()
    stage.mkdir()
    files = {
        'README.txt': b'original runtime readme',
        'bin/msvcp140.dll': b'synthetic C++ runtime',
        'bin/msvcp140_1.dll': b'synthetic C++ runtime extension',
        'licenses/LICENSE.TXT': b'original Microsoft notice',
        'licenses/LICENSE.RTF': b'original RTF notice',
        'licenses/LICENSE.DOCX': b'original DOCX notice',
        'provenance/source-lock.json': b'original source lock',
        'provenance/pe-compatibility.json': b'original PE receipt',
    }
    hashes = {}
    for name, raw in files.items():
        path = native / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
    inner = native / 'native-manifest.json'
    inner.write_bytes(b'original native manifest')
    inner_sha = hashlib.sha256(inner.read_bytes()).hexdigest()
    host_files = {'vcruntime140.dll': b'synthetic VC runtime',
                  'vcruntime140_1.dll': b'synthetic VC runtime extension'}
    host_hashes = {}
    for name, raw in host_files.items():
        (host / name).write_bytes(raw)
        host_hashes[name] = hashlib.sha256(raw).hexdigest()
    python_notice = b'original Python notice'
    (host / 'LICENSE.txt').write_bytes(python_notice)
    host_checks = []
    monkeypatch.setattr(native_runtime, '_bundle_admission', lambda root: (native, 'outer-digest'))
    monkeypatch.setattr(native_runtime, '_check_host', lambda root: host_checks.append(root))
    monkeypatch.setattr(native_runtime, '_verify_native_runtime',
                        lambda root: ({'manifest_sha256': inner_sha}, hashes))
    monkeypatch.setattr(native_runtime, '_read_snapshot', lambda path: (
        {'files': {'runtime/LICENSE.txt': hashlib.sha256(python_notice).hexdigest()}}, 'outer-digest'))
    monkeypatch.setattr(native_runtime, 'FILES', set(files))
    monkeypatch.setattr(native_runtime, 'DLLS', {
        name.removeprefix('bin/'): (len(files[name]), hashes[name])
        for name in files if name.startswith('bin/')})
    monkeypatch.setattr(native_runtime, 'HOST_DLLS', host_hashes)
    report = module._copy_native_dependencies(bundle, stage)
    assert set(report['dlls']) == {'msvcp140.dll', 'msvcp140_1.dll',
                                  'vcruntime140.dll', 'vcruntime140_1.dll'}
    for name in report['dlls']:
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == report['dlls'][name]
    assert (stage / 'native-notices/licenses/LICENSE.TXT').read_bytes() == files['licenses/LICENSE.TXT']
    assert (stage / 'native-notices/licenses/LICENSE.RTF').read_bytes() == files['licenses/LICENSE.RTF']
    assert (stage / 'native-notices/licenses/LICENSE.DOCX').read_bytes() == files['licenses/LICENSE.DOCX']
    assert (stage / 'native-notices/PYTHON_LICENSE.txt').read_bytes() == python_notice
    assert (stage / 'native-notices/native-manifest.json').read_bytes() == b'original native manifest'
    assert len(host_checks) == 2
    assert len([p for p in stage.rglob('*') if p.is_file()]) == 12


@pytest.fixture
def system_voice(setup, installation, monkeypatch):
    """Execute the actual sealed installer verifier using its existing Win32 double."""
    from carr_library import native_runtime
    state = installation.prepare(('wxpython', 'onnxruntime'))
    state.flags.update(target='Windows x64 / CPython 3.11', bundled_python=True)
    state.available.update(('vcruntime140.dll', 'vcruntime140_1.dll'))
    state.seal()
    state.host_checks = []
    monkeypatch.setattr(native_runtime, '_check_host', lambda root: state.host_checks.append(root))
    module = load('prepare_piper_voice')
    # The preparer executes the admitted installer bytes in a fresh namespace.
    # Keep the existing Win32 double local to that namespace, as installation does.
    verifier_builtins = state.mod.__dict__['__builtins__']
    state.ctypes_api = verifier_builtins['__import__']('ctypes')

    def execute_verifier(code, namespace):
        assert namespace['__name__'] == 'carr_ukrainian_voice_system_prerequisites'
        assert namespace['__file__'] == str(state.root / 'install_windows.py')
        namespace['__builtins__'] = verifier_builtins
        exec(code, namespace)

    monkeypatch.setattr(module, 'exec', execute_verifier, raising=False)
    monkeypatch.setattr(module, 'sys', SimpleNamespace(**{**vars(module.sys), 'platform': 'win32'}))
    monkeypatch.setattr(setup, '_installation_root', lambda: state.root)
    monkeypatch.setattr(setup, '_preparer', lambda: module)
    state.preparer = module
    return state


def test_standard_bundle_uses_existing_system32_verifier_without_copying_dlls(system_voice, tmp_path):
    state = system_voice
    stage = tmp_path / 'voice-stage'
    stage.mkdir()
    before = {p.relative_to(state.root): p.read_bytes() for p in state.root.rglob('*') if p.is_file()}
    report = state.preparer._copy_native_dependencies(state.root, stage)
    names = {'msvcp140.dll', 'msvcp140_1.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'}
    assert report['method'] == 'existing-system32-runtime'
    assert set(report['dlls']) == names and report['copied_system_dlls'] is False
    assert {Path(row[0]).name for row in state.loads} == names
    assert all(Path(path).parent == state.system and flags == 0x800
               for path, reserved, flags in state.loads)
    assert len(state.freed) == 4 and not list(stage.iterdir())
    assert report['bootstrap_sha256'] == hashlib.sha256((state.root / 'install_windows.py').read_bytes()).hexdigest()
    assert report['bundle_manifest_sha256'] == hashlib.sha256((state.root / 'bundle-manifest.json').read_bytes()).hexdigest()
    assert {p.relative_to(state.root): p.read_bytes() for p in state.root.rglob('*') if p.is_file()} == before
    assert state.calls == [] and state.builders == []


@pytest.mark.parametrize('missing', ['msvcp140.dll', 'msvcp140_1.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'])
def test_missing_system_voice_dependency_refuses_before_consent_download_and_registration(
        system_voice, setup, library, tmp_path, monkeypatch, capsys, missing):
    from carr_library.runtime_settings import EngineProfileStore
    state = system_voice
    state.available.remove(missing)
    destination = tmp_path / 'voices'
    before = EngineProfileStore(library).snapshot()
    monkeypatch.setattr('builtins.input', lambda *_: pytest.fail('missing prerequisite prompted consent'))
    monkeypatch.setattr(setup, 'install', lambda *a, **k: pytest.fail('missing prerequisite started setup'))
    assert setup.main.__wrapped__(['--interactive', '--library', str(library), '--output', str(destination)]) == 1
    error = capsys.readouterr().err
    assert missing in error and 'https://aka.ms/vc14/vc_redist.x64.exe' in error
    assert 'SetupUkrainianVoices.cmd' in error
    assert not destination.exists() and EngineProfileStore(library).snapshot() == before
    assert len(state.loads) == 4 and len(state.freed) == 3
    assert state.calls == [] and state.builders == []


def test_standard_voice_plan_keeps_explicit_consent_and_reports_system_route(
        system_voice, setup, library, tmp_path, monkeypatch, capsys):
    destination = tmp_path / 'voices'
    monkeypatch.setattr('builtins.input', lambda *_: 'NO')
    monkeypatch.setattr(setup, 'install', lambda *a, **k: pytest.fail('unconfirmed standard voice setup'))
    assert setup.main.__wrapped__(['--interactive', '--library', str(library), '--output', str(destination)]) == 0
    assert 'System32' in capsys.readouterr().out
    assert not destination.exists() and not (library / 'state/audio/engines.json').exists()
    assert len(system_voice.loads) == 4


def test_changed_installed_verifier_is_not_executed(system_voice):
    state = system_voice
    (state.root / 'install_windows.py').write_bytes(b"raise AssertionError('unreviewed code executed')\n")
    with pytest.raises(ValueError, match='verifier changed'):
        state.preparer.check_native_dependencies(state.root)
    assert not state.kernel_calls and not state.loads


def test_uninventoried_verifier_is_not_executed(system_voice):
    state = system_voice
    path = state.root / 'bundle-manifest.json'
    manifest = json.loads(path.read_bytes())
    del manifest['files']['install_windows.py']
    path.write_text(json.dumps(manifest), encoding='utf-8')
    with pytest.raises(ValueError, match='no inventoried'):
        state.preparer.check_native_dependencies(state.root)
    assert not state.kernel_calls and not state.loads


def test_declared_missing_private_runtime_cannot_fall_back_to_system32(system_voice):
    state = system_voice
    state.flags['bundled_native_runtime'] = True
    state.seal()
    with pytest.raises(ValueError, match='declared native runtime supplement is missing'):
        state.preparer.check_native_dependencies(state.root)
    assert not state.kernel_calls and not state.loads


def test_installed_verifier_change_during_system_probe_refuses_admission(system_voice, monkeypatch):
    state = system_voice
    original = state.ctypes_api.WinDLL
    def changed(*args, **kwargs):
        kernel = original(*args, **kwargs)
        actual_release = kernel.FreeLibrary
        def release(handle):
            with (state.root / 'install_windows.py').open('ab') as stream:
                stream.write(b'\n# concurrent change\n')
            return actual_release(handle)
        kernel.FreeLibrary = release
        return kernel
    monkeypatch.setattr(state.ctypes_api, 'WinDLL', changed)
    with pytest.raises(ValueError, match='authority changed'):
        state.preparer.check_native_dependencies(state.root)
    assert len(state.freed) == 4


_PINNED_UK_ONNX = (
    'https://huggingface.co/rhasspy/piper-voices/resolve/'
    '0f820d155f56c1eff931a0089e248431b2194181/'
    'uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx'
)
# Exact CDN target recorded by donor ad3d113; no signed query is retained.
_UK_ONNX_CDN = (
    'https://us.aws.cdn.hf.co/xet-bridge-us/64949e47c841c90374a1fb82/'
    'f05c77acf726e7aa408f10a8e96b9ef7860128a31e74cf704838ffce45133991'
)


def test_pinned_ukrainian_model_redirect_accepts_exact_reviewed_cdn(setup):
    request = setup.urllib.request.Request(_PINNED_UK_ONNX)
    redirected = setup._Redirects().redirect_request(
        request, None, 302, 'Found', {}, _UK_ONNX_CDN)
    assert redirected.full_url == _UK_ONNX_CDN
    assert redirected.get_method() == 'GET'


@pytest.mark.parametrize('corrupt', [False, True], ids=['exact-bytes', 'same-size-corruption'])
def test_cdn_response_still_requires_exact_pinned_content(setup, tmp_path, monkeypatch, corrupt):
    raw = b'synthetic fixed public voice input'
    record = {'name': 'synthetic.onnx', 'bytes': len(raw),
              'sha256': hashlib.sha256(raw).hexdigest(), 'url': _PINNED_UK_ONNX}
    response = BytesIO(b'x' * len(raw) if corrupt else raw)
    response.geturl = lambda: _UK_ONNX_CDN
    response.status = 200
    monkeypatch.setattr(setup, '_preparer',
                        lambda: SimpleNamespace(inputs=lambda: {'downloads': [record]}))
    monkeypatch.setattr(setup, '_opener', lambda: SimpleNamespace(open=lambda *a, **k: response))
    if corrupt:
        with pytest.raises(ValueError, match='SHA-256'):
            setup._download(record, tmp_path)
        assert not list(tmp_path.iterdir())
    else:
        assert setup._download(record, tmp_path).read_bytes() == raw
        assert sorted(path.name for path in tmp_path.iterdir()) == [record['name']]


@pytest.mark.parametrize('url', [
    'https://us.aws.cdn.hf.co.unreviewed.example/model.onnx',
    'https://unreviewed.us.aws.cdn.hf.co/model.onnx',
], ids=['suffix-lookalike', 'unreviewed-subdomain'])
def test_cdn_admission_does_not_admit_host_patterns(setup, url):
    with pytest.raises(ValueError, match='reviewed HTTPS'):
        setup._remote_url(url)
