"""Private setup contracts with independent public data, never supplied ASR.

The inert interpreter and model fixtures are not executed. These checks prove
copy, preparation, admission and failure contracts, not recognition quality.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library import transcription_setup as setup
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.transcription_receipt import DEFAULT_SETTINGS
from carr_library.transcription_service import review_runtime


SYNTHETIC = b'''# Independent public fixture, not the supplied worker.
class Worker:
    def transcribe_one(self, item, settings):
        try:
            segments, info = self.model.transcribe(item['path'], language=settings['language'])
        except TypeError:
            segments, info = self.model.transcribe(item['path'])
        return segments, info

def _v43_settings_attempts(base):
    return [('changed', {'example': 'synthetic'})]
'''


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def local(tmp_path, monkeypatch):
    library = LibraryApp(tmp_path / 'library')
    source = tmp_path / 'original.py'
    source.write_bytes(SYNTHETIC)
    installation = tmp_path / 'standalone'
    installation.mkdir()
    data = {
        'python.exe': b'Independent inert interpreter fixture',
        'LICENSE.txt': b'Public independent fixture; not model rights',
        'models/tiny/model.bin': b'Independent inert model fixture',
        'models/tiny/config.json': b'{}',
        'models/tiny/tokenizer.json': b'{}',
    }
    for name, raw in data.items():
        path = installation / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    preparer = setup._preparer()
    monkeypatch.setattr(preparer, 'SOURCE_BYTES', len(SYNTHETIC))
    monkeypatch.setattr(preparer, 'SOURCE_SHA256', sha256(SYNTHETIC).hexdigest())
    candidate = preparer.prepare(SYNTHETIC)
    monkeypatch.setattr(setup, 'SOURCE_BYTES', len(SYNTHETIC))
    monkeypatch.setattr(setup, 'SOURCE_SHA256', sha256(SYNTHETIC).hexdigest())
    monkeypatch.setattr(setup, 'PREPARED_SHA256', sha256(candidate).hexdigest())
    monkeypatch.setattr(setup, '_preparer', lambda: preparer)
    probes = []
    def probe(root, interpreter, cancelled):
        assert (root / interpreter).read_bytes() == data['python.exe']
        assert not cancelled()
        probes.append((root, interpreter))
        return {'fixture': 'locations only; native recognition was not executed'}
    monkeypatch.setattr(setup, '_probe', probe)
    return SimpleNamespace(source=source, installation=installation,
        library=Path(library.root), output=tmp_path / 'prepared',
        original=data, candidate=candidate, probes=probes)


def inspect(local):
    return setup.inspect_installation(local.source, local.installation, local.library)


def prepare(local, *, review=None, **overrides):
    values = dict(interpreter='python.exe', model='models/tiny', name='Private Whisper',
                  languages=('uk', 'en'), rights='Owner authorized local fixture use', consent=True)
    values.update(overrides)
    return setup.prepare_installation(review or inspect(local), local.output, **values)


def assert_no_output(local):
    assert not local.output.exists()
    assert not tuple(local.output.parent.glob('.transcription-setup-*'))


def test_production_source_and_first_party_helpers_keep_exact_reviewed_pins(tmp_path, monkeypatch):
    assert setup.SOURCE_BYTES == 37_974
    assert setup.SOURCE_SHA256 == '1df2a1694b35bdf69dab614f91f1e8dea99716dfb039182ef5b83ca5ccb46ec9'
    assert setup.PREPARED_SHA256 == '992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08'
    for name, digest in setup.HELPERS.items():
        assert sha256(setup._helper_bytes(name)).hexdigest() == digest
    source = tmp_path / 'unreviewed.py'
    source.write_bytes(b'x' * setup.SOURCE_BYTES)
    module = setup._preparer()
    monkeypatch.setattr(module, 'prepare', lambda raw: pytest.fail('Unreviewed source was transformed'))
    monkeypatch.setattr(setup, '_preparer', lambda: module)
    with pytest.raises(ValueError):
        setup._prepared_source(source)


def test_inspection_is_read_only_and_finds_interpreter_and_model(local):
    before = snapshot(local.source.parent)
    review = inspect(local)
    assert review.interpreters == ('python.exe',)
    assert review.models == ('models/tiny',)
    assert len(review.inventory) == 5
    assert review.bytes == sum(map(len, local.original.values()))
    assert snapshot(local.source.parent) == before
    assert local.probes == []


def test_fresh_output_reuses_preparer_bridge_and_complete_runtime_admission(local):
    before = snapshot(local.installation)
    result = prepare(local)
    assert result['status'] == 'PREPARED_NOT_EXECUTED'
    assert Path(result['manifest']) == local.output / 'installation' / setup.MANIFEST
    assert Path(result['receipt']) == local.output / setup.RECEIPT
    manifest = LocalModelManifest.load(result['manifest'], engine='supplied-whisper')
    manifest.verify(require_complete=True, require_unlinked=True)
    assert manifest.manifest_sha256 == result['manifest_sha256']
    assert manifest.personal_noncommercial is True
    assert manifest.license == 'Owner authorized local fixture use'
    assert (manifest.root / 'supplied_v43.py').read_bytes() == local.candidate
    assert (manifest.root / 'supplied_asr_v43_bridge.py').read_bytes() == setup._helper_bytes('supplied_asr_v43_bridge.py')
    assert snapshot(manifest.root / 'payload') == before
    admitted = review_runtime(result['manifest'], dict(DEFAULT_SETTINGS,
        model='tiny', language='uk', device='cpu', compute_type='int8', task='transcribe'))
    receipt = json.loads(Path(result['receipt']).read_text(encoding='utf-8'))
    assert receipt['status'] == 'PREPARED_NOT_EXECUTED'
    assert receipt['inference'] == receipt['native_model_quality'] == 'NOT_RUN'
    assert receipt['source_sha256'] == sha256(SYNTHETIC).hexdigest()
    assert receipt['prepared_sha256'] == sha256(local.candidate).hexdigest()
    assert receipt['manifest_sha256'] == manifest.manifest_sha256
    assert receipt['model_sha256'] == admitted.model_sha256
    assert receipt['manifest'] == 'installation/local-model.json'
    assert receipt['personal_noncommercial'] is True and receipt['consent'] is True
    assert receipt['rights'] == manifest.license
    assert len(local.probes) == 1
    assert snapshot(local.installation) == before and local.source.read_bytes() == SYNTHETIC
    assert not tuple(local.output.parent.glob('.transcription-setup-*'))
    for name in before:
        assert not os.path.samefile(local.installation / name, manifest.root / 'payload' / name)


@pytest.mark.parametrize('changed', [
    {'consent': False}, {'consent': 1}, {'languages': ()}, {'languages': ('uk', 'uk')},
    {'languages': ('invalid',)}, {'rights': ''}, {'interpreter': '../python.exe'},
    {'model': 'not-selected'},
])
def test_invalid_consent_and_selections_never_publish(local, changed):
    with pytest.raises((TypeError, ValueError)):
        prepare(local, **changed)
    assert_no_output(local)
    assert not local.probes


@pytest.mark.parametrize('change', ['source', 'same-size-runtime', 'added-file', 'missing-model', 'venv'])
def test_changed_reviewed_inputs_fail_before_publication(local, change):
    review = inspect(local)
    if change == 'source':
        local.source.write_bytes(SYNTHETIC + b'\n')
    elif change == 'same-size-runtime':
        path = local.installation / 'python.exe'
        before = path.stat()
        path.write_bytes(b'X' * before.st_size)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    elif change == 'added-file':
        (local.installation / 'added.dat').write_bytes(b'new')
    elif change == 'missing-model':
        (local.installation / 'models/tiny/model.bin').unlink()
    else:
        (local.installation / 'pyvenv.cfg').write_text('home = elsewhere', encoding='utf-8')
    with pytest.raises((ValueError, RuntimeError, OSError)):
        prepare(local, review=review)
    assert_no_output(local)


def test_relocated_virtual_environment_is_not_claimed_portable(local):
    (local.installation / 'pyvenv.cfg').write_text('home = elsewhere', encoding='utf-8')
    with pytest.raises(ValueError, match='virtual|venv'):
        inspect(local)
    assert not local.probes


def test_hard_linked_runtime_files_are_refused(local):
    os.link(local.installation / 'python.exe', local.installation / 'alias.exe')
    with pytest.raises(ValueError, match='independent|hard link'):
        inspect(local)
    assert_no_output(local)


def test_existing_output_is_unchanged(local):
    local.output.mkdir()
    sentinel = local.output / 'keep.txt'
    sentinel.write_text('original', encoding='utf-8')
    with pytest.raises(FileExistsError):
        prepare(local)
    assert sentinel.read_text(encoding='utf-8') == 'original'
    assert tuple(local.output.iterdir()) == (sentinel,)


def test_output_cannot_overlap_the_reviewed_installation(local):
    local.output = local.installation / 'nested'
    with pytest.raises(ValueError):
        prepare(local)
    assert_no_output(local)


def test_probe_failure_removes_only_own_stage(local, monkeypatch):
    unrelated = local.output.parent / '.transcription-setup-unrelated'
    unrelated.mkdir()
    (unrelated / 'keep.txt').write_text('keep', encoding='utf-8')
    def fail(*args):
        raise ValueError('Synthetic dependency location failure')
    monkeypatch.setattr(setup, '_probe', fail)
    with pytest.raises(ValueError, match='dependency location'):
        prepare(local)
    assert not local.output.exists()
    assert tuple(local.output.parent.glob('.transcription-setup-*')) == (unrelated,)
    assert (unrelated / 'keep.txt').read_text(encoding='utf-8') == 'keep'


def test_cancelled_review_never_creates_output(local):
    review = inspect(local)
    with pytest.raises(InterruptedError):
        prepare(local, review=review, cancelled=lambda: True)
    assert_no_output(local)


def test_probe_created_cache_invalidates_complete_inventory(local, monkeypatch):
    def mutate(root, interpreter, cancelled):
        (root / 'cache.pyc').write_bytes(b'Unexpected interpreter output')
        return {'fixture': 'not recognition'}
    monkeypatch.setattr(setup, '_probe', mutate)
    with pytest.raises(ValueError, match='manifest|inventory'):
        prepare(local)
    assert_no_output(local)


def test_post_move_sync_failure_keeps_published_output_for_review(local, monkeypatch):
    original = setup.jobs.publish_noreplace
    def fail_after_move(*args, **kwargs):
        result = original(*args, **kwargs)
        if Path(args[1]) == local.output:
            raise OSError('Synthetic post-move synchronization failure')
        return result
    monkeypatch.setattr(setup.jobs, 'publish_noreplace', fail_after_move)
    with pytest.raises(setup.PublishedSetupError) as caught:
        prepare(local)
    assert caught.value.destination == local.output
    assert local.output.is_dir()
    LocalModelManifest.load(local.output / 'installation' / setup.MANIFEST).verify(
        require_complete=True, require_unlinked=True)
    assert not tuple(local.output.parent.glob('.transcription-setup-*'))


def test_missing_interpreter_is_explicit(local):
    (local.installation / 'python.exe').unlink()
    with pytest.raises(ValueError, match='Python|interpreter'):
        inspect(local)


def test_multiple_complete_models_are_discovered_without_silent_choice(local):
    for name in ('model.bin', 'config.json', 'tokenizer.json'):
        path = local.installation / 'models/base' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'Independent model fixture')
    assert inspect(local).models == ('models/base', 'models/tiny')


def probe_reply():
    packages = ('faster_whisper', 'ctranslate2', 'av', 'onnxruntime',
                'numpy', 'tokenizers', 'huggingface_hub')
    return dict(executable='python.exe', prefix='.', base_prefix='.',
        version='3.14.5', paths=['Lib'], packages={name: {
            'origin': 'Lib/' + name + '/__init__.py',
            'version': 'synthetic', 'distribution_root': 'Lib'} for name in packages})


def test_dependency_location_probe_uses_owned_isolated_offline_command(tmp_path, monkeypatch):
    from carr_library.audio import engines
    root = tmp_path / 'standalone'
    root.mkdir()
    (root / 'python.exe').write_bytes(b'not executed')
    calls = []
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return json.dumps(probe_reply()).encode('utf-8')
    monkeypatch.setattr(engines, '_run', run)
    result = setup._probe(root, 'python.exe', lambda: False)
    assert result == probe_reply()
    argv, kwargs = calls[0]
    assert argv[:6] == [str(root / 'python.exe'), '-I', '-B', '-X', 'utf8', '-c']
    assert argv[-1] == str(root)
    assert kwargs['cwd'] == root and kwargs['timeout'] == 60
    assert kwargs['env']['HF_HUB_OFFLINE'] == '1'
    assert kwargs['env']['PYTHONDONTWRITEBYTECODE'] == '1'
    assert kwargs['env']['OMP_NUM_THREADS'] == '1'


def test_dependency_probe_rejects_incomplete_reply(tmp_path, monkeypatch):
    from carr_library.audio import engines
    root = tmp_path / 'standalone'
    root.mkdir()
    (root / 'python.exe').write_bytes(b'not executed')
    monkeypatch.setattr(engines, '_run', lambda *args, **kwargs: b'{}')
    with pytest.raises(ValueError):
        setup._probe(root, 'python.exe', lambda: False)


@pytest.mark.parametrize('external', [False, True], ids=['missing-local-stdlib-zip', 'external-search-path'])
def test_real_probe_execution_admits_missing_local_zip_but_rejects_external_path(tmp_path, external):
    # Execute the actual probe in an isolated real Python process. Only its
    # interpreter-location namespace and independent package metadata are
    # fixtures; no completed JSON result or ASR package is substituted.
    root = tmp_path / 'standalone'
    library = root / 'Lib'
    library.mkdir(parents=True)
    executable = root / 'python.exe'
    executable.write_bytes(b'Independent location fixture, not executed')
    packages = {'faster_whisper': 'faster-whisper', 'ctranslate2': 'ctranslate2',
        'av': 'av', 'onnxruntime': 'onnxruntime', 'numpy': 'numpy',
        'tokenizers': 'tokenizers', 'huggingface_hub': 'huggingface-hub'}
    for module, distribution in packages.items():
        package = library / module
        package.mkdir()
        (package / '__init__.py').write_text(
            "raise RuntimeError('Probe must not import model packages')\n", encoding='utf-8')
        metadata = library / (module + '-1.0.dist-info')
        metadata.mkdir()
        (metadata / 'METADATA').write_text(
            'Metadata-Version: 2.1\nName: ' + distribution + '\nVersion: 1.0\n', encoding='utf-8')
    search = tmp_path / 'outside.zip' if external else root / 'python314.zip'
    assert not search.exists()
    wrapper = (
        'import importlib.metadata, importlib.util, json, pathlib, sys\n'
        'root = pathlib.Path(sys.argv[1])\n'
        'sys.executable = str(root / "python.exe")\n'
        'sys.prefix = sys.base_prefix = str(root)\n'
        'sys.path = [sys.argv[2], str(root / "Lib")]\n'
        'exec(compile(' + repr(setup._PROBE) + ', "<actual-setup-probe>", "exec"))\n'
    )
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', wrapper,
        str(root), str(search)], capture_output=True, check=False, timeout=15)
    if external:
        assert result.returncode != 0
        assert b'ValueError' in result.stderr
        assert not result.stdout
    else:
        assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
        receipt = json.loads(result.stdout)
        assert receipt['paths'] == ['python314.zip', 'Lib']
        assert receipt['executable'] == 'python.exe'
        assert set(receipt['packages']) == set(packages)
        assert all(value['version'] == '1.0' for value in receipt['packages'].values())


@pytest.mark.parametrize('name,value', [
    ('escape.pth', '../elsewhere\n'), ('python._pth', '/external\n'),
    ('startup.pth', 'import unwanted\n'), ('windows.pth', 'C:\\external\n'),
])
def test_external_python_paths_and_executable_startup_hooks_are_refused(local, name, value):
    (local.installation / name).write_text(value, encoding='utf-8')
    with pytest.raises(ValueError):
        inspect(local)
    assert not local.probes


def test_local_embedded_python_path_file_is_preserved(local):
    (local.installation / 'Lib').mkdir()
    (local.installation / 'python._pth').write_text('.\nLib\nimport site\n', encoding='utf-8')
    result = prepare(local)
    assert (Path(result['manifest']).parent / 'payload/python._pth').read_text(encoding='utf-8') == '.\nLib\nimport site\n'


def test_raw_rights_provenance_is_retained_under_personal_only_profile(local):
    rights = '  Owner note: authorized local use.\nNo redistribution permission.  '
    result = prepare(local, rights=rights)
    manifest = LocalModelManifest.load(result['manifest'])
    receipt = json.loads(Path(result['receipt']).read_text(encoding='utf-8'))
    assert manifest.license == receipt['rights'] == rights
    assert manifest.personal_noncommercial is True
    assert receipt['personal_noncommercial'] is True


def test_model_directly_under_installation_uses_same_single_root_boundary(local):
    (local.installation / 'models/tiny').rename(local.installation / 'tiny')
    result = prepare(local, model='tiny')
    manifest = LocalModelManifest.load(result['manifest'])
    assert manifest.settings['models_dir'] == 'payload'
    manifest.verify(require_complete=True, require_unlinked=True)


def test_cancellation_during_copy_keeps_original_and_removes_stage(local, monkeypatch):
    review = inspect(local)
    before = snapshot(local.installation)
    stopped = []
    original = setup._copy
    def cancel_after_copy(*args, **kwargs):
        original(*args, **kwargs)
        stopped.append(True)
    monkeypatch.setattr(setup, '_copy', cancel_after_copy)
    with pytest.raises(InterruptedError):
        prepare(local, review=review, cancelled=lambda: bool(stopped))
    assert snapshot(local.installation) == before
    assert_no_output(local)


def test_installed_helpers_are_sealed_only_and_never_fall_back_to_sibling_scripts(tmp_path, monkeypatch):
    raw = {name: setup._helper_bytes(name) for name in setup.HELPERS}
    bundle = tmp_path / 'bundle'
    environment = bundle / '.venv'
    module_path = environment / 'Lib/site-packages/carr_library/transcription_setup.py'
    module_path.parent.mkdir(parents=True)
    module_path.write_text('# independent installed-location fixture', encoding='utf-8')
    unsealed = environment / 'Lib/scripts'
    unsealed.mkdir()
    for name, value in raw.items():
        (unsealed / name).write_bytes(value)
    monkeypatch.setattr(setup, '__file__', str(module_path))
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(prefix=str(environment)))
    for name in raw:
        with pytest.raises(ValueError, match='missing|helper'):
            setup._helper_bytes(name)
    sealed = bundle / 'tools/transcription-setup'
    sealed.mkdir(parents=True)
    for name, value in raw.items():
        (sealed / name).write_bytes(value)
        assert setup._helper_bytes(name) == value
    name = next(iter(raw))
    (sealed / name).write_bytes(raw[name] + b'\n# changed')
    with pytest.raises(ValueError, match='differs|identity|checksum'):
        setup._helper_bytes(name)
