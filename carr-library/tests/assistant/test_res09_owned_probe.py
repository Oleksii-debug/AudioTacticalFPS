"""Owned-probe glue with synthetic inference; no model quality claim."""
import hashlib
import importlib.util
import json
from pathlib import Path

from carr_library.assistant import translation_runtime, translation_worker

SPEC = importlib.util.spec_from_file_location(
    'res09_owned_probe_contract',
    Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def test_owned_manifest_probe_keeps_real_job_receipt_resume_and_export_checks(tmp_path, monkeypatch):
    model = tmp_path / 'synthetic-runtime'
    model.mkdir()
    (model / 'python').write_bytes(b'synthetic interpreter; never executed')
    for direction in ('en-uk', 'uk-en'):
        folder = model / direction
        folder.mkdir()
        for name in ('model.bin', 'config.json', 'source.spm', 'target.spm', 'shared_vocabulary.json'):
            (folder / name).write_bytes(('synthetic ' + direction + ' ' + name).encode())
    files = {item.relative_to(model).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
             for item in model.rglob('*') if item.is_file()}
    manifest = model / 'model-manifest.json'
    manifest.write_text(json.dumps(dict(
        schema_version=1, engine='opus-mt', model_id='Synthetic test only', revision='a' * 64,
        license='Synthetic fixture', license_accepted=True, trusted_weights=True,
        personal_noncommercial=False, files=files,
        settings=dict(protocol=translation_runtime.PROTOCOL, interpreter='python',
                      en_uk='en-uk', uk_en='uk-en', port=18509,
                      revisions=translation_runtime.MODEL_REVISIONS))), encoding='utf-8')
    requests = []
    class SyntheticInference:
        def get(self, profile, route, headers, **options):
            assert profile.id.startswith(translation_runtime.PROFILE_PREFIX)
            assert route == '/languages' and not headers
            return json.dumps(translation_worker.CATALOG).encode()
        def post(self, profile, route, payload, headers, **options):
            assert profile.id.startswith(translation_runtime.PROFILE_PREFIX)
            assert route == '/translate' and not headers
            value = json.loads(payload)
            requests.append(value)
            return json.dumps(dict(translatedText=value['q']), ensure_ascii=False).encode()
    monkeypatch.setattr(translation_runtime, 'ManagedTranslationTransport', lambda root: SyntheticInference())
    output = tmp_path / 'probe-evidence'
    report = probe.run('http://127.0.0.1:18509', 'synthetic unit fixture', output,
                       model_manifest=manifest)
    assert report['status'] == 'APPLICATION_PATH_PASS'
    assert len(report['directions']) == 2 and requests
    assert {row['direction'] for row in report['directions']} == {'en-uk', 'uk-en'}
    assert all('disabled_registered_runtime' in row['negative_controls'] for row in report['directions'])
    assert report['registered_runtime']['before'] == report['registered_runtime']['after']
    assert report['registered_runtime']['manifest_sha256'] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert report['linguistic_quality'] == 'NOT_RUN'
    assert report['actual_model_inference'] == 'NOT_INDEPENDENTLY_ATTESTED'
    for direction in ('en-uk', 'uk-en'):
        assert (output / direction / 'structured-translation.json').is_file()
        assert (output / direction / 'translation-provenance.json').is_file()


def test_manifest_cli_retains_explicit_loopback_authorization(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(probe, 'run', lambda *a, **k: pytest.fail('missing authorization reached probe'))
    with pytest.raises(SystemExit) as stopped:
        probe.main(['--origin', 'http://127.0.0.1:18509', '--model-label', 'synthetic',
                    '--output', str(tmp_path / 'new'), '--model-manifest', str(tmp_path / 'manifest')])
    assert stopped.value.code == 2 and not (tmp_path / 'new').exists()


def test_manifest_cli_passes_exact_selection_to_probe(tmp_path, monkeypatch):
    calls = []
    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return dict(status='SYNTHETIC_CALL_ONLY')
    monkeypatch.setattr(probe, 'run', run)
    manifest, output = tmp_path / 'manifest', tmp_path / 'new'
    assert probe.main(['--origin', 'http://127.0.0.1:18509', '--model-label', 'synthetic',
                       '--output', str(output), '--model-manifest', str(manifest),
                       '--allow-loopback', '--quality-review']) == 0
    assert calls == [(('http://127.0.0.1:18509', 'synthetic', output),
                      dict(quality_review=True, model_manifest=manifest))]
