"""Independent per-role mono/stereo export with real local FFmpeg."""
from array import array
import hashlib
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio, production
from carr_library.audio.models import ProductionPlan, Role
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.ui.studio_labels import SCRIPT_HELP


class SyntheticVoice:
    def __init__(self, rate):
        self.rate = rate
        self.calls = 0

    def cache_identity(self, voice):
        return {'fixture': 'role-layout-v1', 'voice': voice, 'rate': self.rate}

    def synthesize(self, text, output, **kwargs):
        self.calls += 1
        frequency = 220 if 'first' in text else 440
        samples = array('h', (round(4000 * math.sin(2 * math.pi * frequency * i / self.rate))
                              for i in range(self.rate // 8)))
        if sys.byteorder != 'little':
            samples.byteswap()
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, self.rate, 0, 'NONE', 'PCM'))
            stream.writeframes(samples.tobytes())
        return output


def pcm(path):
    info = audio.wav_info(path)
    samples = array('h')
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        samples.frombytes(stream.read(info.data_size))
    if sys.byteorder != 'little':
        samples.byteswap()
    return info, samples


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_default_and_roundtrip():
    plan = production.parse_script('Narrator: first.')
    assert 'stem_layout' not in plan.to_dict()['roles'][0]
    assert ProductionPlan.from_dict(plan.to_dict()) == plan
    explicit = production.parse_script('[role Narrator stem_layout=mono]\nNarrator: first.')
    assert explicit.roles[0].stem_layout == 'mono'
    assert explicit.to_dict()['roles'][0]['stem_layout'] == 'mono'
    assert ProductionPlan.from_dict(explicit.to_dict()) == explicit
    assert 'stem_layout=mono' in SCRIPT_HELP


@pytest.mark.parametrize('bad', ['left', 'MONO', 1, True, None, [], {}])
def test_invalid_layout(bad):
    with pytest.raises(ValueError):
        Role('Narrator', stem_layout=bad)
    with pytest.raises(ValueError):
        Role.from_dict({'name': 'Narrator', 'stem_layout': bad})


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('pan', ['left', 'center', 'right'])
def test_layout_preserves_master_and_isolated_frames(tmp_path, rate, pan):
    executable = resolve_ffmpeg()
    assert executable, 'This qualification requires actual local FFmpeg'
    engine = SyntheticVoice(rate)
    script = '\n'.join([
        f'[output format=wav sample_rate={rate} stems=true]',
        f'[role Alice pan={pan} stem_layout=stereo]',
        '[role Bob pan=right stem_layout=stereo]',
        '# First', 'Alice: first.', '[pause 0.125]', 'Bob: second.',
        '# Second', 'Bob: second.', '[pause 0.125]', 'Alice: first.',
    ])
    baseline = production.parse_script(script)
    mixed = production.parse_script(script.replace(
        f'Alice pan={pan} stem_layout=stereo', f'Alice pan={pan} stem_layout=mono'))
    root = tmp_path / 'project'
    first = production.render_project(baseline, root, engine=engine, ffmpeg=executable)
    second = production.render_project(mixed, root, engine=engine, ffmpeg=executable)
    assert first['run_key'] != second['run_key']
    assert sha(first['output']) == sha(second['output'])
    old = Path(first['output']).parent
    new = Path(second['output']).parent
    alice = next(name for name, label in second['stem_labels'].items() if label == 'Alice')
    bob = next(name for name, label in second['stem_labels'].items() if label == 'Bob')
    assert second['stem_channels'] == {alice: 1, bob: 2}
    stereo_info, stereo = pcm(old / alice)
    mono_info, mono = pcm(new / alice)
    assert (mono_info.rate, mono_info.frames, mono_info.channels) == (rate, second['frames'], 1)
    assert stereo_info.frames == mono_info.frames
    assert len(stereo) == len(mono) * 2
    assert max(abs(2 * x - (l + r)) for x, l, r in zip(mono, stereo[::2], stereo[1::2])) <= 2
    assert any(mono)
    assert sha(old / bob) == sha(new / bob)
    assert production._stem_inventory_matches(mixed, second, lambda: False)
    assert production._completed_stem_geometry_matches(new, second, rate, cancelled=lambda: False)
    for forged in ({alice: 2, bob: 2}, {alice: True, bob: 2}, {alice: 1},
                   {alice: 1, bob: 2, 'extra.wav': 2}):
        assert not production._stem_inventory_matches(mixed, dict(second, stem_channels=forged), lambda: False)
    without = dict(second)
    del without['stem_channels']
    assert not production._stem_inventory_matches(mixed, without, lambda: False)
    calls = engine.calls
    repeat = production.render_project(mixed, root, engine=engine, ffmpeg=executable)
    assert repeat['run_key'] == second['run_key'] and engine.calls == calls
    assert sha(repeat['output']) == sha(second['output'])
