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


def trusted_bundle(tmp_path):
    from hashlib import sha256
    manifest = bundle(tmp_path)
    manifest['bundled_launcher'] = True
    manifest['bundled_trusted_client'] = True
    raw = b'Explicit synthetic reviewed-profile declaration; no native acceptance.\n'
    (tmp_path / 'trusted-client-dependencies.json').write_bytes(raw)
    manifest['files']['trusted-client-dependencies.json'] = sha256(raw).hexdigest()
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


@pytest.mark.parametrize('explicit', [False, True])
def test_unselected_trusted_profile_keeps_existing_core_imports(tmp_path, monkeypatch, explicit):
    manifest = bundle(tmp_path)
    if explicit:
        manifest['bundled_trusted_client'] = False
        (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'PASS' and report['trusted_client']['status'] == 'NOT_INCLUDED'
    assert not set(name for _, name in native_checks.TRUSTED_MODULES).intersection(events)


@pytest.mark.parametrize('value', [None, 0, 1, 'true', {}])
def test_trusted_flag_requires_a_boolean_before_any_loading(tmp_path, monkeypatch, value):
    manifest = bundle(tmp_path)
    manifest['bundled_trusted_client'] = value
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL' and report['failed_component'] == 'installation manifest'
    assert not events


@pytest.mark.parametrize('change', ['missing-declaration', 'unlisted-declaration',
                                    'unannounced-declaration', 'without-python', 'without-launcher'])
def test_trusted_declaration_requires_its_actual_selected_bundle_shape(
        tmp_path, monkeypatch, change):
    manifest = trusted_bundle(tmp_path)
    if change in ('missing-declaration', 'unlisted-declaration'):
        del manifest['files']['trusted-client-dependencies.json']
        if change == 'missing-declaration':
            (tmp_path / 'trusted-client-dependencies.json').unlink()
    elif change == 'unannounced-declaration':
        manifest['bundled_trusted_client'] = False
    elif change == 'without-python':
        manifest['bundled_python'] = False
    else:
        manifest['bundled_launcher'] = False
    (tmp_path / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    events = []
    controlled_imports(monkeypatch, events)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == 'FAIL' and report['failed_component'] == 'installation manifest'
    assert not events


def test_selected_trusted_profile_loads_all_reviewed_imports_without_claiming_authority(
        tmp_path, monkeypatch):
    manifest = trusted_bundle(tmp_path)
    raw = (tmp_path / 'bundle-manifest.json').read_bytes()
    events = []
    controlled_imports(monkeypatch, events)
    original = native_checks.import_module
    names = [name for _, name in native_checks.TRUSTED_MODULES]
    def load(name):
        if name in names:
            events.append(name)
            return SimpleNamespace()
        return original(name)
    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert native_checks._manifest(tmp_path) == manifest
    assert report['status'] == report['trusted_client']['status'] == 'PASS'
    assert report['trusted_client']['production_authority'] == 'NOT_ASSESSED'
    assert report['trusted_client']['signature_protocol'] == 'SEPARATE_REQUIRED_ACCEPTANCE'
    assert [name for name in events if name in names] == names
    assert report['checks'][-6:] == [label for label, _ in native_checks.TRUSTED_MODULES]
    assert (tmp_path / 'bundle-manifest.json').read_bytes() == raw


@pytest.mark.parametrize('failure', [name for _, name in native_checks.TRUSTED_MODULES])
def test_each_missing_trusted_import_fails_and_closes_the_real_loader_lifetime(
        tmp_path, monkeypatch, failure):
    trusted_bundle(tmp_path)
    events = []
    handle = SimpleNamespace(close=lambda: events.append('close_native_handle'))
    controlled_imports(monkeypatch, events, native_handle=handle)
    original = native_checks.import_module
    names = [name for _, name in native_checks.TRUSTED_MODULES]
    def load(name):
        if name in names:
            events.append(name)
            if name == failure:
                raise ImportError('The selected trusted runtime import is unavailable.')
            return SimpleNamespace()
        return original(name)
    monkeypatch.setattr(native_checks, 'import_module', load)
    report = native_checks.check_native_dependencies(tmp_path)
    assert report['status'] == report['trusted_client']['status'] == 'FAIL'
    assert report['failed_component'] == dict(
        (name, label) for label, name in native_checks.TRUSTED_MODULES)[failure]
    assert events[-1] == 'close_native_handle' and events.count('close_native_handle') == 1
    assert [name for name in events if name in names] == names[:names.index(failure) + 1]
