import copy
import importlib.util
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

TEXTS = {'ja': '今日は静かな朝です。', 'pl': 'Dzisiaj jest spokojny poranek.',
         'uk': 'Сьогодні тихий ранок.', 'en': 'It is a quiet morning today.'}
PAIRS = list(itertools.permutations(TEXTS, 2))


def put_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def put_pcm(path, data, *, rate=24000, channels=2):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(data)


def timestamp(frame):
    ms = round(frame * 1000 / 24000)
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'


def refresh(folder, manifest):
    manifest['files'] = [{'name': p.name, 'size': p.stat().st_size, 'sha256': probe.sha(p)}
                         for p in sorted(folder.iterdir()) if p.name != 'complete.json']
    put_json(folder / 'complete.json', manifest)
    return {**manifest, 'output': str(folder / 'master.mp3')}


def fixture(folder, languages, *, extended=False, length=80, real_mp3=False):
    folder.mkdir()
    texts = [TEXTS[lang] for lang in languages]
    if extended:
        texts.append(' '.join(f'{i}. {texts[1]}' for i in range(1, 41)))
    lines, scenes, chapters, chunks = [], [], [], []
    cursor = 0
    for scene_index, indices in enumerate(([0], list(range(1, len(texts))))):
        scene_id = f'scene-{scene_index+1:06d}'
        start = cursor
        events = []
        parts = []
        for index in indices:
            event_id = f'line-{index+1:06d}'
            raw = bytes([index+1, 0, index+2, 0]) * length
            parts.append(raw)
            events.append({'kind': 'line', 'event_id': event_id, 'start_frame': cursor-start,
                           'frames': length, 'sha256': str(index+1)*64})
            lines.append({'role': 'Narrator', 'text': texts[index], 'start_frame': cursor,
                          'end_frame': cursor+length, 'event_id': event_id})
            cursor += length
        chunk = b''.join(parts)
        chunks.append(chunk)
        put_pcm(folder / f'chapter-{scene_index+1:06d}.wav', chunk)
        chapters.append({'id': scene_id, 'title': ('First chapter', 'Second chapter')[scene_index],
                         'start_frame': start, 'end_frame': cursor, 'sample_rate': 24000})
        scenes.append({'scene_id': scene_id, 'events': events})
    master = b''.join(chunks)
    put_pcm(folder / 'master.wav', master)
    put_pcm(folder / 'stem-001.wav', master)
    if real_mp3:
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(folder/'master.wav'),
                        str(folder/'master.mp3')], check=True, timeout=30)
    else:
        (folder / 'master.mp3').write_bytes(b'fake container for verifier unit test only')
    (folder / 'chapters.ffmeta').write_text(';FFMETADATA1\n', encoding='utf-8')
    srt = []
    for i, line in enumerate(lines, 1):
        srt.extend([str(i), f"{timestamp(line['start_frame'])} --> {timestamp(line['end_frame'])}",
                    'Narrator: ' + line['text'], ''])
    (folder / 'subtitles.srt').write_text('\n'.join(srt), encoding='utf-8')
    timeline = {'sample_rate': 24000, 'source_sha256': 'c'*64, 'chapters': copy.deepcopy(chapters),
                'scenes': scenes, 'lines': lines}
    put_json(folder / 'timeline.json', timeline)
    manifest = {'status': 'complete', 'frames': cursor, 'sample_rate': 24000,
                'output_name': 'master.mp3', 'run_key': 'd'*64, 'source_sha256': 'c'*64,
                'chapters': chapters, 'stem_names': ['stem-001.wav'],
                'stem_labels': {'stem-001.wav': 'Narrator'}}
    result = refresh(folder, manifest)
    return texts, result, timeline, manifest, master


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('extended', [False, True])
@pytest.mark.parametrize('length', [1, 80, 16385])
def test_exact_receipt(tmp_path, languages, extended, length):
    texts, result, _, _, _ = fixture(tmp_path/'render', languages, extended=extended, length=length)
    expected = [str(i+1)*64 for i in range(len(texts))]
    assert probe.verify_production_render(result, texts) == expected
    probe.verify_exact_replay(result, copy.deepcopy(result), texts, expected)


