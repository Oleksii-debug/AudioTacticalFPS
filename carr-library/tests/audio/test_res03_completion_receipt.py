"""RES-03: completion receipts must describe the full mandatory output."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import _verified_output, parse_script
from carr_library.audio.peak_guard import encode_peak_guard


PLAN = parse_script('[output format=mp3 sample_rate=8000 stems=true]\n# First\nOne.\n# Second\nTwo.')


def _verify(root, cancelled=lambda: False, plan=PLAN):
    return _verified_output(root, 'key', cancelled, plan=plan)


@pytest.fixture(scope='module')
def native_receipt(tmp_path_factory):
    root = tmp_path_factory.mktemp('verified-completion')
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Real encoded completion receipt requires FFmpeg')
    # A positive completion receipt describes real audio, including the
    # measurement and peak-guard result from the production encoder.
    for name, frames in [('master.wav', 8000), ('chapter-000001.wav', 4000),
                         ('chapter-000002.wav', 4000), ('stem-001.wav', 8000)]:
        with wave.open(str(root / name), 'wb') as stream:
            stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * frames)
    for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta'):
        (root / name).write_bytes(name.encode())
    report, decision = encode_peak_guard(root / 'master.wav', root / 'master.mp3',
                                        ffmpeg=Path(binary).resolve(), format='mp3')
    names = ['master.mp3', 'master.wav', 'timeline.json', 'subtitles.srt',
             'chapters.ffmeta', 'chapter-000001.wav', 'chapter-000002.wav', 'stem-001.wav']
    records = []
    for name in names:
        path = root / name
        records.append({'name': name, 'size': path.stat().st_size,
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    result = dict(schema_version=1, status='complete', run_key='key',
                  frames=8000, sample_rate=8000, duration_seconds=1.0,
                  output_name='master.mp3', stem_names=['stem-001.wav'], files=records,
                  measurement_artifact='master.wav', encoded_measurements=report,
                  encoded_peak_guard=decision)
    return root, result


@pytest.fixture
def receipt(tmp_path, native_receipt):
    root, result = native_receipt
    for path in root.iterdir():
        shutil.copyfile(path, tmp_path / path.name)
    return tmp_path, json.loads(json.dumps(result))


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
    data['stem_names'] = []
    data['files'] = [r for r in data['files'] if r['name'] not in ('master.mp3', 'stem-001.wav')]
    for name in ('master.mp3', 'stem-001.wav'):
        (root / name).unlink()
    for key in ('measurement_artifact', 'encoded_measurements', 'encoded_peak_guard'):
        data.pop(key)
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

@pytest.mark.parametrize('name', ['master.mp3', 'stem-001.wav', 'unexpected.wav'])
def test_unreceipted_file_is_not_accepted(receipt, name):
    root, data = receipt
    if name in ('master.mp3', 'stem-001.wav'):
        # Keep the unexpected physical file; use a WAV plan with no stems.
        data['output_name'] = 'master.wav'
        data['stem_names'] = []
        data['files'] = [r for r in data['files'] if r['name'] not in ('master.mp3', 'stem-001.wav')]
        for removed in {'master.mp3', 'stem-001.wav'} - {name}:
            (root / removed).unlink()
        for key in ('measurement_artifact', 'encoded_measurements', 'encoded_peak_guard'):
            data.pop(key)
        plan = parse_script('[output format=wav sample_rate=8000 stems=false]\n# First\nOne.\n# Second\nTwo.')
    else:
        (root / name).write_bytes(b'extra')
        plan = PLAN
    write(root, data)
    assert _verify(root, plan=plan) is None


@pytest.mark.parametrize('field', ['measurement_artifact', 'encoded_measurements', 'encoded_peak_guard'])
def test_unmeasured_encoded_completion_rejected(receipt, field):
    root, data = receipt
    del data[field]
    write(root, data)
    assert _verify(root) is None
