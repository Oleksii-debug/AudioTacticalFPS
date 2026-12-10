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


@pytest.mark.parametrize('channels', [0, 3, -1, True, False, 1.0, '1', None])
def test_role_stem_channels_are_strict_and_do_not_change_pan(channels):
    from carr_library.audio.models import Role
    with pytest.raises(ValueError, match='one or two channels'):
        Role('Guest', pan=-1, stem_channels=channels)


def test_stem_channel_edit_and_saved_plan_preserve_other_role_settings(tmp_path):
    from dataclasses import replace
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.production import (load_plan, replace_role_stem_channels,
                                               replace_role_voice, save_plan)
    source = ("[role 'Гість театру' pan=left voice=local:one]\r\n"
              "[role 'Гість театру' rate=-2 volume=0.8 language=uk]\r\n"
              "[effect 'Гість театру' gain gain_db=-2]\r\n"
              "Гість театру: Точний текст.\r\nNarrator: Reply.")
    initial = parse_script(source)
    assert all('stem_channels' not in role for role in initial.to_dict()['roles'])
    changed = replace_role_stem_channels(source, 'Гість театру', 1)
    plan = parse_script(changed)
    guest = next(role for role in plan.roles if role.name == 'Гість театру')
    original = next(role for role in initial.roles if role.name == guest.name)
    assert replace(guest, stem_channels=2) == original
    assert plan.scenes == initial.scenes and plan.schema_version == initial.schema_version
    assert changed.count('[role ') == source.count('[role ')
    assert '\r\nГість театру: Точний текст.\r\nNarrator: Reply.' in changed
    assert replace_role_stem_channels(changed, guest.name, 1) == changed
    assert ProductionPlan.from_dict(plan.to_dict()) == plan
    saved = tmp_path / 'production.json'
    save_plan(plan, saved)
    assert load_plan(saved) == plan
    voiced = parse_script(replace_role_voice(changed, guest.name, 'local:other', 'uk-UA'))
    assert next(role for role in voiced.roles if role.name == guest.name).stem_channels == 1
    implicit = '[take saved.wav]\r\n[delivery profile=question]\r\nGuest: Exact question?'
    revised = replace_role_stem_channels(implicit, 'Guest', 1)
    assert revised.startswith('[role Guest stem_channels=1]\r\n[take saved.wav]')
    assert parse_script(revised).scenes == parse_script(implicit).scenes
    for setting in ('0', '3', 'true', '1.0', 'mono'):
        with pytest.raises(ValueError):
            parse_script(f'[role Guest stem_channels={setting}]\nGuest: Text.')


