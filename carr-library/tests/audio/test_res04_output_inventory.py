"""A completed render is an exact artifact inventory, including on reuse."""
import json
from hashlib import sha256
from pathlib import Path

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_res04_completed_output_set import make_output, ARTIFACTS

RATES = (8000, 48000, 96000)


def add_unlisted(directory, kind):
    path = directory / ('stem-999.wav' if kind == 'stem' else 'unlisted')
    if kind == 'directory':
        path.mkdir()
    else:
        path.write_bytes(b'Unreceipted content')
    return path


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('kind', ['stem', 'file', 'directory'])
@pytest.mark.parametrize('phase', ['before', 'last-hash', 'last-snapshot'])
def test_extra_output_is_not_reused(tmp_path, monkeypatch, rate, kind, phase):
    plan, _ = make_output(tmp_path, rate)
    added = []
    if phase == 'before':
        added.append(add_unlisted(tmp_path, kind))
    elif phase == 'last-hash':
        original = production.sha256_file
        def hash_then_add(path, **kwargs):
            value = original(path, **kwargs)
            if path.name == ARTIFACTS[-1]:
                added.append(add_unlisted(tmp_path, kind))
            return value
        monkeypatch.setattr(production, 'sha256_file', hash_then_add)
    else:
        original = production._verify_output_snapshots
        def verify_then_add(snapshots, *, cancelled=lambda: False, **kwargs):
            original(snapshots, cancelled=cancelled, **kwargs)
            added.append(add_unlisted(tmp_path, kind))
        monkeypatch.setattr(production, '_verify_output_snapshots', verify_then_add)
    result = production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan)
    assert len(added) == 1 and added[0].exists(), 'Do not delete an unreceipted file on verification'
    assert result is None, 'A complete receipt cannot authorize unlisted artifacts'


@pytest.mark.parametrize('rate', RATES)
def test_declared_music_companion_reusable(tmp_path, rate):
    plan, receipt = make_output(tmp_path, rate)
    name = 'music-000001.mid'
    data = b'MThd\x00\x00\x00\x06\x00\x00\x00\x01\x00\x60MTrk\x00\x00\x00\x04\x00\xff\x2f\x00'
    (tmp_path / name).write_bytes(data)
    receipt['files'].append(dict(name=name, size=len(data), sha256=sha256(data).hexdigest()))
    (tmp_path / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) == receipt
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize('rate', RATES)
def test_inventory_scan_cancellation(tmp_path, monkeypatch, rate):
    plan, _ = make_output(tmp_path, rate)
    real_scan = production.os.scandir
    stop = False
    class CancelScan:
        def __init__(self, path):
            self.scan = real_scan(path)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.scan.close()
        def __iter__(self):
            return self
        def __next__(self):
            nonlocal stop
            entry = next(self.scan)
            stop = True
            return entry
    def scan(path):
        if Path(path) == tmp_path:
            return CancelScan(path)
        return real_scan(path)
    monkeypatch.setattr(production.os, 'scandir', scan)
    with pytest.raises(RenderCancelled):
        production._verified_output(tmp_path, 'test-run', lambda: stop, plan=plan)
    assert stop


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('target', ['master.wav', 'timeline.json', 'complete.json'])
@pytest.mark.parametrize('mode', ['overwrite', 'replace'])
def test_inventory_scan_does_not_open_a_post_hash_mutation_window(tmp_path, monkeypatch, rate, target, mode):
    from tests.audio.test_res04_completed_output_set import change
    plan, _ = make_output(tmp_path, rate)
    real_scan = production.os.scandir
    changed = False
    class MutateScan:
        def __init__(self, path):
            self.scan = real_scan(path)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.scan.close()
        def __iter__(self):
            return self
        def __next__(self):
            nonlocal changed
            entry = next(self.scan)
            if not changed:
                change(tmp_path / target, mode)
                changed = True
            return entry
    def scan(path):
        if Path(path) == tmp_path:
            return MutateScan(path)
        return real_scan(path)
    monkeypatch.setattr(production.os, 'scandir', scan)
    try:
        result = production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan)
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed
    assert result is None
