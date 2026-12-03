"""Owner setup boundary tests; no dependency installation or model inference."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('musicgen_setup_test', ROOT / 'packaging/setup_local_musicgen.py')
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


def support(tmp_path):
    target = tmp_path / 'support'
    shutil.copytree(ROOT / 'packaging/musicgen-setup', target)
    path = target / 'source-lock.json'
    return path, json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def test_exact_public_wheel_candidate_has_no_source_archive(tmp_path):
    path, lock = support(tmp_path)
    result = setup.inputs(path, qualification=True)
    assert len(result['wheels']) == 29
    assert sum(row['bytes'] for row in result['wheels']) == 236069254
    assert all(row['filename'].endswith('.whl') for row in result['wheels'])
    assert not {'av', 'pesq', 'audiocraft'} & {row['name'].lower() for row in result['wheels']}
    assert result['python'] == '3.11.18'


def test_owner_refuses_unqualified_candidate(tmp_path):
    path, lock = support(tmp_path)
    lock['windows_qualified'] = False
    write(path, lock)
    with pytest.raises(ValueError, match='Windows qualification'):
        setup.inputs(path)


def test_owner_acceptance_uses_exact_same_immutable_inputs(tmp_path):
    path, lock = support(tmp_path)
    candidate = setup.inputs(path, qualification=True)
    lock['windows_qualified'] = True  # Synthetic gate-state unit fixture, not runtime evidence.
    write(path, lock)
    owner = setup.inputs(path)
    assert owner['wheels'] == candidate['wheels']
    assert owner['model'] == candidate['model']


@pytest.mark.parametrize('key,value', [
    ('schema', 'unknown'), ('python', '3.11.9'), ('architecture', 'x86'),
    ('backend', {}), ('model', {}), ('versions', {'torch': '2.1.0+cpu'}),
    ('notices', {}),
])
def test_changed_closure_refused(tmp_path, key, value):
    path, lock = support(tmp_path)
    lock[key] = value
    write(path, lock)
    with pytest.raises(ValueError):
        setup.inputs(path, qualification=True)


@pytest.mark.parametrize('name', ['TRANSFORMERS_LICENSE.txt', 'MUSICGEN_MODEL_CARD.md'])
def test_original_license_and_model_card_required(tmp_path, name):
    path, lock = support(tmp_path)
    (path.parent / name).write_bytes(b'unreviewed notice')
    with pytest.raises(ValueError, match='notice changed'):
        setup.inputs(path, qualification=True)


@pytest.mark.parametrize('change', [
    'missing', 'duplicate', 'source', 'extra', 'unknown-name', 'wrong-version',
    'hashless', 'zero-size', 'boolean-size', 'host', 'http', 'credentials',
    'fragment', 'filename', 'unknown-field',
])
def test_wheel_admission_fails_closed(tmp_path, change):
    path, lock = support(tmp_path)
    row = lock['wheels'][0]
    if change == 'missing':
        lock['wheels'].pop()
    elif change == 'duplicate':
        lock['wheels'][-1] = copy.deepcopy(row)
    elif change == 'source':
        row['filename'] = 'transformers-4.33.3.tar.gz'
    elif change == 'extra':
        lock['wheels'].append(copy.deepcopy(row))
    elif change == 'unknown-name':
        row['name'] = 'audiocraft'
    elif change == 'wrong-version':
        row['version'] = '4.34.0'
    elif change == 'hashless':
        row['sha256'] = ''
    elif change == 'zero-size':
        row['bytes'] = 0
    elif change == 'boolean-size':
        row['bytes'] = True
    elif change == 'host':
        row['url'] = row['url'].replace('files.pythonhosted.org', 'example.invalid')
    elif change == 'http':
        row['url'] = row['url'].replace('https:', 'http:')
    elif change == 'credentials':
        row['url'] = row['url'].replace('https://', 'https://user:secret@')
    elif change == 'fragment':
        row['url'] += '#wrong'
    elif change == 'filename':
        row['filename'] = 'other-1-py3-none-any.whl'
    else:
        row['unreviewed'] = True
    write(path, lock)
    with pytest.raises(ValueError):
        setup.inputs(path, qualification=True)


def test_duplicate_json_key_is_refused(tmp_path):
    path, lock = support(tmp_path)
    raw = path.read_text().rstrip()
    path.write_text(raw[:-1] + ',"python":"3.11.18"}')
    with pytest.raises(ValueError, match='Duplicate'):
        setup.inputs(path, qualification=True)


@pytest.mark.parametrize('acceptance', [False, None, 1, 'YES'])
def test_consent_precedes_any_acquisition_or_directory_creation(tmp_path, monkeypatch, acceptance):
    monkeypatch.setattr(setup, 'inputs', lambda *a, **k: pytest.fail('Must reject consent first'))
    output = tmp_path / 'new-component'
    with pytest.raises(ValueError, match='Explicit acceptance'):
        setup.prepare(output, accept_personal_noncommercial=acceptance)
    assert not output.exists()


def test_physical_prefix_does_not_inherit_parent_packages_or_launchers(tmp_path):
    base = tmp_path / 'cpython'
    (base / 'Lib/site-packages').mkdir(parents=True)
    (base / 'Scripts').mkdir()
    (base / 'Lib/stdlib.py').write_bytes(b'original stdlib')
    (base / 'Lib/site-packages/ambient.py').write_bytes(b'do not inherit')
    (base / 'Scripts/pip.exe').write_bytes(b'launcher bound to old prefix')
    (base / 'python.exe').write_bytes(b'original interpreter')
    target = tmp_path / 'copy'
    setup._copy_prefix(base, target)
    assert (target / 'python.exe').read_bytes() == b'original interpreter'
    assert (target / 'Lib/stdlib.py').read_bytes() == b'original stdlib'
    assert (target / 'Lib/site-packages').is_dir()
    assert list((target / 'Lib/site-packages').iterdir()) == []
    assert not (target / 'Scripts').exists()
    assert (base / 'Lib/site-packages/ambient.py').read_bytes() == b'do not inherit'


@pytest.mark.parametrize('destination', ['application', 'application/components/new', 'application/.venv',
                                         'application/runtime/new', '.'])
def test_setup_cannot_write_inside_or_over_installed_core(tmp_path, monkeypatch, destination):
    core = tmp_path / 'application'
    (core / '.venv').mkdir(parents=True)
    (core / 'runtime').mkdir()
    monkeypatch.setattr(sys, 'prefix', str(core / '.venv'))
    monkeypatch.setattr(sys, 'base_prefix', str(core / 'runtime'))
    with pytest.raises(ValueError, match='outside the installed'):
        setup.external_output(tmp_path / destination)


def test_external_component_folder_is_admitted(tmp_path, monkeypatch):
    core = tmp_path / 'application'
    (core / '.venv').mkdir(parents=True)
    (core / 'runtime').mkdir()
    monkeypatch.setattr(sys, 'prefix', str(core / '.venv'))
    monkeypatch.setattr(sys, 'base_prefix', str(core / 'runtime'))
    assert setup.external_output(tmp_path / 'component') == tmp_path / 'component'


def test_child_environment_drops_ambient_network_and_python_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv('SSLKEYLOGFILE', str(tmp_path / 'secret-keylog'))
    monkeypatch.setenv('PYTHONPATH', '/ambient')
    monkeypatch.setenv('HTTP_PROXY', 'http://ambient.invalid')
    monkeypatch.setenv('PIP_INDEX_URL', 'https://ambient.invalid')
    original = dict(setup.os.environ)
    env = setup.child_environment(tmp_path)
    assert not {'SSLKEYLOGFILE', 'PYTHONPATH', 'HTTP_PROXY', 'PIP_INDEX_URL'} & env.keys()
    assert env['PYTHONDONTWRITEBYTECODE'] == '1'
    assert dict(setup.os.environ) == original


def test_tls_context_creates_no_ambient_keylog(tmp_path, monkeypatch):
    target = tmp_path / 'ssl-keylog'
    monkeypatch.setenv('SSLKEYLOGFILE', str(target))
    setup.opener(setup.INDEX_HOSTS)
    assert not target.exists()


@pytest.mark.parametrize('case', ['hash', 'size', 'bound'])
def test_failed_download_removes_only_its_owned_partial(tmp_path, monkeypatch, case):
    data = b'original public bytes'
    url = 'https://files.pythonhosted.org/original.whl'
    class Incoming(io.BytesIO):
        def geturl(self):
            return url
    class Opener:
        def open(self, *a, **k):
            return Incoming(data)
    monkeypatch.setattr(setup, 'opener', lambda _: Opener())
    target = tmp_path / 'new.whl'
    sibling = tmp_path / 'existing.whl'
    sibling.write_bytes(b'preserve')
    checksum = hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError):
        setup.acquire(url, target, expected_sha='0' * 64 if case == 'hash' else checksum,
                      exact_bytes=len(data) + 1 if case == 'size' else None,
                      maximum=1 if case == 'bound' else 1024)
    assert not target.exists()
    assert sibling.read_bytes() == b'preserve'


def test_download_never_replaces_preexisting_file(tmp_path, monkeypatch):
    target = tmp_path / 'existing.whl'
    target.write_bytes(b'preserve')
    monkeypatch.setattr(setup, 'opener', lambda _: pytest.fail('No request may start'))
    with pytest.raises(FileExistsError):
        setup.acquire('https://files.pythonhosted.org/original.whl', target, expected_sha='0' * 64)
    assert target.read_bytes() == b'preserve'


def test_wheel_requires_root_metadata(tmp_path):
    target = tmp_path / 'one-1-py3-none-any.whl'
    with zipfile.ZipFile(target, 'w') as archive:
        archive.writestr('nested/one-1.dist-info/METADATA', 'Name: one\nVersion: 1\n')
    with pytest.raises(ValueError, match='metadata'):
        setup.wheel_records(tmp_path, {'one': '1'})


def test_installed_runtime_cannot_keep_ambient_distributions():
    with pytest.raises(ValueError, match='closure'):
        setup.admitted_installed_versions([{'name': 'one', 'version': '1'},
                                            {'name': 'ambient', 'version': '2'}], {'one': '1'})


def test_inert_plan_preserves_data_and_starts_no_worker(tmp_path, monkeypatch, capsys):
    lock = setup.inputs(qualification=True)
    lock = copy.deepcopy(lock); lock['windows_qualified'] = True
    monkeypatch.setattr(setup, 'inputs', lambda: lock)
    monkeypatch.setattr(setup, 'default_output', lambda: tmp_path / 'new-component')
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('Plan must be inert'))
    assert setup.main.__wrapped__(['--plan']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['backend']['name'] == 'transformers'
    assert result['model']['license'] == 'CC-BY-NC-4.0'
    assert not (tmp_path / 'new-component').exists()


@pytest.mark.parametrize('host,accepted', [('us.aws.cdn.hf.co', True),
                                          ('us.aws.cdn.hf.co.example.invalid', False)])
def test_actual_model_cdn_redirect_is_literal_and_hash_bound(host, accepted):
    import urllib.request
    request = urllib.request.Request('https://huggingface.co/facebook/musicgen-small/resolve/pin/model.safetensors')
    handler = setup.CheckedRedirect(setup.MODEL_HOSTS)
    target = 'https://' + host + '/xet-bridge-us/public-asset'
    if accepted:
        result = handler.redirect_request(request, None, 302, 'Found', {}, target)
        assert result.full_url == target
    else:
        with pytest.raises(ValueError, match='HTTPS source hosts'):
            handler.redirect_request(request, None, 302, 'Found', {}, target)


def native_fixture(tmp_path, monkeypatch):
    from types import SimpleNamespace
    source, runtime, provenance = (tmp_path / 'native', tmp_path / 'runtime', tmp_path / 'provenance')
    source.mkdir(); runtime.mkdir()
    host = {'vcruntime140.dll': b'cpython-vc', 'vcruntime140_1.dll': b'cpython-vc1'}
    native = {'msvcp140.dll': b'reviewed-cpp', 'msvcp140_1.dll': b'reviewed-cpp1'}
    for name, data in host.items():
        (runtime / name).write_bytes(data)
    files = {}
    payloads = {'bin/' + name: data for name, data in native.items()}
    payloads.update({'README.txt': b'private-local notice',
                     'licenses/LICENSE.TXT': b'unchanged original license',
                     'licenses/LICENSE.RTF': b'unchanged original rich text',
                     'licenses/LICENSE.DOCX': b'unchanged original document',
                     'provenance/source-lock.json': b'original source lock',
                     'provenance/pe-compatibility.json': b'original native observation'})
    for name, data in payloads.items():
        p = source / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        files[name] = hashlib.sha256(data).hexdigest()
    inner = {'files': files}
    manifest = source / 'native-manifest.json'
    write(manifest, inner)
    inner_hash = setup.digest(manifest)
    admitted = {'manifest_sha256': inner_hash}
    fake = SimpleNamespace(
        MAX_BYTES=4*1024**2, MANIFEST='native-manifest.json',
        HOST_DLLS={name: hashlib.sha256(data).hexdigest() for name, data in host.items()},
        DLLS={name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in native.items()},
        verify_native_runtime=lambda _: admitted,
        _read_snapshot=lambda p: (json.loads(p.read_text()), setup.digest(p)),
    )
    monkeypatch.setattr(setup, 'NATIVE', fake)
    return source, runtime, provenance, admitted, payloads


def test_original_native_staging_preserves_all_notices_and_host_dlls(tmp_path, monkeypatch):
    source, runtime, provenance, admitted, payloads = native_fixture(tmp_path, monkeypatch)
    original_host = {n: (runtime / n).read_bytes() for n in setup.NATIVE.HOST_DLLS}
    assert setup._stage_native_runtime(source, runtime, provenance, admitted) == admitted
    for name, data in payloads.items():
        assert (provenance / name).read_bytes() == data
    for name in setup.NATIVE.DLLS:
        assert (runtime / name).read_bytes() == (source / 'bin' / name).read_bytes()
    assert {n: (runtime / n).read_bytes() for n in original_host} == original_host


@pytest.mark.parametrize('case', ['host-changed', 'collision', 'source-changed', 'admission-changed', 'inner-changed'])
def test_original_native_staging_fails_before_unreviewed_dll_use(tmp_path, monkeypatch, case):
    source, runtime, provenance, admitted, _ = native_fixture(tmp_path, monkeypatch)
    if case == 'host-changed':
        (runtime / 'vcruntime140.dll').write_bytes(b'changed')
    elif case == 'collision':
        (runtime / 'msvcp140.dll').write_bytes(b'existing owner bytes')
    elif case == 'source-changed':
        (source / 'bin/msvcp140.dll').write_bytes(b'changed')
    elif case == 'admission-changed':
        admitted = {'manifest_sha256': '0' * 64}
    else:
        (source / 'native-manifest.json').write_text('{"files":{}}')
    with pytest.raises(ValueError):
        setup._stage_native_runtime(source, runtime, provenance, admitted)
    if case == 'collision':
        assert (runtime / 'msvcp140.dll').read_bytes() == b'existing owner bytes'
    else:
        assert not (runtime / 'msvcp140.dll').exists()


@pytest.mark.parametrize('external_vc', [True, False])
def test_actual_probe_function_refuses_borrowed_vc_modules(external_vc):
    import ast
    node = next(n for n in ast.parse(setup.NATIVE_PROBE).body
                if isinstance(n, ast.FunctionDef) and n.name == 'require_bundled_native_modules')
    row = {'name': 'msvcp140.dll', 'vc_or_openmp': True,
           'in_bundled_runtime': not external_vc}
    namespace = {'loaded_modules': lambda _: [row]}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<actual-native-probe>', 'exec'), namespace)
    report = {}
    if external_vc:
        with pytest.raises(ValueError, match='outside the acquired runtime'):
            namespace['require_bundled_native_modules'](report, Path('runtime'), phase='actual-torch-import')
    else:
        namespace['require_bundled_native_modules'](report, Path('runtime'), phase='actual-torch-import')
        assert report['loaded_vc_or_openmp_all_bundled'] is True


def test_download_preserves_file_that_appears_before_exclusive_creation(tmp_path, monkeypatch):
    target = tmp_path / 'race.whl'
    url = 'https://files.pythonhosted.org/race.whl'
    class Incoming(io.BytesIO):
        def geturl(self):
            return url
    class Opener:
        def open(self, *a, **k):
            target.write_bytes(b'foreign owner file')
            return Incoming(b'original public bytes')
    monkeypatch.setattr(setup, 'opener', lambda _: Opener())
    with pytest.raises(FileExistsError):
        setup.acquire(url, target, expected_sha='0' * 64)
    assert target.read_bytes() == b'foreign owner file'


@pytest.mark.parametrize('replace_parent', [False, True])
def test_download_preserves_replacement_after_stream_close(tmp_path, monkeypatch, replace_parent):
    parent = tmp_path / 'downloads'
    parent.mkdir()
    target = parent / 'race.whl'
    url = 'https://files.pythonhosted.org/race.whl'
    data = b'original public bytes'
    actual_sha256 = hashlib.sha256
    checksum = actual_sha256(data).hexdigest()
    class Incoming(io.BytesIO):
        def geturl(self):
            return url
    class Opener:
        def open(self, *a, **k):
            return Incoming(data)
    class ObservedHash:
        def __init__(self):
            self.inner = actual_sha256()
        def update(self, block):
            self.inner.update(block)
        def hexdigest(self):
            if replace_parent:
                parent.rename(tmp_path / 'original-downloads')
                parent.mkdir()
            else:
                target.rename(parent / 'original-owned.whl')
            target.write_bytes(b'foreign replacement')
            return self.inner.hexdigest()
    monkeypatch.setattr(setup, 'opener', lambda _: Opener())
    monkeypatch.setattr(setup.hashlib, 'sha256', ObservedHash)
    with pytest.raises(ValueError, match='ownership'):
        setup.acquire(url, target, expected_sha=checksum, exact_bytes=len(data))
    assert target.read_bytes() == b'foreign replacement'


# These process-boundary fixtures are source tests, not native import or model
# inference evidence. The Windows qualification executes the unchanged probe.
_CACHE_HUB_ALIASES = (
    'HUGGINGFACE_HUB_CACHE', 'HF_HUB_CACHE', 'TRANSFORMERS_CACHE',
    'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE',
)


def _native_success(output):
    output.write(json.dumps({
        'native_imports_status': 'PASS',
        'loaded_vc_or_openmp_all_bundled': True,
        'external_vc_or_openmp_modules': [],
    }).encode('utf-8'))


def test_native_probe_binds_and_warms_own_cache_before_seal(tmp_path, monkeypatch):
    from types import SimpleNamespace
    root = tmp_path / 'component'
    root.mkdir()
    foreign = tmp_path / 'foreign-cache'
    foreign.mkdir()
    sentinel = foreign / 'version.txt'
    sentinel.write_bytes(b'foreign owner data')
    environment = {name: str(foreign) for name in
                   (*_CACHE_HUB_ALIASES, 'HF_HOME', 'TORCH_HOME')}
    before = dict(environment)
    marker = root / 'hf-cache' / 'hub' / 'version.txt'

    def run(command, **kwargs):
        assert command[-1] == setup.NATIVE_PROBE
        selected = kwargs['env']
        assert selected['HF_HOME'] == str(root / 'hf-cache')
        assert selected['TORCH_HOME'] == str(root / 'torch-cache')
        assert all(selected[name] == str(marker.parent) for name in _CACHE_HUB_ALIASES)
        assert not marker.exists()
        assert marker.parent.is_dir()
        # Exact upstream 4.33.3 import effect; the real probe is executed in CI.
        marker.write_bytes(b'1')
        _native_success(kwargs['stdout'])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(setup.subprocess, 'run', run)
    report = setup.verify_runtime_child(root / 'runtime' / 'python.exe',
                                        environment, cache_root=root)
    assert report['native_imports_status'] == 'PASS'
    assert environment == before
    assert marker.read_bytes() == b'1'
    assert sentinel.read_bytes() == b'foreign owner data'
    assert sorted(path.name for path in foreign.iterdir()) == ['version.txt']


@pytest.mark.parametrize('marker_bytes', [None, b'0'], ids=['missing-marker', 'wrong-version'])
def test_native_success_cannot_hide_missing_cache_warmup(tmp_path, monkeypatch, marker_bytes):
    from types import SimpleNamespace
    root = tmp_path / 'component'
    root.mkdir()

    def run(command, **kwargs):
        if marker_bytes is not None:
            cache = Path(kwargs['env']['TRANSFORMERS_CACHE'])
            (cache / 'version.txt').write_bytes(marker_bytes)
        _native_success(kwargs['stdout'])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(setup.subprocess, 'run', run)
    with pytest.raises((FileNotFoundError, ValueError)):
        setup.verify_runtime_child(root / 'runtime' / 'python.exe', {}, cache_root=root)


def test_asset_preparation_preserves_actual_import_cache_marker(tmp_path, monkeypatch):
    root = tmp_path / 'component'
    marker = root / 'hf-cache' / 'hub' / 'version.txt'
    marker.parent.mkdir(parents=True)
    marker.write_bytes(b'1')
    payload = b'{}'
    expected = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(setup.backend, 'ASSETS', (('config.json', len(payload), expected),))

    def acquire(url, target, **kwargs):
        assert kwargs['expected_sha'] == expected
        assert kwargs['exact_bytes'] == len(payload)
        with Path(target).open('xb') as stream:
            stream.write(payload)

    monkeypatch.setattr(setup, 'acquire', acquire)
    records = setup.prepare_assets(root)
    assert records == [{'name': 'config.json', 'bytes': len(payload), 'sha256': expected}]
    assert marker.read_bytes() == b'1'
    assert sorted(path.name for path in marker.parent.iterdir()) == ['version.txt']


@pytest.mark.parametrize('kind', ['file', 'link'])
def test_asset_preparation_rejects_nonordinary_warm_cache_before_acquisition(
        tmp_path, monkeypatch, kind):
    root = tmp_path / 'component'
    root.mkdir()
    cache = root / 'hf-cache'
    foreign = tmp_path / 'foreign-cache'
    (foreign / 'hub').mkdir(parents=True)
    if kind == 'file':
        cache.write_bytes(b'not a directory')
    else:
        cache.symlink_to(foreign, target_is_directory=True)
    monkeypatch.setattr(setup, 'acquire', lambda *a, **k: pytest.fail('Cache admission must happen first'))
    with pytest.raises(ValueError, match='ordinary|Links'):
        setup.prepare_assets(root)
    assert not (root / 'model').exists()
    assert list((foreign / 'hub').iterdir()) == []