@pytest.mark.parametrize('rate,frames', [(8000, 1), (44100, 17), (96000, 4099)])
def test_real_mono_matrix_exact_frames_peak_and_phase(tmp_path, rate, frames):
    import struct
    from carr_library.audio import ffmpeg as audio
    pairs = ((32766, 32766), (-32768, -32768), (12000, 0), (0, -16000),
             (24000, -24000), (-2000, 6000))
    values = tuple(pairs[index % len(pairs)] for index in range(frames))
    source, output = tmp_path / 'stereo.wav', tmp_path / 'mono.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<hh', *pair) for pair in values))
    before = source.read_bytes()
    audio.downmix_stereo(source, output, ffmpeg=_ffmpeg())
    info = audio.wav_info(output)
    assert (info.frames, info.rate, info.channels) == (frames, rate, 1)
    with wave.open(str(output), 'rb') as stream:
        actual = tuple(value[0] for value in struct.iter_unpack('<h', stream.readframes(frames)))
    expected = tuple((left + right) // 2 for left, right in values)
    assert actual == expected
    assert max(map(abs, actual)) <= max(abs(value) for pair in values for value in pair)
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        audio.downmix_stereo(source, output, ffmpeg=_ffmpeg())
    assert output.read_bytes()[:4] == b'RIFF'


@pytest.mark.parametrize('master', [False, True])
def test_mono_stem_route_reuses_speech_and_leaves_master_and_auxiliary_stereo(tmp_path, master):
    import hashlib
    import json
    from carr_library.audio import production
    from carr_library.audio.ffmpeg import wav_info
    engine = ToneEngine()
    assets = tmp_path / 'assets'
    assets.mkdir()
    _tone(assets / 'reaction.wav', 700)
    script = ('[output sample_rate=8000 stems=true]\n' + ('[master mix=0]\n' if master else '') +
              '[role "Sound effects" voice=local:one pan=left]\n'
              '[role "Music (dry)" stem_channels=1]\n'
              '[role Guest voice=local:two pan=right]\n'
              '# First\nSound effects: Question?\n[sound reaction.wav]\n'
              '# Second\n[music mood=calm gain=0.1 seed=7]\nGuest: Answer.')
    # The unused mono role named Music (dry) must not change the auxiliary music.
    plan = parse_script(script)
    ffmpeg = _ffmpeg()
    stereo = render_project(plan, tmp_path, engine=engine, ffmpeg=ffmpeg)
    stereo_master = Path(stereo['output']).read_bytes()
    stereo_stems = {name: path.read_bytes() for name, path in _stems(stereo).items()}
    revised = production.replace_role_stem_channels(script, 'Sound effects', 1)
    mono_plan = parse_script(revised)
    mono = render_project(mono_plan, tmp_path, engine=engine, ffmpeg=ffmpeg)
    assert mono['run_key'] != stereo['run_key']
    assert engine.calls == ['Question?', 'Answer.']
    assert Path(mono['output']).read_bytes() == stereo_master
    stems = _stems(mono)
    role_label = 'Sound effects' + (' (pre-master)' if master else '')
    assert set(stems) == set(stereo_stems)
    for label, path in stems.items():
        info = wav_info(path)
        assert (info.frames, info.rate, info.channels) == (
            mono['frames'], mono['sample_rate'], 1 if label == role_label else 2)
        if label != role_label:
            assert path.read_bytes() == stereo_stems[label]
    first_end = mono['chapters'][0]['end_frame']
    assert any(_samples(stems[role_label], 0, first_end))
    assert not any(_samples(stems[role_label], first_end, mono['frames']))
    repeated = render_project(mono_plan, tmp_path, engine=engine, ffmpeg=ffmpeg)
    assert repeated['run_key'] == mono['run_key'] and engine.calls == ['Question?', 'Answer.']
    assert Path(repeated['output']).read_bytes() == stereo_master
    # Re-sealing a stereo replacement cannot authorize the wrong mono geometry.
    filename = next(name for name, label in mono['stem_labels'].items() if label == role_label)
    bad = Path(mono['output']).parent / filename
    bad.write_bytes(stereo_stems[role_label])
    receipt_path = Path(mono['manifest'])
    receipt = json.loads(receipt_path.read_text())
    for record in receipt['files']:
        if record['name'] == filename:
            record.update(size=bad.stat().st_size, sha256=hashlib.sha256(bad.read_bytes()).hexdigest())
    receipt['stem_channels'][filename] = 2
    receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
    assert not production._completed_stem_geometry_matches(
        bad.parent, receipt, plan.sample_rate, plan=mono_plan, cancelled=lambda: False)
    assert production._verified_output(
        bad.parent, mono['run_key'], lambda: False, plan=mono_plan) is None


@pytest.mark.parametrize('fault', ['cancel', 'source-change', 'wrong-geometry'])
def test_mono_route_refuses_post_child_changes_before_publication(tmp_path, monkeypatch, fault):
    from carr_library.audio import ffmpeg as audio
    from carr_library.audio.jobs import RenderCancelled
    source, output = tmp_path / 'input.wav', tmp_path / 'output.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((2, 2, 8000, 17, 'NONE', 'not compressed'))
        stream.writeframes(b'\x08\x00\x04\x00' * 17)
    original = audio.run_ffmpeg
    before_source = source.read_bytes()
    stopped = False

    def native_then_fault(binary, arguments, **options):
        nonlocal stopped
        original(binary, arguments, **options)
        if fault == 'cancel':
            stopped = True
        elif fault == 'source-change':
            with source.open('r+b') as handle:
                handle.seek(-2, 2)
                handle.write(b'\x07\x00')
        else:
            with wave.open(str(arguments[-1]), 'wb') as stream:
                stream.setparams((2, 2, 8000, 17, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00' * 68)

    monkeypatch.setattr(audio, 'run_ffmpeg', native_then_fault)
    expected = (RenderCancelled if fault == 'cancel' else
                PermissionError if fault == 'source-change' and os.name == 'nt' else
                (RuntimeError, ValueError))
    with pytest.raises(expected) as raised:
        audio.downmix_stereo(source, output, ffmpeg=_ffmpeg(), cancelled=lambda: stopped)
    if fault == 'source-change' and os.name == 'nt':
        assert raised.value.errno == 13
        assert getattr(raised.value, 'winerror', None) in (None, 32)
        assert source.read_bytes() == before_source
    assert not output.exists()
    assert not list(tmp_path.glob('.route-*'))
