"""A complete render must retain every track requested by its typed plan."""
import hashlib
import json
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import _verified_output, parse_script


def _write_pcm(path, frames):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(2)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b'\x00\x00\x01\x00' * frames)


def _receipt(root, plan, count, *, labels=True):
    frames = len(plan.scenes) * 80
    names = ['master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta']
    names += [f'chapter-{n:06d}.wav' for n in range(1, len(plan.scenes) + 1)]
    stems = [f'stem-{n:03d}.wav' for n in range(1, count + 1)]
    names += stems
    records = []
    for name in names:
        path = root / name
        if path.suffix == '.wav':
            _write_pcm(path, 80 if name.startswith('chapter-') else frames)
        else:
            path.write_text('fixture', encoding='utf-8')
        records.append(dict(name=name, size=path.stat().st_size,
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    result = dict(schema_version=1, status='complete', run_key='key',
                  output_name='master.wav', frames=frames, sample_rate=8000,
                  duration_seconds=frames/8000, stem_names=stems, files=records)
    if labels:
        result['stem_labels'] = {name: f'Label {i}' for i, name in enumerate(stems)}
    return result


def _write(root, result):
    (root / 'complete.json').write_text(json.dumps(result), encoding='utf-8')


def _verify(root, plan, cancelled=lambda: False):
    return _verified_output(root, 'key', cancelled, plan=plan)


SCENARIOS = [
    ('Narrator: One.', 1),
    ('Alice: One.\nBob: Two.', 2),
    ('# One\nAlice: One.\n# Two\nAlice: Two.', 1),
    ('[role Unused voice=sapi5:default]\nAlice: One.', 1),
    ('[take alternate.wav]\nAlice: One.\nBob: Two.', 2),
    ('Alice: One.\n[sound reaction.wav]', 2),
    ('[music mood=calm]\nAlice: One.', 2),
    ('[clip reaction.wav track=sfx]\nAlice: One.', 2),
    ('[clip rain.wav track=ambience]\n[clip rain2.wav track=ambience]\nAlice: One.', 2),
    ('# First\n[clip one.wav track=music]\nAlice: One.\n# Second\n[clip two.wav track=microphone]\nBob: Two.', 4),
    ('[music mood=calm]\nAlice: One.\n[sound reaction.wav]\n[clip reaction.wav track=sfx]', 4),
    ('[pause 0.1]', 0),
    ('[duration 1]\n[clip one.wav track=ambience]', 1),
]


def _plan(script, stems=True):
    return parse_script(f'[output format=wav sample_rate=8000 stems={str(stems).lower()}]\n'+script)


@pytest.mark.parametrize('script,count', SCENARIOS)
def test_correct_inventory(tmp_path, script, count):
    plan = _plan(script)
    result = _receipt(tmp_path, plan, count)
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) == result


@pytest.mark.parametrize('script,count', [x for x in SCENARIOS if x[1]])
def test_omitted_stem_and_record(tmp_path, script, count):
    plan = _plan(script)
    result = _receipt(tmp_path, plan, count-1)
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) is None


@pytest.mark.parametrize('script,count', SCENARIOS)
def test_fabricated_extra_stem(tmp_path, script, count):
    plan = _plan(script)
    result = _receipt(tmp_path, plan, count+1)
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) is None


@pytest.mark.parametrize('case', ['missing','extra','duplicate','empty','list','nonstring'])
def test_present_labels_must_be_one_to_one(tmp_path, case):
    plan = _plan('Alice: One.\nBob: Two.')
    result = _receipt(tmp_path, plan, 2)
    labels = result['stem_labels']
    if case == 'missing': labels.pop('stem-002.wav')
    if case == 'extra': labels['stem-003.wav'] = 'Extra'
    if case == 'duplicate': labels['stem-002.wav'] = labels['stem-001.wav']
    if case == 'empty': labels['stem-002.wav'] = ' '
    if case == 'list': result['stem_labels'] = []
    if case == 'nonstring': labels['stem-002.wav'] = 7
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) is None


def test_legacy_without_label_map(tmp_path):
    plan = _plan('Alice: One.')
    result = _receipt(tmp_path, plan, 1, labels=False)
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) == result


def test_stems_disabled(tmp_path):
    plan = _plan('Alice: One.\n[sound reaction.wav]', False)
    result = _receipt(tmp_path, plan, 0)
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) == result


def test_stems_disabled_rejects_stems(tmp_path):
    plan = _plan('Alice: One.\n[sound reaction.wav]', False)
    _write(tmp_path, _receipt(tmp_path, plan, 1))
    assert _verify(tmp_path, plan) is None


def test_cancellation_even_when_marker_absent(tmp_path):
    plan = _plan('Alice: One.')
    with pytest.raises(RenderCancelled):
        _verify(tmp_path, plan, lambda: True)


def test_cancellation_on_invalid_inventory(tmp_path):
    plan = _plan('Alice: One.\nBob: Two.')
    _write(tmp_path, _receipt(tmp_path, plan, 0))
    calls = 0
    def stop():
        nonlocal calls
        calls += 1
        return calls >= 4
    with pytest.raises(RenderCancelled):
        _verify(tmp_path, plan, stop)


def test_extra_record_not_declared_as_stem(tmp_path):
    plan = _plan('Alice: One.')
    result = _receipt(tmp_path, plan, 2)
    result['stem_names'].pop()
    result['stem_labels'].pop('stem-002.wav')
    _write(tmp_path, result)
    assert _verify(tmp_path, plan) is None
