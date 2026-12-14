"""Finite EBML extents and actual Matroska/WebM conversion boundaries."""
from hashlib import file_digest, sha256
import io
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget, AudioError
from carr_library.audio.media_types import ConversionPreset


HEADER = b'\x1a\x45\xdf\xa3'
SEGMENT = b'\x18\x53\x80\x67'
CLUSTER = b'\x1f\x43\xb6\x75'


def size_vint(size, width=1):
    assert 0 <= size < (1 << (7 * width)) - 1
    return ((1 << (7 * width)) | size).to_bytes(width, 'big')


def unknown_vint(width):
    return ((1 << (7 * width + 1)) - 1).to_bytes(width, 'big')


def element(identity, payload=b'', *, width=1):
    return identity + size_vint(len(payload), width) + payload


def check_bytes(tmp_path, data, *, start=2):
    path = tmp_path / 'extent.mkv'
    path.write_bytes(data)
    with path.open('rb') as stream:
        stream.seek(start)
        worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == start


@pytest.mark.parametrize('width', range(1, 9))
def test_finite_size_all_widths_and_truncated_payload(tmp_path, width):
    data = element(HEADER) + element(SEGMENT, b'payload', width=width)
    check_bytes(tmp_path, data)
    path = tmp_path / 'truncated.mkv'
    path.write_bytes(data[:-1])
    with path.open('rb') as stream:
        stream.seek(3)
        with pytest.raises(AudioError, match='declared Matroska element'):
            worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3


@pytest.mark.parametrize('width', range(1, 9))
def test_unknown_segment_all_widths_does_not_invent_an_extent(tmp_path, width):
    # The body intentionally has no independent document-level length.
    # Its actual decoding remains the caller's responsibility.
    check_bytes(tmp_path, element(HEADER) + SEGMENT + unknown_vint(width) + b'opaque body')


@pytest.mark.parametrize('data', [
    element(HEADER) + element(SEGMENT),
    element(b'\xec', b'global void') + element(HEADER) + element(SEGMENT, b'one'),
    element(HEADER) + element(b'\xbf', b'\0' * 4) + element(SEGMENT, b'one'),
    element(HEADER) + element(SEGMENT, b'one') + element(HEADER) + element(SEGMENT, b'two'),
    element(HEADER) + element(SEGMENT, b'one') + element(b'\xec') + element(SEGMENT, b'two'),
    element(HEADER) + element(SEGMENT, CLUSTER + unknown_vint(1) + b'opaque cluster'),
    element(HEADER) + element(SEGMENT, CLUSTER + unknown_vint(8) + b'opaque cluster'),
    # RFC 9559 permits ID 0x80. This guard checks extents, not a document schema.
    element(b'\x80') + element(HEADER) + element(SEGMENT),
])
def test_global_elements_concatenation_and_unknown_cluster_are_preserved(tmp_path, data):
    check_bytes(tmp_path, data)


@pytest.mark.parametrize('tail', [
    b'\0',                    # No VINT marker.
    b'\x08\0\0\0\0\x80', # Five-byte ID exceeds the Matroska ID allowance.
    b'\x1a',                 # Incomplete four-byte ID.
    SEGMENT,                 # Missing size.
    SEGMENT + b'\0',         # Size has no VINT marker.
    SEGMENT + b'\x40',       # Incomplete two-byte size.
    SEGMENT + b'\x01\0\0', # Incomplete eight-byte size.
    SEGMENT + size_vint(32) + b'short',
    HEADER + unknown_vint(1),
    b'\xec' + unknown_vint(8),
])
def test_invalid_or_truncated_later_element_restores_position(tmp_path, tail):
    path = tmp_path / 'invalid.mkv'
    path.write_bytes(element(HEADER) + element(SEGMENT, b'complete') + tail)
    with path.open('rb') as stream:
        stream.seek(4)
        with pytest.raises(AudioError, match='declared Matroska element'):
            worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 4


