"""Real synthetic protocol child; no private Whisper execution or model quality."""
import os
from pathlib import Path

import pytest

from carr_library import transcription_service as service
from carr_library.audio import capture_process
from carr_library.audio.jobs import read_json
from carr_library.audio.model_manifest import LocalModelManifest
from tests.test_transcription_service import prepared_environment, real_protocol_child


def after_child_exit(monkeypatch, job, action):
    original = capture_process.stop_owned_process
    observed = []

    def finish(process):
        original(process)
        if not observed and process.poll() == 0:
            status = read_json(job / 'job_status.json')
            assert status['state'] == 'завершено'
            assert (job / 'logs/completion-v1.json').is_file()
            observed.append(True)
            action()

    monkeypatch.setattr(capture_process, 'stop_owned_process', finish)
    return observed


@pytest.mark.parametrize('asset,mutation', [
    ('models/small/model.bin', 'same-size'),
    ('models/small/config.json', 'append'),
    ('models/small/tokenizer.json', 'remove'),
    ('worker.py', 'append'),
    ('python-fixture', 'same-size'),
    ('new-unlisted.py', 'add'),
    ('manifest.json', 'append'),
])
def test_changed_runtime_after_successful_child_is_not_accepted(
        prepared_environment, real_protocol_child, monkeypatch, asset, mutation):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    target = manifest.parent / asset

    def change():
        if mutation == 'same-size':
            old = target.read_bytes()
            target.write_bytes(bytes([old[0] ^ 1]) + old[1:])
        elif mutation == 'append':
            with target.open('ab') as stream:
                stream.write(b'x')
        elif mutation == 'remove':
            target.unlink()
        else:
            target.write_bytes(b'new unlisted runtime file')

    observed = after_child_exit(monkeypatch, job, change)
    with pytest.raises((ValueError, FileNotFoundError)):
        app.run(identity, manifest, timeout=10)
    assert observed == [True]
    assert read_json(job / 'execution.json')['state'] == 'failed'
    assert read_json(job / 'execution.json')['exit_code'] == 0
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


@pytest.mark.parametrize('phase', ['child-exit', 'runtime-review', 'receipt-review', 'definition-review'])
def test_stop_control_remains_authoritative_until_supervisor_commit(
        prepared_environment, real_protocol_child, monkeypatch, phase):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    stopped = []

    def stop():
        if not stopped:
            app.control(identity, 'stop')
            stopped.append(True)

    observed = after_child_exit(monkeypatch, job, stop if phase == 'child-exit' else lambda: None)
    if phase == 'runtime-review':
        original = LocalModelManifest.verify
        def verify(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            if observed:
                stop()
            return result
        monkeypatch.setattr(LocalModelManifest, 'verify', verify)
    elif phase == 'receipt-review':
        original = service.verify_completion
        def verify(*args, **kwargs):
            result = original(*args, **kwargs)
            stop()
            return result
        monkeypatch.setattr(service, 'verify_completion', verify)
    elif phase == 'definition-review':
        original = service.read_definition
        def read(*args, **kwargs):
            result = original(*args, **kwargs)
            if observed:
                stop()
            return result
        monkeypatch.setattr(service, 'read_definition', read)

    with pytest.raises(InterruptedError):
        app.run(identity, manifest, timeout=10)
    assert observed == [True] and stopped == [True]
    assert (job / 'stop.flag').read_bytes() == b''
    execution = read_json(job / 'execution.json')
    assert execution['state'] == 'cancelled' and execution['exit_code'] == 0
    assert execution['termination'] == dict(phase='finalizing', reason='cancel_requested',
                                          exit_observation='before_cleanup')
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)


def test_unchanged_runtime_is_rechecked_after_child_and_accepted(
        prepared_environment, real_protocol_child, monkeypatch):
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    observed = after_child_exit(monkeypatch, job, lambda: None)
    original = LocalModelManifest.verify
    phases = []

    def verify(self, *args, **kwargs):
        phases.append((bool(observed), kwargs.get('require_complete'), kwargs.get('require_unlinked')))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(LocalModelManifest, 'verify', verify)
    result = app.run(identity, manifest, timeout=10)
    assert observed == [True]
    assert phases == [(False, True, True), (True, True, True)]
    assert result['output_count'] == 1
    assert read_json(job / 'execution.json')['state'] == 'complete'


