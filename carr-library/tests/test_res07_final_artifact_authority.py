"""Synthetic bridge completion must not certify altered input/output bytes."""
import json
from pathlib import Path

import pytest
from scripts import supplied_asr_v43_bridge as bridge
from tests.test_res07_bridge_run import job_fixture, assert_complete


def alter(path, mutation):
    if mutation == 'same_size':
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    elif mutation == 'append':
        with path.open('ab') as stream:
            stream.write(b'x')
    elif mutation == 'remove':
        path.unlink()
    elif mutation == 'replace':
        data = path.read_bytes()
        replacement = path.with_name(path.name + '.replacement')
        replacement.write_bytes(data)
        replacement.replace(path)
    else:
        raise AssertionError(mutation)


def no_completion(job):
    assert not (job / 'logs/completion-v1.json').exists()
    assert json.loads((job / 'job_status.json').read_bytes())['state'] != 'completed'


def at_last_export(job, monkeypatch, action):
    original = Path.open
    calls = []
    seen = []

    def opening(self, *args, **kwargs):
        if self.is_relative_to(job / 'results') and args == ('xb',):
            seen.append(self)
            if len(seen) == 8:
                action(seen[0])
                calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', opening)
    return calls


@pytest.mark.parametrize('name', ['uk.wav', 'en.wav'])
@pytest.mark.parametrize('mutation', ['same_size', 'append', 'remove', 'replace'])
def test_source_changed_during_output_copy(job_fixture, monkeypatch, name, mutation):
    job, _, _ = job_fixture
    source = job / 'inputs/group' / name
    calls = at_last_export(job, monkeypatch, lambda _: alter(source, mutation))
    with pytest.raises((ValueError, FileNotFoundError)):
        bridge.run(job)
    assert len(calls) == 1
    no_completion(job)


@pytest.mark.parametrize('mutation', ['same_size', 'append', 'remove', 'replace'])
def test_published_output_changed_during_output_copy(job_fixture, monkeypatch, mutation):
    job, _, _ = job_fixture
    calls = at_last_export(job, monkeypatch, lambda path: alter(path, mutation))
    with pytest.raises((ValueError, FileNotFoundError)):
        bridge.run(job)
    assert len(calls) == 1
    no_completion(job)


def test_unmodified_artifacts_complete(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    calls = at_last_export(job, monkeypatch, lambda _: None)
    bridge.run(job)
    assert len(calls) == 1
    assert_complete(job)


@pytest.mark.parametrize('which', ['input', 'output'])
@pytest.mark.parametrize('mutation', ['same_size', 'append', 'remove', 'replace'])
def test_artifact_changed_after_final_config_read(job_fixture, monkeypatch, which, mutation):
    job, _, _ = job_fixture
    original = bridge.bounded_bytes
    reads = 0

    def read(path, maximum):
        nonlocal reads
        data = original(path, maximum)
        if path == job / 'job_config.json':
            reads += 1
            if reads == 3:
                target = (job / 'inputs/group/uk.wav' if which == 'input' else
                          job / 'results' / ('a' * 32) / 'input-0001/uk.txt')
                alter(target, mutation)
        return data

    monkeypatch.setattr(bridge, 'bounded_bytes', read)
    with pytest.raises((ValueError, FileNotFoundError)):
        bridge.run(job)
    assert reads == 3
    no_completion(job)


def test_no_third_full_input_scan(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    original = bridge.verify_input
    phases = []

    def verify(row, root):
        phases.append((row['relative'], (job / 'results' / ('a' * 32)).exists()))
        return original(row, root)

    monkeypatch.setattr(bridge, 'verify_input', verify)
    bridge.run(job)
    assert phases == [('uk.wav', False), ('en.wav', False),
                      ('uk.wav', True), ('en.wav', True)]
    assert_complete(job)


def test_stop_during_final_output_recheck(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    original = bridge.checked_output_bytes
    reads = []

    def read(path, checksum):
        data = original(path, checksum)
        if path.is_relative_to(job / 'results'):
            reads.append(path)
            (job / 'stop.flag').touch()
        return data

    monkeypatch.setattr(bridge, 'checked_output_bytes', read)
    with pytest.raises(InterruptedError):
        bridge.run(job)
    assert len(reads) == 1
    no_completion(job)
