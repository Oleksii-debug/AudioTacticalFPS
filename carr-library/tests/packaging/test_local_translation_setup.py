"""Pinned model-data admission and the existing owner-local setup boundary.

Model files below are synthetic. These tests exercise copying/consent and
refusal paths; they are not actual OPUS inference or linguistic acceptance.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'resonance_translation_setup_contract', ROOT / 'packaging/setup_local_translation.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def write(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def identity(raw):
    return dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    models, evidence = tmp_path / 'models', tmp_path / 'evidence'
    models.mkdir()
    evidence.mkdir()
    pins = {}
    for pair, (repository, weights_hash, weights_size) in setup.PAIRS.items():
        root = models / pair
        root.mkdir()
        raw = {name: ('synthetic ' + pair + ' ' + name).encode()
               for name in ('model.bin', 'config.json', 'source.spm', 'target.spm',
                            'README.md', 'shared_vocabulary.json')}
        for name, content in raw.items():
            (root / name).write_bytes(content)
        converted = {name: identity(content) for name, content in raw.items()}
        before = {name: identity(raw.get(name, ('source ' + name).encode()))
                  for name in setup.SOURCE_FILES}
        before['model.safetensors'] = dict(size=weights_size, sha256=weights_hash)
        pins[pair] = {name: before[name]['sha256'] for name in ('source.spm', 'target.spm')}
        revision = setup.MODEL_REVISIONS[pair]
        metadata = dict(id=repository, sha=revision, cardData=dict(license='cc-by-4.0'))
        metadata_path = evidence / (pair + '-upstream-metadata.json')
        write(metadata_path, metadata)
        acquisition = dict(repository=repository, revision=revision, declared_license='cc-by-4.0',
            metadata_sha256=hashlib.sha256(metadata_path.read_bytes()).hexdigest(),
            files=[dict(path=name, **value,
                        source_url=f'https://huggingface.co/{repository}/resolve/{revision}/{name}',
                        upstream_git_blob='a' * 40) for name, value in before.items()])
        records = {
            'acquisition.json': acquisition,
            'source-before.json': before,
            'source-after.json': before,
            'converted-before.json': converted,
            'converted-after.json': converted,
            'conversion.json': dict(source_revision=revision, packages=setup.CONVERTER,
                quantization='int8', trust_remote_code=False, source_unchanged=True),
        }
        for suffix, value in records.items():
            write(evidence / (pair + '-' + suffix), value)
        (evidence / (pair + '-model-notice.md')).write_bytes(raw['README.md'])
    # Synthetic tokenizers are admitted only by this explicit test double.
    monkeypatch.setattr(setup, 'TOKENIZERS', pins)
    return SimpleNamespace(models=models, evidence=evidence)


def test_complete_inputs_copy_only_data_and_preserve_notices(inputs, tmp_path):
    target = tmp_path / 'transfer-inputs'
    admitted = setup.copy_inputs(inputs.models, inputs.evidence, target)
    assert set(admitted) == {'en-uk', 'uk-en'}
    assert setup.inspect_inputs(target / 'models', target / 'evidence') == admitted
    assert not tuple(target.rglob('*.py'))
    for pair in admitted:
        assert (target / 'models' / pair / 'README.md').read_bytes() == (
            target / 'evidence' / (pair + '-model-notice.md')).read_bytes()


@pytest.mark.parametrize('fault', ('weights', 'unlisted-code', 'tokenizer', 'revision', 'license',
                                   'source-url', 'source-change', 'converted-change', 'notice'))
def test_changed_inputs_refuse_before_publication(inputs, tmp_path, fault):
    root = inputs.models / 'en-uk'
    if fault == 'weights':
        (root / 'model.bin').write_bytes(b'changed')
    elif fault == 'unlisted-code':
        (root / 'worker.py').write_bytes(b'not an allowed model asset')
    elif fault == 'tokenizer':
        setup.TOKENIZERS['en-uk']['source.spm'] = '0' * 64
    elif fault == 'notice':
        (inputs.evidence / 'en-uk-model-notice.md').write_text('changed', encoding='utf-8')
    else:
        suffix = {'revision': 'acquisition.json', 'license': 'acquisition.json',
                  'source-url': 'acquisition.json', 'source-change': 'source-after.json',
                  'converted-change': 'converted-after.json'}[fault]
        path = inputs.evidence / ('en-uk-' + suffix)
        value = json.loads(path.read_text())
        if fault == 'revision':
            value['revision'] = '0' * 40
        elif fault == 'license':
            value['declared_license'] = 'unreviewed'
        elif fault == 'source-url':
            value['files'][0]['source_url'] = 'https://example.com/moving-model'
        else:
            value['model.bin' if fault == 'converted-change' else 'source.spm']['sha256'] = '0' * 64
        write(path, value)
    target = tmp_path / 'never-published'
    with pytest.raises(ValueError):
        setup.copy_inputs(inputs.models, inputs.evidence, target)
    assert not target.exists()


def test_duplicate_evidence_field_is_rejected(inputs):
    path = inputs.evidence / 'en-uk-conversion.json'
    path.write_text('{"quantization":"int8","quantization":"float32"}', encoding='utf-8')
    with pytest.raises(ValueError, match='Repeated'):
        setup.inspect_inputs(inputs.models, inputs.evidence)


def test_hardlinked_model_is_rejected(inputs, tmp_path):
    source = inputs.models / 'en-uk/model.bin'
    os.link(source, tmp_path / 'second-name.bin')
    with pytest.raises(ValueError, match='file changed'):
        setup.inspect_inputs(inputs.models, inputs.evidence)


def test_copy_race_cannot_publish_changed_model(inputs, tmp_path, monkeypatch):
    original = setup.shutil.copyfileobj
    def change(source, destination, **kwargs):
        original(source, destination, **kwargs)
        destination.write(b'changed after input review')
    monkeypatch.setattr(setup.shutil, 'copyfileobj', change)
    with pytest.raises(ValueError, match='changed while copying'):
        setup.copy_inputs(inputs.models, inputs.evidence, tmp_path / 'staging')


@pytest.fixture
def owner(tmp_path, monkeypatch):
    here = tmp_path / 'installed/tools/translation-setup'
    here.mkdir(parents=True)
    monkeypatch.setattr(setup, 'HERE', here)
    return SimpleNamespace(here=here, output=tmp_path / 'external/translator')


def invoke(arguments):
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return setup.main(arguments)


def test_plan_never_downloads_executes_or_registers(owner, monkeypatch):
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('plan reached preparation'))
    assert invoke(['--output', str(owner.output)]) == 0
    assert not owner.output.parent.exists()


@pytest.mark.parametrize('reply', ('NO', '', 'yes', EOFError()))
def test_decline_never_prepares_runtime(owner, monkeypatch, reply):
    def respond(*args):
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr('builtins.input', respond)
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('decline reached preparation'))
    assert invoke(['--interactive', '--output', str(owner.output)]) == 0
    assert not owner.output.parent.exists()


def test_explicit_preparation_uses_selected_external_output(owner, monkeypatch):
    calls = []
    def prepare(output, **kwargs):
        calls.append((output, kwargs))
        return dict(status='PREPARED', manifest=str(output / 'opus-manifest.json'),
                    manifest_sha256='1' * 64)
    monkeypatch.setattr('builtins.input', lambda *a: 'YES')
    monkeypatch.setattr(setup, 'prepare', prepare)
    assert invoke(['--interactive', '--output', str(owner.output)]) == 0
    assert calls == [(owner.output, dict(models=owner.here / 'opus/models',
        evidence=owner.here / 'opus/evidence', port=18509))]
    assert not owner.output.exists()


def test_unattended_setup_requires_accepted_license(owner, monkeypatch):
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('unapproved preparation'))
    with pytest.raises(SystemExit) as failure:
        invoke(['--download', '--output', str(owner.output)])
    assert failure.value.code == 2
    assert not owner.output.parent.exists()


def test_explicit_library_registration_uses_prepared_manifest_identity(owner, tmp_path, monkeypatch):
    from carr_library import runtime_settings
    library = tmp_path / 'library'
    library.mkdir()
    calls = []
    class Store:
        def __init__(self, selected):
            assert selected == library
        def register(self, manifest, **kwargs):
            calls.append((manifest, kwargs))
            return SimpleNamespace(id='a' * 32)
    monkeypatch.setattr(runtime_settings, 'EngineProfileStore', Store)
    monkeypatch.setattr(setup, 'prepare', lambda output, **k: dict(
        status='PREPARED', manifest=str(output / 'opus-manifest.json'), manifest_sha256='1' * 64))
    assert invoke(['--download', '--accept-licenses', '--output', str(owner.output),
                   '--library', str(library)]) == 0
    assert calls == [(owner.output / 'opus-manifest.json', dict(
        name='Англійська ↔ українська, OPUS-MT', expected_sha256='1' * 64))]


def test_existing_output_is_retained_without_prompt(owner, monkeypatch):
    owner.output.mkdir(parents=True)
    sentinel = owner.output / 'keep'
    sentinel.write_bytes(b'existing owner files')
    monkeypatch.setattr('builtins.input', lambda *a: pytest.fail('existing output reached prompt'))
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('existing output reached preparation'))
    assert invoke(['--interactive', '--output', str(owner.output)]) == 1
    assert sentinel.read_bytes() == b'existing owner files'


def test_missing_models_refuse_before_host_download(owner, tmp_path, monkeypatch):
    monkeypatch.setattr(setup.sys, 'platform', 'win32')
    monkeypatch.setattr(setup, '_support', lambda: pytest.fail('missing models reached host preparation'))
    with pytest.raises((FileNotFoundError, ValueError)):
        setup.prepare(owner.output, models=tmp_path / 'missing', evidence=tmp_path / 'missing-evidence')
    assert not owner.output.parent.exists()


def test_preparation_removes_ambient_hip_dll_search_before_private_import(owner, inputs, monkeypatch):
    monkeypatch.setattr(setup.sys, 'platform', 'win32')
    monkeypatch.setenv('HIP_PATH', 'C:\\ambient-rocm')
    monkeypatch.setattr(setup.shutil, 'disk_usage', lambda *a: SimpleNamespace(free=8 * 1024**3))
    def admitted_host(scratch, environment):
        assert not any(key.upper() == 'HIP_PATH' for key in environment)
        raise RuntimeError('observed private host boundary')
    monkeypatch.setattr(setup, '_support',
                        lambda: SimpleNamespace(prepare_python_runtime=admitted_host))
    with pytest.raises(RuntimeError, match='observed private host boundary'):
        setup.prepare(owner.output, models=inputs.models, evidence=inputs.evidence)
    assert not owner.output.exists()


def test_package_copy_does_not_write_inside_admitted_inputs(inputs):
    with pytest.raises(ValueError, match='separate'):
        setup.copy_inputs(inputs.models, inputs.evidence, inputs.models / 'extra-copy')
    assert not (inputs.models / 'extra-copy').exists()
