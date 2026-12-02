"""Synthetic ACE-Step worker receipts and real PCM, not model inference."""
import json
import wave
from pathlib import Path

import pytest
from carr_library.audio import music


@pytest.mark.parametrize('case,accepted', [
    ('valid_mono', True), ('valid_stereo', True), ('valid_order', True),
    ('float_frames', False), ('float_rate', False), ('float_channels', False),
    ('bool_channels', False), ('duplicate_engine', False),
    ('duplicate_frames', False), ('duplicate_rate', False), ('duplicate_channels', False),
    ('extra', False), ('missing', False), ('wrong_engine', False),
    ('wrong_frames', False), ('wrong_rate', False), ('wrong_channels', False),
    ('array', False), ('invalid_json', False), ('oversized', False),
    ('invalid_utf8', False), ('string_output', False),
])
def test_ace_step_pcm_receipt(tmp_path, monkeypatch, case, accepted):
    class Manifest:
        root = tmp_path
        settings = {'python': 'python', 'package_dir': 'package',
                    'model_name': 'acestep-v15-turbo'}

        def asset(self, name):
            return self.root / name

        def directory(self, name):
            return self.root / name

    channels = 2 if case == 'valid_stereo' else 1
    frames, rate = 80000, 8000
    converted = []
    target = tmp_path / 'музика.wav'
    unrelated = tmp_path / 'selected.wav'
    unrelated.write_bytes(b'preserve')

    def worker(*args, **kwargs):
        request = json.loads(kwargs['data'])
        with wave.open(request['output'], 'wb') as out:
            out.setnchannels(channels)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(b'\x00\x01' * frames * channels)
        receipt = {'engine': 'ace-step', 'frames': frames,
                   'sample_rate': rate, 'channels': channels}
        if case.startswith('float_'):
            key = {'float_frames': 'frames', 'float_rate': 'sample_rate',
                   'float_channels': 'channels'}[case]
            receipt[key] = float(receipt[key])
        if case == 'bool_channels':
            receipt['channels'] = True
        if case == 'valid_order':
            return json.dumps(receipt, sort_keys=True).encode()
        if case.startswith('duplicate_'):
            key = {'duplicate_engine': 'engine', 'duplicate_frames': 'frames',
                   'duplicate_rate': 'sample_rate', 'duplicate_channels': 'channels'}[case]
            return ('{' + json.dumps(key) + ':null,' + json.dumps(receipt)[1:]).encode()
        if case == 'extra': receipt['unexpected'] = 1
        if case == 'missing': del receipt['frames']
        if case == 'wrong_engine': receipt['engine'] = 'musicgen'
        if case == 'wrong_frames': receipt['frames'] += 1
        if case == 'wrong_rate': receipt['sample_rate'] += 1
        if case == 'wrong_channels': receipt['channels'] = 2
        if case == 'array': return b'[]'
        if case == 'invalid_json': return b'not JSON'
        if case == 'invalid_utf8': return b'\xff'
        if case == 'oversized': return b' ' * 1024 + json.dumps(receipt).encode()
        if case == 'string_output': return json.dumps(receipt)
        return json.dumps(receipt).encode()

    def convert(raw, output, **kwargs):
        assert Path(raw).is_file()
        converted.append(kwargs)
        Path(output).write_bytes(b'conversion boundary')

    monkeypatch.setattr(music, '_run', worker)
    monkeypatch.setattr(music, '_binary', lambda path: path)
    monkeypatch.setattr(music, '_convert_music_chunk', convert)
    options = dict(frame_count=8000, sample_rate=rate, tempo=90, mood='calm',
                   seed=0, gain=.2, ffmpeg='unused', manifest=Manifest(), cancelled=lambda: False)
    if accepted:
        music._render_acestep_chunk(target, **options)
        assert len(converted) == 1 and target.is_file()
    else:
        with pytest.raises(ValueError):
            music._render_acestep_chunk(target, **options)
        assert not converted and not target.exists()
    assert unrelated.read_bytes() == b'preserve'
    assert not list(tmp_path.glob('.ace-step-*'))
