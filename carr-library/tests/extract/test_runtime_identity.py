"""Real local CLI/model tests; source fixtures isolate fingerprint boundary."""
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import json
import re
import shutil
import subprocess
from unittest.mock import patch

import pytest
from carr_library.extract import runtime_identity as ri
from carr_library.extract.page_ocr import Config
from carr_library.extract.ocr_languages import OcrLanguageError
from carr_library.extract.pinned_tessdata import MODELS, OSD_MODEL, POLICY



@pytest.fixture(autouse=True)
def source_fixture(tmp_path):
    # Exercise real file hashing with synthetic source files; the pinned
    # model staging module is the exact upstream candidate, not a double.
    for name in ('page_ocr.py', 'orientation.py', 'ocr_orientation_bridge.py',
                 'pinned_tessdata.py', 'runtime_identity.py', 'ocr_languages.py',
                 'model_catalog.py', 'ocr_model_store.py', 'managed_ocr.py',
                 'ocr_model_catalog.py', 'ocr-model-catalog.json', 'ocr_process.py'):
        (tmp_path / name).write_bytes(name.encode())
    with patch.object(ri, '__file__', str(tmp_path / 'runtime_identity.py')):
        yield tmp_path


def test_real_pinned_multilingual_and_osd():
    if not shutil.which('tesseract'):
        pytest.skip('Tesseract unavailable')
    cfg = Config('eng+ukr+slk', orientation=True, model_policy=POLICY)
    a = ri.runtime_identity(cfg)
    assert a == ri.runtime_identity(cfg)
    assert a['ocr']['model_sha256'] == {**{k: v[1] for k, v in MODELS.items()}, 'osd': OSD_MODEL[1]}
    assert a['ocr']['version'].startswith('tesseract ')
    assert str(Path(shutil.which('tesseract')).parent) not in json.dumps(a)
    assert len(a['ocr']['executable_sha256']) == 64
    assert a != ri.runtime_identity(replace(cfg, orientation=False))


def test_real_default_model_change_and_pinned_rejection(tmp_path, monkeypatch):
    exe = shutil.which('tesseract')
    if not exe:
        pytest.skip('Tesseract unavailable')
    selected_runtime = ri.ocr_runtime.discover_ocr_runtime('eng')
    origin = selected_runtime.tessdata
    if origin is None:
        report = subprocess.check_output([exe, '--list-langs'], text=True)
        origin = Path(re.search(r'^List of available languages in "([^"\r\n]+)"', report, re.M)[1])
    original_model = ri._hash(origin / 'eng.traineddata')
    dest = tmp_path / 'models'
    dest.mkdir()
    shutil.copyfile(origin / 'eng.traineddata', dest / 'eng.traineddata')
    monkeypatch.setenv('TESSDATA_PREFIX', str(dest))
    # This case exercises PATH/default-model identity. An explicitly selected
    # portable runtime correctly ignores TESSDATA_PREFIX, so choose the real
    # executable's unbundled route without changing production discovery or
    # any bytes in the selected portable installation.
    unbundled = ri.ocr_runtime.OcrRuntime(exe)
    monkeypatch.setattr(ri.ocr_runtime, 'discover_ocr_runtime', lambda *a, **k: unbundled)
    a = ri.runtime_identity(Config())
    assert 'portable' not in a['ocr']
    assert a['ocr']['model_sha256']['eng'] == MODELS['eng'][1]
    with (dest / 'eng.traineddata').open('ab') as f:
        f.write(b'synthetic change')
    b = ri.runtime_identity(Config())
    assert a != b
    with pytest.raises(ri.IdentityError):
        ri.runtime_identity(Config(model_policy=POLICY))
    (dest / 'eng.traineddata').unlink()
    with pytest.raises(ri.IdentityError):
        ri.runtime_identity(Config())
    assert ri._hash(origin / 'eng.traineddata') == original_model
    assert selected_runtime is not None
    selected_runtime.assert_unchanged()


def test_missing_engine_and_source_change(source_fixture):
    with patch.object(ri.ocr_runtime, 'discover_ocr_runtime', return_value=None):
        a = ri.runtime_identity(Config())
        assert a['ocr'] == {'state': 'missing'}
        (source_fixture / 'page_ocr.py').write_bytes(b'new adapter behavior')
        assert a != ri.runtime_identity(Config())
        assert a != ri.runtime_identity(Config(timeout=10))


def test_resource_limit(tmp_path):
    p = tmp_path / 'bounded'
    p.write_bytes(b'12345')
    with pytest.raises(ri.IdentityError):
        ri._hash(p, limit=4)


