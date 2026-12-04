"""Finite AVI truncation must never become a completed media conversion."""
import hashlib
import struct
import subprocess
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


@pytest.mark.parametrize('declared', [4, 40, 0, 0xffffffff])
def test_complete_or_unknown_avi_extent_preserves_reader(tmp_path, declared):
    # A finite first RIFF may be followed by OpenDML AVIX or other data.
    path = tmp_path / 'extent.avi'
    original = (b'RIFF' + struct.pack('<I', declared) + b'AVI ').ljust(48, b'\0')
    path.write_bytes(original)
    with path.open('rb') as stream:
        stream.seek(7)
        assert worker.check_declared_extent(stream, 'avi') is None
        assert stream.tell() == 7
    assert path.read_bytes() == original


def test_truncated_finite_avi_extent_preserves_reader_and_bytes(tmp_path):
    path = tmp_path / 'truncated.avi'
    original = (b'RIFF' + struct.pack('<I', 41) + b'AVI ').ljust(48, b'\0')
    path.write_bytes(original)
    with path.open('rb') as stream:
        stream.seek(7)
        with pytest.raises(AudioError, match='declared media container is truncated'):
            worker.check_declared_extent(stream, 'avi')
        assert stream.tell() == 7
    assert path.read_bytes() == original


@pytest.mark.parametrize('signature,kind,container', [
    (b'RIFF', b'WAVE', 'avi'),
    (b'RIFF', b'AVI ', 'wav'),
    (b'RIFX', b'AVI ', 'avi'),
])
def test_avi_extent_never_reinterprets_another_container(tmp_path, signature, kind, container):
    path = tmp_path / 'other.media'
    path.write_bytes(signature + struct.pack('<I', 100000) + kind)
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, container)
        assert stream.tell() == 0


def _first_audio_chunk_end(raw):
    """Walk the fixture's RIFF/LIST headers; do not search compressed payloads."""
    assert raw[:4] == b'RIFF' and raw[8:12] == b'AVI '
    assert struct.unpack_from('<I', raw, 4)[0] + 8 == len(raw)
    offset = 12
    while offset + 12 <= len(raw):
        name, size = raw[offset:offset + 4], struct.unpack_from('<I', raw, offset + 4)[0]
        end = offset + 8 + size
        assert end <= len(raw)
        if name == b'LIST' and raw[offset + 8:offset + 12] == b'movi':
            first = offset + 12
            assert raw[first:first + 4] == b'00wb'
            payload = struct.unpack_from('<I', raw, first + 4)[0]
            assert 0 < payload < 144000 * 2
            return first + 8 + payload + payload % 2
        offset = end + size % 2
    raise AssertionError('The real AVI fixture has no first audio chunk.')


def test_actual_avi_truncation_retains_completed_item_and_never_publishes_prefix(tmp_path):
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None, 'Prepare the reviewed FFmpeg runtime.'
    wav = tmp_path / 'Джерело.wav'
    samples = b'\x11\x01' * 144000
    with wave.open(str(wav), 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(samples)
    avi = tmp_path / 'Повний запис.avi'
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
                    '-threads', '1', '-i', str(wav), '-c:a', 'pcm_s16le', str(avi)],
                   check=True, capture_output=True, timeout=30)
    original = avi.read_bytes()
    cut = _first_audio_chunk_end(original)
    truncated = tmp_path / 'Обрізаний запис.avi'
    truncated.write_bytes(original[:cut])

    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic AVI conversion')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=1024**3, disk_bytes=64 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    inspected = service.inspect([avi, truncated])
    assert all(item.container == 'avi' for item in inspected)
    preset = ConversionPreset(sample_rate=48000, channels=1)
    job = service.prepare([MediaChoice(item, item.streams[0].index, preset) for item in inspected],
                          allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    with pytest.raises(AudioError, match='declared media container is truncated'):
        service.run(job)
    summary = service.verify(job)
    assert summary['status'] == 'failed' and summary['completed'] == 1
    result = summary['outputs'][0]
    assert result['decoded_frames'] == 144000
    output = service.root / job / 'results' / '000001' / result['path']
    with wave.open(str(output), 'rb') as stream:
        assert stream.readframes(stream.getnframes()) == samples
    before = output.stat().st_ino, output.read_bytes()
    reopened = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    with pytest.raises(AudioError, match='declared media container is truncated'):
        reopened.run(job)
    assert reopened.verify(job)['completed'] == 1
    assert (output.stat().st_ino, output.read_bytes()) == before
    assert not (service.root / job / 'results' / '000002').exists()
    assert broker.snapshot()['leases'] == []
    assert avi.read_bytes() == original and truncated.read_bytes() == original[:cut]
    for row in service.definition(job)['inputs']:
        retained = service.root / job / row['retained']
        assert hashlib.sha256(retained.read_bytes()).hexdigest() == row['sha256']
