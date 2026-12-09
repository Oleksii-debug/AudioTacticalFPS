import importlib.util
import math
from pathlib import Path
import shutil
import struct
import subprocess
import wave

import pytest

from carr_library.audio.mp3_gapless import correct_ffmpeg_mp3_delay

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
FFMPEG = shutil.which('ffmpeg')
pytestmark = pytest.mark.skipif(FFMPEG is None, reason='FFmpeg executable unavailable')


def pcm(path, data):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(data)


def samples(frames, frequency, level):
    return b''.join(struct.pack('<hh', round(level*math.sin(2*math.pi*frequency*i/24000)),
        round(level*.65*math.cos(2*math.pi*(frequency+67)*i/24000))) for i in range(frames))


def mix(source, target, frames):
    # Direct native filter contract from audio.ffmpeg.mix_scene, not the probe helper.
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'wav', '-i', str(source),
        '-filter_complex', f'[0:a]alimiter=limit=0.95:level=0:latency=1,atrim=end_sample={frames}[out]',
        '-map', '[out]', '-ar', '24000', '-ac', '2', '-c:a', 'pcm_s16le', '-rf64', 'auto',
        '-f', 'wav', '-n', str(target)], check=True, timeout=30, capture_output=True)


@pytest.mark.parametrize('frames', [576, 1153, 12000, 16385])
@pytest.mark.parametrize('level', [5000, 32767])
@pytest.mark.parametrize('fault', [None, 'unrelated', 'inverted', 'swapped', 'zero-channel',
                                  'changed-sample', 'pre-master-label', 'missing-chapter'])
