import copy
import hashlib
import importlib.util
import itertools
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
from types import SimpleNamespace
import wave

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

TEXTS = {'ja': '今日は静かな朝です。', 'pl': 'Dzisiaj jest spokojny poranek.',
         'uk': 'Сьогодні тихий ранок.', 'en': 'It is a quiet morning today.'}
PAIRS = list(itertools.permutations(TEXTS, 2))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def put_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def fixture(project, languages, *, edited=False, length=12000):
    texts = [TEXTS[lang] for lang in languages]
    if edited:
        texts[1] += ' Edited.'
    script = '\n'.join(texts)
    title = 'Local OmniVoice acceptance'
    scenes = [{'id': f'scene-{i+1:06d}', 'title': label,
               'events': [{'kind': 'line', 'text': text, 'language': lang}]}
              for i, (label, text, lang) in enumerate(zip(('First chapter', 'Second chapter'), texts, languages))]
    plan_dict = {'title': title, 'original_script': script, 'input_kind': 'script',
                 'sample_rate': 24000, 'scenes': scenes, 'output_format': 'mp3'}
    plan = SimpleNamespace(title=title, input_kind='script', sample_rate=24000,
        source_sha256=hashlib.sha256(script.encode('utf-8')).hexdigest(),
        scenes=[SimpleNamespace(**scene) for scene in scenes], to_dict=lambda: copy.deepcopy(plan_dict))
    key = digest({'plan': plan_dict, 'engine': 'synthetic fixture'})
    folder = project / 'renders' / key
    folder.mkdir(parents=True)
    chapters = [{'id': scene['id'], 'title': scene['title'], 'start_frame': i*length,
                 'end_frame': (i+1)*length, 'sample_rate': 24000} for i, scene in enumerate(scenes)]
    metadata = [';FFMETADATA1', 'title=Local OmniVoice acceptance']
    for chapter in chapters:
        metadata += ['[CHAPTER]', 'TIMEBASE=1/24000', f"START={chapter['start_frame']}",
                     f"END={chapter['end_frame']}", 'title=' + chapter['title']]
    (folder/'chapters.ffmeta').write_bytes(('\n'.join(metadata)+'\n').encode('utf-8'))
    put_json(project/('plan-'+key+'.json'), plan_dict)
    manifest = {'schema_version': 1, 'source_sha256': plan.source_sha256, 'plan_sha256': digest(plan_dict),
                'input_kind': 'script', 'duration_seconds': 2*length/24000, 'frames': 2*length,
                'run_key': key, 'chapters': chapters, 'encoded_peak_guard': {'gain_db': 0}}
    put_json(folder/'complete.json', manifest)
    result = {**copy.deepcopy(manifest), 'output': str(folder/'master.mp3'), 'manifest': str(folder/'complete.json')}
    return plan, result, manifest, folder


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('edited', [False, True])
@pytest.mark.parametrize('length', [1, 12000, 16385])
def test_exact_requested_plan(tmp_path, languages, edited, length):
    plan, result, _, _ = fixture(tmp_path, languages, edited=edited, length=length)
    probe.verify_plan_receipt(result, tmp_path, plan, digest=digest)


