"""Cancellation at the retained production boundary must not mean corruption."""
import hashlib
import json
from pathlib import Path

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled


@pytest.fixture
def completed(tmp_path):
    root = tmp_path / 'completed'
    root.mkdir()
    records = []
    for name in ('master.wav', 'subtitles.srt', 'stem-001.wav'):
        path = root / name
        path.write_bytes(name.encode())
        records.append(dict(name=name, size=path.stat().st_size,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    marker = root / 'complete.json'
    receipt = dict(schema_version=1, run_key='fixture', status='complete',
                   output_name='master.wav', stem_names=['stem-001.wav'], files=records)
    marker.write_text(json.dumps(receipt), encoding='utf-8')
    return root, receipt


def verify(root, cancelled=lambda: False):
    return production._verified_output(root, 'fixture', cancelled)


@pytest.mark.parametrize('present', [False, True])
def test_already_cancelled_before_receipt_read(completed, monkeypatch, present):
    root, _ = completed
    if not present:
        (root / 'complete.json').unlink()
    monkeypatch.setattr(production, '_read_json', lambda *a, **k: pytest.fail('Cancelled receipt was read'))
    with pytest.raises(RenderCancelled):
        verify(root, lambda: True)


@pytest.mark.parametrize('result_kind', ['valid', 'wrong-key', 'read-error', 'native-interrupt'])
def test_cancelled_receipt_read(completed, monkeypatch, result_kind):
    root, receipt = completed
    stopped = False
    def read(*args, **kwargs):
        nonlocal stopped
        stopped = True
        if result_kind == 'read-error':
            raise OSError('synthetic read failure')
        if result_kind == 'native-interrupt':
            raise InterruptedError('synthetic native interrupt')
        return receipt if result_kind == 'valid' else {**receipt, 'run_key': 'wrong'}
    monkeypatch.setattr(production, '_read_json', read)
    expected = InterruptedError if result_kind == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        verify(root, lambda: stopped)


@pytest.mark.parametrize('name', ['master.wav', 'subtitles.srt', 'stem-001.wav'])
@pytest.mark.parametrize('boundary', ['stat', 'hash', 'hash-mismatch', 'native-interrupt'])
def test_cancelled_artifact_read(completed, monkeypatch, name, boundary):
    root, _ = completed
    stopped = False
    original_stat = production.regular_file
    original_hash = production.sha256_file
    def stat(path, **kwargs):
        nonlocal stopped
        value = original_stat(path, **kwargs)
        if path.name == name and boundary == 'stat':
            stopped = True
        return value
    def digest(path, **kwargs):
        nonlocal stopped
        if path.name != name or boundary == 'stat':
            return original_hash(path, **kwargs)
        value = original_hash(path, **kwargs)
        stopped = True
        if boundary == 'native-interrupt':
            raise InterruptedError('synthetic native interrupt')
        return '0' * 64 if boundary == 'hash-mismatch' else value
    monkeypatch.setattr(production, 'regular_file', stat)
    monkeypatch.setattr(production, 'sha256_file', digest)
    expected = InterruptedError if boundary == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        verify(root, lambda: stopped)
    assert stopped


@pytest.mark.parametrize('corrupt', [False, True])
def test_non_cancelled_receipt_retains_original_semantics(completed, corrupt):
    root, receipt = completed
    if corrupt:
        (root / 'master.wav').write_bytes(b'changed')
    assert verify(root) == (None if corrupt else receipt)
