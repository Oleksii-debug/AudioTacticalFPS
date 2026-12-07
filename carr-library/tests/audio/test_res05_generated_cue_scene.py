"""Actual local cue -> positioned scene -> master/stems, without voice assets."""
from array import array
import hashlib
import json
import math
import os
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
    assert_stem_pan(data, clip['start_frame'], clip['frames'], 1.0)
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


def assert_stem_pan(data, start, frames, pan):
    """Measure actual stereo PCM, not the mere presence of a timeline setting."""
    samples = array('h')
    samples.frombytes(data[start * 4:(start + frames) * 4])
    if sys.byteorder != 'little':
        samples.byteswap()
    assert len(samples) == frames * 2
    left, right = samples[::2], samples[1::2]
    lp = sum(v * v for v in left)
    rp = sum(v * v for v in right)
    assert lp + rp > 0
    angle = (pan + 1) * math.pi / 4
    expected_right = math.sin(angle) ** 2
    actual_right = rp / (lp + rp)
    # Permit PCM16 rounding; a swapped channel or incorrect pan law fails.
    assert abs(actual_right - expected_right) <= 0.005
    if pan == 1:
        assert max(map(abs, left)) <= 1
    elif pan == -1:
        assert max(map(abs, right)) <= 1
    return actual_right


def cue_result(result):
    master = Path(result['output'])
    timeline = json.loads((master.parent / 'timeline.json').read_text(encoding='utf-8'))
    clips = [clip for scene in timeline['scenes'] for clip in scene.get('clips', [])]
    assert len(clips) == 1
    names = [name for name, label in result['stem_labels'].items() if label.startswith('Clip track: sfx')]
    assert len(names) == 1
    return master, clips[0], master.parent / names[0]


@pytest.mark.parametrize('pan', [-1.0, -0.5, 0.0, 0.5])
def test_generated_cue_quantitative_pan(tmp_path, pan):
    binary = Path(resolve_ffmpeg()).resolve()
    root = tmp_path / 'project'
    assets = root / 'assets'
    assets.mkdir(parents=True)
    render_sound_cue(assets / 'generated.wav', cue='noise', duration=1, seed=7, ffmpeg=binary)
    plan = production.parse_script('\n'.join([
        '[output format=wav sample_rate=24000 stems=true]',
        f'[clip generated.wav id=generated-cue track=sfx start=0.25 duration=0.5 gain_db=-6 pan={pan}]',
        'Narrator: Synthetic test signal.',
    ]))
    result = production.render_project(plan, root, engine=SyntheticVoice(24000), ffmpeg=binary)
    master, clip, stem = cue_result(result)
    fraction = assert_stem_pan(payload(stem), clip['start_frame'], clip['frames'], pan)
    assert audio.wav_info(stem).frames == audio.wav_info(master).frames
    print('GENERATED_CUE_PAN ' + json.dumps(dict(pan=pan, right_energy_fraction=fraction)))


@pytest.mark.parametrize('rate', [24000, 48000])
def test_generated_cue_replacement_invalidates_only_dependent_audio(tmp_path, rate):
    binary = Path(resolve_ffmpeg()).resolve()
    root = tmp_path / 'project'
    assets = root / 'assets'
    assets.mkdir(parents=True)
    source = assets / 'generated.wav'
    first = render_sound_cue(source, cue='noise', duration=1, seed=7, ffmpeg=binary)
    original_receipt = Path(first['manifest'])
    first_hash = digest(source)
    old_stat = source.stat()
    plan = production.parse_script('\n'.join([
        f'[output format=wav sample_rate={rate} stems=true]',
        '[music engine=procedural mood=calm tempo=90 gain=0.1 seed=13]',
        '[clip generated.wav id=generated-cue track=sfx start=0.25 duration=0.5 gain_db=-6 pan=right]',
        'Narrator: Synthetic test signal.',
    ]))
    voice = SyntheticVoice(rate)
    before = production.render_project(plan, root, engine=voice, ffmpeg=binary)
    old_master, old_clip, old_stem = cue_result(before)
    old_master_hash, old_stem_hash = digest(old_master), digest(old_stem)
    calls = voice.calls
    assert calls > 0 and old_clip['source_sha256'] == first_hash

    staging = tmp_path / 'replacement'
    staging.mkdir()
    second = render_sound_cue(staging / source.name, cue='noise', duration=1, seed=8, ffmpeg=binary)
    second_hash = digest(second['path'])
    assert second_hash != first_hash
    assert Path(second['path']).stat().st_size == old_stat.st_size
    os.replace(second['path'], source)
    os.replace(second['manifest'], original_receipt)
    # Content identity must win even if the size and modification time match.
    os.utime(source, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    assert source.stat().st_mtime_ns == old_stat.st_mtime_ns
    receipt_hash = digest(original_receipt)

    after = production.render_project(plan, root, engine=voice, ffmpeg=binary)
    new_master, new_clip, new_stem = cue_result(after)
    assert after['status'] == 'complete' and after['run_key'] != before['run_key']
    assert new_clip['source_sha256'] == second_hash
    assert new_clip['sha256'] != old_clip['sha256']
    assert (new_clip['start_frame'], new_clip['frames']) == (old_clip['start_frame'], old_clip['frames'])
    assert digest(new_master) != old_master_hash and digest(new_stem) != old_stem_hash
    assert digest(old_master) == old_master_hash and digest(old_stem) == old_stem_hash
    assert voice.calls == calls, 'Unchanged speech must not be synthesized again'
    assert_stem_pan(payload(new_stem), new_clip['start_frame'], new_clip['frames'], 1.0)
    again = production.render_project(plan, root, engine=voice, ffmpeg=binary)
    assert again['run_key'] == after['run_key']
    assert digest(again['output']) == digest(new_master) and voice.calls == calls
    assert digest(source) == second_hash and digest(original_receipt) == receipt_hash
    print('GENERATED_CUE_REPLACEMENT ' + json.dumps(dict(
        rate=rate, previous=before['run_key'], current=after['run_key'],
        previous_source=first_hash, current_source=second_hash, voice_calls=calls,
        previous_output_preserved=True, cache_reused=True), sort_keys=True))
