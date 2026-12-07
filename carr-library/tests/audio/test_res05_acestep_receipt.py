"""Synthetic ACE-Step worker receipts and real PCM, not model inference."""
import json
import struct
import wave
from pathlib import Path

import pytest
from carr_library.audio import music


def _float_fixture(path, frames, rate, channels):
    pcm = struct.pack('<f', .125) * frames * channels
    Path(path).write_bytes(struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + len(pcm),
        b'WAVE', b'fmt ', 16, 3, channels, rate, rate * channels * 4,
        channels * 4, 32, b'data', len(pcm)) + pcm)

@pytest.mark.parametrize('case,accepted', [
    ('valid_mono', True), ('valid_stereo', True), ('valid_order', True),
    ('integer_fallback', False), ('float_frames', False), ('float_rate', False), ('float_channels', False),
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
        if case == 'integer_fallback':
            with wave.open(request['output'], 'wb') as out:
                out.setnchannels(channels)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(b'\x00\x01' * frames * channels)
        else:
            _float_fixture(request['output'], frames, rate, channels)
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


@pytest.mark.parametrize('engine', ['musicgen', 'ace-step'])
@pytest.mark.parametrize('mutation', ['none', 'after-validation', 'before-read', 'after-read', 'replace'])
def test_neural_raw_pcm_lease(tmp_path, monkeypatch, engine, mutation):
    """Real PCM and FFmpeg; the neural worker itself is a contract double."""
    import os
    import shutil
    import subprocess
    from types import SimpleNamespace
    from carr_library.audio import ffmpeg as ffmpeg_module

    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    root = tmp_path / 'model'
    root.mkdir()
    cache = root / 'hf-cache'
    cache.mkdir()
    manifest = SimpleNamespace(
        root=root, files=(),
        settings={'python': 'python', 'package_dir': 'package',
                  'model_name': 'acestep-v15-turbo'},
        asset=lambda name: root / name,
        directory=lambda name: root / name)
    monkeypatch.setattr(music, '_binary', lambda path: path)
    monkeypatch.setattr(music, '_musicgen_profile',
                        lambda manifest, cancelled: ('unused', 'cpu', cache))
    target = tmp_path / 'cue.partial.wav'
    sibling = tmp_path / 'source.wav'
    sibling.write_bytes(b'preserve source')
    raw = None
    conversions = []
    real_info = ffmpeg_module.wav_info

    def change(path, *, replace=False):
        data = bytearray(path.read_bytes())
        data[-2] ^= 0x7f
        if replace:
            other = path.with_suffix('.replacement')
            other.write_bytes(data)
            os.replace(other, path)
        else:
            before = path.stat()
            path.write_bytes(data)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))

    def info(path, **kwargs):
        result = real_info(path, **kwargs)
        if mutation == 'after-validation' and Path(path) == raw:
            change(raw)
        return result

    def run(command, **kwargs):
        nonlocal raw
        if 'data' in kwargs:
            request = json.loads(kwargs['data'])
            raw = Path(request['output'])
            if engine == 'ace-step':
                _float_fixture(raw, 80000, 8000, 1)
            else:
                with wave.open(str(raw), 'wb') as out:
                    out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                    out.writeframes(b'\x00\x10' * 80000)
            return json.dumps({'engine': engine, 'frames': 80000,
                               'sample_rate': 8000, 'channels': 1}).encode()
        conversions.append(command)
        if mutation in ('before-read', 'replace'):
            change(raw, replace=mutation == 'replace')
        result = subprocess.run([str(x) for x in command], capture_output=True,
                                check=True, timeout=30, env=kwargs.get('env'))
        if mutation == 'after-read':
            change(raw)
        return result.stderr

    monkeypatch.setattr(ffmpeg_module, 'wav_info', info)
    monkeypatch.setattr(music, '_run', run)
    options = dict(frame_count=8000, sample_rate=8000, mood='calm', tempo=90,
                   seed=17, gain=.5, ffmpeg=binary, manifest=manifest,
                   cancelled=lambda: False)
    render = (music._render_musicgen_chunk if engine == 'musicgen'
              else music._render_acestep_chunk)
    if engine == 'musicgen':
        options['previous'] = None
    if mutation == 'none':
        render(target, **options)
        assert real_info(target).frames == 8000
        assert len(conversions) == (2 if engine == 'ace-step' else 1)
    else:
        # Windows can refuse the competing writer immediately. POSIX may
        # allow it, but the retained reader must reject the changed input
        # before the caller can accept the partial chunk as a checkpoint.
        with pytest.raises((OSError, RuntimeError)):
            render(target, **options)
        if mutation == 'after-validation':
            assert not conversions
    assert sibling.read_bytes() == b'preserve source'
    assert not list(tmp_path.glob('.musicgen-*'))
    assert not list(tmp_path.glob('.ace-step-*'))
