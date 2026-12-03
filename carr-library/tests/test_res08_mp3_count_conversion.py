"""Exercise exact convert_item and probe with native FFmpeg, controlled admission."""
from contextlib import contextmanager
from hashlib import sha256
import shutil, subprocess, time, wave
from types import SimpleNamespace

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError
from tests.test_res08_mp3_frame_count import _layout


def corrupt(path, style):
    raw = bytearray(path.read_bytes()); start, mark, ends, count = _layout(raw)
    raw = raw[:ends[-2] if style != 'half' else ends[-1 - count // 2]]
    if style == 'bytes':
        raw[mark + 12:mark + 16] = (len(raw) - start).to_bytes(4, 'big')
    else:
        raw[mark + 4:mark + 8] = (1).to_bytes(4, 'big')
    path.write_bytes(raw)


@pytest.mark.parametrize('rate', [8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('case', ['good_input', 'good_output', 'input_one', 'input_half', 'input_bytes', 'output_one', 'output_bytes'])
def test_conversion_boundary(tmp_path, monkeypatch, rate, channels, case):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg unavailable')
    job = tmp_path / 'робота'; job.mkdir()
    stage = tmp_path / 'результати'; stage.mkdir()
    source_fmt = 'mp3' if 'input' in case else 'wav'
    target_fmt = 'wav' if 'input' in case else 'mp3'
    source = job / ('джерело.' + source_fmt)
    options = ['-c:a', 'libmp3lame', '-b:a', '32k'] if source_fmt == 'mp3' else ['-c:a', 'pcm_s16le']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', f'sine=frequency=377:sample_rate={rate}:duration=2',
                    '-ac', str(channels), *options, str(source)], check=True, capture_output=True, timeout=30)
    if case.startswith('input_'):
        corrupt(source, case.split('_')[1])
    original = source.read_bytes()
    target = stage / ('результат.' + target_fmt)
    calls = []

    class Preset:
        format = target_fmt
        sample_rate = rate
        pcm_bits = 16
        bitrate_kbps = 32
        title = 'Тест'; artist = 'Автор'; album = 'Альбом'
        @classmethod
        def from_dict(cls, data):
            obj = cls(); obj.channels = channels; return obj
        def validate_encoder(self): pass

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
        result = subprocess.run([str(x) for x in command], check=True, capture_output=True, timeout=30)
        worker.check(cancelled)
        return result

    # Inject output corruption after the genuine gapless-header repair, so
    # its separate validation does not mask the frame-count regression.
    original_correction = worker.correct_ffmpeg_mp3_delay

    def corrupt_after_correction(path, **kwargs):
        corrected = original_correction(path, **kwargs)
        if case.startswith('output_'):
            assert path == target
            corrupt(path, case.split('_')[1])
        return corrected

    def wav_info(path):
        with wave.open(str(path), 'rb') as w:
            return SimpleNamespace(rate=w.getframerate(), channels=w.getnchannels(), frames=w.getnframes())

    substitutions = dict(time=time, regular=lambda p: p.stat(), file_identity=lambda s: (s.st_ino, s.st_size),
        ConversionPreset=Preset, output_name=lambda row: target.name, processors=processors, verified_reader=reader,
        _run=run, wav_info=wav_info, correct_ffmpeg_mp3_delay=corrupt_after_correction)
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
               preset={}, container=source_fmt, stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    if not case.startswith('good'):
        with pytest.raises(AudioError, match='declared MP3 frame count'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == ([] if case.startswith('input_') else [str(target)])
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        reference = subprocess.check_output([ffmpeg, '-v', 'error', '-xerror', '-i', str(target),
                                             '-map', '0:a:0', '-f', 's16le', 'pipe:1'], timeout=30)
        assert result['decoded_frames'] == len(reference) // (2 * channels)
        assert result['sample_rate'] == rate and result['channels'] == channels
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert len(calls) == 3
    assert source.read_bytes() == original
    assert not (stage / 'verification.wav').exists()
