"""Installation must load native extensions and honor optional bundle flags."""
import json
import os
from types import SimpleNamespace

import pytest

from carr_library import native_checks


def bundle(tmp_path, *, model=False, ocr=False):
    manifest = {'schema': 1, 'target': native_checks.TARGET, 'bundled_python': True,
                'bundled_model': model, 'bundled_ocr': ocr,
                'bundled_launcher': False, 'bundled_audio_runtime': False,
                'source_commit': 'a' * 40, 'files': {'README.txt': 'b' * 64}}
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def controlled_imports(monkeypatch, events, *, failure=None, telemetry_failure=False,
                       ocr_status='PASS', native_handle=None):
    def activate(*, bundle_root):
        events.append(('activate_bundled_runtime', str(bundle_root)))
        return native_handle

    def telemetry():
        events.append('disable_native_telemetry')
        if telemetry_failure:
            raise RuntimeError('The model runtime was loaded before its offline policy.')

    def ocr(*, timeout):
        events.append(('canonical_ocr_check', timeout, os.environ.get('CARR_OCR_DIR')))
        return {'status': ocr_status, 'runtime': 'portable', 'synthetic_recognition': 'RESEARCH'}

    modules = {name: SimpleNamespace() for _, name in native_checks.NATIVE_MODULES}
    modules.update({'carr_library.native_runtime': SimpleNamespace(activate_bundled_runtime=activate),
                    'carr_library.offline_policy': SimpleNamespace(disable_native_telemetry=telemetry),
                    'tokenizers.tokenizers': SimpleNamespace(),
                    'carr_library.extract.ocr_runtime': SimpleNamespace(check_runtime=ocr)})

    def load(name):
        events.append(name)
        if name == failure:
            raise ImportError('DLL load failed: MSVCP140.dll was not found')
        if name not in modules:
            pytest.fail('Unexpected dependency import: ' + name)
        return modules[name]

    monkeypatch.setattr(native_checks, 'import_module', load)


def test_base_native_extensions_are_loaded_without_optional_engines(tmp_path, monkeypatch):
    bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    monkeypatch.setattr(native_checks.sys, 'platform', 'linux')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert events == ['carr_library.native_runtime', ('activate_bundled_runtime', str(tmp_path)),
                      *[name for _, name in native_checks.NATIVE_MODULES]]
    assert report['platform'] == 'linux'
    assert report['windows_execution'] == 'NOT_RUN'
    assert report['windows_nvda'] == report['native_gui'] == 'NOT_RUN'
    assert report['semantic']['status'] == report['ocr']['status'] == 'NOT_INCLUDED'


@pytest.mark.parametrize('failure', [None, 'pypdfium2.raw'])
def test_loader_handle_survives_imports_and_closes_on_success_or_failure(
        tmp_path, monkeypatch, failure):
    bundle(tmp_path)
    events = []
    handle = SimpleNamespace(close=lambda: events.append('close_native_handle'))
    controlled_imports(monkeypatch, events, failure=failure, native_handle=handle)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == ('FAIL' if failure else 'PASS')
    assert events[-1] == 'close_native_handle'
    assert events.count('close_native_handle') == 1
    assert events.index('pypdfium2.raw') < events.index('close_native_handle')