@pytest.mark.parametrize('point', [
    'config-write', 'config-hash', 'temporary-log',
    'callback-after-config', 'marker-after-config',
    'callback-after-running', 'marker-after-running',
    'marker-before-launch',
])
def test_res12_prelaunch_failure_retains_owned_inputs_and_can_retry(
        prepared_environment, real_protocol_child, monkeypatch, point):
    import errno
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    definition = app.definition(identity)
    owned = job / definition['inputs'][0]['path']
    before = owned.read_bytes()
    stopped, launched = False, []
    original_atomic = service.atomic_json
    original_digest = service.digest_file
    original_temp = service.tempfile.TemporaryFile
    original_start = capture_process.start_owned_process

    def stop(marker):
        nonlocal stopped
        if marker:
            app.control(identity, 'stop')
        else:
            stopped = True

    def atomic(path, value, *args, **kwargs):
        if path == job / 'job_config.json' and point == 'config-write':
            raise OSError(errno.ENOSPC, 'synthetic configuration disk full')
        result = original_atomic(path, value, *args, **kwargs)
        if path == job / 'job_config.json' and point in ('callback-after-config', 'marker-after-config'):
            stop(point.startswith('marker'))
        if path == job / 'execution.json' and value['state'] == 'running' and point in (
                'callback-after-running', 'marker-after-running'):
            stop(point.startswith('marker'))
        return result

    def digest(path, *args, **kwargs):
        if path == job / 'job_config.json' and point == 'config-hash':
            raise OSError(errno.EIO, 'synthetic configuration read failure')
        return original_digest(path, *args, **kwargs)

    def temporary(*args, **kwargs):
        if point == 'temporary-log':
            raise OSError(errno.ENOSPC, 'synthetic diagnostic disk full')
        result = original_temp(*args, **kwargs)
        if point == 'marker-before-launch':
            stop(True)
        return result

    def forbidden(*args, **kwargs):
        launched.append(True)
        pytest.fail('A stopped or failed prelaunch operation started a child')

    cancellation = point.startswith(('callback', 'marker'))
    with monkeypatch.context() as patch:
        patch.setattr(service, 'atomic_json', atomic)
        patch.setattr(service, 'digest_file', digest)
        patch.setattr(service.tempfile, 'TemporaryFile', temporary)
        patch.setattr(capture_process, 'start_owned_process', forbidden)
        with pytest.raises(InterruptedError if cancellation else OSError):
            app.run(identity, manifest, timeout=10, cancelled=lambda: stopped)
    assert launched == []
    execution = read_json(job / 'execution.json')
    assert execution['state'] == ('cancelled' if cancellation else 'failed')
    assert execution['exit_code'] is None
    assert execution['termination'] == dict(phase='prelaunch',
        reason='cancel_requested' if cancellation else 'prelaunch_error',
        exit_observation='unavailable')
    assert owned.read_bytes() == before and source.read_bytes() == before
    assert app.definition(identity) == definition
    assert not (job / 'logs/completion-v1.json').exists()
    with pytest.raises((ValueError, FileNotFoundError)):
        app.completed(identity)
    # A fresh explicit Run clears its own old controls and archives the inert
    # failed/cancelled state. Use the existing real synthetic protocol child.
    assert capture_process.start_owned_process is original_start
    result = app.run(identity, manifest, timeout=10)
    assert result['output_count'] == 1
    assert read_json(job / 'execution.json')['state'] == 'complete'
    historical = [read_json(path) for path in (job / 'history').glob('*/execution.json')]
    assert execution in historical
    assert owned.read_bytes() == before


def test_res12_secondary_state_write_failure_preserves_primary_error(
        prepared_environment, real_protocol_child, monkeypatch):
    import errno
    app, manifest, source, settings = prepared_environment()
    identity = app.prepare([source], manifest, settings)
    job = app._job(identity)
    definition = app.definition(identity)
    owned = job / definition['inputs'][0]['path']
    original_atomic = service.atomic_json
    primary = OSError(errno.ENOSPC, 'primary config write failure')
    secondary = OSError(errno.EIO, 'secondary terminal record failure')

    def atomic(path, value, *args, **kwargs):
        if path == job / 'job_config.json':
            raise primary
        if path == job / 'execution.json' and value['state'] == 'failed':
            raise secondary
        return original_atomic(path, value, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, 'atomic_json', atomic)
        with pytest.raises(OSError) as exc:
            app.run(identity, manifest, timeout=10)
    assert exc.value is primary
    assert any('Could not persist the terminal transcription state' in note
               for note in getattr(primary, '__notes__', []))
    assert read_json(job / 'execution.json')['state'] == 'verifying'
    assert owned.read_bytes() == source.read_bytes()
    assert not (job / 'logs/completion-v1.json').exists()
    assert app.run(identity, manifest, timeout=10)['output_count'] == 1
