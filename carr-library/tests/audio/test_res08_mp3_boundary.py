"""Exercise production convert_item gates with real FFmpeg, controlled ownership."""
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


def truncate_frame(path, probe):
    packets = json.loads(subprocess.check_output([probe, '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)], timeout=30))['packets']
    packet = packets[-1]
    assert int(packet['size']) > 4
    with path.open('r+b') as stream:
        stream.truncate(int(packet['pos']) + 4)


@pytest.mark.parametrize('rate', [8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('scenario', ['valid_input', 'bad_input', 'valid_output', 'bad_output'])
def test_mp3_unindexed_conversion_boundary(tmp_path, monkeypatch, rate, channels, scenario):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    is_input = scenario.endswith('input')
    source = job / ('джерело.mp3' if is_input else 'джерело.wav')
    target = stage / ('результат.wav' if is_input else 'результат.mp3')
    command = [ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', f'sine=sample_rate={rate}:duration=0.6',
        '-ac', str(channels), '-c:a', 'libmp3lame' if is_input else 'pcm_s16le']
    if is_input:
        command += ['-write_xing', '0', '-b:a', '32k']
    subprocess.run([*command, str(source)], check=True, capture_output=True, timeout=30)
    if scenario == 'bad_input':
        truncate_frame(source, probe)
    original = source.read_bytes()
    calls = []

    class Preset:
        format = 'wav' if is_input else 'mp3'
        sample_rate = rate
        pcm_bits = 16
        bitrate_kbps = 32
        title = 'Тест'
        artist = ''
        album = ''

        @classmethod
        def from_dict(cls, data):
            value = cls()
            value.channels = channels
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
        if not is_input and command[-1] == target:
            args[-1:-1] = ['-write_xing', '0']  # Simulate unindexed encoder output.
        result = subprocess.run(args, check=True, capture_output=True, timeout=30)
        if scenario == 'bad_output' and command[-1] == target:
            truncate_frame(target, probe)
        worker.check(cancelled)
        return result

    def media_probe(binary, path, **kwargs):
        data = json.loads(subprocess.check_output([binary, '-v', 'error', '-show_streams',
            '-show_format', '-of', 'json', str(path)], timeout=30))
        s = data['streams'][0]
        return data['format']['format_name'].split(',')[0], False, [SimpleNamespace(
            index=s['index'], codec=s['codec_name'], sample_rate=int(s['sample_rate']),
            channels=s['channels'], pcm_bits=s.get('bits_per_sample', 0))]

    def wav_info(path):
        with wave.open(str(path), 'rb') as w:
            return SimpleNamespace(rate=w.getframerate(), channels=w.getnchannels(), frames=w.getnframes())

    substitutions = dict(time=time, regular=lambda p: p.stat(), file_identity=lambda s: (s.st_ino, s.st_size),
        ConversionPreset=Preset, output_name=lambda row: target.name, processors=processors, verified_reader=reader,
        stream_hash=lambda f, cancelled: sha256(f.read()).hexdigest(), _run=run,
        probe_media=media_probe, wav_info=wav_info, WHITELIST='wav,mp3', OUTPUT_CONTAINERS={'wav': 'wav', 'mp3': 'mp3'})
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
        preset={}, container='mp3' if is_input else 'wav', stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64*1024**2)
    if scenario.startswith('bad'):
        with pytest.raises(AudioError, match='incomplete MP3 audio frame'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == ([] if is_input else [str(target)])
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        reference = subprocess.check_output([ffmpeg, '-v', 'error', '-xerror', '-i', str(target),
            '-map', '0:a:0', '-f', 's16le', 'pipe:1'], timeout=30)
        assert result['decoded_frames'] == len(reference) // (2 * channels)
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert result['sample_rate'] == rate and result['channels'] == channels
        assert len(calls) == 2
    assert not (stage / 'verification.wav').exists()
    assert source.read_bytes() == original
