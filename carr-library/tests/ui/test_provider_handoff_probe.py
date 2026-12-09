"""Independent ownership, retained diagnostics and failed-modal cleanup boundaries."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def probe():
    path = Path(__file__).resolve().parents[2] / 'scripts/windows_provider_handoff_smoke.py'
    spec = importlib.util.spec_from_file_location('provider_handoff_boundary_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def windows():
    states = {100: dict(pid=os.getpid(), thread=7, parent=0, live=True),
              200: dict(pid=os.getpid(), thread=7, parent=100, live=True)}

    def process(hwnd, output):
        output._obj.value = states[hwnd]['pid']
        return states[hwnd]['thread']

    native = SimpleNamespace(
        IsWindow=Mock(side_effect=lambda hwnd: bool(states.get(hwnd, {}).get('live'))),
        GetWindowThreadProcessId=Mock(side_effect=process),
        GetParent=Mock(side_effect=lambda hwnd: states[hwnd]['parent']))
    host = SimpleNamespace(GetHandle=lambda: 100)

    class Dialog:
        def __init__(self):
            self.parent = SimpleNamespace(GetHandle=lambda: 100)
        def GetHandle(self): return 200
        def GetParent(self): return self.parent
        def IsModal(self): return True
        def IsShown(self): return True
        def GetTitle(self): raise AssertionError('Diagnostics must not read dialog text.')
        def GetValue(self): raise AssertionError('Diagnostics must not read private values.')

    dialog = Dialog()
    wx = SimpleNamespace(Dialog=Dialog, GetTopLevelWindows=lambda: [dialog])
    return SimpleNamespace(native=native, host=host, dialog=dialog, wx=wx, states=states)


def test_fresh_parent_wrapper_is_admitted_by_both_exact_owned_native_handles(probe, windows):
    assert windows.dialog.GetParent() is not windows.host
    found, observations = probe.owned_dialogs(windows.wx, windows.native, windows.host)
    assert found == [windows.dialog]
    assert observations['host']['hwnd'] == 100 and observations['host']['owned']
    row, = observations['dialogs']
    assert row['matches_host'] and row['owned']
    assert row['hwnd'] == 200 and row['parent_hwnd'] == row['wx_parent_hwnd'] == 100
    assert row['process_id'] == os.getpid() and row['thread_id'] == 7
    assert row['shown'] and row['modal']


@pytest.mark.parametrize('fault', ['host-absent', 'host-dead', 'host-foreign', 'host-threadless',
    'child-dead', 'child-foreign', 'child-threadless', 'child-other-thread',
    'native-parent', 'wx-parent', 'wx-parent-absent'])
def test_ambiguous_or_foreign_window_identity_cannot_select_a_modal(probe, windows, fault):
    if fault == 'host-absent':
        windows.host = None
    elif fault.endswith('-dead'):
        windows.states[100 if fault.startswith('host') else 200]['live'] = False
    elif fault.endswith('-foreign'):
        windows.states[100 if fault.startswith('host') else 200]['pid'] = os.getpid() + 1
    elif fault.endswith('-threadless'):
        windows.states[100 if fault.startswith('host') else 200]['thread'] = 0
    elif fault == 'child-other-thread':
        windows.states[200]['thread'] = 8
    elif fault == 'native-parent':
        windows.states[200]['parent'] = 999
    elif fault == 'wx-parent':
        windows.dialog.parent = SimpleNamespace(GetHandle=lambda: 999)
    else:
        windows.dialog.parent = None
    found, observations = probe.owned_dialogs(windows.wx, windows.native, windows.host)
    assert found == [] and observations['dialogs'][0]['matches_host'] is False


def test_absent_window_cannot_query_native_owner_or_parent(probe, windows):
    value = probe.window_identity(windows.native, 0)
    assert value == dict(hwnd=0, live=False, process_id=0, thread_id=0, parent_hwnd=0, owned=False)
    windows.native.IsWindow.assert_not_called()
    windows.native.GetWindowThreadProcessId.assert_not_called()
    windows.native.GetParent.assert_not_called()


def test_window_observation_inventory_is_bounded(probe, windows):
    windows.wx.GetTopLevelWindows = lambda: [windows.dialog] * 65
    with pytest.raises(AssertionError, match='inventory'):
        probe.owned_dialogs(windows.wx, windows.native, windows.host)


def test_progress_is_readable_before_completion_and_excludes_arbitrary_profile_data(probe, tmp_path, capsys):
    receipt = {'status': 'FAIL'}
    checkpoint = probe.progress_writer(tmp_path / 'result.json', receipt)
    checkpoint('settings_modal_enter', language='uk', scenario='unchanged', settings_returned=False)
    path = tmp_path / 'result-progress.jsonl'
    row, = [json.loads(line) for line in path.read_text().splitlines()]
    assert row == receipt['last_checkpoint'] and row['process_id'] == os.getpid()
    assert row['stage'] == 'settings_modal_enter' and row['settings_returned'] is False
    assert 'CHECKPOINT ' in capsys.readouterr().out
    before = path.read_bytes()
    with pytest.raises(ValueError, match='lifecycle'):
        checkpoint('unsafe', profile={'key': 'synthetic-do-not-log'})
    assert path.read_bytes() == before
    assert 'synthetic-do-not-log' not in capsys.readouterr().out
    assert receipt['status'] == 'FAIL'
    with pytest.raises(FileExistsError):
        probe.progress_writer(tmp_path / 'result.json', {})
    assert path.read_bytes() == before


@pytest.mark.parametrize('settings_returned', [False, True])
def test_expired_failure_cleanup_persists_evidence_before_nonzero_exit(
        probe, tmp_path, monkeypatch, settings_returned):
    checkpoint = probe.progress_writer(tmp_path / 'failed.json', {'status': 'FAIL'})
    monkeypatch.setattr(probe, 'monotonic', lambda: 10)

    class Stopped(BaseException):
        pass

    def stop(code):
        row, = [json.loads(line) for line in (tmp_path / 'failed-progress.jsonl').read_text().splitlines()]
        assert row['stage'] == 'failure_cleanup_timeout'
        assert row['settings_returned'] is settings_returned and row['timeout_seconds'] == 5
        assert code == 1
        raise Stopped

    terminate = Mock(side_effect=stop)
    monkeypatch.setattr(probe.os, '_exit', terminate)
    probe.enforce_failure_cleanup_deadline(11, checkpoint, settings_returned=settings_returned)
    terminate.assert_not_called()
    with pytest.raises(Stopped):
        probe.enforce_failure_cleanup_deadline(10, checkpoint, settings_returned=settings_returned)
    terminate.assert_called_once_with(1)


def test_nonwindows_cannot_emit_a_native_pass(probe, tmp_path, monkeypatch):
    output = tmp_path / 'result.json'
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    monkeypatch.setattr(probe.sys, 'argv', [probe.__file__, '--source-commit', 'a' * 40,
                                          '--output', str(output)])
    monkeypatch.setattr(probe, 'native_cases', Mock(side_effect=AssertionError('Native route ran on Linux.')))
    assert probe.main() == 1
    value = json.loads(output.read_text())
    assert value['status'] == 'FAIL' and 'Actual Windows' in value['error']
    probe.native_cases.assert_not_called()


@pytest.mark.parametrize('settings_returned', [False, True])
def test_expired_failure_cleanup_exits_even_when_checkpoint_cannot_be_written(
        probe, monkeypatch, settings_returned):
    monkeypatch.setattr(probe, 'monotonic', lambda: 10)
    checkpoint = Mock(side_effect=OSError('Persistent synthetic receipt failure.'))

    class Stopped(BaseException):
        pass

    terminate = Mock(side_effect=Stopped)
    monkeypatch.setattr(probe.os, '_exit', terminate)
    with pytest.raises(Stopped):
        probe.enforce_failure_cleanup_deadline(10, checkpoint, settings_returned=settings_returned)
    terminate.assert_called_once_with(1)
    checkpoint.assert_called_once_with('failure_cleanup_timeout',
        settings_returned=settings_returned, timeout_seconds=5)


@pytest.mark.parametrize('persistent', [False, True])
def test_completion_checkpoint_failure_cannot_emit_pass(probe, tmp_path, monkeypatch, persistent):
    output = tmp_path / 'result.json'
    stages = []

    def checkpoint(stage, **values):
        stages.append(stage)
        if stage == 'qualification_complete' or (persistent and stage == 'qualification_failed'):
            raise OSError('Synthetic completion receipt failure.')

    def completed_native(wx, directory, receipt, checkpoint):
        # Isolate main's verdict boundary. This is not a native execution claim.
        receipt['cases'] = [{'status': 'PASS'} for _ in range(8)]

    monkeypatch.setattr(probe.sys, 'platform', 'win32')
    monkeypatch.setattr(probe.sys, 'argv', [probe.__file__, '--source-commit', 'a' * 40,
                                          '--output', str(output)])
    monkeypatch.setattr(probe.sys, 'path', list(sys.path))
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(version=lambda: 'source-verdict-fixture'))
    monkeypatch.setattr(probe, 'source_identity', lambda expected: {'commit': expected})
    monkeypatch.setattr(probe, 'module_identity', lambda: {'fixture': 'not native evidence'})
    monkeypatch.setattr(probe, 'progress_writer', lambda output, receipt: checkpoint)
    monkeypatch.setattr(probe, 'native_cases', completed_native)
    assert probe.main() == 1
    value = json.loads(output.read_text(encoding='utf-8'))
    assert value['status'] == 'FAIL' and value['error'] == 'OSError: Synthetic completion receipt failure.'
    assert 'qualification_complete' in stages and 'qualification_failed' in stages


@pytest.mark.parametrize('contents', ['empty', 'operation', 'missing_table'])
def test_ledger_inspection_closes_actual_connection_on_success_or_refusal(probe, monkeypatch, tmp_path, contents):
    path = tmp_path / 'operations.sqlite'
    with closing(sqlite3.connect(path)) as setup:
        setup.execute('CREATE TABLE operation (id TEXT)')
        if contents != 'missing_table':
            setup.execute('CREATE TABLE translation_receipt (id TEXT)')
        if contents == 'operation':
            setup.execute("INSERT INTO operation VALUES ('must-refuse')")
        setup.commit()
    original = sqlite3.connect
    opened = []

    def connect(*args, **kwargs):
        connection = original(*args, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr(probe.sqlite3, 'connect', connect)
    if contents == 'empty':
        probe.require_empty_ledger(path)
    else:
        with pytest.raises(AssertionError if contents == 'operation' else sqlite3.OperationalError):
            probe.require_empty_ledger(path)
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError, match='closed'):
        opened[0].execute('SELECT 1')