@pytest.mark.parametrize('stop_at', [1, 2, 4, 7, 10, 16, 17])
def test_cancellation_during_bounded_headers_restores_position(tmp_path, stop_at):
    path = tmp_path / 'cancel.mkv'
    path.write_bytes(element(HEADER) + element(b'\xec', b'void') + element(SEGMENT, b'body'))
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with path.open('rb') as stream:
        stream.seek(3)
        with pytest.raises(InterruptedError):
            worker.check_matroska_extent(stream, cancelled=cancelled)
        assert stream.tell() == 3
    assert calls == stop_at


def test_initial_cancellation_precedes_metadata_and_payload_io(monkeypatch):
    class Header(io.BytesIO):
        def fileno(self):
            raise AssertionError('Cancelled read must not obtain file metadata.')
        def read(self, size=-1):
            raise AssertionError('Cancelled read must not consume headers or payloads.')
    with Header(SEGMENT + size_vint(0)) as stream:
        stream.seek(1)
        with pytest.raises(InterruptedError):
            worker.check_matroska_extent(stream, cancelled=lambda: True)
        assert stream.tell() == 1


@pytest.mark.parametrize('truncated', [False, True])
def test_large_finite_segment_is_skipped_without_payload_allocation(monkeypatch, truncated):
    payload_size = 2**40
    data = SEGMENT + size_vint(payload_size, 8)
    class Header(io.BytesIO):
        def fileno(self):
            return 1
        def read(self, size=-1):
            assert 0 <= size <= 7
            return super().read(size)
    monkeypatch.setattr(worker, 'os', SimpleNamespace(
        fstat=lambda _: SimpleNamespace(st_size=len(data) + payload_size - int(truncated))))
    with Header(data) as stream:
        if truncated:
            with pytest.raises(AudioError, match='declared Matroska element'):
                worker.check_matroska_extent(stream, cancelled=lambda: False)
        else:
            worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 0


def native_element(data, offset):
    """Independent fixture scanner, only used on complete encoder output."""
    def read(position, identifier=False):
        marker, width = 128, 1
        while not data[position] & marker:
            marker >>= 1
            width += 1
        assert width <= (4 if identifier else 8)
        value = int.from_bytes(data[position:position + width], 'big')
        return (value if identifier else value & ((1 << (7 * width)) - 1)), width
    identity, id_width = read(offset, identifier=True)
    size_offset = offset + id_width
    size, size_width = read(size_offset)
    assert size != (1 << (7 * size_width)) - 1
    payload = size_offset + size_width
    return identity, payload, payload + size, size_offset, size_width


@pytest.fixture(scope='module')
def native_runtime():
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected:
        pytest.skip('Requires the configured local FFmpeg runtime')
    binary = Path(selected).resolve(strict=True)
    probe = binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe')
    def checksum(path):
        with path.open('rb') as stream:
            return file_digest(stream, 'sha256').hexdigest()
    return binary, {'ffmpeg_sha256': checksum(binary), 'ffprobe_sha256': checksum(probe)}


@pytest.fixture(scope='module', params=[('mkv', 'pcm_s16le'), ('webm', 'libopus')],
                ids=['matroska-pcm', 'webm-opus'])
def native_media(request, tmp_path_factory, native_runtime):
    binary, _ = native_runtime
    suffix, codec = request.param
    root = tmp_path_factory.mktemp('matroska-' + suffix)
    source, target = root / 'source.wav', root / ('complete.' + suffix)
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * 144000)
    subprocess.run([str(binary), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-i', str(source), '-map', '0:a:0', '-c:a', codec, '-cluster_time_limit', '100',
        '-cluster_size_limit', '10000', str(target)],
        check=True, capture_output=True, timeout=30)
    data = target.read_bytes()
    offset = 0
    while True:
        segment = native_element(data, offset)
        if segment[0] == 0x18538067:
            break
        offset = segment[2]
    offset = segment[1]
    while True:
        cluster = native_element(data, offset)
        if cluster[0] == 0x1F43B675:
            break
        offset = cluster[2]
    assert cluster[2] < segment[2] <= len(data)
    return suffix, data, segment, cluster


