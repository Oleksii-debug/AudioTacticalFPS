"""Retained supervisor facts from real harmless children, never ASR quality."""
import copy
import errno
import json
import os
import signal
import threading

import pytest

from carr_library import transcription_service as service
from carr_library.audio import capture_process
from carr_library.audio.jobs import atomic_json, read_json
from carr_library.transcription_backup import _execution
from tests.test_transcription_service import prepared_environment, real_protocol_child


def capture_children(monkeypatch):
    original = capture_process.start_owned_process
    children = []

    def start(*args, **kwargs):
        process = original(*args, **kwargs)
        children.append(process)
        return process

    monkeypatch.setattr(capture_process, 'start_owned_process', start)
    return children


def test_observed_abrupt_native_exit_survives_restart_archive(
        prepared_environment, real_protocol_child, monkeypatch):
    mode = 'windows_terminate' if os.name == 'nt' else 'signal_kill'
    expected_exit = 0xE0000042 if os.name == 'nt' else -signal.SIGKILL
    app, manifest, source, settings = prepared_environment(mode)
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    children = capture_children(monkeypatch)
    with pytest.raises(RuntimeError, match='exit code ' + str(expected_exit)):
        app.run(identity, manifest, timeout=10)
    previous = read_json(job / 'execution.json')
    assert previous['exit_code'] == children[0].poll() == expected_exit
    assert previous['termination'] == dict(phase='running', reason='worker_exit',
                                          exit_observation='before_cleanup')
    _execution(previous)
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)
    with pytest.raises(RuntimeError, match='exit code ' + str(expected_exit)):
        app.run(identity, manifest, timeout=10)
    archived = [read_json(path) for path in (job / 'history').glob('*/execution.json')]
    assert previous in archived
    for record in archived:
        _execution(record)
    assert children[1].poll() == expected_exit
    assert app.definition(identity)['inputs'][0]['bytes'] == source.stat().st_size


@pytest.mark.parametrize('mode,reason', [
    ('wait', 'deadline_exceeded'), ('diagnostic_limit', 'diagnostic_limit'),
])
def test_supervisor_limit_preserves_actual_cleanup_exit_without_child_output(
        prepared_environment, real_protocol_child, monkeypatch, mode, reason):
    app, manifest, source, settings = prepared_environment(mode)
    identity = app.prepare([source], manifest, settings)
    children = capture_children(monkeypatch)
    monkeypatch.setattr(service, 'MAX_LOG_BYTES', 4096)
    with pytest.raises(TimeoutError if mode == 'wait' else RuntimeError):
        app.run(identity, manifest, timeout=1 if mode == 'wait' else 10)
    raw = (app._job(identity) / 'execution.json').read_bytes()
    record = json.loads(raw)
    assert record['state'] == 'failed'
    assert record['exit_code'] == children[0].poll() is not None
    assert record['termination'] == dict(phase='running', reason=reason,
                                        exit_observation='after_cleanup')
    assert b'SYNTHETIC-CHILD-OUTPUT-NOT-FOR-RETENTION' not in raw
    assert len(raw) < 1024
    _execution(record)
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


@pytest.mark.parametrize('worker_acknowledged', [False, True])
def test_cancellation_records_observation_separately_from_stop_acknowledgement(
        prepared_environment, real_protocol_child, monkeypatch, worker_acknowledged):
    app, manifest, source, settings = prepared_environment('wait')
    identity = app.prepare([source], manifest, settings)
    children = capture_children(monkeypatch)
    cancelled = threading.Event()
    requested = []

    def progress(*args):
        if not requested:
            requested.append(True)
            if worker_acknowledged:
                app.control(identity, 'stop')
            else:
                cancelled.set()

    with pytest.raises(InterruptedError):
        app.run(identity, manifest, cancelled=cancelled.is_set, progress=progress, timeout=10)
    record = read_json(app._job(identity) / 'execution.json')
    assert requested and record['state'] == 'cancelled'
    assert record['exit_code'] == children[0].poll() is not None
    assert record['termination'] == dict(phase='running',
        reason='worker_stopped' if worker_acknowledged else 'cancel_requested',
        exit_observation='before_cleanup' if worker_acknowledged else 'after_cleanup')
    if worker_acknowledged:
        assert record['exit_code'] == 130
    _execution(record)


