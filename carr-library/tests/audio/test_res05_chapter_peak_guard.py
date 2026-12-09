"""Exercise chapter preservation across actual peak-guard encoding attempts."""
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.peak_guard import encode_peak_guard, peak_guard_matches
from carr_library.audio.export_measurement import measure_encoded_output


@pytest.mark.parametrize('format', ['mp3', 'm4b'])
@pytest.mark.parametrize('count', [3, 32])
@pytest.mark.parametrize('material', ['transient', 'steady'])
@pytest.mark.parametrize('title,expected', [
    ('ї' * 499 + '\\', 'ї' * 499 + '\\ '),
    ('First\r\n[CHAPTER]\nSTART=99\nEND=100', 'First\n[CHAPTER]\nSTART=99\nEND=100'),
])
def test_chapters_survive_peak_guard(tmp_path, format, count, material, title, expected):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Requires installed FFmpeg and ffprobe')
    rate, frames = 48000, 102000
    source = tmp_path / 'master.wav'
    rng = random.Random(37)
    samples = array('h')
    for i in range(frames):
        if material == 'transient':
            amp = 13000 if i % (rate // 8) < rate // 100 else 280
            left = round(amp * (1 if rng.random() > .5 else -1))
            right = round(amp * math.sin(2 * math.pi * 3001 * i / rate))
        else:
            left = round(6000 * math.sin(2 * math.pi * 220 * i / rate))
            right = round(4000 * math.sin(2 * math.pi * 331 * i / rate))
        samples.extend((left, right))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', ''))
        stream.writeframes(samples.tobytes())
    rows = [{'title': title if i == count // 2 else f'Chapter {i}',
             'start_frame': i * frames // count, 'end_frame': (i + 1) * frames // count}
            for i in range(count)]
    metadata = tmp_path / 'chapters.ffmeta'
    metadata.write_text(production._chapter_metadata_document('Project', rows, rate),
                        encoding='utf-8', newline='\n')
    original = [sha256(p.read_bytes()).hexdigest() for p in (source, metadata)]
    output = tmp_path / ('master.' + format)
    report, decision = encode_peak_guard(source, output, ffmpeg=Path(ffmpeg),
                                          format=format, metadata=metadata)
    assert peak_guard_matches(decision, report)
    assert report == measure_encoded_output(output, format=format, ffmpeg=Path(ffmpeg))
    assert report['true_peak_dbfs'] <= 0
    if format == 'mp3':
        # Inspect actual version, not just ffprobe's permissive tag parser.
        with output.open('rb') as stream:
            assert stream.read(5) == b'ID3\x03\x00'
    data = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-show_chapters',
                                              '-of', 'json', str(output)], timeout=15))
    assert len(data['chapters']) == count
    for i, (actual, row) in enumerate(zip(data['chapters'], rows)):
        assert actual['tags']['title'] == (expected if i == count // 2 else row['title'])
        assert abs(float(actual['start_time']) - row['start_frame'] / rate) <= .001
        assert abs(float(actual['end_time']) - row['end_frame'] / rate) <= .001
    assert original == [sha256(p.read_bytes()).hexdigest() for p in (source, metadata)]
    assert not list(tmp_path.glob('.peak-guard-*'))
    print('CHAPTER_PEAK ' + json.dumps({'format': format, 'count': count, 'material': material,
        'attempts': decision['attempts'], 'gain_db': decision['gain_db'],
        'initial_peak': decision['initial_true_peak_dbfs'], 'peak': report['true_peak_dbfs'],
        'lufs': report['integrated_lufs']}))
