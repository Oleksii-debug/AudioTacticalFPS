"""Synthetic full production probe: independently measure PCM master and exported chapters."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio, production
from carr_library.audio.runtime import resolve_ffmpeg


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_pcm(path, rate, frames, amplitude, hz, channels=1, phase=0):
    values = array('h', (round(amplitude * math.sin(2 * math.pi * hz * i / rate + phase))
                         for i in range(frames) for _ in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


class SyntheticVoice:
    """Synthetic audio only; no model, voice profile or human recording."""
    def __init__(self, rate, hot):
        self.rate, self.hot = rate, hot
        self.calls = 0

    def cache_identity(self, voice):
        return {'fixture': 'res05-master-peak-v1', 'rate': self.rate,
                'hot': self.hot, 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls += 1
        return write_pcm(output, self.rate, 2 * self.rate,
                         32760 if self.hot else 7000,
                         self.rate / 4 if self.hot else 440,
                         phase=math.pi / 4 if self.hot else 0)


def payload(path):
    info = audio.wav_info(path)
    with path.open('rb') as stream:
        stream.seek(info.data_offset)
        data = stream.read(info.data_size)
    assert len(data) == info.frames * info.channels * 2
    return data


@pytest.mark.parametrize('rate', [24000, 48000, 96000])
@pytest.mark.parametrize('positioned,hot,stress_clip', [
    (False, False, False), (True, False, False),
    (False, True, False), (True, True, False),
    (True, False, True), (True, True, True),
])
def test_full_scene_master_peak_evidence(tmp_path, rate, positioned, hot, stress_clip):
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg, 'Real FFmpeg required for this qualification'
    ffmpeg = Path(ffmpeg).resolve()
    root = tmp_path / 'project'
    root.mkdir()
    assets = root / 'assets'
    assets.mkdir()
    imported = write_pcm(assets / 'reaction.wav', rate, rate // 2,
                         30000 if stress_clip else 2000,
                         rate / 4 if stress_clip else 850,
                         channels=2 if stress_clip else 1,
                         phase=math.pi / 4 if stress_clip else 0)
    original_hash = sha(imported)
    observations = []
    for mode in ('bypass', 'explicit'):
        script = [f'[output format=wav sample_rate={rate} stems=true]']
        if mode == 'explicit':
            script += ['[master mix=1]', '[master-effect loudness target_lufs=-18 peak_db=-1]']
        script += ['# Chapter one', '[music engine=procedural mood=calm tempo=90 gain=0.15 seed=7]']
        if stress_clip:
            script += ['[clip reaction.wav id=stress-a track=sfx start=0.5 gain_db=6]',
                       '[clip reaction.wav id=stress-b track=sfx start=0.5 gain_db=6]']
        elif positioned:
            script += ['[clip reaction.wav track=sfx start=0.5 pan=left]']
        script += ['Narrator: Synthetic test signal.', '# Chapter two', '[pause 1]']
        plan = production.parse_script('\n'.join(script))
        engine = SyntheticVoice(rate, hot)
        result = production.render_project(plan, root, engine=engine, ffmpeg=ffmpeg)
        master = Path(result['output'])
        info = audio.wav_info(master)
        assert info.rate == rate and info.channels == 2
        assert info.frames == result['frames']
        assert result['status'] == 'complete'
        chapters = sorted(master.parent.glob('chapter-*.wav'))
        assert len(chapters) == 2
        assert b''.join(map(payload, chapters)) == payload(master)
        measured = audio.measure_loudness(master, ffmpeg=ffmpeg)
        peak = measured['true_peak_dbfs']
        lufs = measured['integrated_lufs']
        assert peak is not None and lufs is not None
        assert result['measurements']['true_peak_dbfs'] == peak
        assert result['measurements']['integrated_lufs'] == lufs
        assert not audio.measure_peak(master)['clipped']
        before = sha(master)
        calls = engine.calls
        repeat = production.render_project(plan, root, engine=engine, ffmpeg=ffmpeg)
        assert repeat['run_key'] == result['run_key']
        assert sha(Path(repeat['output'])) == before and engine.calls == calls
        assert sha(imported) == original_hash
        report = result.get('master_processing', {}).get('loudness_target')
        # A miss is recorded, never converted into a claimed quality pass.
        observations.append(dict(mode=mode, rate=rate, positioned=positioned, hot=hot,
            stress_clip=stress_clip, frames=info.frames, lufs=lufs, dbtp=peak, target_report=report,
            proposed_headroom='PASS' if peak <= -1 else 'FAIL',
            sha256=before, chapter_frames=[audio.wav_info(p).frames for p in chapters]))
    print('RES05_FULL_SCENE_PEAK ' + json.dumps(observations, ensure_ascii=False, sort_keys=True))