@pytest.mark.parametrize('module', [name for _, name in native_checks.NATIVE_MODULES])
def test_missing_native_dll_is_failure_json_and_nonzero(tmp_path, monkeypatch, capsys, module):
    bundle(tmp_path)
    controlled_imports(monkeypatch, [], failure=module)
    monkeypatch.setattr(native_checks.sys, 'platform', 'win32')
    assert native_checks.main(['--bundle-root', str(tmp_path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report['status'] == report['windows_execution'] == 'FAIL'
    assert 'MSVCP140.dll' in report['error']
    assert report['windows_nvda'] == 'NOT_RUN'


def test_runtime_loader_failure_prevents_native_imports(tmp_path, monkeypatch):
    bundle(tmp_path, model=True, ocr=True)
    events = []
    controlled_imports(monkeypatch, events, failure='carr_library.native_runtime')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert report['failed_component'] == 'bundled native runtime'
    assert report['semantic']['status'] == report['ocr']['status'] == 'NOT_RUN'
    assert events == ['carr_library.native_runtime']


@pytest.mark.parametrize('flag', [False, True])
def test_native_runtime_flag_is_delegated_to_canonical_loader(tmp_path, monkeypatch, flag):
    manifest = bundle(tmp_path)
    manifest['bundled_native_runtime'] = flag
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    assert native_checks.check_native_dependencies(tmp_path)['status'] == 'PASS'
    assert events[1] == ('activate_bundled_runtime', str(tmp_path))


def test_optional_semantic_uses_shared_policy_before_tokenizers(tmp_path, monkeypatch):
    bundle(tmp_path, model=True)
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert events.index('carr_library.offline_policy') < events.index('disable_native_telemetry')
    assert events.index('disable_native_telemetry') < events.index('tokenizers.tokenizers')
    assert 'onnxruntime' not in events  # Only the canonical policy may initialize it.
    assert report['semantic'] == {'status': 'PASS', 'telemetry': 'disabled', 'inference': 'NOT_RUN'}


def test_failed_telemetry_policy_fails_before_tokenizer_or_ocr(tmp_path, monkeypatch):
    bundle(tmp_path, model=True, ocr=True)
    events = []
    controlled_imports(monkeypatch, events, telemetry_failure=True)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert 'offline' in report['error']
    assert 'tokenizers.tokenizers' not in events
    assert 'carr_library.extract.ocr_runtime' not in events


@pytest.mark.parametrize('status', ['PASS', 'FAIL'])
def test_bundled_ocr_reuses_canonical_check_and_restores_environment(
        tmp_path, monkeypatch, status):
    bundle(tmp_path, ocr=True)
    events = []
    controlled_imports(monkeypatch, events, ocr_status=status)
    monkeypatch.setenv('CARR_OCR_DIR', '/previous-explicit-runtime')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == status
    assert ('canonical_ocr_check', 30, str(tmp_path / 'ocr')) in events
    assert os.environ['CARR_OCR_DIR'] == '/previous-explicit-runtime'


@pytest.mark.parametrize('change', [
    'duplicate_key', 'boolean_schema', 'string_model_flag', 'missing_ocr_flag',
    'unknown_field', 'bad_commit', 'bad_hash', 'traversal', 'case_collision', 'bad_json',
    'string_native_flag',
])
def test_invalid_manifest_rejected_before_native_imports(tmp_path, monkeypatch, change):
    manifest = bundle(tmp_path)
    if change == 'boolean_schema':
        manifest['schema'] = True
    elif change == 'string_model_flag':
        manifest['bundled_model'] = 'false'
    elif change == 'missing_ocr_flag':
        del manifest['bundled_ocr']
    elif change == 'unknown_field':
        manifest['disable_checks'] = True
    elif change == 'bad_commit':
        manifest['source_commit'] = 'HEAD'
    elif change == 'bad_hash':
        manifest['files']['README.txt'] = 'not-a-sha256'
    elif change == 'traversal':
        manifest['files']['../outside.dll'] = 'a' * 64
    elif change == 'case_collision':
        manifest['files']['readme.TXT'] = 'b' * 64
    elif change == 'string_native_flag':
        manifest['bundled_native_runtime'] = 'false'
    raw = json.dumps(manifest)
    if change == 'duplicate_key':
        raw = '{"bundled_model":true,' + raw[1:]
    elif change == 'bad_json':
        raw = '{'
    (tmp_path / 'bundle-manifest.json').write_text(raw, encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert report['failed_component'] == 'installation manifest'
    assert not events


@pytest.mark.parametrize('name', [
    'bundled_native_runtime', 'bundled_launcher', 'bundled_audio_runtime',
])
@pytest.mark.parametrize('flag', [False, True])
def test_current_optional_flags_are_preserved_for_native_admission(
        tmp_path, monkeypatch, name, flag):
    manifest = bundle(tmp_path)
    manifest[name] = flag
    raw = json.dumps(manifest).encode('utf-8')
    path = tmp_path / 'bundle-manifest.json'
    path.write_bytes(raw)
    events = []
    controlled_imports(monkeypatch, events)

    assert native_checks._manifest(tmp_path) == manifest
    assert native_checks.check_native_dependencies(tmp_path)['status'] == 'PASS'
    assert events[0] == 'carr_library.native_runtime'
    assert path.read_bytes() == raw


@pytest.mark.parametrize('name', [
    'bundled_native_runtime', 'bundled_launcher', 'bundled_audio_runtime',
])
@pytest.mark.parametrize('value', [None, 0, 1, 'false'])
def test_optional_flags_reject_non_boolean_values_before_loading(
        tmp_path, monkeypatch, name, value):
    manifest = bundle(tmp_path)
    manifest[name] = value
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert report['failed_component'] == 'installation manifest'
    assert not events


def test_legacy_manifest_without_additive_optional_fields_remains_supported(
        tmp_path, monkeypatch):
    manifest = bundle(tmp_path)
    manifest.pop('bundled_launcher')
    manifest.pop('bundled_audio_runtime')
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    assert native_checks._manifest(tmp_path) == manifest
    assert native_checks.check_native_dependencies(tmp_path)['status'] == 'PASS'


def test_exact_source_tree_identity_is_accepted_without_changing_manifest(
        tmp_path, monkeypatch):
    manifest = bundle(tmp_path)
    manifest['source_tree'] = 'c' * 40
    raw = json.dumps(manifest).encode('utf-8')
    path = tmp_path / 'bundle-manifest.json'
    path.write_bytes(raw)
    events = []
    controlled_imports(monkeypatch, events)
    assert native_checks._manifest(tmp_path) == manifest
    assert native_checks.check_native_dependencies(tmp_path)['status'] == 'PASS'
    assert path.read_bytes() == raw


@pytest.mark.parametrize('value', [True, None, 'HEAD', 'c' * 39, 'C' * 40, 'c' * 41])
def test_invalid_source_tree_is_rejected_before_native_loading(tmp_path, monkeypatch, value):
    manifest = bundle(tmp_path)
    manifest['source_tree'] = value
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert report['failed_component'] == 'installation manifest'
    assert not events


def word_bundle(tmp_path):
    manifest = bundle(tmp_path)
    manifest['files'][native_checks.WORD_WHEEL] = native_checks.WORD_SHA256
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def test_full_word_client_import_uses_sealed_pin_without_querying_word(tmp_path, monkeypatch):
    word_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    original = native_checks.import_module

    def forbidden(*args, **kwargs):
        pytest.fail('Installation queried or started Microsoft Word.')

    def load(name):
        if name == 'comtypes':
            events.append(name)
            return SimpleNamespace(__version__='1.5.0')
        if name == 'comtypes.client':
            events.append(name)
            return SimpleNamespace(GetActiveObject=forbidden, CreateObject=forbidden)
        return original(name)

    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert events[-2:] == ['comtypes', 'comtypes.client']
    assert report['word'] == {'status': 'PASS', 'version': '1.5.0',
                               'application': 'NOT_RUN', 'user_document': 'NOT_RUN'}
    assert report['checks'][-1] == 'Word COM client import'


@pytest.mark.parametrize('kind', ['changed-hash', 'foreign-version', 'case-alias', 'duplicate-wheel'])
def test_unreviewed_word_wheel_refuses_before_com_import(tmp_path, monkeypatch, kind):
    manifest = word_bundle(tmp_path)
    if kind == 'changed-hash':
        manifest['files'][native_checks.WORD_WHEEL] = 'f' * 64
    elif kind == 'foreign-version':
        del manifest['files'][native_checks.WORD_WHEEL]
        manifest['files']['wheelhouse/comtypes-9.0-py3-none-any.whl'] = native_checks.WORD_SHA256
    elif kind == 'case-alias':
        del manifest['files'][native_checks.WORD_WHEEL]
        manifest['files'][native_checks.WORD_WHEEL.replace('comtypes', 'COMTYPES')] = native_checks.WORD_SHA256
    else:
        manifest['files']['wheelhouse/comtypes-1.4.0-py3-none-any.whl'] = 'e' * 64
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['word']['status'] == 'FAIL'
    assert report['failed_component'] == 'Word COM client import'
    assert not any(name in events for name in ('comtypes', 'comtypes.client'))
    assert report['word']['application'] == report['word']['user_document'] == 'NOT_RUN'


@pytest.mark.parametrize('kind', ['missing-runtime', 'wrong-version', 'missing-client'])
def test_full_word_import_failure_never_becomes_installation_ready(tmp_path, monkeypatch, kind):
    word_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    original = native_checks.import_module

    def load(name):
        if name == 'comtypes':
            events.append(name)
            if kind == 'missing-runtime':
                raise ImportError('The admitted COM client is absent.')
            return SimpleNamespace(__version__='9.0' if kind == 'wrong-version' else '1.5.0')
        if name == 'comtypes.client':
            events.append(name)
            raise ImportError('The admitted COM client entrypoint is absent.')
        return original(name)

    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['word']['status'] == 'FAIL'
    assert report['failed_component'] == 'Word COM client import'
    assert ('comtypes.client' in events) is (kind == 'missing-client')
    assert report['word']['application'] == report['word']['user_document'] == 'NOT_RUN'


def test_included_word_remains_unexecuted_if_an_earlier_native_dependency_fails(tmp_path, monkeypatch):
    word_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events, failure='pypdfium2.raw')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL' and report['word']['status'] == 'NOT_RUN'
    assert 'comtypes' not in events and 'comtypes.client' not in events


def trusted_bundle(tmp_path):
    manifest = bundle(tmp_path)
    manifest['files'].update(native_checks.TRUSTED_WHEELS)
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def test_sealed_trusted_client_requires_runtime_admission_without_authority(tmp_path, monkeypatch):
    trusted_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    original = native_checks.import_module
    versions = {'tuf': '7.0.1', 'securesystemslib': '1.6.0'}
    def admission():
        events.append('require_update_runtime')
        return versions
    def load(name):
        if name == 'carr_library.security.updates':
            events.append(name)
            return SimpleNamespace(require_update_runtime=admission)
        return original(name)
    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert events[-2:] == ['carr_library.security.updates', 'require_update_runtime']
    assert report['trusted_client'] == {'status': 'PASS', 'versions': versions,
                                       'authority': 'NOT_CONFIGURED', 'activation': 'NOT_RUN'}


@pytest.mark.parametrize('kind', [
    'missing-tuf', 'missing-securesystemslib', 'changed-hash',
    'foreign-version', 'case-alias', 'extra-version',
])
def test_incomplete_or_unreviewed_trust_wheels_refuse_before_client_import(tmp_path, monkeypatch, kind):
    manifest = trusted_bundle(tmp_path)
    name = 'wheelhouse/tuf-7.0.1-py3-none-any.whl'
    if kind == 'missing-tuf':
        del manifest['files'][name]
    elif kind == 'missing-securesystemslib':
        del manifest['files']['wheelhouse/securesystemslib-1.6.0-py3-none-any.whl']
    elif kind == 'changed-hash':
        manifest['files'][name] = 'e' * 64
    elif kind == 'foreign-version':
        manifest['files'][name.replace('7.0.1', '9.0.0')] = manifest['files'].pop(name)
    elif kind == 'case-alias':
        manifest['files'][name.replace('/tuf-', '/TUF-')] = manifest['files'].pop(name)
    else:
        manifest['files'][name.replace('7.0.1', '6.0.0')] = 'e' * 64
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['trusted_client']['status'] == 'FAIL'
    assert report['failed_component'] == 'Signed-update client import'
    assert 'carr_library.security.updates' not in events
    assert report['trusted_client']['authority'] == 'NOT_CONFIGURED'
    assert report['trusted_client']['activation'] == 'NOT_RUN'


def test_trusted_admission_failure_keeps_installation_unready_and_closes_runtime(tmp_path, monkeypatch):
    trusted_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events,
        native_handle=SimpleNamespace(close=lambda: events.append('closed')))
    original = native_checks.import_module
    def refused():
        raise RuntimeError('Controlled missing reviewed update dependency.')
    def load(name):
        if name == 'carr_library.security.updates':
            return SimpleNamespace(require_update_runtime=refused)
        return original(name)
    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['trusted_client']['status'] == 'FAIL'
    assert report['failed_component'] == 'Signed-update client import'
    assert 'Controlled missing reviewed update dependency' in report['error']
    assert events[-1] == 'closed' and events.count('closed') == 1
    assert report['trusted_client']['authority'] == 'NOT_CONFIGURED'
    assert report['trusted_client']['activation'] == 'NOT_RUN'


def test_trusted_client_stays_unexecuted_after_earlier_native_failure(tmp_path, monkeypatch):
    trusted_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events, failure='pypdfium2.raw')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL' and report['trusted_client']['status'] == 'NOT_RUN'
    assert 'carr_library.security.updates' not in events


def detector_bundle(tmp_path):
    manifest = bundle(tmp_path)
    manifest['files'][native_checks.OCR_LANGUAGE_WHEEL] = native_checks.OCR_LANGUAGE_SHA256
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def detector_imports(monkeypatch, events, *, failure=None):
    original = native_checks.import_module
    identity = {'policy': 'py3langid-0.4.0-bounded-v1', 'package': 'py3langid',
                'version': '0.4.0', 'model_bytes': 4586720,
                'model_sha256': 'f4f4a2c3465ca1f081541037f9cac23021d68151c2f709c55ae5eedfca522963'}

    def verify():
        events.append('detector_identity')
        if failure == 'changed-model':
            raise RuntimeError('The pinned detector model changed.')
        return identity

    def forbidden(*args, **kwargs):
        pytest.fail('Installation instantiated an OCR language classifier.')

    def load(name):
        if name == 'numpy':
            events.append(name)
            if failure == 'missing-numpy':
                raise ImportError('The reviewed numerical runtime is absent.')
            return SimpleNamespace(__version__='1.26.4' if failure == 'wrong-numpy' else '2.3.5')
        if name == 'numpy._core._multiarray_umath':
            events.append(name)
            return SimpleNamespace()
        if name == 'carr_library.extract.language_detection':
            events.append(name)
            return SimpleNamespace(detector_identity=verify, Detector=forbidden)
        return original(name)

    monkeypatch.setattr(native_checks, 'import_module', load)
    return identity


def test_sealed_ocr_detector_verifies_identity_without_language_inference(tmp_path, monkeypatch):
    detector_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    identity = detector_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert events[-4:] == ['numpy', 'numpy._core._multiarray_umath',
                           'carr_library.extract.language_detection', 'detector_identity']
    assert report['ocr_language_detection'] == {
        'status': 'PASS', 'identity': identity, 'numpy': '2.3.5', 'inference': 'NOT_RUN'}
    assert report['ocr']['status'] == 'NOT_INCLUDED'
    assert report['checks'][-1] == 'Automatic OCR language detector identity'


@pytest.mark.parametrize('kind', ['changed-hash', 'foreign-version', 'case-alias', 'duplicate-wheel'])
def test_unreviewed_ocr_detector_wheel_refuses_before_numerical_import(tmp_path, monkeypatch, kind):
    manifest = detector_bundle(tmp_path)
    name = native_checks.OCR_LANGUAGE_WHEEL
    if kind == 'changed-hash':
        manifest['files'][name] = 'e' * 64
    elif kind == 'foreign-version':
        manifest['files'][name.replace('0.4.0', '9.0.0')] = manifest['files'].pop(name)
    elif kind == 'case-alias':
        manifest['files'][name.replace('/py3langid-', '/PY3LANGID-')] = manifest['files'].pop(name)
    else:
        manifest['files'][name.replace('0.4.0', '0.3.0')] = 'e' * 64
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['ocr_language_detection']['status'] == 'FAIL'
    assert report['failed_component'] == 'Automatic OCR language detector identity'
    assert 'numpy' not in events and 'carr_library.extract.language_detection' not in events
    assert report['ocr_language_detection']['inference'] == 'NOT_RUN'


@pytest.mark.parametrize('failure', ['missing-numpy', 'wrong-numpy', 'changed-model'])
def test_ocr_detector_admission_failure_closes_runtime_and_keeps_inference_unrun(
        tmp_path, monkeypatch, failure):
    detector_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events,
        native_handle=SimpleNamespace(close=lambda: events.append('closed')))
    detector_imports(monkeypatch, events, failure=failure)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['ocr_language_detection']['status'] == 'FAIL'
    assert report['failed_component'] == 'Automatic OCR language detector identity'
    assert ('detector_identity' in events) is (failure == 'changed-model')
    assert events[-1] == 'closed' and events.count('closed') == 1
    assert report['ocr_language_detection']['inference'] == 'NOT_RUN'


def test_included_ocr_detector_remains_unrun_after_earlier_native_failure(tmp_path, monkeypatch):
    detector_bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events, failure='pypdfium2.raw')
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL'
    assert report['ocr_language_detection'] == {'status': 'NOT_RUN', 'inference': 'NOT_RUN'}
    assert 'numpy' not in events and 'carr_library.extract.language_detection' not in events


def test_manual_base_profile_does_not_import_optional_language_detector(tmp_path, monkeypatch):
    bundle(tmp_path)
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS'
    assert report['ocr_language_detection'] == {'status': 'NOT_INCLUDED', 'inference': 'NOT_RUN'}
    assert all('numpy' not in name and 'language_detection' not in name
               for name in events if isinstance(name, str))
