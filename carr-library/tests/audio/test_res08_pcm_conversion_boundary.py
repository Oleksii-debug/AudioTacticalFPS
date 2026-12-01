"""Exercise the conversion boundary with actual FFmpeg and controlled leases."""
from contextlib import contextmanager
from hashlib import sha256
import json
import shutil
import subprocess
import time
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def truncate_with_matching_outer(path, fmt):
    raw = path.read_bytes()
    damaged = bytearray(raw[:-32768])
    endian = 'big' if fmt == 'aiff' else 'little'
    damaged[4:8] = (len(damaged) - 8).to_bytes(4, endian)
    path.write_bytes(damaged)


@pytest.mark.parametrize('fmt', ['wav', 'aiff'])
@pytest.mark.parametrize('scenario', ['valid_input', 'bad_input', 'valid_output', 'bad_output'])
def test_exact_convert_item_pcm_chunk(tmp_path, monkeypatch, fmt, scenario):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg runtime unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    source_fmt = fmt if scenario.endswith('input') else 'wav'
    target_fmt = 'wav' if scenario.endswith('input') else fmt
    source = job / ('джерело.' + source_fmt)
    codec = 'pcm_s16be' if source_fmt == 'aiff' else 'pcm_s16le'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=sample_rate=48000',
        '-af', 'atrim=end_sample=32768', '-ac', '1', '-c:a', codec, str(source)],
        check=True, capture_output=True, timeout=30)
    if scenario == 'bad_input':
        truncate_with_matching_outer(source, source_fmt)
    original = source.read_bytes()
    target = stage / ('результат.' + target_fmt)
    calls = []

    class Preset:
        format = target_fmt
        sample_rate = 48000
        channels = 1
        pcm_bits = 16
        bitrate_kbps = 96
        title = 'Тест'
        artist = ''
        album = ''

        @classmethod
        def from_dict(cls, data):
            return cls()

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
        result = subprocess.run([str(x) for x in command], check=True, capture_output=True, timeout=30)
        if scenario == 'bad_output' and command[-1] == target:
            truncate_with_matching_outer(target, target_fmt)
        worker.check(cancelled)
        return result

    def media_probe(binary, path, **kwargs):
        raw = json.loads(subprocess.check_output([binary, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
        data = raw['streams'][0]
        return raw['format']['format_name'], False, [SimpleNamespace(index=data['index'], codec=data['codec_name'],
            sample_rate=int(data['sample_rate']), channels=data['channels'], pcm_bits=data.get('bits_per_sample', 0))]

    def wav_info(path):
        with wave.open(str(path), 'rb') as w:
            return SimpleNamespace(rate=w.getframerate(), channels=w.getnchannels(), frames=w.getnframes())

    substitutions = dict(time=time, regular=lambda p: p.stat(), file_identity=lambda s: (s.st_ino, s.st_size),
        ConversionPreset=Preset, output_name=lambda row: target.name, processors=processors, verified_reader=reader,
        stream_hash=lambda f, cancelled: sha256(f.read()).hexdigest(), _run=run,
        probe_media=media_probe, wav_info=wav_info, WHITELIST='wav,aiff', OUTPUT_CONTAINERS={'wav': 'wav', 'aiff': 'aiff'})
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
        preset={}, container=source_fmt, stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    if scenario.startswith('bad'):
        with pytest.raises(AudioError, match='declared media audio chunk is truncated'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == ([] if scenario == 'bad_input' else [str(target)])
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert result['decoded_frames'] == 32768
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert result['sample_rate'] == 48000 and result['channels'] == 1
        assert len(calls) == 2
    assert not (stage / 'verification.wav').exists()
    assert source.read_bytes() == original