def convert_native(tmp_path, data, suffix, native_runtime):
    binary, processor = native_runtime
    job, stage = tmp_path / 'job', tmp_path / 'stage'
    job.mkdir()
    stage.mkdir()
    retained = job / 'source.media'
    retained.write_bytes(data)
    preset = ConversionPreset(format='wav', sample_rate=48000, channels=1)
    row = {'index': 1, 'name': 'source.' + suffix, 'retained': retained.name,
           'bytes': len(data), 'sha256': sha256(data).hexdigest(),
           'container': 'matroska', 'stream_index': 0, 'preset': preset.to_dict()}
    result = worker.convert_item(job, {'processor': processor}, row, stage, selected=binary,
        cancelled=lambda: False, budget=AudioBudget(timeout=30, max_output_bytes=4 * 1024**2,
            threads=1, max_alloc_bytes=64 * 1024**2, reserve_disk_bytes=0, max_staging_files=32))
    assert retained.read_bytes() == data
    output = stage / result['path']
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert result['decoded_frames'] == 144000
    with wave.open(str(output), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (144000, 48000, 1)
        if suffix == 'mkv':
            assert stream.readframes(144000) == b'\x11\x01' * 144000
    assert not (stage / 'verification.wav').exists()


@pytest.mark.parametrize('size_mode', ['finite', 'unknown-segment', 'unknown-cluster', 'both-unknown'])
def test_actual_native_complete_and_streaming_inputs(tmp_path, native_media, native_runtime, size_mode):
    suffix, original, segment, cluster = native_media
    data = bytearray(original)
    if size_mode in ('unknown-segment', 'both-unknown'):
        offset, width = segment[3:]
        data[offset:offset + width] = unknown_vint(width)
    if size_mode in ('unknown-cluster', 'both-unknown'):
        offset, width = cluster[3:]
        data[offset:offset + width] = unknown_vint(width)
    convert_native(tmp_path, bytes(data), suffix, native_runtime)


def test_actual_native_truncated_segment_rejected_before_encoding(
        tmp_path, native_media, native_runtime, monkeypatch):
    suffix, original, _, cluster = native_media
    damaged = original[:cluster[2]]
    calls = []
    actual_run = worker._run
    def observed(command, **options):
        calls.append(tuple(str(value) for value in command))
        return actual_run(command, **options)
    monkeypatch.setattr(worker, '_run', observed)
    with pytest.raises(AudioError, match='declared Matroska element'):
        convert_native(tmp_path, damaged, suffix, native_runtime)
    assert calls == []
    assert (tmp_path / 'job' / 'source.media').read_bytes() == damaged
    assert list((tmp_path / 'stage').iterdir()) == []


# The Ogg, Matroska and MOV readers share the same cursor-settlement contract.
def _restore_contract_ogg_page():
    raw = (b'OggS\x00\x06' + bytes(8) + (1).to_bytes(4, 'little')
           + bytes(4) + bytes(4) + b'\x01\x01x')
    crc = 0
    for value in raw:
        crc ^= value << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc & 0x80000000 else 0)) & 0xffffffff
    return raw[:22] + crc.to_bytes(4, 'little') + raw[26:]


_RESTORE_READERS = [
    ('ogg', worker.check_ogg_extent, _restore_contract_ogg_page()),
    ('matroska', worker.check_matroska_extent, element(HEADER) + element(SEGMENT)),
    ('mov', worker.check_mov_extent, b'\x00\x00\x00\x08free'),
]