def test_launcher_failure_is_retained_without_inventing_a_child_exit(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    primary = OSError(errno.ENOEXEC, 'Synthetic launcher rejection')

    def fail(*args, **kwargs):
        raise primary

    monkeypatch.setattr(capture_process, 'start_owned_process', fail)
    with pytest.raises(OSError) as exc:
        app.run(identity, manifest, timeout=10)
    assert exc.value is primary
    record = read_json(app._job(identity) / 'execution.json')
    assert record['state'] == 'failed' and record['exit_code'] is None
    assert record['termination'] == dict(phase='launch', reason='launch_error',
                                        exit_observation='unavailable')
    _execution(record)


def test_stop_and_terminal_write_failures_preserve_timeout_and_reap_child(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment('wait')
    identity = app.prepare([source], manifest, settings)
    children = capture_children(monkeypatch)

    def stop_failure(*args, **kwargs):
        raise OSError(errno.ENOSPC, 'Synthetic stop marker write failure')

    def record_failure(path, value, *args, **kwargs):
        if path.name == 'execution.json' and value['state'] == 'failed':
            raise OSError(errno.ENOSPC, 'Synthetic terminal record write failure')
        return atomic_json(path, value, *args, **kwargs)

    monkeypatch.setattr(app, 'control', stop_failure)
    monkeypatch.setattr(service, 'atomic_json', record_failure)
    with pytest.raises(TimeoutError, match='time budget') as exc:
        app.run(identity, manifest, timeout=1)
    assert children[0].poll() is not None
    assert getattr(children[0], '_carr_family_quiescent', False)
    notes = getattr(exc.value, '__notes__', ())
    assert any('Could not persist the transcription stop request' in note for note in notes)
    assert any('Could not persist the terminal transcription state' in note for note in notes)
    assert read_json(app._job(identity) / 'execution.json')['state'] == 'running'
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


def terminal_record():
    return dict(schema=service.SCHEMA, state='failed', run_id='a' * 32,
        updated='2026-12-03T00:00:00+00:00', exit_code=-9,
        termination=dict(phase='running', reason='worker_exit', exit_observation='before_cleanup'))


@pytest.mark.parametrize('mutation', [
    lambda r: r.update(exit_code=True),
    lambda r: r.update(exit_code=2**32),
    lambda r: r.update(exit_code=-(2**31) - 1),
    lambda r: r.update(exit_code=None),
    lambda r: r.update(exit_code=0),
    lambda r: r.update(state='complete'),
    lambda r: r.update(state='cancelled'),
    lambda r: r['termination'].update(phase='prelaunch'),
    lambda r: r['termination'].update(phase=[]),
    lambda r: r['termination'].update(reason='assumed_out_of_memory'),
    lambda r: r['termination'].update(reason='worker_stopped'),
    lambda r: r['termination'].update(exit_observation='after_cleanup'),
    lambda r: r['termination'].update(child_output='not permitted'),
    lambda r: r['termination'].pop('phase'),
    lambda r: r.update(termination=None),
    lambda r: r.update(child_output='not permitted'),
])
def test_forged_or_unbounded_terminal_diagnostics_cannot_enter_saved_state(mutation):
    record = terminal_record()
    mutation(record)
    with pytest.raises(ValueError):
        _execution(record)


@pytest.mark.parametrize('exit_code', [-9, 3, 0xC0000005, 2**32 - 1])
def test_portable_observed_exit_codes_are_valid_in_terminal_metadata(exit_code):
    record = terminal_record()
    record['exit_code'] = exit_code
    _execution(record)
    legacy = copy.deepcopy(record)
    legacy.pop('termination')
    legacy['exit_code'] = None
    _execution(legacy)
