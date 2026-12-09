import copy
import importlib.util
import itertools
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

PAIRS = list(itertools.permutations(('uk', 'en', 'ja', 'pl'), 2))
TEXTS = {'uk': 'Сьогодні тихий ранок.', 'en': 'It is a quiet morning today.',
         'ja': '今日は静かな朝です。', 'pl': 'Dzisiaj jest spokojny poranek.'}


def fixture(folder, languages, extended, length):
    folder.mkdir()
    plan_scenes, scenes, lines, chapters = [], [], [], []
    cursor = 0
    texts = [TEXTS[lang] for lang in languages]
    if extended:
        texts.append(' '.join(f'{i}. {texts[1]}' for i in range(1, 41)))
    for i, indices in enumerate(([0], list(range(1, len(texts))))):
        scene_id = f'scene-{i+1:06d}'
        planned, events = [], []
        start = cursor
        for j in indices:
            event_id = f'event-{j+1:06d}'
            language = None if j == 0 else languages[1]
            planned.append(SimpleNamespace(id=event_id, role='Narrator', text=texts[j],
                language=language, literal=False, source_start=None, source_end=None))
            event = {'kind': 'line', 'event_id': event_id, 'start_frame': cursor-start,
                     'frames': length, 'sha256': str(j+1)*64}
            if language is not None:
                event['language'] = language
            events.append(event)
            lines.append({'event_id': event_id, 'role': 'Narrator', 'text': texts[j],
                'start_frame': cursor, 'end_frame': cursor+length, 'literal_narration': False,
                'source_start': None, 'source_end': None})
            cursor += length
        chapters.append({'id': scene_id, 'start_frame': start, 'end_frame': cursor})
        scenes.append({'scene_id': scene_id, 'events': events})
        plan_scenes.append(SimpleNamespace(id=scene_id, events=planned))
    timeline = {'scenes': scenes, 'lines': lines, 'chapters': chapters}
    result = {'output': str(folder/'master.mp3'), 'frames': cursor}
    path = folder/'timeline.json'
    path.write_text(json.dumps(timeline, ensure_ascii=False), encoding='utf-8')
    return SimpleNamespace(scenes=plan_scenes), result, timeline, path


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('extended', [False, True])
@pytest.mark.parametrize('length', [1, 12000, 16385])
def test_exact_timeline(tmp_path, languages, extended, length):
    plan, result, _, _ = fixture(tmp_path/'render', languages, extended, length)
    probe.verify_requested_timeline(result, plan)