class _ReaderRestoreProbe:
    def __init__(self, stream, position, *, read_error=None, restore_error=None,
                 stop_on_restore=False):
        self.stream = stream
        self.position = position
        self.read_error = read_error
        self.restore_error = restore_error
        self.stop_on_restore = stop_on_restore
        self.read_failed = False
        self.restore_failed = False
        self.restore_attempts = 0
        self.stopped = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        if self.read_error is not None and not self.read_failed:
            self.read_failed = True
            raise self.read_error
        return self.stream.read(size)

    def seek(self, offset, whence=0):
        restoring = (
            whence == 0 and offset == self.position
            and self.stream.tell() != self.position
        )
        if restoring:
            self.restore_attempts += 1
            if self.stop_on_restore:
                self.stopped = True
            if self.restore_error is not None and not self.restore_failed:
                self.restore_failed = True
                raise self.restore_error
        return self.stream.seek(offset, whence)


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
def test_primary_reader_error_survives_ordinary_cursor_restore_failure(
        tmp_path, kind, checker, data):
    path = tmp_path / f'{kind}-primary-restore.bin'
    path.write_bytes(data)
    primary = OSError('injected primary media-reader failure')
    cleanup = OSError('injected cursor restoration failure')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(
            raw, position, read_error=primary, restore_error=cleanup
        )
        with pytest.raises(OSError) as caught:
            checker(probe, cancelled=lambda: False)

        assert caught.value is primary
        assert probe.restore_attempts == 1
        assert any(
            'Media reader position restoration also failed: OSError' in note
            for note in getattr(primary, '__notes__', ())
        )

        # A caller can explicitly reset the cursor and retry the same bytes.
        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
def test_cleanup_only_cursor_restore_failure_is_not_hidden(tmp_path, kind, checker, data):
    path = tmp_path / f'{kind}-cleanup-only.bin'
    path.write_bytes(data)
    cleanup = OSError('injected cursor restoration failure')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(raw, position, restore_error=cleanup)
        with pytest.raises(OSError) as caught:
            checker(probe, cancelled=lambda: False)
        assert caught.value is cleanup
        assert probe.restore_attempts == 1

        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
def test_stop_arriving_during_failed_cursor_restore_wins_with_cleanup_note(
        tmp_path, kind, checker, data):
    path = tmp_path / f'{kind}-late-stop.bin'
    path.write_bytes(data)
    cleanup = OSError('injected cursor restoration failure')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(
            raw, position, restore_error=cleanup, stop_on_restore=True
        )
        with pytest.raises(InterruptedError) as caught:
            checker(probe, cancelled=lambda: probe.stopped)
        assert probe.restore_attempts == 1
        assert any(
            'Media reader position restoration also failed: OSError' in note
            for note in getattr(caught.value, '__notes__', ())
        )

        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
def test_stop_arriving_during_successful_cursor_restore_is_observed(
        tmp_path, kind, checker, data):
    path = tmp_path / f'{kind}-late-stop-success.bin'
    path.write_bytes(data)
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(raw, position, stop_on_restore=True)
        with pytest.raises(InterruptedError):
            checker(probe, cancelled=lambda: probe.stopped)
        assert probe.restore_attempts == 1
        assert raw.tell() == position

    assert path.read_bytes() == data


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
@pytest.mark.parametrize('control_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_process_control_during_cursor_restore_is_never_suppressed(
        tmp_path, kind, checker, data, control_type):
    path = tmp_path / f'{kind}-process-control.bin'
    path.write_bytes(data)
    primary = OSError('injected primary media-reader failure')
    control = control_type('process control during cursor restoration')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(
            raw, position, read_error=primary, restore_error=control
        )
        with pytest.raises(control_type) as caught:
            checker(probe, cancelled=lambda: False)
        assert caught.value is control
        assert probe.restore_attempts == 1
        assert any(
            'Media reader operation also failed: OSError' in note
            for note in getattr(control, '__notes__', ())
        )

        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data

