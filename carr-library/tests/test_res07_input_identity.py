"""Bind retained input and definition observations across verification phases."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest
from carr_library import transcription_state as state
from carr_library.transcription_receipt import DEFAULT_SETTINGS


@pytest.fixture
def job(tmp_path):
    identity = 'e'*32
    root = tmp_path / identity
    rows, origins = [], []
    for name in ('a.wav','b.wav'):
        relative = 'inputs/root-0/' + name
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'original bytes')
        row = dict(path=relative, root='inputs/root-0', relative=name,
                   bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())
        rows.append(row)
        origins.append(dict(row, path=str(tmp_path / 'old' / name), root=str(tmp_path / 'old')))
    value = dict(schema=state.SCHEMA, id=identity, title='Synthetic',
                 created='2026-11-30T00:00:00+00:00', settings=dict(DEFAULT_SETTINGS),
                 runtime_manifest_sha256='b'*64, model_sha256='c'*64,
                 inputs=rows, source_provenance=origins)
    (root / 'job.json').write_text(json.dumps(value), encoding='utf-8')
    return root, value


def _replace(path):
    path = Path(path)
    replacement = path.with_name(path.name + '.replacement')
    replacement.write_bytes(path.read_bytes())
    os.replace(replacement, path)


def test_definition_replacement_after_snapshot_is_rejected(job, monkeypatch):
    root, _ = job
    original = state._read_json_snapshot
    def snapshot(path, **kw):
        result = original(path, **kw)
        _replace(path)
        return result
    monkeypatch.setattr(state, '_read_json_snapshot', snapshot)
    with pytest.raises(ValueError, match='changed during verification'):
        state.read_definition(root)


@pytest.mark.parametrize('trigger,target', [('a.wav','a.wav'), ('b.wav','a.wav'),
                                             ('job.json','a.wav'), ('job.json','job.json')])
def test_same_byte_replacement_during_digest_is_rejected(job, monkeypatch, trigger, target):
    root, value = job
    original = state.digest_file
    target_path = root / ('job.json' if target == 'job.json' else value['inputs'][0]['path'])
    def digest(path, **kw):
        result = original(path, **kw)
        if Path(path).name == trigger:
            _replace(target_path)
        return result
    monkeypatch.setattr(state, 'digest_file', digest)
    with pytest.raises(ValueError, match='changed during verification'):
        state.read_definition(root)


def _hardlink(source, target):
    try:
        os.link(source, target)
    except (OSError, NotImplementedError):
        pytest.skip('Hard links are unavailable on this test filesystem.')


def test_hardlinked_definition_rejected_before_snapshot(job, monkeypatch, tmp_path):
    root, _ = job
    _hardlink(root / 'job.json', tmp_path / 'alias.json')
    def forbidden(*args, **kwargs):
        pytest.fail('A hard-linked definition must be refused before reading its bytes.')
    monkeypatch.setattr(state, '_read_json_snapshot', forbidden)
    with pytest.raises(ValueError, match='hard-link'):
        state.read_definition(root)


def test_hardlink_added_after_retained_input_digest_is_rejected(job, monkeypatch, tmp_path):
    root, _ = job
    original = state.digest_file
    def digest(path, **kw):
        result = original(path, **kw)
        if Path(path).name == 'a.wav':
            _hardlink(path, tmp_path / 'alias.wav')
        return result
    monkeypatch.setattr(state, 'digest_file', digest)
    with pytest.raises(ValueError, match='hard-link|changed during verification'):
        state.read_definition(root)


def test_unchanged_files_remain_readable(job):
    root, value = job
    assert state.read_definition(root) == value
