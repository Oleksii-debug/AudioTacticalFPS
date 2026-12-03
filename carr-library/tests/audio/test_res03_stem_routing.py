"""Dialogue stems must not share identities with built-in music and sound tracks."""
from array import array
from pathlib import Path
import math
import os
import shutil
import sys
import wave

import pytest

from carr_library.audio.production import _auxiliary_stem_labels, parse_script, render_project


@pytest.mark.parametrize('roles,expected', [
    (['Alice'], ('Sound effects', 'Music (dry)')),
    (['Sound effects'], ('Auxiliary / Sound effects', 'Music (dry)')),
    (['Music (dry)'], ('Sound effects', 'Auxiliary / Music (dry)')),
    (['Sound effects', 'Auxiliary / Sound effects', 'Music (dry)', 'Auxiliary / Music (dry)'],
     ('Auxiliary / Auxiliary / Sound effects', 'Auxiliary / Auxiliary / Music (dry)')),
])
def test_auxiliary_labels(roles, expected):
    assert _auxiliary_stem_labels(roles) == expected
    assert _auxiliary_stem_labels(list(reversed(roles))) == expected
    assert not set(roles).intersection(expected)


class ToneEngine:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'res03-stem-routing-tone-v1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        _tone(output, 330 + sum(map(ord, text)) % 200)
        return output


def _tone(path, frequency):
    samples = array('h', (int(3000 * math.sin(i * 2 * math.pi * frequency / 8000)) for i in range(1600)))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 1600, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())


def _samples(path, first, end):
    with wave.open(str(path), 'rb') as stream:
        assert stream.getsampwidth() == 2
        stream.setpos(first)
        samples = array('h', stream.readframes(end - first))
        if sys.byteorder != 'little':
            samples.byteswap()
        assert len(samples) == (end - first) * stream.getnchannels()
        return samples


def _ffmpeg():
    path = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    if not path.is_file():
        pytest.skip('FFmpeg unavailable')
    return path


def _stems(result):
    directory = Path(result['output']).parent
    return {label: directory / name for name, label in result['stem_labels'].items()}


def test_sound_named_role_without_sound_events_is_exported(tmp_path):
    engine = ToneEngine()
    plan = parse_script('[output sample_rate=8000 stems=true]\nSound effects: Dialogue.')
    result = render_project(plan, tmp_path, engine=engine, ffmpeg=_ffmpeg())
    stems = _stems(result)
    assert set(stems) == {'Sound effects'}
    assert any(_samples(stems['Sound effects'], 0, result['frames']))
    assert engine.calls == ['Dialogue.']


def test_colliding_roles_sound_and_music_remain_separate_across_chapters(tmp_path):
    assets = tmp_path / 'assets'
    assets.mkdir()
    _tone(assets / 'reaction.wav', 700)
    engine = ToneEngine()
    script = ('[output sample_rate=8000 stems=true]\n'
              '[role "Sound effects" voice=local:one]\n'
              '[role "Music (dry)" voice=local:two]\n'
              '# First\nSound effects: Question?\n[sound reaction.wav]\n'
              '# Second\n[music mood=calm gain=0.15 seed=7]\nMusic (dry): Answer.')
    plan = parse_script(script)
    ffmpeg = _ffmpeg()
    result = render_project(plan, tmp_path, engine=engine, ffmpeg=ffmpeg)
    stems = _stems(result)
    assert set(stems) == {'Sound effects', 'Music (dry)', 'Auxiliary / Sound effects', 'Auxiliary / Music (dry)'}
    first, second = result['chapters']
    split, end = first['end_frame'], second['end_frame']
    assert second['start_frame'] == split
    assert end == result['frames']
    for name in ('Sound effects', 'Auxiliary / Sound effects'):
        assert any(_samples(stems[name], 0, split))
        assert not any(_samples(stems[name], split, end))
    for name in ('Music (dry)', 'Auxiliary / Music (dry)'):
        assert not any(_samples(stems[name], 0, split))
        assert any(_samples(stems[name], split, end))
    assert _samples(stems['Sound effects'], 0, split) != _samples(stems['Auxiliary / Sound effects'], 0, split)
    assert engine.calls == ['Question?', 'Answer.']
    before = {name: path.read_bytes() for name, path in stems.items()}
    repeated = render_project(plan, tmp_path, engine=engine, ffmpeg=ffmpeg)
    assert repeated['run_key'] == result['run_key']
    assert engine.calls == ['Question?', 'Answer.']
    assert {name: path.read_bytes() for name, path in _stems(repeated).items()} == before