@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
@pytest.mark.parametrize('restore_fails', [False, True], ids=['restore-success', 'restore-failure'])
def test_late_stop_during_cursor_restore_wins_over_primary_reader_failure(
        tmp_path, kind, checker, data, restore_fails):
    path = tmp_path / f'{kind}-late-stop-primary.bin'
    path.write_bytes(data)
    primary = OSError('injected primary media-reader failure')
    cleanup = OSError('injected cursor restoration failure') if restore_fails else None
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(
            raw, position, read_error=primary, restore_error=cleanup,
            stop_on_restore=True
        )
        with pytest.raises(InterruptedError) as caught:
            checker(probe, cancelled=lambda: probe.stopped)

        notes = getattr(caught.value, '__notes__', ())
        assert any('Media reader operation also failed: OSError' in note for note in notes)
        if restore_fails:
            assert any(
                'Media reader position restoration also failed: OSError' in note
                for note in notes
            )
        else:
            assert not any('position restoration also failed' in note for note in notes)
        assert probe.restore_attempts == 1

        # The original bytes remain available for an explicit caller retry.
        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data

class _StopAfterRead:
    def __init__(self, stream, stop_at):
        self.stream, self.stop_at = stream, stop_at
        self.reads = 0
        self.stopped = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        data = self.stream.read(size)
        self.reads += 1
        if self.reads == self.stop_at:
            self.stopped = True
        return data


@pytest.mark.parametrize('raw,stop_at', [
    (b'\x00', 1),
    (b'\x1a', 2),
    (SEGMENT + b'\x00', 3),
    (SEGMENT + b'\x40', 4),
    (SEGMENT + b'\x81', 4),
])
def test_stop_wins_over_late_invalid_read(tmp_path, raw, stop_at):
    path = tmp_path / 'перевірка Ω.mkv'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(1)
        observed = _StopAfterRead(stream, stop_at)
        try:
            with pytest.raises(InterruptedError):
                worker.check_matroska_extent(observed, cancelled=lambda: observed.stopped)
        finally:
            assert stream.tell() == 1
        assert observed.reads == stop_at
        with pytest.raises(AudioError):
            worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1
    assert path.read_bytes() == raw


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4])
def test_stop_at_valid_read_and_fresh_retry(tmp_path, stop_at):
    raw = SEGMENT + b'\x81x'
    path = tmp_path / 'повтор Ω.mkv'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(1)
        observed = _StopAfterRead(stream, stop_at)
        with pytest.raises(InterruptedError):
            worker.check_matroska_extent(observed, cancelled=lambda: observed.stopped)
        assert stream.tell() == 1
        assert observed.reads == stop_at
        worker.check_matroska_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1
    assert path.read_bytes() == raw



@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
@pytest.mark.parametrize('primary_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('control_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_original_process_control_survives_process_control_cursor_restore(
        tmp_path, kind, checker, data, primary_type, control_type):
    path = tmp_path / f'{kind}-primary-and-control-restore.bin'
    path.write_bytes(data)
    primary = primary_type('original parser process-control signal')
    cleanup = control_type('cursor restoration process-control signal')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(
            raw, position, read_error=primary, restore_error=cleanup
        )
        with pytest.raises(primary_type) as caught:
            checker(probe, cancelled=lambda: False)
        assert caught.value is primary
        assert probe.restore_attempts == 1
        assert any(
            'Media reader position restoration also failed: ' + control_type.__name__ in note
            for note in getattr(primary, '__notes__', ())
        )
        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data


@pytest.mark.parametrize('kind,checker,data', _RESTORE_READERS, ids=['ogg', 'matroska', 'mov'])
@pytest.mark.parametrize('control_type', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_process_control_cursor_restore_without_primary_is_not_hidden(
        tmp_path, kind, checker, data, control_type):
    path = tmp_path / f'{kind}-control-only-restore.bin'
    path.write_bytes(data)
    cleanup = control_type('cursor restoration process-control signal')
    position = 3

    with path.open('rb') as raw:
        raw.seek(position)
        probe = _ReaderRestoreProbe(raw, position, restore_error=cleanup)
        with pytest.raises(control_type) as caught:
            checker(probe, cancelled=lambda: False)
        assert caught.value is cleanup
        assert probe.restore_attempts == 1
        raw.seek(position)
        checker(raw, cancelled=lambda: False)
        assert raw.tell() == position

    assert path.read_bytes() == data
