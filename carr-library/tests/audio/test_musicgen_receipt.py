"""Synthetic worker receipts, real WAV data; no MusicGen model inference."""
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import music
from tests.audio.musicgen_float_fixture import float_wave


@pytest.mark.parametrize('case', [
    'valid', 'stereo', 'short_tolerance', 'truncated_payload', 'too_short',
    'wrong_engine', 'wrong_frames', 'wrong_rate', 'wrong_channels',
    'bool_channels', 'float_frames', 'extra_field', 'missing_field',
    'invalid_json', 'wrong_width', 'three_channels', 'empty',
    'cancelled', 'existing_sibling',
])
def test_musicgen_receipt_before_conversion(tmp_path, monkeypatch, case):
    root = tmp_path / 'assets'
    (root / 'hf-cache').mkdir(parents=True)
    manifest = SimpleNamespace(root=root, files=(), asset=lambda name: Path(sys.executable).resolve(),
        settings={'source_revision': music.MUSICGEN_SOURCE, 'python': 'python'})
    output = tmp_path / 'part.partial.wav'
    sibling = output.with_suffix('.neural.wav')
    if case == 'existing_sibling':
        sibling.write_bytes(b'preserve independent file')
    stopped = False
    conversions = []
    raw_paths = []
    real_run = music._run
    binary = shutil.which('ffmpeg')

    def run(command, **kwargs):
        nonlocal stopped
        if '-c' not in command:
            conversions.append(command)
            if binary:
                return real_run(command, **kwargs)
            return b''
        job = json.loads(kwargs['data'])
        raw = Path(job['output'])
        raw_paths.append(raw)
        channels = 2 if case == 'stereo' else 3 if case == 'three_channels' else 1
        width = 1 if case == 'wrong_width' else 2
        frames = {'short_tolerance': 7840, 'too_short': 7000, 'empty': 0}.get(case, 8000)
        if case == 'wrong_width':
            with wave.open(str(raw), 'wb') as f:
                f.setnchannels(channels)
                f.setsampwidth(width)
                f.setframerate(8000)
                f.writeframes((b'\x11' * width * channels) * frames)
        else:
            float_wave(raw, [.125] * frames * channels, channels)
        if case == 'truncated_payload':
            raw.write_bytes(raw.read_bytes()[:-2000])
        receipt = {'engine': 'musicgen', 'frames': frames, 'sample_rate': 8000, 'channels': channels}
        changes = {'wrong_engine': ('engine', 'ace-step'), 'wrong_frames': ('frames', frames-1),
                   'wrong_rate': ('sample_rate', 16000), 'wrong_channels': ('channels', 2),
                   'bool_channels': ('channels', True), 'float_frames': ('frames', float(frames)),
                   'extra_field': ('extra', 1)}
        if case in changes:
            key, value = changes[case]
            receipt[key] = value
        if case == 'missing_field':
            del receipt['frames']
        if case == 'cancelled':
            stopped = True
        return b'not JSON' if case == 'invalid_json' else json.dumps(receipt).encode()

    monkeypatch.setattr(music, '_run', run)
    args = dict(frame_count=8000, sample_rate=8000, mood='calm', tempo=90, seed=1,
                gain=.2, ffmpeg=binary or 'ffmpeg', manifest=manifest, previous=None,
                cancelled=lambda: stopped)
    valid = case in ('valid', 'stereo', 'short_tolerance', 'existing_sibling')
    if valid:
        if not binary:
            pytest.skip('Native FFmpeg required for float transport and true-peak measurement')
        music._render_musicgen_chunk(output, **args)
        assert len(conversions) == 2
        if binary:
            with wave.open(str(output), 'rb') as f:
                assert (f.getnframes(), f.getframerate(), f.getnchannels(), f.getsampwidth()) == (8000, 8000, 1, 2)
        if case == 'existing_sibling':
            assert sibling.read_bytes() == b'preserve independent file'
    else:
        with pytest.raises((ValueError, InterruptedError)):
            music._render_musicgen_chunk(output, **args)
        assert not conversions
        assert not output.exists()
    assert raw_paths and not raw_paths[0].exists()
    assert not list(tmp_path.glob('.musicgen-*'))
