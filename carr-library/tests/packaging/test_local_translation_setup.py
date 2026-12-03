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
    # Only the helper's platform gate is doubled; filesystem admission keeps
    # the actual host platform and its real local-file checks.
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32',
        version_info=(3, 11, 0, 'final', 0), executable=setup.sys.executable,
        stderr=setup.sys.stderr))
    monkeypatch.setattr(setup, '_support', lambda *a: pytest.fail('missing models reached host preparation'))
    with pytest.raises((FileNotFoundError, ValueError)):
        setup.prepare(owner.output, models=tmp_path / 'missing', evidence=tmp_path / 'missing-evidence')
    assert not owner.output.parent.exists()


def test_preparation_removes_ambient_hip_dll_search_before_private_import(owner, inputs, monkeypatch):
    from carr_library.audio import jobs
    native_platform = jobs.sys.platform
    # Only the helper's platform gate is doubled; filesystem admission keeps
    # the actual host platform and its real local-file checks.
    monkeypatch.setattr(setup, 'sys', SimpleNamespace(platform='win32',
        version_info=(3, 11, 0, 'final', 0), executable=setup.sys.executable,
        stderr=setup.sys.stderr))
    monkeypatch.setenv('HIP_PATH', 'C:\\ambient-rocm')
    monkeypatch.setattr(setup.shutil, 'disk_usage', lambda *a: SimpleNamespace(free=8 * 1024**3))
    def admitted_host(scratch, environment, *, native_snapshot):
        assert jobs.sys.platform == native_platform
        assert native_snapshot is None
        assert not any(key.upper() == 'HIP_PATH' for key in environment)
        raise RuntimeError('observed private host boundary')
    # The synthetic fixture does not claim an installed bundle. The real
    # bundle authorization boundary has separate snapshot/refusal coverage.
    monkeypatch.setattr(setup, '_bundle_snapshot', lambda: None)
    monkeypatch.setattr(setup, '_support',
                        lambda snapshot: SimpleNamespace(prepare_python_runtime=admitted_host))
    with pytest.raises(RuntimeError, match='observed private host boundary'):
        setup.prepare(owner.output, models=inputs.models, evidence=inputs.evidence)
    assert not owner.output.exists()


def test_package_copy_does_not_write_inside_admitted_inputs(inputs):
    with pytest.raises(ValueError, match='separate'):
        setup.copy_inputs(inputs.models, inputs.evidence, inputs.models / 'extra-copy')
    assert not (inputs.models / 'extra-copy').exists()


def test_library_overlap_refuses_before_prompt_or_preparation(owner, tmp_path, monkeypatch):
    library = tmp_path / 'selected-library'
    library.mkdir()
    output = library / 'private-translator'
    monkeypatch.setattr('builtins.input', lambda *a: pytest.fail('overlap reached prompt'))
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: pytest.fail('overlap reached preparation'))
    assert invoke(['--interactive', '--output', str(output), '--library', str(library)]) == 1
    assert not output.exists()


def test_registration_failure_retains_prepared_manifest_identity_for_recovery(owner, tmp_path, monkeypatch):
    from carr_library import runtime_settings
    library = tmp_path / 'library'
    library.mkdir()
    class Store:
        def __init__(self, selected):
            assert selected == library
        def register(self, manifest, **kwargs):
            raise RuntimeError('synthetic registration conflict')
    monkeypatch.setattr(runtime_settings, 'EngineProfileStore', Store)
    prepared = dict(status='PREPARED', manifest=str(owner.output / 'opus-manifest.json'),
                    manifest_sha256='1' * 64)
    monkeypatch.setattr(setup, 'prepare', lambda *a, **k: dict(prepared))
    captured = io.StringIO()
    with redirect_stdout(captured), redirect_stderr(io.StringIO()):
        status = setup.main(['--download', '--accept-licenses', '--output', str(owner.output),
                             '--library', str(library)])
    result = json.loads(captured.getvalue())
    assert status == 1 and result['status'] == 'PREPARED'
    assert result['manifest'] == prepared['manifest'] and result['manifest_sha256'] == '1' * 64
    assert result['registration_status'] == 'FAILED'
    assert result['registration_error'] == 'RuntimeError: synthetic registration conflict'


@pytest.fixture
def qualified(inputs):
    evidence = inputs.evidence
    (evidence / 'probe/en-uk').mkdir(parents=True)
    (evidence / 'probe/uk-en').mkdir(parents=True)
    write(evidence / 'probe/runtime-evidence.json', dict(
        schema='res09-local-runtime-probe/1', status='APPLICATION_PATH_PASS',
        directions=[dict(direction=pair) for pair in setup.PAIRS],
        linguistic_quality='NOT_RUN'))
    for pair in setup.PAIRS:
        write(evidence / ('probe/quality-review-' + pair + '.json'), dict(
            schema='res09-quality-review/1', direction=pair, linguistic_quality='NOT_RUN',
            cases=[dict(id=f'Q{index:03d}', semantic_review='NOT_RUN') for index in range(1, 33)]))
        write(evidence / 'probe' / pair / 'structured-translation.json', dict(
            synthetic_boundary_fixture=True, not_actual_model_output=True))
    (evidence / 'independent-quality-review.md').write_text(
        'Synthetic acceptance record for refusal/copy contract tests only.', encoding='utf-8')
    receipt = dict(schema='res09-opus-quality-acceptance/1', verdict='ACCEPTED',
        reference=setup.REFERENCE, model_revisions=setup.MODEL_REVISIONS,
        directions={pair: dict(cases_reviewed=32, notes_reviewed=True,
                               long_document_reviewed=True, verdict='ACCEPTED') for pair in setup.PAIRS},
        files={name: identity((evidence / name).read_bytes()) for name in setup.QUALITY_FILES})
    write(evidence / 'quality-review.json', receipt)
    names = tuple(pair + '-' + suffix for pair in setup.PAIRS for suffix in
                  ('source-before.json', 'source-after.json', 'converted-before.json', 'converted-after.json'))
    write(evidence / 'reproduction.json', dict(schema='res09-opus-data-reproduction/1',
        reference=setup.REFERENCE, producer_commit='d' * 40, converter_packages=setup.CONVERTER,
        original_evidence=receipt['files'], inventories={name: setup._value(evidence / name) for name in names}))
    return inputs


