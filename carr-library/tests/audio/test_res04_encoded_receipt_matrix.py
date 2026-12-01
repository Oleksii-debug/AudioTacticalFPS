"""Real encoded listening copies remain bound to verified completion receipts."""
from array import array
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.models import SAMPLE_RATES
from carr_library.audio.peak_guard import encode_peak_guard

FORMATS = ('flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')


@pytest.fixture(scope='module')
def ffmpeg():
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary or not Path(binary).is_file():
        pytest.skip('Requires installed FFmpeg')
    return Path(binary).absolute()


def make_master(path, rate, frames):
    samples = array('h', (sample for i in range(frames) for sample in (
        round(4200*math.sin(2*math.pi*220*i/rate)),
        round(2900*math.sin(2*math.pi*330*i/rate)))))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())


def record(path):
    return dict(name=path.name, size=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())


def mutate(path):
    info = path.stat()
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('milliseconds', (120, 1100))
def test_encoded_completion_reuse_and_rejection(tmp_path, monkeypatch, ffmpeg, format, rate, milliseconds):
    frames = round(rate*milliseconds/1000)
    master = tmp_path/'master.wav'
    make_master(master, rate, frames)
    chapter = tmp_path/'chapter-000001.wav'; stem = tmp_path/'stem-001.wav'
    shutil.copyfile(master, chapter); shutil.copyfile(master, stem)
    for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta'):
        (tmp_path/name).write_text('Synthetic receipt fixture', encoding='utf-8')
    output = tmp_path/('master.'+format)
    source_hash = record(master)['sha256']
    report, decision = encode_peak_guard(master, output, ffmpeg=ffmpeg, format=format)
    assert record(master)['sha256'] == source_hash
    assert report['sha256'] == record(output)['sha256']
    assert report['true_peak_dbfs'] is None or report['true_peak_dbfs'] < -5
    assert decision['gain_db'] == 0
    if milliseconds == 1100:
        assert report['status'] == 'measured'
        assert report['integrated_lufs'] is not None
    plan = SimpleNamespace(output_format=format, sample_rate=rate, export_stems=True, scenes=(1,))
    paths = [master, output, chapter, *(tmp_path/name for name in ('timeline.json', 'subtitles.srt', 'chapters.ffmeta')), stem]
    receipt = dict(schema_version=1, run_key='encoded-fixture', status='complete', output_name=output.name,
                   sample_rate=rate, frames=frames, duration_seconds=frames/rate, stem_names=[stem.name],
                   measurement_artifact=master.name, files=[record(p) for p in paths],
                   encoded_measurements=report, encoded_peak_guard=decision)
    marker = tmp_path/'complete.json'
    def save(value):
        marker.write_text(json.dumps(value), encoding='utf-8')
    def verify():
        return production._verified_output(tmp_path, 'encoded-fixture', lambda: False, plan=plan)
    save(receipt)
    assert verify() == receipt
    for field in ('encoded_measurements', 'encoded_peak_guard'):
        invalid = deepcopy(receipt)
        del invalid[field]
        save(invalid)
        assert verify() is None
    invalid = deepcopy(receipt)
    invalid['encoded_measurements']['sha256'] = '0'*64
    save(invalid)
    assert verify() is None
    invalid = deepcopy(receipt)
    invalid['encoded_peak_guard']['gain_db'] = -1
    save(invalid)
    assert verify() is None
    save(receipt)
    original = production.sha256_file
    changed = False
    def hash_then_mutate(path, **kwargs):
        nonlocal changed
        if path == stem:
            mutate(output)
            changed = True
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', hash_then_mutate)
    try:
        result = verify()
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed and result is None
    assert record(master)['sha256'] == source_hash
    print(format, rate, milliseconds, report['integrated_lufs'], report['true_peak_dbfs'], decision['status'])
