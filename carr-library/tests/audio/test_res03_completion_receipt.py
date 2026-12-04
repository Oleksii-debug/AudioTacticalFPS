"""RES-03: completion receipts must describe the full mandatory output."""
import hashlib
import json
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import _verified_output, parse_script


PLAN = parse_script('[output format=mp3 sample_rate=8000 stems=true]\n# First\nOne.\n# Second\nTwo.')


def _verify(root, cancelled=lambda: False, plan=PLAN):
    return _verified_output(root, 'key', cancelled, plan=plan)


@pytest.fixture
def receipt(tmp_path):
    names = ['master.mp3', 'master.wav', 'timeline.json', 'subtitles.srt',
             'chapters.ffmeta', 'chapter-000001.wav', 'chapter-000002.wav', 'stem-001.wav']
    records = []
    for name in names:
        path = tmp_path / name
        if path.suffix == '.wav':
            frames = 4000 if name.startswith('chapter-') else 8000
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((2, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00\x00\x01\x00' * frames)
        else:
            path.write_bytes(name.encode())
        records.append({'name': name, 'size': path.stat().st_size,
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    result = dict(schema_version=1, status='complete', run_key='key',
                  frames=8000, sample_rate=8000, duration_seconds=1.0,
                  output_name='master.mp3', stem_names=['stem-001.wav'], files=records)
    # Synthetic receipt fields bind to the exact fixture bytes. This test checks
    # receipt integrity; it does not claim a measured audio signal.
    # Undefined level/peak still require finite nonnegative LRA (silent input: 0.0).
    result['measurement_artifact'] = 'master.wav'
    result['encoded_measurements'] = {
        'artifact': 'master.mp3', 'format': 'mp3', 'sha256': records[0]['sha256'],
        'integrated_lufs': None, 'true_peak_dbfs': None, 'loudness_range_lu': 0.0,
        'status': 'unmeasurable', 'true_peak_over_full_scale': None,
        'measurement': 'FFmpeg loudnorm decoded input measurements',
    }
    result['encoded_peak_guard'] = {
        'attempts': 1, 'gain_db': 0.0, 'initial_true_peak_dbfs': None, 'status': 'unknown',
    }
    return tmp_path, result


def write(root, data):
    (root / 'complete.json').write_text(json.dumps(data), encoding='utf-8')


@pytest.mark.parametrize('name', ['master.wav', 'timeline.json', 'chapters.ffmeta',
                                  'chapter-000001.wav', 'chapter-000002.wav'])
def test_missing_required(receipt, name):
    root, data = receipt
    data['files'] = [r for r in data['files'] if r['name'] != name]
    (root / name).unlink()
    write(root, data)
    assert _verify(root) is None


@pytest.mark.parametrize('field,value', [
    ('schema_version', True), ('output_name', 'master.wav'), ('frames', True),
    ('duration_seconds', None), ('duration_seconds', True), ('duration_seconds', 2),
    ('sample_rate', 16000), ('stem_names', []),
    ('stem_names', ['stem-001.wav', 'stem-001.wav']),
])
def test_invalid_field(receipt, field, value):
    root, data = receipt
    data[field] = value
    write(root, data)
    assert _verify(root) is None


def test_top_level_list(receipt):
    root, _ = receipt
    write(root, [])
    assert _verify(root) is None


def test_bool_size(receipt):
    root, data = receipt
    path = root / 'master.mp3'
    path.write_bytes(b'x')
    data['files'][0].update(size=True, sha256=hashlib.sha256(b'x').hexdigest())
    write(root, data)
    assert _verify(root) is None


def test_valid(receipt):
    root, data = receipt
    write(root, data)
    assert _verify(root) == data


def test_cancel(receipt):
    root, data = receipt
    write(root, data)
    with pytest.raises(RenderCancelled):
        _verify(root, lambda: True)


def test_corrupt(receipt):
    root, data = receipt
    write(root, data)
    (root / 'master.mp3').write_bytes(b'bad')
    assert _verify(root) is None


def test_valid_wav_no_stems(receipt):
    root, data = receipt
    data['output_name'] = 'master.wav'
    for field in ('measurement_artifact', 'encoded_measurements', 'encoded_peak_guard'):
        data.pop(field)
    data['stem_names'] = []
    data['files'] = [r for r in data['files'] if r['name'] not in ('master.mp3', 'stem-001.wav')]
    for name in ('master.mp3', 'stem-001.wav'):
        (root / name).unlink()
    write(root, data)
    plan = parse_script('[output format=wav sample_rate=8000 stems=false]\n# First\nOne.\n# Second\nTwo.')
    assert _verify(root, plan=plan) == data


def test_valid_silent_stem_enabled(receipt):
    root, data = receipt
    data['stem_names'] = []
    data['files'] = [r for r in data['files'] if r['name'] != 'stem-001.wav']
    (root / 'stem-001.wav').unlink()
    write(root, data)
    plan = parse_script('[output format=mp3 sample_rate=8000 stems=true]\n# First\n[pause 0.5]\n# Second\n[pause 0.5]')
    assert _verify(root, plan=plan) == data


@pytest.mark.parametrize('bad', [None, -1.0, True, float('nan'), float('inf'), '-inf'])
def test_invalid_encoded_loudness_range(receipt, bad):
    root, data = receipt
    data['encoded_measurements']['loudness_range_lu'] = bad
    write(root, data)
    assert _verify(root) is None