FAULTS = ('wrong-source', 'wrong-plan', 'wrong-input-kind', 'wrong-duration', 'bool-schema',
          'saved-plan-mutation', 'saved-plan-missing', 'wrong-chapter-id', 'wrong-title',
          'wrong-timebase', 'wrong-start', 'wrong-end', 'extra-chapter', 'empty-metadata',
          'metadata-crlf', 'wrong-output', 'wrong-manifest', 'wrong-run-key', 'wrong-attenuation')


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('edited', [False, True])
@pytest.mark.parametrize('fault', FAULTS)
def test_reject_wrong_requested_plan(tmp_path, languages, edited, fault):
    plan, result, manifest, folder = fixture(tmp_path, languages, edited=edited)
    path = folder/'chapters.ffmeta'
    metadata = path.read_bytes()
    field_changes = {'wrong-source': ('source_sha256', 'e'*64), 'wrong-plan': ('plan_sha256', 'f'*64),
        'wrong-input-kind': ('input_kind', 'narration'), 'wrong-duration': ('duration_seconds', 42),
        'bool-schema': ('schema_version', True)}
    if fault in field_changes:
        key, value = field_changes[fault]
        result[key] = manifest[key] = value
    elif fault == 'saved-plan-mutation':
        changed = plan.to_dict(); changed['scenes'][1]['events'][0]['language'] = 'fr'
        put_json(tmp_path/('plan-'+result['run_key']+'.json'), changed)
    elif fault == 'saved-plan-missing':
        (tmp_path/('plan-'+result['run_key']+'.json')).unlink()
    elif fault == 'wrong-chapter-id':
        result['chapters'][0]['id'] = manifest['chapters'][0]['id'] = 'other-id'
    elif fault == 'wrong-title': path.write_bytes(metadata.replace(b'title=Local OmniVoice acceptance', b'title=Other'))
    elif fault == 'wrong-timebase': path.write_bytes(metadata.replace(b'TIMEBASE=1/24000', b'TIMEBASE=1/48000'))
    elif fault == 'wrong-start': path.write_bytes(metadata.replace(b'START=0', b'START=42'))
    elif fault == 'wrong-end': path.write_bytes(metadata.replace(b'END=12000', b'END=11999'))
    elif fault == 'extra-chapter': path.write_bytes(metadata+metadata[metadata.index(b'[CHAPTER]'):])
    elif fault == 'empty-metadata': path.write_bytes(b';FFMETADATA1\n')
    elif fault == 'metadata-crlf': path.write_bytes(metadata.replace(b'\n', b'\r\n'))
    elif fault == 'wrong-output': result['output'] = str(tmp_path/'master.mp3')
    elif fault == 'wrong-manifest': result['manifest'] = str(tmp_path/'complete.json')
    elif fault == 'wrong-run-key': result['run_key'] = '../other'
    elif fault == 'wrong-attenuation': result['encoded_peak_guard']['gain_db'] = -3
    put_json(folder/'complete.json', manifest)
    with pytest.raises(ValueError):
        probe.verify_plan_receipt(result, tmp_path, plan, digest=digest)


@pytest.mark.parametrize('name', ['complete.json', 'chapters.ffmeta', 'plan'])
def test_redirected_receipt(tmp_path, name):
    plan, result, _, folder = fixture(tmp_path, ('uk', 'ja'))
    path = (tmp_path/('plan-'+result['run_key']+'.json')) if name == 'plan' else folder/name
    other = tmp_path/'redirect-target'
    path.rename(other)
    try:
        path.symlink_to(other)
    except OSError:
        pytest.skip('Symlink privilege unavailable.')
    with pytest.raises(ValueError):
        probe.verify_plan_receipt(result, tmp_path, plan, digest=digest)


def encode(folder, ffmpeg, *, frames, rate=24000, channels=2, silent=False):
    source = folder/'source.wav'
    with wave.open(str(source), 'wb') as audio:
        audio.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        raw = b''.join(struct.pack('<h', 0 if silent else round(4000*math.sin(2*math.pi*220*i/rate)))*channels
                       for i in range(frames))
        audio.writeframes(raw)
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(source), str(folder/'master.mp3')],
                   check=True, timeout=30, capture_output=True)
    return source


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='FFmpeg executable unavailable')
@pytest.mark.parametrize('frames', [576, 1152, 12000, 24001, 48000])
@pytest.mark.parametrize('fault', [None, 'shorter', 'longer', 'mono', 'wrong-rate', 'silent'])
def test_real_listening_copy(tmp_path, frames, fault):
    ffmpeg = shutil.which('ffmpeg')
    folder = tmp_path/'render'; folder.mkdir()
    actual = frames-1 if fault == 'shorter' else frames+1 if fault == 'longer' else frames
    source = encode(folder, ffmpeg, frames=actual, rate=48000 if fault == 'wrong-rate' else 24000,
                    channels=1 if fault == 'mono' else 2, silent=fault == 'silent')
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    put_json(folder/'timeline.json', {'lines': [{'start_frame': 0, 'end_frame': frames}]})
    if fault is None:
        shutil.copyfile(source, folder/'master.wav')
    result = {'frames': frames, 'output': str(folder/'master.mp3'), 'encoded_peak_guard': {'gain_db': 0}}
    if fault is None:
        probe.verify_listening_copy(result, ffmpeg, tmp_path)
    else:
        with pytest.raises(ValueError):
            probe.verify_listening_copy(result, ffmpeg, tmp_path)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert not list(tmp_path.glob('.res01-decode-*'))
