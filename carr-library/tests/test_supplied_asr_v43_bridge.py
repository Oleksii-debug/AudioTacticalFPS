"""Integrity checks for the public bridge, using generated transcript files."""
from hashlib import sha256
import json
import os
import sys
from types import SimpleNamespace

import pytest

from scripts import supplied_asr_v43_bridge as bridge


def test_worker_progress_replaces_the_snapshot_with_an_open_reader(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    with target.open('rb') as reader:
        def release(_seconds):
            assert reader.read() == b'{"done":0}'
            reader.close()

        monkeypatch.setattr(bridge, 'sleep', release)
        digest = bridge.publish_json(target, {'done': 1})
        if os.name == 'nt':
            # Windows denies replacement until the old reader releases it.
            assert reader.closed
        else:
            # POSIX replacement is atomic even with the original inode open.
            assert not reader.closed
            assert reader.read() == b'{"done":0}'
            assert json.loads(target.read_bytes()) == {'done': 1}
    raw = target.read_bytes()
    assert json.loads(raw) == {'done': 1}
    assert digest == sha256(raw).hexdigest()
    assert list(tmp_path.iterdir()) == [target]


def test_bridge_uses_only_the_retained_input_and_checks_the_bytes(tmp_path):
    root = tmp_path / 'inputs' / 'group'
    root.mkdir(parents=True)
    path = root / 'audio.wav'
    path.write_bytes(b'known test bytes')
    row = {'path': str(path), 'root': str(root), 'relative': path.name,
           'bytes': path.stat().st_size, 'sha256': sha256(path.read_bytes()).hexdigest()}
    bridge.verify_input(row, tmp_path)
    with pytest.raises(ValueError, match='outside'):
        bridge.verify_input({**row, 'relative': '../audio.wav'}, tmp_path)
    path.write_bytes(b'changed fixture!')
    assert path.stat().st_size == row['bytes']
    with pytest.raises(ValueError, match='selected bytes'):
        bridge.verify_input(row, tmp_path)


def test_worker_acknowledges_only_a_verified_stop_marker(tmp_path, monkeypatch):
    def interrupted(job):
        raise InterruptedError('Interrupted')

    monkeypatch.setattr(sys, 'argv', ['worker', '--job-dir', str(tmp_path)])
    monkeypatch.setattr(bridge, 'run', interrupted)
    with pytest.raises(InterruptedError):
        bridge.main()
    (tmp_path / 'stop.flag').touch()
    assert bridge.main() == 130
    (tmp_path / 'stop.flag').write_bytes(b'invalid control')
    with pytest.raises(ValueError, match='must be empty'):
        bridge.main()


def test_bridge_accepts_empty_recognition_but_rejects_inconsistent_requested_exports(tmp_path):
    target = tmp_path / 'results' / 'input-0001'
    target.mkdir(parents=True)
    meta_path, base = tmp_path / 'cache.json', target / 'sample'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': target.name}
    settings = {'language': 'uk', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': True, 'output_json': True, 'output_srt': False, 'output_vtt': False}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'uk', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': '', 'segments': [], 'duration': 2}
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=target.parent)
    supplied = {'normalize_text': str.strip}
    raw = json.dumps(meta)
    meta_path.write_text(raw, encoding='utf-8')
    base.with_suffix('.json').write_text(raw, encoding='utf-8')
    outputs = bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
    assert outputs == {
        base.with_suffix('.txt'): ([0], sha256(b'').hexdigest()),
        base.with_suffix('.json'): ([0], sha256(raw.encode('utf-8')).hexdigest()),
    }
    assert base.with_suffix('.txt').read_bytes() == b''
    base.with_suffix('.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='JSON export'):
        bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)


@pytest.mark.parametrize('start,end', [(0.1, float('nan')), (-1, 0.2), (0.1, 7)])
def test_bridge_rejects_invalid_segment_times(start, end):
    data = {'detected_language': 'uk', 'duration': 2,
            'segments': [{'start': start, 'end': end, 'text': 'Тест.'}]}
    with pytest.raises(ValueError, match='timing'):
        bridge.verified_segments(data, {'language': 'uk'})