@pytest.mark.parametrize('verdict', ['NOT_REVIEWED', 'REJECTED', 'APPLICATION_PATH_PASS'])
def test_mechanical_probe_success_does_not_authorize_default_model_delivery(qualified, verdict):
    path = qualified.evidence / 'quality-review.json'
    receipt = setup._value(path)
    receipt['verdict'] = verdict
    write(path, receipt)
    with pytest.raises(ValueError, match='independent ACCEPTED'):
        setup.inspect_qualified_inputs(qualified.models, qualified.evidence)


@pytest.mark.parametrize('fault', ['long-document', 'notes', 'case-count', 'run', 'output', 'reproduction'])
def test_default_model_gate_refuses_incomplete_review_or_changed_actual_output(qualified, fault):
    path = qualified.evidence / 'quality-review.json'
    receipt = setup._value(path)
    if fault == 'long-document':
        receipt['directions']['en-uk']['long_document_reviewed'] = False
    elif fault == 'notes':
        receipt['directions']['uk-en']['notes_reviewed'] = False
    elif fault == 'case-count':
        receipt['directions']['en-uk']['cases_reviewed'] = 31
    elif fault == 'run':
        receipt['reference'] = dict(setup.REFERENCE, run_id=1)
    elif fault == 'output':
        (qualified.evidence / 'probe/en-uk/structured-translation.json').write_text('{}')
    elif fault == 'reproduction':
        reproduced = setup._value(qualified.evidence / 'reproduction.json')
        reproduced['inventories']['en-uk-converted-before.json']['model.bin']['sha256'] = '0' * 64
        write(qualified.evidence / 'reproduction.json', reproduced)
    write(path, receipt)
    with pytest.raises(ValueError):
        setup.inspect_qualified_inputs(qualified.models, qualified.evidence)


def test_default_gate_requires_exact_source_approved_review_bytes(qualified, tmp_path):
    expected = tmp_path / 'source-approved-review.json'
    expected.write_bytes((qualified.evidence / 'quality-review.json').read_bytes() + b'\n')
    with pytest.raises(ValueError, match='source-approved'):
        setup.inspect_qualified_inputs(qualified.models, qualified.evidence, expected_review=expected)


def test_qualified_copy_retains_complete_original_review_and_reproduction(qualified, tmp_path):
    target = tmp_path / 'qualified-copy'
    setup.copy_inputs(qualified.models, qualified.evidence, target)
    assert setup.inspect_qualified_inputs(target / 'models', target / 'evidence',
        expected_review=qualified.evidence / 'quality-review.json') == setup.inspect_inputs(
            qualified.models, qualified.evidence)
    for name in (*setup.QUALITY_FILES, 'quality-review.json', 'reproduction.json'):
        assert (target / 'evidence' / name).read_bytes() == (qualified.evidence / name).read_bytes()
    assert setup._value(target / 'evidence/probe/runtime-evidence.json')['linguistic_quality'] == 'NOT_RUN'


def test_shared_native_preparer_executes_captured_bytes_after_original_changes(tmp_path, monkeypatch):
    import tarfile
    import sys
    support = setup._support()
    original_here = support.HERE
    here = tmp_path / 'piper-setup'
    (here / 'native-runtime').mkdir(parents=True)
    (here / 'native-runtime/source-lock.json').write_bytes(
        (original_here / 'native-runtime/source-lock.json').read_bytes())
    native = here / 'prepare_native_runtime.py'
    native.write_text('raise RuntimeError("changed native helper executed")', encoding='utf-8')
    captured = (b'import pathlib,sys\n'
                b'p=pathlib.Path(sys.argv[-1]);p.mkdir();(p/"captured").write_text(__file__)\n')
    snapshot = dict(raw=captured, path=str(native), sha256=hashlib.sha256(captured).hexdigest())
    scratch = tmp_path / 'owned'
    scratch.mkdir()
    monkeypatch.setattr(support, 'HERE', here)
    def download(url, output, *args, **kwargs):
        if output.name == 'python.tar.gz':
            with tarfile.open(output, 'w:gz') as archive:
                data = b'synthetic Python archive; never executed'
                entry = tarfile.TarInfo('python/README.txt')
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        else:
            output.write_bytes(b'synthetic native archive; never extracted')
    monkeypatch.setattr(support, '_download', download)
    run = support.subprocess.run
    def controlled(arguments, **kwargs):
        if 'pip' in arguments:
            return SimpleNamespace(returncode=0)
        assert arguments[0] == sys.executable and 'compile(raw,original' in arguments[4]
        result = run(arguments, **kwargs)
        assert result.returncode == 0
        raise RuntimeError('captured native execution observed')
    monkeypatch.setattr(support.subprocess, 'run', controlled)
    with pytest.raises(RuntimeError, match='captured native execution observed'):
        support.prepare_python_runtime(scratch, dict(os.environ), native_snapshot=snapshot)
    assert (scratch / 'native/captured').read_text() == str(native)
