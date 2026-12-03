"""Actual FFmpeg; controlled leases, processor admission and verification reader."""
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


def truncate_packet_prefix(path, probe):
    packets = json.loads(subprocess.check_output([probe, '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)], timeout=30))['packets']
    packet = packets[len(packets)//2]
    with path.open('r+b') as stream:
        stream.truncate(int(packet['pos']) + int(packet['size']))


@pytest.mark.parametrize('rate', [16000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('scenario', ['valid_input', 'bad_input', 'valid_output', 'bad_output'])
def test_mov_conversion_boundary(tmp_path, monkeypatch, rate, channels, scenario):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('local FFmpeg unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    is_input = scenario.endswith('input')
    source = job / ('джерело.m4a' if is_input else 'джерело.wav')
    target = stage / ('результат.wav' if is_input else 'результат.m4a')
    command = [ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', f'sine=sample_rate={rate}:duration=2',
        '-ac', str(channels), '-c:a', 'aac' if is_input else 'pcm_s16le']
    if is_input:
        command += ['-movflags', '+faststart']
    subprocess.run([*command, str(source)], check=True, capture_output=True, timeout=30)
    if scenario == 'bad_input':
        truncate_packet_prefix(source, probe)
    original = source.read_bytes()
    calls = []

    class Preset:
        format = 'wav' if is_input else 'm4a'
        sample_rate = rate
        pcm_bits = 16
        bitrate_kbps = 96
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
        # Force the damaged-output fixture to retain its front-loaded index;
        # the production mux options for correct outputs are left unchanged.
        if scenario == 'bad_output' and command[-1] == target:
            args[-1:-1] = ['-movflags', '+faststart']
        result = subprocess.run(args, check=True, capture_output=True, timeout=30)
        if scenario == 'bad_output' and command[-1] == target:
            truncate_packet_prefix(target, probe)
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
        probe_media=media_probe, wav_info=wav_info, WHITELIST='wav,mov', OUTPUT_CONTAINERS={'wav': 'wav', 'm4a': 'mov'})
    for key, value in substitutions.items():
        monkeypatch.setattr(worker, key, value, raising=False)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(),
        preset={}, container='mov' if is_input else 'wav', stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64*1024**2)
    if scenario.startswith('bad'):
        with pytest.raises(AudioError, match='declared MOV box'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert calls == ([] if is_input else [str(target)])
    else:
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert result['decoded_frames'] > 0
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert result['sample_rate'] == rate and result['channels'] == channels
        assert len(calls) == 2
    assert not (stage / 'verification.wav').exists()
    assert source.read_bytes() == original
