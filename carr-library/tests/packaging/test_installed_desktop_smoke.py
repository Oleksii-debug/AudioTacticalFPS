"""Probe-parent diagnostic contracts; no native desktop result is represented."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def probe(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / 'scripts/windows_installed_desktop_smoke.py'
    spec = importlib.util.spec_from_file_location('desktop_smoke_diagnostics_test', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Exercise the parent without claiming a Windows installation or changing
    # the process-wide platform used by pytest and its real temporary files.
    monkeypatch.setattr(module, 'sys', SimpleNamespace(platform='win32', executable=sys.executable))
    monkeypatch.setattr(module, 'admit', lambda args: (tmp_path, 'b' * 64))
    return module


@pytest.mark.parametrize('outcome', ['timeout', 'nonzero', 'success'])
def test_parent_retains_child_evidence_before_temporary_cleanup(probe, tmp_path, monkeypatch, outcome):
    seen = []
    native_log = b'x' * 18000 + b'\nlast native phase\n'

    def run(command, *, cwd, env, stdin, stdout, stderr, timeout):
        assert timeout == 90
        child_report = Path(command[command.index('--report') + 1])
        seen.append(child_report.parent)
        child_report.write_text(json.dumps({'status': 'PASS', 'child_value': 'retained'}), encoding='utf-8')
        child_report.with_suffix('.phase.json').write_text(
            json.dumps({'phase': 'closing-desktop', 'pid': 123}), encoding='utf-8')
        stdout.write(native_log)
        if outcome == 'timeout':
            raise subprocess.TimeoutExpired(command, timeout)
        return SimpleNamespace(returncode=1 if outcome == 'nonzero' else 0)

    monkeypatch.setattr(probe, 'subprocess', SimpleNamespace(
        run=run, DEVNULL=subprocess.DEVNULL, STDOUT=subprocess.STDOUT))
    destination = tmp_path / 'result.json'
    code = probe.main(['--bundle', str(tmp_path), '--source-commit', 'a' * 40,
                       '--report', str(destination)])
    report = json.loads(destination.read_bytes())
    assert code == (0 if outcome == 'success' else 1)
    assert report['status'] == ('PASS' if outcome == 'success' else 'FAIL')
    assert report['child_value'] == 'retained'
    assert report['child_phase'] == {'phase': 'closing-desktop', 'pid': 123}
    assert report['child_log_tail'].encode('utf-8') == native_log[-16000:]
    assert len(seen) == 1 and not seen[0].exists()
    if outcome == 'timeout':
        assert 'timed out after 90 seconds' in report['error']


def test_incomplete_child_report_does_not_hide_timeout_or_log(probe, tmp_path, monkeypatch):
    def run(command, *, stdout, timeout, **kwargs):
        child_report = Path(command[command.index('--report') + 1])
        child_report.write_bytes(b'{"status":')
        stdout.write(b'last useful native diagnostic')
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(probe, 'subprocess', SimpleNamespace(
        run=run, DEVNULL=subprocess.DEVNULL, STDOUT=subprocess.STDOUT))
    destination = tmp_path / 'result.json'
    assert probe.main(['--bundle', str(tmp_path), '--source-commit', 'a' * 40,
                       '--report', str(destination)]) == 1
    report = json.loads(destination.read_bytes())
    assert report['status'] == 'FAIL'
    assert 'timed out after 90 seconds' in report['error']
    assert report['child_report_error']
    assert report['child_log_tail'] == 'last useful native diagnostic'
