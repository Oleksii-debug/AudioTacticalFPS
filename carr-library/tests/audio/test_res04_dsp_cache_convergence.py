"""DSP upgrades revisit old cache identities without resynthesizing unchanged speech.

The legacy runs use the current real renderer and FFmpeg with historical cache
identities only. They are cache-upgrade fixtures, not a reconstruction of old DSP.
"""
from array import array
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio, mastering, production


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Native FFmpeg required')
    return Path(value)


class SpeechFixture:
    def __init__(self, *, short_first=False):
        self.calls = []
        self.short_first = short_first

    def cache_identity(self, voice):
        return {'fixture': 'dsp-convergence-pcm-v1', 'voice': voice,
                'short_first': self.short_first}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        frames = 17 if self.short_first and text == 'Affected.' else 1600
        amplitude = 5000 if text == 'Affected.' else 3000
        values = array('h', (amplitude if index % 8 < 4 else -amplitude
                             for index in range(frames)))
        if sys.byteorder != 'little':
            values.byteswap()
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
            stream.writeframes(values.tobytes())
        return output


def observe_processing(monkeypatch):
    calls = []
    actual = audio.process_voice

    def process(source, output, **kwargs):
        calls.append((audio.wav_info(source).frames,
                      tuple(effect.kind for effect in kwargs.get('effects', ()) if effect.enabled)))
        return actual(source, output, **kwargs)

    monkeypatch.setattr(audio, 'process_voice', process)
    return calls


def identity(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def test_denoise_upgrade_reprocesses_only_affected_voice_and_retains_raw_speech(
        tmp_path, binary, monkeypatch):
    plan = production.parse_script(
        '[output sample_rate=8000 stems=false]\n'
        '[role A voice=local:fixture]\n[role B voice=local:fixture]\n'
        '[effect A denoise reduction_db=.01 floor_db=-80]\n'
        'A: Affected.\nB: Unchanged.')
    engine = SpeechFixture()
    processed = observe_processing(monkeypatch)
    current_identity = audio.denoise_cache_identity
    monkeypatch.setattr(audio, 'denoise_cache_identity', lambda effects: {})
    first = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    first_hash = identity(first['output'])
    assert engine.calls == ['Affected.', 'Unchanged.'] and len(processed) == 2

    monkeypatch.setattr(audio, 'denoise_cache_identity', current_identity)
    processed.clear()
    second = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert second['run_key'] != first['run_key']
    assert engine.calls == ['Affected.', 'Unchanged.']
    assert processed == [(1600, ('denoise',))]
    assert identity(first['output']) == first_hash == identity(second['output'])

    processed.clear()
    third = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert third['run_key'] == second['run_key'] and not processed
    assert len(engine.calls) == 2


def test_short_resample_upgrade_reuses_unaffected_processed_voice(tmp_path, binary, monkeypatch):
    plan = production.parse_script(
        '[output sample_rate=16000 stems=false]\n'
        '[role A voice=local:fixture]\n[role B voice=local:fixture]\n'
        'A: Affected.\nB: Unchanged.')
    engine = SpeechFixture(short_first=True)
    processed = observe_processing(monkeypatch)
    current_identity = audio.short_voice_resample_cache_identity
    current_revision = audio.SHORT_VOICE_RESAMPLE_REVISION
    monkeypatch.setattr(audio, 'short_voice_resample_cache_identity', lambda *args: {})
    monkeypatch.setattr(audio, 'SHORT_VOICE_RESAMPLE_REVISION', 0)
    first = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    first_hash = identity(first['output'])
    assert engine.calls == ['Affected.', 'Unchanged.'] and len(processed) == 2

    monkeypatch.setattr(audio, 'short_voice_resample_cache_identity', current_identity)
    monkeypatch.setattr(audio, 'SHORT_VOICE_RESAMPLE_REVISION', current_revision)
    processed.clear()
    second = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert second['run_key'] != first['run_key']
    assert engine.calls == ['Affected.', 'Unchanged.']
    assert processed == [(17, ())]
    assert identity(first['output']) == first_hash == identity(second['output'])
    assert second['frames'] == 3234

    processed.clear()
    third = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert third['run_key'] == second['run_key'] and not processed
    assert len(engine.calls) == 2


def test_master_upgrade_recomputes_mix_without_reprocessing_speech(tmp_path, binary, monkeypatch):
    plan = production.parse_script(
        '[output sample_rate=8000 stems=false]\n[master mix=.5]\n'
        '[master-effect denoise reduction_db=.01 floor_db=-80]\n'
        'Affected.\nUnchanged.', voice='local:fixture')
    engine = SpeechFixture()
    processed = observe_processing(monkeypatch)
    master_calls = []
    actual = mastering.process_master

    def process(*args, **kwargs):
        master_calls.append(True)
        return actual(*args, **kwargs)

    monkeypatch.setattr(mastering, 'process_master', process)
    current_revision = mastering.MASTER_REVISION
    assert current_revision > 3
    monkeypatch.setattr(mastering, 'MASTER_REVISION', 3)
    first = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    first_hash = identity(first['output'])
    assert len(processed) == len(engine.calls) == 2 and len(master_calls) == 1

    monkeypatch.setattr(mastering, 'MASTER_REVISION', current_revision)
    processed.clear()
    second = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert second['run_key'] != first['run_key'] and not processed
    assert len(engine.calls) == len(master_calls) == 2
    assert second['master_processing']['revision'] == current_revision
    assert identity(first['output']) == first_hash == identity(second['output'])

    third = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert third['run_key'] == second['run_key'] and not processed
    assert len(engine.calls) == len(master_calls) == 2
