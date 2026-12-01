import importlib.util
import math
from pathlib import Path
import shutil
import struct
import subprocess
import wave

import pytest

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


@pytest.mark.parametrize('fault', ['unrelated', 'swapped', 'zero-channel', 'pre-master-label'])
def test_old_receipt_and_real_mp3_admit_wrong_stem(tmp_path, fault):
    import hashlib
    import json
    from types import SimpleNamespace

    project = tmp_path/'project'
    key = 'd'*64
    folder = project/'renders'/key
    folder.mkdir(parents=True)
    frames = 12000
    texts = ['Сьогодні тихий ранок.', '今日は静かな朝です。']
    source_text = '\n'.join(texts)
    source_sha = hashlib.sha256(source_text.encode('utf-8')).hexdigest()
    chapters, scenes, lines, planned_scenes = [], [], [], []
    parts, mixed = [], []
    metadata = [';FFMETADATA1', 'title=Local OmniVoice acceptance']
    for i, (title, text) in enumerate(zip(('First chapter', 'Second chapter'), texts)):
        start, end = i*frames, (i+1)*frames
        scene_id, event_id = f'scene-{i+1}', f'event-{i+1}'
        part = samples(frames, 211+178*i, 10000)
        parts.append(part)
        source = tmp_path/f'input-{i}.wav'
        pcm(source, part)
        chapter_path = folder/f'chapter-{i+1:06d}.wav'
        mix(source, chapter_path, frames)
        with wave.open(str(chapter_path), 'rb') as audio:
            mixed.append(audio.readframes(frames))
        chapter = {'id': scene_id, 'title': title, 'start_frame': start,
                   'end_frame': end, 'sample_rate': 24000}
        chapters.append(chapter)
        event = {'kind': 'line', 'event_id': event_id, 'start_frame': 0, 'frames': frames,
                 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
        language = 'ja' if i else None
        if language: event['language'] = language
        scenes.append({'scene_id': scene_id, 'events': [event]})
        lines.append({'event_id': event_id, 'role': 'Narrator', 'text': text, 'start_frame': start,
                      'end_frame': end, 'literal_narration': False, 'source_start': None, 'source_end': None})
        planned_scenes.append(SimpleNamespace(id=scene_id, title=title, events=[SimpleNamespace(
            id=event_id, role='Narrator', text=text, language=language, literal=False,
            source_start=None, source_end=None)]))
        metadata.extend(['[CHAPTER]', 'TIMEBASE=1/24000', f'START={start}', f'END={end}', 'title='+title])
    (folder/'chapters.ffmeta').write_text('\n'.join(metadata)+'\n', encoding='utf-8')
    pcm(folder/'master.wav', b''.join(mixed))
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(folder/'master.wav'),
        '-b:a', '192k', str(folder/'master.mp3')], check=True, timeout=30, capture_output=True)
    stem = b''.join(parts)
    if fault == 'unrelated': stem = samples(frames*2, 701, 10000)
    if fault == 'swapped': stem = b''.join(struct.pack('<hh', b,a) for a,b in struct.iter_unpack('<hh', stem))
    if fault == 'zero-channel': stem = b''.join(struct.pack('<hh', a,0) for a,b in struct.iter_unpack('<hh', stem))
    pcm(folder/'stem-001.wav', stem)
    timeline = {'sample_rate': 24000, 'source_sha256': source_sha, 'chapters': chapters,
                'scenes': scenes, 'lines': lines}
    (folder/'timeline.json').write_text(json.dumps(timeline, ensure_ascii=False), encoding='utf-8')
    srt = ('1\n00:00:00,000 --> 00:00:00,500\nNarrator: '+texts[0]+'\n\n'
           '2\n00:00:00,500 --> 00:00:01,000\nNarrator: '+texts[1]+'\n')
    (folder/'subtitles.srt').write_text(srt, encoding='utf-8')
    plan_dict = {'title': 'Local OmniVoice acceptance', 'input_kind': 'script', 'sample_rate': 24000,
                 'original_script': source_text, 'scenes': [s.id for s in planned_scenes]}
    plan = SimpleNamespace(title=plan_dict['title'], input_kind='script', sample_rate=24000,
        source_sha256=source_sha, scenes=planned_scenes, to_dict=lambda: plan_dict)
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    (project/('plan-'+key+'.json')).write_text(json.dumps(plan_dict, ensure_ascii=False), encoding='utf-8')
    result = {'schema_version': 1, 'source_sha256': source_sha, 'plan_sha256': digest(plan_dict),
              'status': 'complete', 'input_kind': 'script', 'duration_seconds': 1.0, 'frames': frames*2,
              'sample_rate': 24000, 'output_name': 'master.mp3', 'run_key': key, 'chapters': chapters,
              'stem_names': ['stem-001.wav'], 'stem_labels': {'stem-001.wav':
                  'Narrator (pre-master)' if fault == 'pre-master-label' else 'Narrator'},
              'encoded_peak_guard': {'gain_db': 0}, 'output': str(folder/'master.mp3'),
              'manifest': str(folder/'complete.json')}
    result['files'] = [{'name': p.name, 'size': p.stat().st_size, 'sha256': probe.sha(p)}
                       for p in sorted(folder.iterdir())]
    (folder/'complete.json').write_text(json.dumps(result), encoding='utf-8')
    probe.verify_plan_receipt(result, project, plan, digest=digest)
    probe.verify_requested_timeline(result, plan)
    probe.verify_production_render(result, texts)
    probe.verify_listening_copy(result, FFMPEG, project)
    with pytest.raises(ValueError):
        probe.verify_dry_stem(result, FFMPEG, project)
