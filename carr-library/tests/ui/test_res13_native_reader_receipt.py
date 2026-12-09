"""Console code pages must never replace a native Reader acceptance verdict."""
import importlib.util
import io
import json
from pathlib import Path
import sys

import pytest


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('encoding', ['cp1252', 'cp437', 'ascii', 'utf-8'])
@pytest.mark.parametrize('status, expected_exit', [('PASS', 0), ('FAIL', 1), ('NOT_RUN', 77)])
def test_native_reader_receipt_preserves_unicode_and_exit(monkeypatch, tmp_path, encoding, status, expected_exit, language):
    path = Path(__file__).with_name('native_reading_provider_smoke.py')
    spec = importlib.util.spec_from_file_location('res13_native_reader_probe', path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    text = 'Український текст — Prameň & AT&T — 😀'
    destination = tmp_path / 'nested' / 'reader.json'
    monkeypatch.setattr(sys, 'argv', [str(path), '--source-commit', 'a' * 40, '--report', str(destination), '--language', language])
    monkeypatch.setattr(sys, 'platform', 'win32' if status != 'NOT_RUN' else 'linux')

    def native_run(report, source_commit, timeout):
        report['provider_stages'].append({'value': text})
        if status == 'FAIL':
            raise AssertionError(text)
        report['status'] = 'PASS'

    monkeypatch.setattr(probe, 'run', native_run)
    raw = io.BytesIO()
    with io.TextIOWrapper(raw, encoding=encoding, errors='strict') as console:
        with monkeypatch.context() as patch:
            patch.setattr(sys, 'stdout', console)
            result = probe.main()
        console.flush()
        observed = json.loads(raw.getvalue().decode(encoding))
    receipt = json.loads(destination.read_text(encoding='utf-8'))
    assert result == expected_exit
    assert observed == receipt
    assert receipt['status'] == status
    assert receipt['language'] == language
    assert receipt['nvda'] == receipt['physical_keyboard'] == 'NOT_RUN'
    if status != 'NOT_RUN':
        assert receipt['provider_stages'] == [{'value': text}]
        assert text in destination.read_text(encoding='utf-8')
    if status == 'FAIL':
        assert text in receipt['error']
