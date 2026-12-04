"""Exercise ASF input and WMA publication with real FFmpeg and controlled leases."""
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
from tests.audio.test_res08_asf_extent import geometry, transform


def truncate_with_matching_outer(path):
    raw = path.read_bytes()
    p, e, packet, n = geometry(raw)
    path.write_bytes(transform((raw, p, e, packet, n), 'both_sizes_rewritten'))


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('scenario', ['valid_input', 'bad_input', 'valid_output', 'bad_output'])
def test_exact_convert_item_asf(tmp_path, monkeypatch, channels, scenario):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg runtime unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    source_fmt = 'asf' if scenario.endswith('input') else 'wav'
    target_fmt = 'wav' if scenario.endswith('input') else 'wma'
    source = job / ('джерело.' + source_fmt)
    codec = 'wmav2' if source_fmt == 'asf' else 'pcm_s16le'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'sine=sample_rate=48000',
        '-af', 'atrim=end_sample=98304', '-ac', str(channels), '-c:a', codec, '-f', source_fmt, str(source)],
        check=True, capture_output=True, timeout=30)
    if scenario == 'bad_input':
        truncate_with_matching_outer(source)
    original = source.read_bytes()
    target = stage / ('результат.' + target_fmt)
    calls = []

    selected_channels = channels

    class Preset:
        format = target_fmt
        sample_rate = 48000
        channels = selected_channels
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
            truncate_with_matching_outer(target)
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
        probe_media=media_probe, wav_info=wav_info, WHITELIST='wav,asf', OUTPUT_CONTAINERS={'wav': 'wav', 'wma': 'asf'})
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
        preset={}, container=source_fmt, stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    if scenario.startswith('bad'):
        with pytest.raises(AudioError, match='ASF extent'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == ([] if scenario == 'bad_input' else [str(target)])
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        pcm = subprocess.check_output([ffmpeg, '-v', 'error', '-i', str(target), '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'], timeout=30)
        assert result['decoded_frames'] == len(pcm) // (2 * channels)
        assert result['decoded_frames'] > 0
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert result['sample_rate'] == 48000 and result['channels'] == channels
        assert len(calls) == 2
    assert not (stage / 'verification.wav').exists()
    assert source.read_bytes() == original
