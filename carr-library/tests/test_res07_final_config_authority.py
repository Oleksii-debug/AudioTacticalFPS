"""Exercise the complete synthetic bridge publication, not ASR inference."""
import json
from pathlib import Path

import pytest
from scripts import supplied_asr_v43_bridge as bridge
from tests.test_res07_bridge_run import job_fixture, assert_complete


def change_config(path, mutation):
    before = path.read_bytes()
    if mutation == 'same_size_setting':
        data = before.replace(b'"model": "tiny"', b'"model": "base"')
        assert len(data) == len(before) and data != before
        path.write_bytes(data)
    elif mutation == 'valid_language':
        config = json.loads(before)
        config['settings']['language'] = 'uk'
        path.write_bytes(bridge.canonical(config))
    elif mutation == 'only_whitespace':
        path.write_bytes(before + b'\n')
    elif mutation == 'invalid_json':
        path.write_bytes(b'{')
    elif mutation == 'removed':
        path.unlink()
    elif mutation == 'same_bytes':
        path.write_bytes(before)
    else:
        raise AssertionError(mutation)


def inject(job, manifest, monkeypatch, phase, mutate):
    config = job / 'job_config.json'
    calls = []
    if phase in ('first_export', 'last_export'):
        original = Path.open
        count = 0

        def open_path(self, *args, **kwargs):
            nonlocal count
            if self.is_relative_to(job / 'results') and args == ('xb',):
                count += 1
                if count == (1 if phase == 'first_export' else 8):
                    mutate(config)
                    calls.append(count)
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', open_path)
    elif phase == 'last_manifest_read':
        original = bridge.bounded_bytes
        count = 0

        def read(path, maximum):
            nonlocal count
            data = original(path, maximum)
            if path == manifest:
                count += 1
                if count == 3:
                    mutate(config)
                    calls.append(count)
            return data

        monkeypatch.setattr(bridge, 'bounded_bytes', read)
    else:
        raise AssertionError(phase)
    return calls


@pytest.mark.parametrize('phase', ['first_export', 'last_export', 'last_manifest_read'])
@pytest.mark.parametrize('mutation', ['same_size_setting', 'valid_language', 'only_whitespace', 'invalid_json', 'removed'])
def test_changed_config_cannot_be_sealed(job_fixture, monkeypatch, phase, mutation):
    job, _, manifest = job_fixture
    calls = inject(job, manifest, monkeypatch, phase, lambda path: change_config(path, mutation))
    with pytest.raises((ValueError, FileNotFoundError)):
        bridge.run(job)
    assert len(calls) == 1
    assert not (job / 'logs/completion-v1.json').exists()
    assert json.loads((job / 'job_status.json').read_bytes())['state'] != 'completed'


@pytest.mark.parametrize('phase', ['first_export', 'last_export', 'last_manifest_read'])
def test_unchanged_config_bytes_still_seal(job_fixture, monkeypatch, phase):
    job, _, manifest = job_fixture
    calls = inject(job, manifest, monkeypatch, phase, lambda path: change_config(path, 'same_bytes'))
    bridge.run(job)
    assert len(calls) == 1
    assert_complete(job)


def test_stop_after_final_config_read_prevents_receipt(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    config = job / 'job_config.json'
    original = bridge.bounded_bytes
    count = 0

    def read(path, maximum):
        nonlocal count
        data = original(path, maximum)
        if path == config:
            count += 1
            if count == 3:
                (job / 'stop.flag').touch()
        return data

    monkeypatch.setattr(bridge, 'bounded_bytes', read)
    with pytest.raises(InterruptedError):
        bridge.run(job)
    assert count == 3
    assert not (job / 'logs/completion-v1.json').exists()
