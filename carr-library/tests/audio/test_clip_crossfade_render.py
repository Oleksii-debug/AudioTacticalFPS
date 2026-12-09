"""Actual FFmpeg acceptance for complementary fades on the current clip graph."""
from dataclasses import replace
import json
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio import clip_audio
from carr_library.audio.clips import ClipEditor, clip_directive
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.models import Clip
from carr_library.audio.production import parse_script, render_project
from carr_library.audio.runtime import resolve_ffmpeg


class NoSpeech:
    def cache_identity(self, *args, **kwargs):
        raise AssertionError('A clip-only crossfade cannot ask for a speech identity.')
    def synthesize(self, *args, **kwargs):
        raise AssertionError('A clip-only crossfade cannot start a speech engine.')


def constant(path, rate):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, rate, 'NONE', 'PCM'))
        stream.writeframes(struct.pack('<h', 4000) * rate)


def channels(path):
    info = wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        raw = stream.read(info.data_size)
    samples = struct.unpack('<' + 'h' * (len(raw) // 2), raw)
    return info, [samples[index::info.channels] for index in range(info.channels)]


@pytest.mark.parametrize('rate', [8000, 44100])
def test_real_crossfade_preserves_master_frames_complementary_level_and_checked_resume(
        tmp_path, monkeypatch, rate):
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None and ffmpeg.is_file(), 'The strict native suite needs the selected actual FFmpeg runtime.'
    root = tmp_path / 'audio'
    assets = root / 'assets'
    assets.mkdir(parents=True)
    first_path, second_path = assets / 'one.wav', assets / 'two.wav'
    constant(first_path, 8000)
    constant(second_path, 16000)
    originals = {path: path.read_bytes() for path in (first_path, second_path)}
    first = Clip('left', first_path.name, trim_start=.1, duration=.4, track='sfx')
    second = Clip('right', second_path.name, start=.4, trim_start=.2, duration=.4, track='sfx')
    script = (f'[output sample_rate={rate} stems=false]\n'
              + clip_directive(first) + '\n' + clip_directive(second) + '\n')
    editor = ClipEditor(script, root)
    original = render_project(editor.plan, root, engine=NoSpeech(), ffmpeg=ffmpeg)
    edited = editor.apply(dict(action='crossfade', clip_id='left', other_id='right',
                               crossfade_seconds=.1))
    plan = parse_script(edited['script'])
    result = render_project(plan, root, engine=NoSpeech(), ffmpeg=ffmpeg)
    before_info, before = channels(original['output'])
    info, actual = channels(result['output'])
    expected_frames = round(.8 * rate)
    assert result['run_key'] != original['run_key']
    assert before_info.frames == info.frames == result['frames'] == expected_frames
    assert (info.rate, info.channels) == (rate, 2)
    for old, current in zip(before, actual):
        steady = sum(old[round(.15 * rate):round(.25 * rate)]) / round(.1 * rate)
        overlap = current[round(.31 * rate):round(.39 * rate)]
        assert steady > 2000
        assert min(overlap) > steady * .97 and max(overlap) < steady * 1.03
        assert max(abs(value) for value in current[round(.72 * rate):]) <= 2
    timeline = json.loads((Path(result['output']).parent / 'timeline.json').read_text(encoding='utf-8'))
    left, right = timeline['scenes'][0]['clips']
    assert (left['start_frame'], right['start_frame']) == (0, round(.3 * rate))
    assert left['frames'] == right['frames'] == round(.4 * rate)
    assert (left['source_start'], left['source_end']) == (800, 4000)
    assert (right['source_start'], right['source_end']) == (3200, 9600)
    assert replace(plan.scenes[0].clips[0], fade_out=0) == first
    assert replace(plan.scenes[0].clips[1], start=.4, fade_in=0) == second
    monkeypatch.setattr(clip_audio, 'process_clip',
                        lambda *a, **k: pytest.fail('Exact resumed recipe must reuse sealed clip PCM.'))
    resumed = render_project(plan, root, engine=NoSpeech(), ffmpeg=ffmpeg)
    assert resumed['run_key'] == result['run_key'] and resumed['output'] == result['output']
    assert {path: path.read_bytes() for path in originals} == originals
