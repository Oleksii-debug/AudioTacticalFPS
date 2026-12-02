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
    assert read_json(job / 'execution.json')['exit_code'] is None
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
    assert read_json(job / 'execution.json')['state'] == 'cancelled'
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
