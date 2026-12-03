"""Neutral timing controls must preserve the actual source PCM and cache identity."""
import math
import os
from pathlib import Path
import shutil
import struct
import wave

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.models import Effect
from carr_library.audio.production import parse_script, render_project


FFMPEG = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
native = pytest.mark.skipif(not FFMPEG.is_file(), reason='Requires native FFmpeg')
NEUTRAL = (
    Effect('tempo'),
    Effect('tempo', (('factor', 1),)),
    Effect('pitch'),
    Effect('pitch', (('semitones', 0),)),
)


def tone(path, rate, frames):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack(f'<{frames}h', *(
            round(8000 * math.cos(2 * math.pi * 437 * i / rate))
            for i in range(frames))))
    return path


def pcm(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        payload = stream.read(info.data_size)
    assert len(payload) == info.data_size
    return (info.frames, info.rate, info.channels, payload)


@pytest.mark.parametrize('effect', NEUTRAL)
def test_identity_controls_are_not_compiled(effect):
    assert audio.neutral_timing_effect(effect)
    assert audio.effect_filters((effect,)) == []


@pytest.mark.parametrize('effect', [
    Effect('tempo', (('factor', .75),)),
    Effect('tempo', (('factor', 1.25),)),
    Effect('pitch', (('semitones', -1),)),
    Effect('pitch', (('semitones', 1),)),
    Effect('gain'),
])
def test_nonidentity_controls_still_compile(effect):
    assert not audio.neutral_timing_effect(effect)
    assert audio.effect_filters((effect,))


def test_disabled_identity_is_not_a_new_render_revision():
    effect = Effect('tempo', (('factor', 1),), enabled=False)
    assert not audio.neutral_timing_effect(effect)
    assert audio.effect_filters((effect,)) == []


@native
@pytest.mark.parametrize('rate', [8000, 48000])
@pytest.mark.parametrize('frames', [1, 17, 63, 160, 511, 1600, 8000])
@pytest.mark.parametrize('effect', NEUTRAL)
def test_native_identity_preserves_all_frames_and_pcm(tmp_path, rate, frames, effect):
    source = tone(tmp_path / 'source.wav', rate, frames)
    original = source.read_bytes()
    dry = audio.process_voice(source, tmp_path / 'dry.wav', ffmpeg=FFMPEG,
                              sample_rate=rate)
    neutral = audio.process_voice(source, tmp_path / 'neutral.wav', ffmpeg=FFMPEG,
                                  sample_rate=rate, effects=(effect,))
    assert pcm(neutral) == pcm(dry)
    assert pcm(neutral)[:3] == (frames, rate, 2)
    assert source.read_bytes() == original


@native
def test_neutral_roles_reuse_dry_processing_and_reopen_completed_production(tmp_path, monkeypatch):
    class SyntheticEngine:
        calls = 0

        def cache_identity(self, voice):
            return {'synthetic': 'res04-neutral-timing', 'voice': voice}

        def synthesize(self, text, output, **kwargs):
            self.calls += 1
            return tone(output, 8000, 1600)

    engine = SyntheticEngine()
    process = audio.process_voice
    processed = []

    def spy(*args, **kwargs):
        processed.append(kwargs.get('effects', ()))
        return process(*args, **kwargs)

    monkeypatch.setattr(audio, 'process_voice', spy)
    dry_plan = parse_script('[output sample_rate=8000 stems=true]\nNarrator: Test.')
    neutral_plan = parse_script('[output sample_rate=8000 stems=true]\n'
                                '[effect Narrator tempo factor=1]\n'
                                '[effect Narrator pitch semitones=0]\nNarrator: Test.')
    first = render_project(dry_plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    second = render_project(neutral_plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    assert first['run_key'] != second['run_key']
    assert pcm(first['output']) == pcm(second['output'])
    assert pcm(second['output'])[:3] == (1600, 8000, 2)
    assert engine.calls == 1
    assert processed == [()]
    assert render_project(neutral_plan, tmp_path, engine=engine, ffmpeg=FFMPEG)['run_key'] == second['run_key']
    assert engine.calls == 1
    assert processed == [()]
