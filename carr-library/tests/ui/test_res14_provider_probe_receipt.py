"""Independent refusal checks for the native provider evidence boundary."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def probe():
    path = Path(__file__).with_name('native_res14_provider_translation_smoke.py')
    spec = importlib.util.spec_from_file_location('res14_native_provider_probe_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def exports(tmp_path):
    before, after = tmp_path / 'before', tmp_path / 'after'
    before.mkdir()
    after.mkdir()
    for root in (before, after):
        (root / 'original.txt').write_bytes(b'Immutable source.')
        (root / 'translated.txt').write_bytes(b'Accepted derivative.')
    for root, authority in ((before, 'ledger-bound'), (after, 'checkpoint-only')):
        (root / 'translation-provenance.json').write_text(json.dumps({
            'schema': 'carr-translation-export/4', 'quotation_authority': False,
            'source_sha256': 'a' * 64, 'decoded_receipt_evidence': [authority]}), encoding='utf-8')
    return before, after


def test_accepts_exact_payloads_and_explicit_historical_authority(probe, exports):
    before, after = exports
    result = probe.restored_export_evidence(before, after)
    assert result['payload_bytes'] == 'IDENTICAL'
    assert result['before']['original.txt'] == result['after']['original.txt']
    assert result['before']['translation-provenance.json'] != result['after']['translation-provenance.json']
    assert result['provenance_transition'] == {
        'decoded_receipt_evidence': {'before': ['ledger-bound'], 'after': ['checkpoint-only']}}


@pytest.mark.parametrize('change', ['payload', 'extra-file', 'missing-file', 'restored-authority',
                                    'original-authority', 'other-provenance'])
def test_no_other_data_or_authority_change_can_pass(probe, exports, change):
    before, after = exports
    if change == 'payload':
        (after / 'translated.txt').write_bytes(b'Changed derivative.')
    elif change == 'extra-file':
        (after / 'extra.txt').write_bytes(b'Unaccounted output.')
    elif change == 'missing-file':
        (after / 'original.txt').unlink()
    else:
        target = before if change == 'original-authority' else after
        path = target / 'translation-provenance.json'
        value = json.loads(path.read_text(encoding='utf-8'))
        if change == 'restored-authority':
            value['decoded_receipt_evidence'] = ['ledger-bound']
        elif change == 'original-authority':
            value['decoded_receipt_evidence'] = ['checkpoint-only']
        else:
            value['quotation_authority'] = True
        path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(AssertionError):
        probe.restored_export_evidence(before, after)


def test_nonwindows_cannot_emit_native_pass_or_run_application(probe, tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    monkeypatch.setattr(probe, 'run_native', lambda *_: pytest.fail('A native route ran on Linux.'))
    report = tmp_path / 'native.json'
    assert probe.main(['--native', '--source-commit', 'a' * 40, '--report', str(report)]) == 77
    value = json.loads(report.read_text(encoding='utf-8'))
    assert value['status'] == value['nvda'] == value['model_inference'] == 'NOT_RUN'
    assert value['keyboard_events'] == value['consent_decisions'] == []


def test_a_report_cannot_overwrite_earlier_evidence(probe, tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    report = tmp_path / 'native.json'
    original = b'Preserved previous native evidence.\n'
    report.write_bytes(original)
    with pytest.raises(FileExistsError):
        probe.main(['--native', '--source-commit', 'a' * 40, '--report', str(report)])
    assert report.read_bytes() == original


def test_isolated_native_interpreter_can_load_owned_nvda_lifecycle(probe):
    code = '''
import importlib.util
from pathlib import Path
import sys
assert sys.flags.isolated
path = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location('res14_probe', path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
helper = probe.nvda_source_helper()
assert Path(helper.__file__).resolve() == path.with_name('native_nvda_research_smoke.py').resolve()
assert helper.NVDA_VERSION == '2026.3.2'
assert callable(helper.start_nvda) and callable(helper.read_events)
'''
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(Path(probe.__file__).resolve())],
                            capture_output=True, text=True, timeout=15, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
