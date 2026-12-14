"""Strict loudnorm report validation and actual FFmpeg PCM/encoded measurements."""
from array import array
import hashlib
import itertools
import json
import math
import re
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


REPORT = '[Parsed_loudnorm_0 @ 0x1234] \n' + GOOD
NATIVE = "Input #0, wav, from 'test.wav':\n"


@pytest.mark.parametrize('address', ['0x1234', '0000001234ABC'])
@pytest.mark.parametrize('ending', ['\n', '\r\n'])
def test_native_report_ignores_metadata(address, ending):
    report = REPORT.replace('0x1234', address)
    log = NATIVE + '  Metadata:\n    title : ' + GOOD + '\n' + report + '\n'
    assert tuple(parse_loudnorm_input(log.replace('\n', ending)).values()) == (-18.01, .3, 2.)


@pytest.mark.parametrize('body', ['', '    title : ' + GOOD,
    '    title : ' + GOOD + '\n    comment : ' + REPORT.replace('\n', '\n    : '),
    '[Parsed_loudnorm_0 @ 0x1234] \n{}',
    '[Parsed_loudnorm_0 @ 0x1234] \n{"input_i":',
    REPORT + '\n' + REPORT,
    REPORT + '\n[Parsed_loudnorm_0 @ 0x1234] \n{}'])
def test_missing_or_ambiguous_native_report_fails(body):
    with pytest.raises(RuntimeError, match='measurement'):
        parse_loudnorm_input(NATIVE + body)


@pytest.mark.parametrize('codec,ext', [('pcm_s16le', 'wav'), ('flac', 'flac')])
@pytest.mark.parametrize('tag', [GOOD, 'Title ' + GOOD,
    'First line\n[Parsed_loudnorm_0 @ 0x1234] \n' + GOOD])
def test_real_ffmpeg_metadata_does_not_change_measurements(tmp_path, codec, ext, tag):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires actual FFmpeg')
    clean = tmp_path / ('clean.' + ext)
    tagged = tmp_path / ('tagged.' + ext)
    subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=440:sample_rate=48000:duration=2', '-c:a', codec, str(clean)], check=True)
    subprocess.run([binary, '-v', 'error', '-i', str(clean), '-c:a', 'copy',
        '-metadata', 'title=' + tag, str(tagged)], check=True)
    original = hashlib.sha256(tagged.read_bytes()).digest()
    reports = []
    for path in (clean, tagged):
        run = subprocess.run([binary, '-hide_banner', '-nostdin', '-loglevel', 'info',
            '-i', str(path), '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json',
            '-f', 'null', '-'], capture_output=True, text=True, check=True)
        reports.append(parse_loudnorm_input(run.stderr))
    assert reports[0] == reports[1]
    assert reports[1]['integrated_lufs'] != -18.01
    assert hashlib.sha256(tagged.read_bytes()).digest() == original


@pytest.mark.parametrize('codec,ext', [
    ('libmp3lame', 'mp3'), ('aac', 'm4a'),
    ('libopus', 'opus'), ('libvorbis', 'ogg'),
])
@pytest.mark.parametrize('tag', [GOOD, 'First line\n' + REPORT,
    'First line\r\n' + REPORT.replace('\n', '\r\n')])
def test_encoded_metadata_does_not_replace_native_report(tmp_path, codec, ext, tag):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires actual FFmpeg')
    # Encode the same deterministic PCM source twice, varying metadata only.
    # Do not remux: an MP3 remux can change gapless presentation metadata.
    reports = []
    decoded = []
    for name, metadata in [('clean', 'clean'), ('tagged', tag)]:
        path = tmp_path / (name + '.' + ext)
        subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
            'sine=frequency=997:sample_rate=48000:duration=2', '-c:a', codec,
            '-metadata', 'title=' + metadata, str(path)], check=True)
        original = hashlib.sha256(path.read_bytes()).digest()
        pcm = subprocess.run([binary, '-v', 'error', '-i', str(path),
            '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le', '-'],
            capture_output=True, check=True).stdout
        assert len(pcm) % 2 == 0
        frames = len(pcm) // 2
        if codec == 'aac':
            # Native AAC decoder may expose the final padded packet.
            assert 96000 <= frames <= 96000 + 1023
        else:
            assert frames == 96000
        decoded.append((frames, hashlib.sha256(pcm).digest()))
        run = subprocess.run([binary, '-hide_banner', '-nostdin', '-loglevel', 'info',
            '-i', str(path), '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json',
            '-f', 'null', '-'], capture_output=True, text=True, check=True)
        if name == 'tagged':
            assert GOOD in run.stderr, 'Metadata must reach FFmpeg diagnostics'
        reports.append(parse_loudnorm_input(run.stderr))
        assert hashlib.sha256(path.read_bytes()).digest() == original
    assert decoded[0] == decoded[1]
    assert reports[0] == reports[1]
    assert reports[1]['integrated_lufs'] != -18.01


@pytest.mark.parametrize('rate', [8000, 48000])
@pytest.mark.parametrize('kind', ['complete', 'partial', 'truncated'])
def test_real_native_measurement_refuses_unsettled_second_report(tmp_path, rate, kind):
    binary = shutil.which('ffmpeg')
    assert binary is not None, 'Requires actual local FFmpeg.'
    source = tmp_path / 'майстер.wav'
    subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=2', '-c:a', 'pcm_s16le',
        str(source)], check=True, timeout=30)
    before = hashlib.sha256(source.read_bytes()).digest()
    run = subprocess.run([binary, '-hide_banner', '-nostats', '-i', str(source),
        '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, text=True, check=True, timeout=30)
    expected = parse_loudnorm_input(run.stderr)
    assert expected['integrated_lufs'] is not None
    header = re.search(r'(?m)^\[Parsed_loudnorm_\d+ @ (?:0x)?[0-9a-fA-F]+\][ \t]*\r?\n', run.stderr)
    assert header is not None
    start = run.stderr.index('{', header.end())
    end = run.stderr.index('}', start) + 1
    report = run.stderr[start:end]
    extra = {'complete': report, 'partial': '{"input_tp":"-9"}',
             'truncated': '{"input_tp":'}[kind]
    # Model an incomplete/duplicate result immediately after the native report,
    # without changing the original signal, header, or actual FFmpeg trailer.
    ambiguous = run.stderr[:end] + '\n' + extra + run.stderr[end:]
    with pytest.raises(RuntimeError, match='measurement'):
        parse_loudnorm_input(ambiguous)
    assert parse_loudnorm_input(run.stderr) == expected
    assert hashlib.sha256(source.read_bytes()).digest() == before


@pytest.mark.parametrize('ending', ['\n', '\r\n'])
def test_native_report_retains_ordinary_trailer_and_silence(ending):
    log = ending.join(['Input #0, wav, from test:', '[Parsed_loudnorm_0 @ 0x1234] ',
        '{"input_i":"-inf","input_tp":"-inf","input_lra":"0.00"}',
        '[out#0/null @ 0x1234] audio:0KiB', 'size=N/A', ''])
    assert parse_loudnorm_input(log) == {
        'integrated_lufs': None, 'true_peak_dbfs': None, 'loudness_range_lu': 0.0}
