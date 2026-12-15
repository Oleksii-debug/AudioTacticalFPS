"""Real long material through the existing converter, queue and publication owner."""
from hashlib import sha256
from pathlib import Path
import struct
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget, AudioError
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


RATE = 16000
SECONDS = 600
TAIL = 137
FRAMES = RATE * SECONDS + TAIL


def digest(path):
    h = sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            h.update(block)
    return h.hexdigest()


def pcm_digest(path):
    h = sha256()
    with wave.open(str(path), 'rb') as stream:
        for block in iter(lambda: stream.readframes(65536), b''):
            h.update(block)
    return h.hexdigest()


@pytest.fixture
def long_environment(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic long conversion')
    binary = resolve_ffmpeg()
    assert binary is not None, 'A selected local FFmpeg runtime is required.'
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=binary, broker=broker)
    source = tmp_path / 'Довгий матеріал Ω.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        for i in range(SECONDS):
            stream.writeframesraw(struct.pack('<h', 1000 if i % 2 == 0 else -1000) * RATE)
        stream.writeframesraw(struct.pack('<h', 12000) * TAIL)
    return service, broker, binary, source


def prepare(environment, format='wav', rate=RATE, disk=128 * 1024**2):
    service, _, _, source = environment
    inspection = service.inspect([source])[0]
    preset = ConversionPreset(format=format, sample_rate=rate, channels=1,
        bitrate_kbps=96, title='Довгий матеріал Ω', artist='Synthetic', album='RES-08')
    return service.prepare([MediaChoice(inspection, inspection.streams[0].index, preset)],
        allowance=ConversionAllowance(disk_bytes=disk, timeout_seconds=180, threads=2))


@pytest.mark.parametrize('format,rate', [('wav', RATE), ('flac', RATE),
    ('mp3', RATE), ('opus', 48000), ('m4a', RATE)])
def test_real_ten_minute_conversion_reopens_every_required_format(long_environment,
        tmp_path, format, rate):
    service, broker, binary, source = long_environment
    before = digest(source)
    job = prepare(long_environment, format, rate)
    assert service.run(job)['status'] == 'complete'
    result = service.verify(job)['outputs'][0]
    root = service.root / job
    output = root / 'results/000001' / result['path']
    assert digest(output) == result['sha256']
    assert result['sample_rate'] == rate and result['channels'] == 1
    reopened = service.inspect([output])[0]
    assert len(reopened.streams) == 1 and not reopened.has_video
    assert reopened.streams[0].sample_rate == rate and reopened.streams[0].channels == 1
    decoded = tmp_path / 'decoded.wav'
    run_process([str(binary), '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
        '-protocol_whitelist', 'file', '-i', str(output), '-map', '0:a:0',
        '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le', '-f', 'wav', str(decoded)],
        budget=AudioBudget(timeout=180, max_output_bytes=128 * 1024**2),
        owned_tree=True, watch=(decoded,))
    expected = FRAMES * rate // RATE
    with wave.open(str(decoded), 'rb') as pcm:
        count = pcm.getnframes()
        assert count == result['decoded_frames']
        assert pcm.getframerate() == rate and pcm.getnchannels() == 1
        pcm.setpos(count - rate)
        tail = pcm.readframes(rate)
    assert max(x[0] for x in struct.iter_unpack('<h', tail)) > 6000
    if format == 'm4a':
        # The decoder can expose padded AAC samples; this is not the
        # presentation duration. Report the measured raw frames truthfully.
        assert 0 <= count - expected <= 1023
    else:
        assert count == expected
    if format in ('wav', 'flac'):
        assert pcm_digest(decoded) == pcm_digest(source)
    assert digest(source) == before
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []


def test_long_conversion_stops_at_output_disk_allowance(long_environment):
    service, broker, _, source = long_environment
    before = digest(source)
    job = prepare(long_environment, disk=24 * 1024**2)
    with pytest.raises(AudioError, match='output disk budget'):
        service.run(job)
    root = service.root / job
    summary = service.verify(job)
    assert summary['status'] == 'failed' and summary['completed'] == 0
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    assert digest(source) == before


def test_long_conversion_cancel_after_encode_before_publication_then_resume(long_environment,
        monkeypatch):
    service, broker, _, source = long_environment
    before = digest(source)
    job = prepare(long_environment)
    cancelled = [False]
    actual = worker._run

    def stop_after_encode(command, **options):
        result = actual(command, **options)
        if '-progress' in command:
            cancelled[0] = True
        return result

    monkeypatch.setattr(worker, '_run', stop_after_encode)
    with pytest.raises(InterruptedError):
        service.run(job, cancelled=lambda: cancelled[0])
    root = service.root / job
    summary = service.verify(job)
    assert summary['status'] == 'cancelled' and summary['completed'] == 0
    assert not list((root / 'results').iterdir())
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
    monkeypatch.setattr(worker, '_run', actual)
    assert service.run(job)['status'] == 'complete'
    result = service.verify(job)['outputs'][0]
    assert result['decoded_frames'] == FRAMES
    assert digest(source) == before
    assert not list(root.glob('.work-*')) and broker.snapshot()['leases'] == []
