"""Actual encoding and probe; controlled process admission and read leases."""
from contextlib import contextmanager
from hashlib import sha256
import shutil
import subprocess
import time
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import media_worker as worker


@pytest.mark.parametrize('format', ('wav', 'flac', 'mp3', 'm4a', 'aac', 'aiff'))
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('case', ('valid', 'empty', 'missing', 'changed', 'inherited'))
def test_conversion_rejects_changed_metadata(tmp_path, monkeypatch, format, channels, case):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('Local FFmpeg and FFprobe required.')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    source = job / 'Оригінал.wav'
    target = stage / ('Результат.' + format)
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=377:sample_rate=48000:duration=0.25', '-ac', str(channels),
        '-metadata', 'title=Unselected source title', '-metadata', 'artist=Unselected source artist',
        '-metadata', 'album=Unselected source album', str(source)], check=True, timeout=30)
    original = source.read_bytes()
    calls = []

    class Preset:
        sample_rate = 48000
        pcm_bits = 16
        bitrate_kbps = 128
        title = '' if case in ('empty', 'inherited') else 'Тест 🎵'
        artist = '' if case in ('empty', 'inherited') else 'Автор'
        album = '' if case in ('empty', 'inherited') else 'Альбом'

        @classmethod
        def from_dict(cls, data):
            value = cls()
            value.format, value.channels = format, channels
            return value

        def validate_encoder(self):
            pass

    @contextmanager
    def processors(*args, **kwargs):
        yield ffmpeg, probe, ('test', 'test')

    @contextmanager
    def reader(path, **kwargs):
        with path.open('rb') as stream:
            yield stream

    def run(command, *, cancelled, budget, watch=(), progress=None):
        worker.check(cancelled)
        calls.append(str(command[-1]))
        args = [str(x) for x in command]
        if command[-1] == target and command[0] == ffmpeg:
            if case == 'missing':
                index = args.index('title=' + Preset.title)
                del args[index - 1:index + 1]
            elif case == 'changed':
                index = args.index('artist=' + Preset.artist)
                args[index] = 'artist=Other artist'
            elif case == 'inherited':
                args[-1:-1] = ['-metadata', 'album=Unselected source album']
                if format in ('aac', 'aiff'):
                    args[-1:-1] = ['-write_id3v2', '1']
        result = subprocess.run(args, check=True, capture_output=True, timeout=30)
        worker.check(cancelled)
        return result

    def wav_info(path):
        with wave.open(str(path), 'rb') as stream:
            return SimpleNamespace(rate=stream.getframerate(), channels=stream.getnchannels(), frames=stream.getnframes())

    substitutions = dict(time=time, regular=lambda p: p.stat(), file_identity=lambda s: (s.st_ino, s.st_size),
        ConversionPreset=Preset, output_name=lambda row: target.name, processors=processors, verified_reader=reader,
        stream_hash=lambda f, cancelled: sha256(f.read()).hexdigest(), _run=run, wav_info=wav_info)
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
        preset={}, container='wav', stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64*1024**2)
    if case in ('missing', 'changed', 'inherited'):
        with pytest.raises(ValueError, match='encoded output.*reviewed.*tag'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == [str(target), str(target)]  # Encode and inventory; no receipt/verification PCM.
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert result['decoded_frames'] > 0
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert result['sample_rate'] == 48000 and result['channels'] == channels
        assert len(calls) == 3
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