def test_actual_stem_reconstruction(tmp_path, frames, level, fault):
    folder = tmp_path/'render'
    folder.mkdir()
    parts = [samples(frames, 211, level), samples(frames+23, 389, level)]
    for i, part in enumerate(parts, 1):
        source = tmp_path/f'input-{i}.wav'
        pcm(source, part)
        mix(source, folder/f'chapter-{i:06d}.wav', len(part)//4)
    stem = b''.join(parts)
    result = {'output': str(folder/'master.mp3'), 'frames': len(stem)//4,
              'stem_labels': {'stem-001.wav': 'Narrator'},
              'chapters': [{'start_frame': 0, 'end_frame': frames},
                           {'start_frame': frames, 'end_frame': len(stem)//4}]}
    if fault == 'unrelated': stem = samples(len(stem)//4, 701, level)
    if fault == 'inverted': stem = b''.join(struct.pack('<hh', -a, -b) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'swapped': stem = b''.join(struct.pack('<hh', b,a) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'zero-channel': stem = b''.join(struct.pack('<hh', a,0) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'changed-sample':
        at = frames*4 + 40
        stem = stem[:at] + struct.pack('<h', 12345) + stem[at+2:]
    if fault == 'pre-master-label': result['stem_labels']['stem-001.wav'] = 'Narrator (pre-master)'
    if fault == 'missing-chapter': result['chapters'].pop()
    pcm(folder/'stem-001.wav', stem)
    if fault is None:
        probe.verify_dry_stem(result, FFMPEG, tmp_path)
    else:
        with pytest.raises(ValueError):
            probe.verify_dry_stem(result, FFMPEG, tmp_path)
    assert not list(tmp_path.glob('.res01-stem-*'))


@pytest.mark.parametrize('frames,gain_db,fault', [
    (12000, 0, None), (12000, -3, None), (48023, 0, None), (48023, -3, None),
    (48023, 0, 'unrelated'), (48023, 0, 'inverted'), (48023, 0, 'swapped'),
    (48023, 0, 'zero-channel'), (48023, 0, 'silent'), (48023, 0, 'short'),
    (48023, 0, 'mono'), (48023, 0, 'rate'), (48023, 0, 'missing-guard'),
    (48023, 0, 'invalid-gain'), (48023, 0, 'corrupt'),
])
def test_actual_listening_copy(tmp_path, frames, gain_db, fault):
    import json

    folder = tmp_path/'render'
    folder.mkdir()
    original = samples(frames, 211, 10000)
    pcm(folder/'master.wav', original)
    source = tmp_path/'encode.wav'
    data = original
    if fault == 'unrelated': data = samples(frames, 701, 10000)
    if fault == 'inverted': data = b''.join(struct.pack('<hh', -a, -b) for a,b in struct.iter_unpack('<hh', data))
    if fault == 'swapped': data = b''.join(struct.pack('<hh', b,a) for a,b in struct.iter_unpack('<hh', data))
    if fault == 'zero-channel': data = b''.join(struct.pack('<hh', a,0) for a,b in struct.iter_unpack('<hh', data))
    if fault == 'silent': data = bytes(len(data))
    if fault == 'short': data = data[:-4000]
    pcm(source, data)
    output = folder/'master.mp3'
    if fault == 'corrupt':
        output.write_bytes(b'not an MP3')
    else:
        # Match the production encoder and its private-output gapless repair.
        # FFmpeg 9.1 otherwise emits a split-delay tag at 24 kHz. Bind the repair
        # to the actual fixture, never to the expected master: wrong geometry
        # must still reach and fail the independent listening-copy verifier.
        command = [FFMPEG, '-nostdin', '-v', 'error', '-i', str(source),
                   '-af', f'volume={gain_db}dB', '-c:a', 'libmp3lame', '-b:a', '192k']
        if fault == 'mono': command += ['-ac', '1']
        if fault == 'rate': command += ['-ar', '16000']
        subprocess.run([*command, str(output)], check=True, timeout=30, capture_output=True)
        correct_ffmpeg_mp3_delay(output, expected_rate=16000 if fault == 'rate' else 24000,
            expected_channels=1 if fault == 'mono' else 2,
            expected_frames=None if fault == 'rate' else len(data)//4)
    (folder/'timeline.json').write_text(json.dumps({'lines': [
        {'start_frame': 0, 'end_frame': frames//2},
        {'start_frame': frames//2, 'end_frame': frames}]}), encoding='utf-8')
    result = {'output': str(output), 'frames': frames, 'encoded_peak_guard': {'gain_db': gain_db}}
    if fault == 'missing-guard': result.pop('encoded_peak_guard')
    if fault == 'invalid-gain': result['encoded_peak_guard']['gain_db'] = float('nan')
    if fault is None:
        probe.verify_listening_copy(result, FFMPEG, tmp_path)
    else:
        with pytest.raises(subprocess.CalledProcessError if fault == 'corrupt' else ValueError):
            probe.verify_listening_copy(result, FFMPEG, tmp_path)
    assert not list(tmp_path.glob('.res01-decode-*'))


@pytest.mark.parametrize('boundary,fault', [
    (576, None), (1153, None), (12011, None), (12012, None), (12013, None), (16385, None),
    (12012, 'missing-all'), (12012, 'missing-second'), (12012, 'extra'),
    (12012, 'chapter-title'), (12012, 'programme-title'), (12012, 'boundary'),
    (12012, 'reverse'), (12012, 'corrupt'),
])
def test_actual_embedded_chapters(tmp_path, boundary, fault):
    import json

    folder = tmp_path / 'render'
    folder.mkdir()
    output = folder / 'master.mp3'
    total = boundary + 12023
    pcm(folder / 'master.wav', samples(total, 211, 10000))
    chapters = [dict(title='First chapter', sample_rate=24000, start_frame=0, end_frame=boundary),
                dict(title='Second chapter', sample_rate=24000, start_frame=boundary, end_frame=total)]
    (folder / 'timeline.json').write_text(json.dumps({'chapters': chapters}), encoding='utf-8')
    rows = [dict(chapter) for chapter in chapters]
    title = 'Local OmniVoice acceptance'
    if fault == 'missing-all': rows.clear()
    if fault == 'missing-second': rows.pop()
    if fault == 'extra': rows.append(dict(title='Unexpected', start_frame=total, end_frame=total+24))
    if fault == 'chapter-title': rows[1]['title'] = 'Wrong chapter'
    if fault == 'programme-title': title = 'Wrong programme'
    if fault == 'boundary':
        rows[0]['end_frame'] += 240
        rows[1]['start_frame'] += 240
    if fault == 'reverse': rows.reverse()
    meta = [';FFMETADATA1', 'title=' + title]
    for row in rows:
        meta.extend(['[CHAPTER]', 'TIMEBASE=1/24000', f"START={row['start_frame']}",
                     f"END={row['end_frame']}", 'title=' + row['title']])
    metadata = folder / 'chapters.ffmeta'
    metadata.write_bytes(('\n'.join(meta) + '\n').encode('utf-8'))
    if fault == 'corrupt':
        output.write_bytes(b'not an MP3')
    else:
        # Match the product's native chapter export options, not the probe helper.
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'wav', '-i', str(folder/'master.wav'),
                        '-f', 'ffmetadata', '-i', str(metadata), '-map_metadata', '1',
                        '-map_chapters', '1', '-map', '0:a:0', '-c:a', 'libmp3lame',
                        '-id3v2_version', '3', '-b:a', '192k', '-f', 'mp3', '-n', str(output)],
                       check=True, timeout=30, capture_output=True)
    result = {'output': str(output), 'frames': total}
    if fault is None:
        probe.verify_embedded_chapters(result, FFMPEG)
    else:
        with pytest.raises(subprocess.CalledProcessError if fault == 'corrupt' else ValueError):
            probe.verify_embedded_chapters(result, FFMPEG)


@pytest.mark.parametrize('frames,level', [(576, 5000), (1153, 32767), (16385, 32767)])
@pytest.mark.parametrize('fault', [None, 'wrong-label', 'wrong-mix', 'wrong-effect',
    'wrong-master-hash', 'changed-stem', 'inverted-stem', 'missing-chapter', 'wrong-frames'])
def test_pre_master_stem_reconstruction(tmp_path, frames, level, fault):
    from carr_library.audio.mastering import process_master

    folder = tmp_path / 'render'
    folder.mkdir()
    parts = [samples(frames, 211, level), samples(frames + 23, 389, level)]
    total = sum(len(part) // 4 for part in parts)
    stem = b''.join(parts)
    mixed = []
    for i, part in enumerate(parts, 1):
        source, target = tmp_path / f'in-{i}.wav', tmp_path / f'mix-{i}.wav'
        pcm(source, part)
        mix(source, target, len(part) // 4)
        with wave.open(str(target), 'rb') as audio:
            mixed.append(audio.readframes(audio.getnframes()))
    pcm(tmp_path / 'assembled.wav', b''.join(mixed))
    master = folder / 'master.wav'
    process_master(tmp_path / 'assembled.wav', master, ffmpeg=FFMPEG)
    result = {'output': str(folder / 'master.mp3'), 'frames': total,
              'stem_labels': {'stem-001.wav': 'Narrator (pre-master)'},
              'chapters': [{'start_frame': 0, 'end_frame': frames},
                           {'start_frame': frames, 'end_frame': total}],
              'master_processing': {'effects': [], 'mix': 1, 'sample_rate': 24000,
                                    'frames': total, 'output_sha256': probe.sha(master)}}
    if fault == 'wrong-label':
        result['stem_labels']['stem-001.wav'] = 'Narrator'
    if fault == 'wrong-mix':
        result['master_processing']['mix'] = .5
    if fault == 'wrong-effect':
        result['master_processing']['effects'] = [{'kind': 'compressor'}]
    if fault == 'wrong-master-hash':
        result['master_processing']['output_sha256'] = '0' * 64
    if fault == 'changed-stem':
        stem = samples(total, 701, level)
    if fault == 'inverted-stem':
        stem = b''.join(struct.pack('<hh', -a, -b) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'missing-chapter':
        result['chapters'].pop()
    if fault == 'wrong-frames':
        result['master_processing']['frames'] += 1
    pcm(folder / 'stem-001.wav', stem)
    if fault is None:
        probe.verify_dry_stem(result, FFMPEG, tmp_path, pre_master=True)
    else:
        with pytest.raises(ValueError):
            probe.verify_dry_stem(result, FFMPEG, tmp_path, pre_master=True)
    assert not list(tmp_path.glob('.res01-stem-*'))


@pytest.mark.parametrize('languages', [('en', 'uk'), ('uk', 'en')])
def test_actual_current_script_render_receipt(tmp_path, languages):
    from carr_library.audio.production import parse_script, render_project

    class Tone:
        def cache_identity(self, voice, **kwargs):
            return {'fixture': 'res01-v3-receipt-only', 'voice': voice}

        def segment_limit(self, voice):
            return 400

        def synthesize(self, text, output, **kwargs):
            with wave.open(str(output), 'wb') as audio:
                audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
                audio.writeframes(b''.join(struct.pack('<h', int(18000 * math.sin(
                    i * 2 * math.pi * (220 + sum(map(ord, text)) % 200) / 24000)))
                    for i in range(24000)))
            return output

    project = tmp_path / 'project'
    project.mkdir()
    (project / 'assets').mkdir()
    voice = 'local-test:voice'
    plan = parse_script(probe.script_for(voice, languages), title='Local OmniVoice acceptance')
    assert plan.render_schema_version >= 3
    expected = [probe.CASES[lang][0] for lang in languages]
    result = render_project(plan, project, engine=Tone(), ffmpeg=FFMPEG)
    assert len(probe.verify_scene_render(result, expected, plan, FFMPEG, project)) == 2
    # The unmodified legacy verifier must still reject a pre-master label.
    with pytest.raises(ValueError, match='stem identity'):
        probe.verify_render(result, expected)
