"""Strict required-suite scheduling; exclusivity does not waive any verdict."""
from collections import Counter
import importlib.util
from pathlib import Path
import sys
import threading

import pytest


def _runner(monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'ci_check.py'
    spec = importlib.util.spec_from_file_location('exclusive_ci_check', script)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    for name in ('media.py', 'first.py', 'second.py'):
        (tmp_path / name).touch()
    return runner


@pytest.mark.parametrize('installed', [False, True])
def test_exclusive_failure_is_retained_and_remaining_suites_run(monkeypatch, tmp_path, capsys, installed):
    runner = _runner(monkeypatch, tmp_path)
    called = []
    mutex = threading.Lock()
    finished = threading.Event()
    parallel = threading.Barrier(2)

    def invoke(suite, *, allow_loopback, installed):
        with mutex:
            called.append(suite)
        assert not allow_loopback
        assert installed == expected_installed
        if suite == 'media.py':
            assert called == ['media.py']
            finished.set()
            return False
        assert finished.is_set()
        parallel.wait(timeout=10)
        return True

    expected_installed = installed
    monkeypatch.setattr(runner, 'run_suite', invoke)
    options = ['--installed'] if installed else []
    monkeypatch.setattr(sys, 'argv', ['ci_check.py', '--jobs', '2', *options,
                        '--exclusive-suite', 'media.py',
                        'first.py', 'media.py', 'second.py'])
    assert runner.main() == 1
    assert called[0] == 'media.py'
    assert Counter(called) == Counter(('first.py', 'media.py', 'second.py'))
    assert 'Required suites complete: 3; passed=2; failed=1' in capsys.readouterr().out
    assert runner.SUITE_TIMEOUT_SECONDS == 600


@pytest.mark.parametrize('exclusive', [('missing.py',), ('media.py', 'media.py')])
def test_invalid_exclusive_selector_starts_no_suite(monkeypatch, tmp_path, exclusive):
    runner = _runner(monkeypatch, tmp_path)

    def unexpected(*args, **kwargs):
        pytest.fail('A required suite started before exclusivity validation')

    monkeypatch.setattr(runner, 'run_suite', unexpected)
    options = [value for suite in exclusive for value in ('--exclusive-suite', suite)]
    monkeypatch.setattr(sys, 'argv', ['ci_check.py', '--jobs', '2', *options, 'media.py'])
    with pytest.raises(SystemExit) as exc:
        runner.main()
    assert exc.value.code == 2


def test_no_exclusive_selector_retains_serial_order(monkeypatch, tmp_path, capsys):
    runner = _runner(monkeypatch, tmp_path)
    called = []

    def invoke(suite, **kwargs):
        called.append(suite)
        return True

    monkeypatch.setattr(runner, 'run_suite', invoke)
    monkeypatch.setattr(sys, 'argv', ['ci_check.py', 'first.py', 'media.py', 'second.py'])
    assert runner.main() == 0
    assert called == ['first.py', 'media.py', 'second.py']
    assert 'Required suites complete: 3; passed=3; failed=0' in capsys.readouterr().out