FAULTS = ('event-id', 'language', 'unexpected-first-language', 'missing-language', 'literal',
          'source-span', 'missing-source-span', 'selected-take', 'delivery', 'pause-after',
          'clip', 'chapter-tail', 'chapter-head', 'line-gap', 'missing-line', 'extra-line',
          'wrong-text', 'wrong-role', 'boolean-offset')


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('extended', [False, True])
@pytest.mark.parametrize('fault', FAULTS)
def test_reject_wrong_timeline(tmp_path, languages, extended, fault):
    plan, result, timeline, path = fixture(tmp_path/'render', languages, extended, 80)
    first, second = timeline['scenes']
    event, line = second['events'][0], timeline['lines'][1]
    if fault == 'event-id':
        event['event_id'] = line['event_id'] = 'other-id'
    if fault == 'language': event['language'] = 'fr'
    if fault == 'unexpected-first-language': first['events'][0]['language'] = languages[0]
    if fault == 'missing-language': del event['language']
    if fault == 'literal': line['literal_narration'] = True
    if fault == 'source-span': line['source_start'], line['source_end'] = 1, 3
    if fault == 'missing-source-span': del line['source_end']
    if fault == 'selected-take': event['selected_take'] = {'asset': 'other.wav'}
    if fault == 'delivery': event['delivery'] = {'profile': 'other'}
    if fault == 'pause-after': event['pause_after_frames'] = 1
    if fault == 'clip': second['clips'] = [{'clip_id': 'other'}]
    if fault == 'chapter-tail':
        timeline['chapters'][-1]['end_frame'] += 1
        result['frames'] += 1
    if fault == 'chapter-head':
        first['events'][0]['start_frame'] += 1
        timeline['lines'][0]['start_frame'] += 1
        timeline['lines'][0]['end_frame'] += 1
        timeline['chapters'][0]['end_frame'] += 1
    if fault == 'line-gap':
        event['start_frame'] += 1
        line['start_frame'] += 1
        line['end_frame'] += 1
    if fault == 'missing-line': timeline['lines'].pop()
    if fault == 'extra-line': timeline['lines'].append(copy.deepcopy(line))
    if fault == 'wrong-text': line['text'] += ' changed'
    if fault == 'wrong-role': line['role'] = 'Other'
    if fault == 'boolean-offset': event['start_frame'] = False
    path.write_text(json.dumps(timeline, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(ValueError):
        probe.verify_requested_timeline(result, plan)


def test_old_receipt_admits_resealed_wrong_lines(tmp_path):
    import hashlib
    import wave
    plan, result, timeline, path = fixture(tmp_path/'render', ('uk', 'ja'), True, 12000)
    folder = path.parent
    timeline.update(sample_rate=24000, source_sha256='c'*64)
    for i, chapter in enumerate(timeline['chapters']):
        chapter.update(title=('First chapter', 'Second chapter')[i], sample_rate=24000)
    raw = b'\x11\x01\x22\x01' * result['frames']
    def pcm(name, data):
        with wave.open(str(folder/name), 'wb') as audio:
            audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(data)
    pcm('master.wav', raw)
    pcm('stem-001.wav', raw)
    for i, chapter in enumerate(timeline['chapters']):
        pcm(f'chapter-{i+1:06d}.wav', raw[chapter['start_frame']*4:chapter['end_frame']*4])
    (folder/'master.mp3').write_bytes(b'placeholder for receipt component only')
    (folder/'chapters.ffmeta').write_text(';FFMETADATA1\n', encoding='utf-8')
    def stamp(frame):
        ms = round(frame*1000/24000)
        seconds, ms = divmod(ms, 1000)
        return f'00:00:{seconds:02},{ms:03}'
    srt = []
    for i, line in enumerate(timeline['lines'], 1):
        srt += [str(i), f"{stamp(line['start_frame'])} --> {stamp(line['end_frame'])}",
                'Narrator: ' + line['text'], '']
    (folder/'subtitles.srt').write_text('\n'.join(srt), encoding='utf-8')
    result.update(status='complete', sample_rate=24000, output_name='master.mp3', run_key='d'*64,
        source_sha256='c'*64, chapters=timeline['chapters'], stem_names=['stem-001.wav'],
        stem_labels={'stem-001.wav': 'Narrator'})
    expected = [line['text'] for line in timeline['lines']]
    def seal(value):
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        result['files'] = [{'name': p.name, 'size': p.stat().st_size,
                            'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                           for p in sorted(folder.iterdir()) if p.name != 'complete.json']
        (folder/'complete.json').write_text(json.dumps(result), encoding='utf-8')
    seal(timeline)
    assert probe.verify_render(result, expected) == ['1'*64, '2'*64, '3'*64]
    probe.verify_requested_timeline(result, plan)
    mutations = {
        'event-id': lambda e, l, s: (e.update(event_id='wrong'), l.update(event_id='wrong')),
        'language': lambda e, l, s: e.update(language='fr'),
        'missing-language': lambda e, l, s: e.pop('language'),
        'literal': lambda e, l, s: l.update(literal_narration=True),
        'source-span': lambda e, l, s: l.update(source_start=1, source_end=2),
        'take': lambda e, l, s: e.update(selected_take={'asset':'other.wav'}),
        'delivery': lambda e, l, s: e.update(delivery={'profile':'other'}),
        'pause': lambda e, l, s: e.update(pause_after_frames=100),
        'clips': lambda e, l, s: s.update(clips=[{'clip_id':'other'}]),
        'one-frame-gap': lambda e, l, s: (e.update(start_frame=e['start_frame']+1, frames=e['frames']-1),
                                           l.update(start_frame=l['start_frame']+1)),
        'one-frame-tail': lambda e, l, s: (e.update(frames=e['frames']-1),
                                            l.update(end_frame=l['end_frame']-1)),
    }
    for name, mutate in mutations.items():
        changed = copy.deepcopy(timeline)
        scene = changed['scenes'][1]
        mutate(scene['events'][0], changed['lines'][1], scene)
        seal(changed)
        assert probe.verify_render(result, expected) == ['1'*64, '2'*64, '3'*64], name
        with pytest.raises(ValueError):
            probe.verify_requested_timeline(result, plan)


def test_redirected_timeline(tmp_path):
    plan, result, _, path = fixture(tmp_path/'render', ('uk', 'ja'), False, 80)
    outside = tmp_path/'outside.json'
    path.rename(outside)
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip('Symlink privilege unavailable.')
    with pytest.raises(ValueError):
        probe.verify_requested_timeline(result, plan)


@pytest.mark.parametrize('fault', [None, 'missing', 'empty', 'wrong-programme', 'wrong-title',
    'wrong-start', 'wrong-end', 'wrong-timebase', 'extra-chapter', 'timeline-title',
    'timeline-id', 'timeline-rate', 'wrong-plan-title', 'wrong-plan-scene', 'crlf'])
def test_exact_chapter_metadata(tmp_path, fault):
    titles = ('First chapter', 'Second chapter')
    scenes = [SimpleNamespace(id=f'scene-{i}', title=title) for i, title in enumerate(titles)]
    plan = SimpleNamespace(title='Local OmniVoice acceptance', scenes=scenes)
    chapters = [{'id': scene.id, 'title': scene.title, 'sample_rate': 24000,
                 'start_frame': i * 12000, 'end_frame': (i + 1) * 12000}
                for i, scene in enumerate(scenes)]
    text = (';FFMETADATA1\ntitle=Local OmniVoice acceptance\n'
            '[CHAPTER]\nTIMEBASE=1/24000\nSTART=0\nEND=12000\ntitle=First chapter\n'
            '[CHAPTER]\nTIMEBASE=1/24000\nSTART=12000\nEND=24000\ntitle=Second chapter\n')
    path = tmp_path / 'chapters.ffmeta'
    if fault == 'empty': text = ''
    if fault == 'wrong-programme': text = text.replace('Local OmniVoice acceptance', 'Other')
    if fault == 'wrong-title': text = text.replace('First chapter', 'Other')
    if fault == 'wrong-start': text = text.replace('START=12000', 'START=12001')
    if fault == 'wrong-end': text = text.replace('END=24000', 'END=23999')
    if fault == 'wrong-timebase': text = text.replace('TIMEBASE=1/24000', 'TIMEBASE=1/1000')
    if fault == 'extra-chapter': text += '[CHAPTER]\nTIMEBASE=1/24000\nSTART=24000\nEND=25000\ntitle=Other\n'
    if fault == 'timeline-title': chapters[0]['title'] = 'Other'
    if fault == 'timeline-id': chapters[0]['id'] = 'other'
    if fault == 'timeline-rate': chapters[0]['sample_rate'] = 48000
    if fault == 'wrong-plan-title': plan.title = 'Other'
    if fault == 'wrong-plan-scene': scenes[0].title = 'Other'
    if fault == 'crlf': text = text.replace('\n', '\r\n')
    if fault != 'missing': path.write_bytes(text.encode('utf-8'))
    (tmp_path / 'timeline.json').write_text(json.dumps({'chapters': chapters}), encoding='utf-8')
    result = {'output': str(tmp_path / 'master.mp3'), 'frames': 24000}
    if fault is None:
        probe.verify_chapter_metadata(result, plan)
    else:
        with pytest.raises(ValueError):
            probe.verify_chapter_metadata(result, plan)
