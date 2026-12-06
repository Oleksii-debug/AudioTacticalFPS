from copy import deepcopy
from pathlib import Path
import sys
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from res06_creative_handoff import ASSET
from res06_staged_render import (approved_binding, file_hash, synthetic_clip,
                                 validate_bound_scene, verify_render)
from test_res06_creative_handoff import UK, EN, fixture


def test_fixture_pcm(tmp_path):
    first, second = tmp_path / 'a.wav', tmp_path / 'b.wav'
    assert synthetic_clip(first) == synthetic_clip(second) == file_hash(first)
    with wave.open(str(first), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 24000, 9600)
        assert any(stream.readframes(9600))
    with pytest.raises(FileExistsError):
        synthetic_clip(first)


def test_binding_preserves_other_text():
    script = f'Guide: Початок?\r\n[clip "{ASSET}" duration=0.2]\r\nGuest: End.\n'
    key = 'a' * 64
    assert approved_binding(script, key + '.wav', key) == script.replace(ASSET, key + '.wav')


@pytest.mark.parametrize('script,name,key', [
    ('missing', 'a'*64+'.wav', 'a'*64), (ASSET*2, 'a'*64+'.wav', 'a'*64),
    (ASSET, '../'+'a'*64+'.wav', 'a'*64), (ASSET, 'x.wav', 'x'),
    (ASSET, 'g'*64+'.wav', 'g'*64), (ASSET, 'b'*64+'.wav', 'a'*64),
])
def test_reject_binding(script, name, key):
    with pytest.raises(ValueError):
        approved_binding(script, name, key)


def bound():
    data = fixture()
    name = 'a'*64+'.wav'
    data['scenes'][0]['clips'][0]['asset'] = name
    return data, name


def test_bound_oracle_does_not_mutate():
    data, name = bound()
    before = deepcopy(data)
    validate_bound_scene(data, UK, EN, name, ('Що сховано в оранжереї?', 'A rare orchid survived.'))
    assert data == before


@pytest.mark.parametrize('change', ['asset', 'duration', 'dialogue', 'clip_count'])
def test_bound_oracle_rejects_changes(change):
    data, name = bound()
    scene = data['scenes'][0]
    if change == 'asset':
        scene['clips'][0]['asset'] = ASSET
    elif change == 'duration':
        scene['clips'][0]['duration'] = 0.3
    elif change == 'dialogue':
        scene['events'][2]['text'] = 'Different answer.'
    else:
        scene['clips'].append(deepcopy(scene['clips'][0]))
    with pytest.raises(ValueError):
        validate_bound_scene(data, UK, EN, name, ('Що сховано в оранжереї?', 'A rare orchid survived.'))


def receipt(tmp_path):
    names = ['master.wav', *[f'stem-{i:03d}.wav' for i in range(1, 5)], 'timeline.json', 'subtitles.srt']
    records = []
    for name in names:
        path = tmp_path / name
        if name.endswith('.wav'):
            _rewrite_pcm(path)
        else:
            path.write_bytes(b'fixture')
        records.append(dict(name=name, size=path.stat().st_size, sha256=file_hash(path)))
    return dict(status='complete', source_sha256='source', plan_sha256='plan', sample_rate=24000,
                output=str(tmp_path / names[0]), frames=9600, stem_names=names[1:5],
                stem_labels=dict(zip(names[1:5], ('Guide', 'Guest', 'Music (dry)', 'Clip track: ambience'))),
                files=records, measurements={'clipped': False})


def test_verified_receipt(tmp_path):
    result = receipt(tmp_path)
    assert len(verify_render(result, 'source', 'plan')) == 5


@pytest.mark.parametrize('change', ['hash', 'size', 'missing', 'duplicate', 'rate', 'frames', 'labels', 'clipped', 'plan', 'source'])
def test_reject_receipt(tmp_path, change):
    result = receipt(tmp_path)
    if change == 'hash':
        result['files'][0]['sha256'] = 'wrong'
    elif change == 'size':
        result['files'][0]['size'] = 1
    elif change == 'missing':
        (tmp_path / 'subtitles.srt').unlink()
    elif change == 'duplicate':
        result['files'].append(result['files'][0])
    elif change == 'rate':
        result['sample_rate'] = 48000
    elif change == 'frames':
        result['frames'] = 8000
    elif change == 'labels':
        result['stem_labels']['stem-001.wav'] = 'Wrong role'
    elif change == 'clipped':
        result['measurements']['clipped'] = True
    elif change == 'plan':
        result['plan_sha256'] = 'wrong'
    else:
        result['source_sha256'] = 'wrong'
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')


@pytest.mark.parametrize('change', ['duplicate_stem', 'master_as_stem', 'unrelated_label_keys',
                                    'nonwave_stem', 'nonwave_stem_with_matching_label',
                                    'missing_label', 'extra_label', 'wrong_label_container'])
def test_reject_inconsistent_stem_identity(tmp_path, change):
    result = receipt(tmp_path)
    names = result['stem_names']
    labels = result['stem_labels']
    if change == 'duplicate_stem':
        names[-1] = names[0]
    elif change == 'master_as_stem':
        labels['master.wav'] = labels.pop(names[-1])
        names[-1] = 'master.wav'
    elif change == 'unrelated_label_keys':
        result['stem_labels'] = {f'unrelated-{i}.wav': value
                                 for i, value in enumerate(labels.values())}
    elif change in ('nonwave_stem', 'nonwave_stem_with_matching_label'):
        if change == 'nonwave_stem_with_matching_label':
            labels['timeline.json'] = labels.pop(names[-1])
        names[-1] = 'timeline.json'
    elif change == 'missing_label':
        labels.pop(names[-1])
    elif change == 'extra_label':
        labels['extra.wav'] = 'Guest'
    else:
        result['stem_labels'] = list(labels.values())
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')


def _rewrite_pcm(path, *, channels=2, width=2, sample=1000, truncated=False):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(int(sample).to_bytes(width, 'little', signed=True) * channels * 9600)
    if truncated:
        with path.open('r+b') as handle:
            handle.truncate(path.stat().st_size - 4)


def _refresh_record(result, path):
    record = next(record for record in result['files'] if record['name'] == path.name)
    record.update(size=path.stat().st_size, sha256=file_hash(path))


@pytest.mark.parametrize('name,change', [
    ('master.wav', 'mono'), ('stem-001.wav', 'mono'),
    ('master.wav', 'width'), ('stem-002.wav', 'width'),
    ('master.wav', 'truncated'), ('stem-003.wav', 'truncated'),
    ('master.wav', 'silent'), ('stem-004.wav', 'silent'),
    ('master.wav', 'positive_clip'), ('master.wav', 'negative_clip'),
])
def test_reject_invalid_pcm_even_with_matching_hash(tmp_path, name, change):
    result = receipt(tmp_path)
    # All other files genuinely satisfy the stereo signed-16-bit contract.
    for wav in tmp_path.glob('*.wav'):
        _rewrite_pcm(wav)
        _refresh_record(result, wav)
    path = tmp_path / name
    _rewrite_pcm(path, channels=1 if change == 'mono' else 2,
                 width=3 if change == 'width' else 2,
                 sample={'silent': 0, 'positive_clip': 32767, 'negative_clip': -32768}.get(change, 1000),
                 truncated=change == 'truncated')
    _refresh_record(result, path)
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')