@pytest.mark.parametrize('module', ['ocr_languages.py', 'ocr_process.py'])
def test_model_identifier_rules_are_bound_to_resume_identity(source_fixture, module):
    with patch.object(ri.ocr_runtime, 'discover_ocr_runtime', return_value=None):
        before = ri.runtime_identity(Config())
        (source_fixture / module).write_bytes(b'changed OCR execution or model identifier rules')
        assert before != ri.runtime_identity(Config())


@pytest.mark.parametrize('languages', ['script/../eng', '../eng', 'script/Latin/eng',
                                      'script\\Latin', '/eng', 'eng+'])
def test_unsafe_model_identifiers_fail_before_engine_discovery(languages):
    with patch.object(ri.ocr_runtime, 'discover_ocr_runtime',
                      side_effect=AssertionError('invalid settings must not discover a runtime')):
        # Invalid settings are now rejected at construction, before fingerprinting.
        with pytest.raises(OcrLanguageError):
            ri.runtime_identity(Config(languages=languages))


def test_engine_version_change_detected(tmp_path):
    # Only the trusted runtime's CLI response is injected. Real fixture files
    # are hashed; the synthetic executable is never launched.
    exe = tmp_path / 'trusted-fixture'
    exe.write_bytes(b'synthetic executable')
    models = tmp_path / 'models'
    models.mkdir()
    (models / 'eng.traineddata').write_bytes(b'synthetic model')
    runtime = ri.ocr_runtime.OcrRuntime(str(exe))
    with patch.object(ri.ocr_runtime, 'discover_ocr_runtime', return_value=runtime):
        def result(version):
            report = f'List of available languages in "{models}" (1):\neng\n'
            with patch.object(ri, 'run_ocr', side_effect=[
                subprocess.CompletedProcess([], 0, stdout=version.encode()),
                subprocess.CompletedProcess([], 0, stdout=report.encode())]) as run:
                identity = ri.runtime_identity(Config())
                assert [call.args[1] for call in run.call_args_list] == [
                    [str(exe), '--version'], [str(exe), '--list-langs']]
                return identity
        a, b = result('tesseract 5.5.0'), result('tesseract 5.6.0')
        assert a['ocr']['version'] == 'tesseract 5.5.0'
        assert b['ocr']['version'] == 'tesseract 5.6.0'
        assert a['ocr']['executable_sha256'] == b['ocr']['executable_sha256']
        assert a['ocr']['model_sha256'] == b['ocr']['model_sha256']
        assert a != b


def test_unvalidated_settings_rejected_before_discovery():
    with patch.object(ri.ocr_runtime, 'discover_ocr_runtime') as discover:
        with pytest.raises(TypeError, match='validated OCR configuration'):
            ri.runtime_identity(SimpleNamespace(languages='eng', timeout=30,
                                                orientation=False, model_policy='default'))
        discover.assert_not_called()


@pytest.mark.parametrize('detector_available', [True, False])
@pytest.mark.parametrize('remove_geometry', [True, False])
def test_automatic_page_coverage_is_bound_to_resume_identity(
        source_fixture, monkeypatch, detector_available, remove_geometry):
    from carr_library.extract import language_detection
    from hashlib import sha256

    for name in ('language_detection.py', 'ocr_regions.py', 'ocr_page_coverage.py'):
        (source_fixture / name).write_bytes(name.encode())

    def detector(remaining):
        remaining()
        if not detector_available:
            raise language_detection.DetectorUnavailable('synthetic unavailable detector')
        return {'synthetic': True}

    monkeypatch.setattr(language_detection, 'detector_identity', detector)
    monkeypatch.setattr(ri.ocr_runtime, 'discover_ocr_runtime', lambda *a, **k: None)
    automatic = Config(automatic_languages=True)
    manual = Config()
    before = ri.runtime_identity(automatic)
    manual_before = ri.runtime_identity(manual)
    assert before == ri.runtime_identity(automatic)
    assert before['source_sha256']['ocr_page_coverage.py'] == sha256(
        b'ocr_page_coverage.py').hexdigest()
    assert 'ocr_page_coverage.py' not in manual_before['source_sha256']
    geometry = source_fixture / 'ocr_page_coverage.py'
    if remove_geometry:
        geometry.unlink()
        with pytest.raises(ri.IdentityError):
            ri.runtime_identity(automatic)
    else:
        geometry.write_bytes(b'changed geometry decision')
        assert before != ri.runtime_identity(automatic)
    assert manual_before == ri.runtime_identity(manual)
