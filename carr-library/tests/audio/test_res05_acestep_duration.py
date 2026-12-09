"""Synthetic duration contract: upstream generation is longer than a short cue."""
import json
import struct
from pathlib import Path

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('cue_frames,raw_frames,accepted', [
    (8000, 8000, False), (8000, 1, False),
    (8000, 79599, False), (8000, 79600, True),
    (8000, 79999, True), (8000, 80000, True),
    (8000, 80100, True), (96000, 80000, False),
    (96000, 95599, False), (96000, 95600, True),
    (96000, 96000, True),
])
def test_ace_step_generation_duration(tmp_path, monkeypatch, cue_frames, raw_frames, accepted):
    class Manifest:
        root = tmp_path
        settings = {'python': 'python', 'package_dir': 'package',
                    'model_name': 'acestep-v15-turbo'}

        def asset(self, name):
            return self.root / name

        def directory(self, name):
            return self.root / name

    rate = 8000
    target = tmp_path / 'cue.wav'
    converted = []

    def worker(*args, **kwargs):
        request = json.loads(kwargs['data'])
        assert request['duration'] == max(10, cue_frames / rate)
        pcm = struct.pack('<f', .125) * raw_frames
        Path(request['output']).write_bytes(struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF',
            36 + len(pcm), b'WAVE', b'fmt ', 16, 3, 1, rate, rate * 4,
            4, 32, b'data', len(pcm)) + pcm)
        return json.dumps({'engine': 'ace-step', 'frames': raw_frames,
                           'sample_rate': rate, 'channels': 1}).encode()

    def convert(raw, output, **kwargs):
        assert kwargs['frame_count'] == cue_frames
        assert Path(raw).is_file()
        converted.append(True)
        Path(output).write_bytes(b'conversion boundary')

    monkeypatch.setattr(music, '_run', worker)
    monkeypatch.setattr(music, '_binary', lambda path: path)
    monkeypatch.setattr(music, '_convert_music_chunk', convert)
    options = dict(frame_count=cue_frames, sample_rate=rate, tempo=90, mood='calm',
                   seed=0, gain=.2, ffmpeg='unused', manifest=Manifest(), cancelled=lambda: False)
    if accepted:
        music._render_acestep_chunk(target, **options)
        assert converted == [True] and target.is_file()
    else:
        with pytest.raises(ValueError, match='requested generation duration'):
            music._render_acestep_chunk(target, **options)
        assert not converted and not target.exists()
    assert not list(tmp_path.glob('.ace-step-*'))
