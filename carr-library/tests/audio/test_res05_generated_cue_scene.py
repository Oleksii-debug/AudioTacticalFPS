"""Actual local cue -> positioned scene -> master/stems, without voice assets."""
from array import array
import hashlib
import json
import math
from pathlib import Path
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio, production
from carr_library.audio.music import render_sound_cue
from carr_library.audio.runtime import resolve_ffmpeg


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def payload(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        data = stream.read(info.data_size)
    assert len(data) == info.frames * info.channels * 2
    return data


class SyntheticVoice:
    def __init__(self, rate):
        self.rate = rate
        self.calls = 0

    def cache_identity(self, voice):
        return {'fixture': 'res05-generated-cue-scene-v1', 'rate': self.rate, 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls += 1
        samples = array('h', (round(3000 * math.sin(2 * math.pi * 440 * i / self.rate))
                              for i in range(self.rate)))
        if sys.byteorder != 'little':
            samples.byteswap()
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, self.rate, 0, 'NONE', 'PCM'))
            stream.writeframes(samples.tobytes())
        return output


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('cue', ['door', 'click', 'chime', 'noise'])
def test_generated_cue_in_production_scene(tmp_path, rate, cue):
    executable = resolve_ffmpeg()
    assert executable, 'This qualification requires actual local FFmpeg'
    binary = Path(executable).resolve()
    root = tmp_path / 'project'
    assets = root / 'assets'
    assets.mkdir(parents=True)
    source = assets / 'generated.wav'
    generated = render_sound_cue(source, cue=cue, duration=1, seed=7, ffmpeg=binary)
    receipt = Path(generated['manifest'])
    source_hash, receipt_hash = digest(source), digest(receipt)
    assert generated['provenance']['sha256'] == source_hash
    script = '\n'.join([
        f'[output format=wav sample_rate={rate} stems=true]',
        '# Chapter one',
        '[music engine=procedural mood=calm tempo=90 gain=0.1 seed=13]',
        '[clip generated.wav id=generated-cue track=sfx start=0.25 duration=0.5 gain_db=-6 pan=right]',
        'Narrator: Synthetic test signal.',
        '# Chapter two', '[music off]', '[pause 1]',
    ])
    plan = production.parse_script(script)
    voice = SyntheticVoice(rate)
    result = production.render_project(plan, root, engine=voice, ffmpeg=binary)
    master = Path(result['output'])
    info = audio.wav_info(master)
    assert result['status'] == 'complete'
    assert (info.rate, info.channels, info.frames) == (rate, 2, result['frames'])
    timeline = json.loads((master.parent / 'timeline.json').read_text(encoding='utf-8'))
    clips = [clip for scene in timeline['scenes'] for clip in scene.get('clips', [])]
    assert len(clips) == 1
    clip = clips[0]
    assert (clip['clip_id'], clip['track'], clip['source_sha256']) == ('generated-cue', 'sfx', source_hash)
    assert (clip['start_frame'], clip['frames'], clip['source_rate'], clip['source_frames']) == (
        rate // 4, rate // 2, 24000, 24000)
    chapters = sorted(master.parent.glob('chapter-*.wav'))
    assert len(chapters) == 2
    assert b''.join(map(payload, chapters)) == payload(master)
    names = [name for name, label in result['stem_labels'].items() if label.startswith('Clip track: sfx')]
    assert len(names) == 1
    stem = master.parent / names[0]
    stem_info = audio.wav_info(stem)
    assert (stem_info.frames, stem_info.rate, stem_info.channels) == (info.frames, rate, 2)
    data = payload(stem)
    assert any(data[clip['start_frame'] * 4:(clip['start_frame'] + clip['frames']) * 4])
    measurements = audio.measure_loudness(master, ffmpeg=binary)
    assert measurements['true_peak_dbfs'] is not None
    assert measurements['true_peak_dbfs'] <= -1.0
    assert not audio.measure_peak(master)['clipped']
    assert measurements['true_peak_dbfs'] == result['measurements']['true_peak_dbfs']
    master_hash, calls = digest(master), voice.calls
    repeat = production.render_project(plan, root, engine=voice, ffmpeg=binary)
    assert repeat['run_key'] == result['run_key']
    assert digest(repeat['output']) == master_hash and voice.calls == calls
    assert digest(source) == source_hash and digest(receipt) == receipt_hash
    print('GENERATED_CUE_SCENE ' + json.dumps(dict(cue=cue, rate=rate,
        frames=info.frames, source_sha256=source_hash, master_sha256=master_hash,
        peak=measurements['true_peak_dbfs'], lufs=measurements['integrated_lufs'],
        clip=clip, cache_reused=True), sort_keys=True))
