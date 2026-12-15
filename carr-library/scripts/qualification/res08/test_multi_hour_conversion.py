"""Explicit source-only multi-hour media qualification; not default pytest collection.

Run with scripts/ci_check.py scripts/qualification/res08/test_multi_hour_conversion.py.
All content is generated locally in bounded chunks and deleted per case.
"""
from hashlib import sha256
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits

RATE = 16000
TAIL = 137
MIB = 1024**2
GIB = 1024**3


def digest(path):
    value = sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(MIB), b''):
            value.update(block)
    return value.hexdigest()


def pcm_digest(path):
    value = sha256()
    with wave.open(str(path), 'rb') as stream:
        for block in iter(lambda: stream.readframes(65536), b''):
            value.update(block)
    return value.hexdigest()


@pytest.mark.parametrize('seconds,format,rate,stop_first', [
    (3600, 'wav', RATE, False),
    (3600, 'mp3', RATE, False),
    (7200, 'flac', RATE, True),
    (7200, 'opus', 48000, False),
    (7200, 'm4a', RATE, False),
], ids=['1h-wav', '1h-mp3', '2h-flac-stop-resume', '2h-opus', '2h-m4a'])
def test_multi_hour_product_roundtrip(tmp_path, monkeypatch, seconds, format, rate, stop_first):
    assert shutil.disk_usage(tmp_path).free >= 3 * GIB, 'Isolated long test needs 3 GiB free.'
    with TemporaryDirectory(prefix='res08-', dir=tmp_path) as directory:
        root = Path(directory)
        app = LibraryApp(root / 'library')
        app.create_workspace('Synthetic multi-hour conversion')
        binary = resolve_ffmpeg()
        assert binary is not None, 'Selected local FFmpeg required.'
        broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(
            cpu_slots=2, memory_bytes=GIB, disk_bytes=2 * GIB, min_free_disk_bytes=0))
        service = MediaConversionService(app.root, ffmpeg=binary, broker=broker)
        source = root / 'Довгий матеріал Ω.wav'
        frames = seconds * RATE + TAIL
        with wave.open(str(source), 'wb') as stream:
            stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            positive = struct.pack('<h', 1000) * RATE
            negative = struct.pack('<h', -1000) * RATE
            for second in range(seconds):
                stream.writeframesraw(positive if second % 2 == 0 else negative)
            stream.writeframesraw(struct.pack('<h', 12000) * TAIL)
        before = digest(source)
        inspected = service.inspect([source])[0]
        preset = ConversionPreset(format=format, sample_rate=rate, channels=1,
            bitrate_kbps=96, title='Довгий матеріал Ω', artist='Synthetic', album='RES-08')
        job = service.prepare([MediaChoice(inspected, inspected.streams[0].index, preset)],
            allowance=ConversionAllowance(disk_bytes=GIB, timeout_seconds=180, threads=2))
        job_root = service.root / job
        if stop_first:
            cancelled = [False]
            actual = worker._run

            def stop_after_encode(command, **options):
                result = actual(command, **options)
                if '-progress' in command:
                    cancelled[0] = True
                return result

            with monkeypatch.context() as patch:
                patch.setattr(worker, '_run', stop_after_encode)
                with pytest.raises(InterruptedError):
                    service.run(job, cancelled=lambda: cancelled[0])
            summary = service.verify(job)
            assert summary['status'] == 'cancelled' and summary['completed'] == 0
            assert not list((job_root / 'results').iterdir())
            assert not list(job_root.glob('.work-*')) and broker.snapshot()['leases'] == []
            assert digest(source) == before
        assert service.run(job)['status'] == 'complete'
        result = service.verify(job)['outputs'][0]
        output = job_root / 'results/000001' / result['path']
        assert digest(output) == result['sha256']
        assert (result['sample_rate'], result['channels']) == (rate, 1)
        reopened = service.inspect([output])[0]
        assert len(reopened.streams) == 1 and not reopened.has_video
        assert (reopened.streams[0].sample_rate, reopened.streams[0].channels) == (rate, 1)
        decoded = root / 'decoded.wav'
        run_process([str(binary), '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
            '-protocol_whitelist', 'file', '-i', str(output), '-map', '0:a:0',
            '-vn', '-sn', '-dn', '-c:a', 'pcm_s16le', '-f', 'wav', str(decoded)],
            budget=AudioBudget(timeout=180, max_output_bytes=GIB),
            owned_tree=True, watch=(decoded,))
        expected = frames * rate // RATE
        with wave.open(str(decoded), 'rb') as pcm:
            count = pcm.getnframes()
            assert count == result['decoded_frames']
            assert (pcm.getframerate(), pcm.getnchannels()) == (rate, 1)
            pcm.setpos(count - rate)
            tail = pcm.readframes(rate)
        assert max(sample[0] for sample in struct.iter_unpack('<h', tail)) > 6000
        if format == 'm4a':
            # Raw AAC decoding can expose terminal padding. It is not presentation duration.
            assert 0 <= count - expected <= 1023
        else:
            assert count == expected
        if format in ('wav', 'flac'):
            assert pcm_digest(decoded) == pcm_digest(source)
        assert digest(source) == before
        assert not list(job_root.glob('.work-*')) and broker.snapshot()['leases'] == []
