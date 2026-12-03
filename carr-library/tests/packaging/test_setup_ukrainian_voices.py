"""Setup behavior; actual pinned model/native execution has a separate Windows gate."""
import hashlib
from io import BytesIO
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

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


def test_bundle_without_admitted_native_runtime_is_not_ready(setup, tmp_path, monkeypatch):
    from carr_library import native_runtime
    (tmp_path / 'bundle-manifest.json').write_text('{}')
    monkeypatch.setattr(setup, '_installation_root', lambda: tmp_path)
    monkeypatch.setattr(native_runtime, '_bundle_admission', lambda root: (None, 'digest'))
    with pytest.raises(ValueError, match='SetupLocalNative.cmd'):
        setup._native_bundle()


_PINNED_UK_ONNX = (
    'https://huggingface.co/rhasspy/piper-voices/resolve/'
    '0f820d155f56c1eff931a0089e248431b2194181/'
    'uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx'
)
# Observed HEAD redirect for that unchanged revision; no signed query is retained.
_UK_ONNX_CDN = (
    'https://us.aws.cdn.hf.co/xet-bridge-us/64949e47c841c90374a1fb82/'
    'f05c77acf726e7aa408f10a8e96b9ef7860128a31e74cf704838ffce45133991'
)


def test_pinned_ukrainian_model_redirect_accepts_exact_observed_cdn(setup):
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