FAULTS = ('srt-time', 'srt-number', 'srt-role', 'srt-order', 'srt-extra-text',
          'chapter-missing', 'chapter-content', 'chapter-length', 'chapter-rate', 'chapter-truncated',
          'chapter-gap', 'chapter-title', 'chapter-scene', 'chapter-duplicate-id',
          'stem-missing', 'stem-route', 'stem-length', 'stem-rate', 'stem-silent', 'stem-truncated',
          'event-id', 'event-offset', 'event-length', 'event-duplicate', 'event-scene', 'line-role',
          'timeline-source', 'result-source', 'result-run-key', 'metadata-missing')


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('extended', [False, True])
@pytest.mark.parametrize('fault', FAULTS)
def test_reject_consistent_but_false_receipt(tmp_path, languages, extended, fault):
    folder = tmp_path/'render'
    texts, result, timeline, manifest, master = fixture(folder, languages, extended=extended)
    if fault.startswith('srt-'):
        p = folder/'subtitles.srt'
        srt = p.read_text(encoding='utf-8')
        if fault == 'srt-time': srt = srt.replace('00:00:00,000', '00:00:42,000', 1)
        if fault == 'srt-number': srt = srt.replace('1\n', '42\n', 1)
        if fault == 'srt-role': srt = srt.replace('Narrator:', 'Impostor:', 1)
        if fault == 'srt-order': srt = srt.replace(texts[0], '\u0001', 1).replace(texts[1], texts[0], 1).replace('\u0001', texts[1], 1)
        if fault == 'srt-extra-text': srt = srt.replace(texts[0], texts[0] + ' EXTRA', 1)
        p.write_text(srt, encoding='utf-8')
    elif fault.startswith('chapter-'):
        p = folder/'chapter-000001.wav'
        if fault == 'chapter-missing': p.unlink()
        if fault == 'chapter-content': put_pcm(p, b'\x11\0\x12\0' * 80)
        if fault == 'chapter-length': put_pcm(p, master[:316])
        if fault == 'chapter-rate': put_pcm(p, master[:320], rate=48000)
        if fault == 'chapter-truncated': p.write_bytes(p.read_bytes()[:-2])
        if fault == 'chapter-gap': timeline['chapters'][1]['start_frame'] += 1
        if fault == 'chapter-title': timeline['chapters'][0]['title'] = 'Wrong chapter'
        if fault == 'chapter-scene': timeline['scenes'][0]['scene_id'] = 'wrong'
        if fault == 'chapter-duplicate-id':
            timeline['chapters'][1]['id'] = timeline['chapters'][0]['id']
            timeline['scenes'][1]['scene_id'] = timeline['scenes'][0]['scene_id']
        manifest['chapters'] = copy.deepcopy(timeline['chapters'])
    elif fault.startswith('stem-'):
        p = folder/'stem-001.wav'
        if fault == 'stem-missing':
            p.unlink(); manifest['stem_names'] = []; manifest['stem_labels'] = {}
        if fault == 'stem-route': manifest['stem_labels']['stem-001.wav'] = 'Different voice'
        if fault == 'stem-length': put_pcm(p, master[:-4])
        if fault == 'stem-rate': put_pcm(p, master, rate=48000)
        if fault == 'stem-silent': put_pcm(p, b'\0'*320 + master[320:])
        if fault == 'stem-truncated': p.write_bytes(p.read_bytes()[:-2])
    elif fault.startswith('event-') or fault == 'line-role':
        event = timeline['scenes'][0]['events'][0]
        if fault == 'event-id': event['event_id'] = 'different'
        if fault == 'event-offset': event['start_frame'] += 1
        if fault == 'event-length': event['frames'] += 1
        if fault == 'event-duplicate':
            timeline['scenes'][1]['events'][0]['event_id'] = event['event_id']
            timeline['lines'][1]['event_id'] = event['event_id']
        if fault == 'event-scene':
            timeline['scenes'][1]['events'].insert(0, timeline['scenes'][0]['events'].pop())
        if fault == 'line-role': timeline['lines'][0]['role'] = 'Other'
    elif fault == 'timeline-source': timeline['source_sha256'] = 'e'*64
    elif fault == 'metadata-missing': (folder/'chapters.ffmeta').unlink()
    put_json(folder/'timeline.json', timeline)
    result = refresh(folder, manifest)
    if fault == 'result-source': result['source_sha256'] = 'e'*64
    if fault == 'result-run-key': result['run_key'] = 'e'*64
    with pytest.raises(ValueError):
        probe.verify_production_render(result, texts)


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('fault', ['new-file-receipt', 'new-line-hash', 'bad-srt'])
def test_replay_rechecks_evidence(tmp_path, languages, fault):
    folder = tmp_path/'render'
    texts, result, timeline, manifest, _ = fixture(folder, languages)
    before = copy.deepcopy(result)
    hashes = ['1'*64, '2'*64]
    if fault == 'new-file-receipt': (folder/'master.mp3').write_bytes(b'changed but resealed')
    if fault == 'new-line-hash':
        timeline['scenes'][0]['events'][0]['sha256'] = 'f'*64
        put_json(folder/'timeline.json', timeline)
    if fault == 'bad-srt':
        p = folder/'subtitles.srt'; p.write_text(p.read_text(encoding='utf-8').replace('Narrator:', 'Other:'), encoding='utf-8')
    replay = refresh(folder, manifest)
    with pytest.raises(ValueError):
        probe.verify_exact_replay(before, replay, texts, hashes)


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='FFmpeg executable unavailable')
def test_real_mp3_container(tmp_path):
    texts, result, _, _, _ = fixture(tmp_path/'render', ('uk', 'ja'), length=12000, real_mp3=True)
    assert probe.verify_production_render(result, texts) == ['1'*64, '2'*64]
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', result['output'], '-f', 'null', '-'],
                   check=True, timeout=30)
