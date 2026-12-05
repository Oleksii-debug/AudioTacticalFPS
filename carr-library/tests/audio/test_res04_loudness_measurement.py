"""Strict loudnorm report validation and actual FFmpeg PCM/encoded measurements."""
from array import array
import itertools
import json
import math
import shutil
import subprocess
import sys
import wave

import pytest
from carr_library.audio.loudness_measurement import parse_loudnorm_input


GOOD = '{"input_i":"-18.01","input_tp":"0.30","input_lra":"2.0"}'


@pytest.mark.parametrize('bad', [
    '', '{}', GOOD + GOOD, '{"input_i":"-18"}',
    GOOD.replace('"-18.01"', 'true'),
    GOOD.replace('"0.30"', 'false'),
    GOOD.replace('"2.0"', 'null'),
    GOOD.replace('"-18.01"', '"nan"'),
    GOOD.replace('"0.30"', '"inf"'),
    GOOD.replace('"2.0"', '"-inf"'),
    GOOD.replace('"2.0"', '"-0.01"'),
    GOOD.replace('"0.30"', '1e999'),
    GOOD.replace('"-18.01"', '"-1e999"'),
    GOOD.replace('"2.0"', '"2.0","input_lra":"4.0"'),
    GOOD.replace('"-18.01"', '"-18.01","input_i":"-10"'),
])
def test_invalid_report(bad):
    with pytest.raises(RuntimeError, match='measurement'):
        parse_loudnorm_input(bad)


@pytest.mark.parametrize('report,expected', [
    (GOOD, (-18.01, .3, 2.0)),
    ('{"input_i":"-inf","input_tp":"-inf","input_lra":"0.00"}', (None, None, 0.0)),
    ('{"input_i":"-inf","input_tp":"-3.00","input_lra":"0.00"}', (None, -3.0, 0.0)),
    ('{"input_i":-18,"input_tp":-1,"input_lra":0}', (-18.0, -1.0, 0.0)),
])
def test_valid_report(report, expected):
    result = parse_loudnorm_input('FFmpeg log\n' + report + '\nend')
    assert tuple(result.values()) == expected


@pytest.mark.parametrize('rate', [8000, 24000, 48000])
@pytest.mark.parametrize('material,seconds', [('tone', 2), ('silence', 2), ('tone', .2)])
def test_real_pcm_and_lossless_decoder(tmp_path, rate, material, seconds):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires actual FFmpeg')
    source = tmp_path / 'майстер.wav'
    values = array('h', (round(6000 * math.sin(2 * math.pi * 440 * i / rate))
                         if material == 'tone' else 0
                         for i in range(round(rate * seconds)) for _ in range(2)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', ''))
        stream.writeframes(values.tobytes())
    original = source.read_bytes()
    target = tmp_path / 'майстер.flac'
    subprocess.run([binary, '-v', 'error', '-i', str(source), '-c:a', 'flac', str(target)], check=True)
    encoded = target.read_bytes()
    reports = []
    for path in (source, target):
        run = subprocess.run([binary, '-hide_banner', '-nostats', '-i', str(path),
            '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json', '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf-8', check=True)
        reports.append(parse_loudnorm_input(run.stderr))
    assert reports[0] == reports[1]
    result = reports[0]
    assert result['loudness_range_lu'] >= 0
    if material == 'silence':
        assert result['integrated_lufs'] is None and result['true_peak_dbfs'] is None
    elif seconds < .4:
        assert result['integrated_lufs'] is None and result['true_peak_dbfs'] is not None
    else:
        assert result['integrated_lufs'] is not None and result['true_peak_dbfs'] is not None
        assert result['true_peak_dbfs'] < 0
    assert source.read_bytes() == original and target.read_bytes() == encoded
    print(rate, material, seconds, json.dumps(result))


FIELDS = {'input_i': '-18.01', 'input_tp': '0.30', 'input_lra': '2.0'}


@pytest.mark.parametrize('order', list(itertools.permutations(FIELDS)))
def test_report_order(order):
    raw = json.dumps({key: FIELDS[key] for key in order})
    assert tuple(parse_loudnorm_input('unrelated {"tag":"fixture"}\n' + raw).values()) == (-18.01, .30, 2.)


@pytest.mark.parametrize('second', [
    '{"input_tp":"-9","input_lra":"0","input_i":"-30"}',
    '{"input_lra":"0","input_i":"-30","input_tp":"-9"}',
    '{"input_tp":"-9"}',
    '{"input_lra":"0","input_i":"-30","input_i":"-31","input_tp":"-9"}',
])
@pytest.mark.parametrize('reverse', [False, True])
def test_multiple_reports_are_rejected(second, reverse):
    blocks = [GOOD, second]
    if reverse:
        blocks.reverse()
    with pytest.raises(RuntimeError, match='measurement'):
        parse_loudnorm_input('\n'.join(blocks))
