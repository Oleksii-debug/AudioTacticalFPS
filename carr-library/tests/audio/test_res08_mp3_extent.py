import json
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker
from carr_library.audio.media_worker import check_mp3_extent
from carr_library.audio.capture_types import AudioError


def validate(path, *, cancelled=lambda: False):
    with path.open('rb') as stream:
        stream.seek(2)
        try:
            check_mp3_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 2


@pytest.mark.parametrize('rate', [8000, 22050, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('vbr', [False, True])
@pytest.mark.parametrize('xing', [False, True])
def test_real_mp3_byte_extent(tmp_path, rate, channels, vbr, xing):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    ffprobe = Path(ffmpeg).with_name('ffprobe' + Path(ffmpeg).suffix)
    assert ffprobe.is_file(), 'FFprobe must accompany the selected FFmpeg runtime'
    path = tmp_path / 'джерело.mp3'
    options = ['-q:a', '4'] if vbr else ['-b:a', '32k' if rate < 32000 else '64k']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=3', '-ac', str(channels),
        '-c:a', 'libmp3lame', *options, '-write_xing', str(int(xing)), str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    # Use the independent demuxer on the intact source, not a byte midpoint
    # or the production frame-size helper. Test both sides of the contract.
    probe = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)],
        check=True, capture_output=True)
    packets = json.loads(probe.stdout)['packets']
    assert len(packets) >= 4
    middle = len(packets) // 2
    boundary = int(packets[middle]['pos'])
    size = int(packets[middle]['size'])
    assert int(packets[middle-1]['pos']) + int(packets[middle-1]['size']) == boundary
    assert boundary + size == int(packets[middle+1]['pos'])
    assert size > 4 and 0 < boundary < boundary + size < len(original)
    prefix = original[:boundary]
    path.write_bytes(prefix)
    if xing:
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
    else:
        validate(path)  # No independent total; a complete frame prefix is ambiguous.
    assert path.read_bytes() == prefix
    for cut in (boundary + 4, boundary + size - 1):
        damaged = original[:cut]
        path.write_bytes(damaged)
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
        assert path.read_bytes() == damaged


@pytest.mark.parametrize('raw', [b'ID3\x03\x00\x00\x00\x00\x01\x00',
    b'ID3\x04\x00\x10\x00\x00\x00\x01'])
def test_truncated_id3_extent(tmp_path, raw):
    path = tmp_path / 'tag.mp3'
    path.write_bytes(raw)
    with pytest.raises(AudioError, match='declared MP3'):
        validate(path)


def test_cancellation_restores_position(tmp_path):
    path = tmp_path / 'cancel.mp3'
    path.write_bytes(b'unknown')
    def cancelled():
        raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        validate(path, cancelled=cancelled)


# MPEG-2 Layer III, mono, 24 kHz / 64 kbit/s: independently known 192-byte frame.
_FRAME_BYTES = 192
_FRAME = bytes.fromhex('fff384c0') + bytes(_FRAME_BYTES - 4)
_LONG_FRAMES = 4096


class _MP3RestoreProbe:
    def __init__(self, stream, position, *, fail_restore=False, stop_on_restore=False, restore_error=None):
        self.stream = stream
        self.position = position
        self.fail_restore = fail_restore
        self.stop_on_restore = stop_on_restore
        self.restore_error = restore_error
        self.failed = False
        self.restore_attempts = 0
        self.stop_requested = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def seek(self, offset, whence=0):
        restoring = (
            whence == 0 and offset == self.position
            and self.stream.tell() != self.position
        )
        if restoring:
            self.restore_attempts += 1
            if self.stop_on_restore:
                self.stop_requested = True
            if self.restore_error is not None and not self.failed:
                self.failed = True
                raise self.restore_error
            if self.fail_restore and not self.failed:
                self.failed = True
                raise OSError('injected MP3 reader position restoration failure')
        return self.stream.seek(offset, whence)


def _minimal_mp3_with_id3():
    return b'ID3\x04\x00\x00\x00\x00\x00\x00' + _FRAME


def test_mp3_extent_preserves_primary_error_when_cursor_restore_fails_and_retries(
    tmp_path, monkeypatch
):
    path = tmp_path / 'mp3-restore.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)
    primary = InterruptedError('injected Stop during MP3 frame-count scan')

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(stream, 2, fail_restore=True)

        def fail_scan(*args, **kwargs):
            raise primary

        with monkeypatch.context() as patch:
            patch.setattr(media_worker, '_mp3_check_frame_count', fail_scan)
            with pytest.raises(InterruptedError) as caught:
                check_mp3_extent(wrapped, cancelled=lambda: False)

        assert caught.value is primary
        assert wrapped.restore_attempts == 1
        assert any(
            'MP3 reader position restoration also failed: OSError' in note
            for note in getattr(primary, '__notes__', ())
        )
        assert stream.tell() != 2
        stream.seek(2)

        # The failed cleanup is one-shot; a clean retry restores the cursor.
        check_mp3_extent(wrapped, cancelled=lambda: False)
        assert wrapped.restore_attempts == 2
        assert stream.tell() == 2

    assert path.read_bytes() == data


def test_mp3_extent_does_not_hide_cleanup_only_failure_and_retries(tmp_path):
    path = tmp_path / 'mp3-cleanup-only.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(stream, 2, fail_restore=True)
        with pytest.raises(OSError, match='injected MP3 reader position restoration failure'):
            check_mp3_extent(wrapped, cancelled=lambda: False)
        assert wrapped.restore_attempts == 1
        stream.seek(2)

        check_mp3_extent(wrapped, cancelled=lambda: False)
        assert wrapped.restore_attempts == 2
        assert stream.tell() == 2

    assert path.read_bytes() == data


def test_mp3_extent_observes_stop_arriving_during_cursor_restore(tmp_path):
    path = tmp_path / 'mp3-stop-on-restore.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(stream, 2, stop_on_restore=True)
        with pytest.raises(InterruptedError):
            check_mp3_extent(wrapped, cancelled=lambda: wrapped.stop_requested)
        assert wrapped.restore_attempts == 1
        assert stream.tell() == 2

    assert path.read_bytes() == data



@pytest.mark.parametrize('indexed', [False, True])
@pytest.mark.parametrize('mode', ['exact', 'partial', 'missing', 'cancel'])
def test_long_mp3_scan_bounded_checkpoints(tmp_path, indexed, mode):
    path = tmp_path / 'довгий потік.mp3'
    data = _FRAME * _LONG_FRAMES
    if indexed:
        # Mono MPEG-2 unprotected header: Xing starts at byte 13.
        info = bytearray(_FRAME)
        info[13:25] = b'Info' + (1).to_bytes(4, 'big') + _LONG_FRAMES.to_bytes(4, 'big')
        data = bytes(info) + data
    if mode == 'partial':
        data = data[:-1]
    elif mode == 'missing':
        data = data[:-_FRAME_BYTES]
    path.write_bytes(data)
    offsets = []
    with path.open('rb') as stream:
        stream.seek(2)

        def cancelled():
            offsets.append(stream.tell())
            return mode == 'cancel' and len(offsets) == 36

        if mode == 'cancel':
            with pytest.raises(InterruptedError):
                check_mp3_extent(stream, cancelled=cancelled)
            assert len(offsets) == 36
            assert 32 * _FRAME_BYTES < offsets[-1] <= 4 * 32 * _FRAME_BYTES + _FRAME_BYTES
        elif mode == 'partial' or (mode == 'missing' and indexed):
            with pytest.raises(AudioError, match='declared MP3'):
                check_mp3_extent(stream, cancelled=cancelled)
        else:
            check_mp3_extent(stream, cancelled=cancelled)
        assert stream.tell() == 2
    if mode != 'cancel':
        # Eager first-block checks preserve short-scan Stop behavior; later
        # full checks are bounded to one per 32 frames, including final checks.
        assert 159 <= len(offsets) <= 166
    assert all(b - a <= 32 * _FRAME_BYTES for a, b in zip(offsets, offsets[1:]))
    assert path.read_bytes() == data


@pytest.mark.parametrize('mode', ['exact', 'partial', 'cancel'])
def test_long_mp3_id3_boundary_bounded_checkpoints(mode):
    from io import BytesIO
    from carr_library.audio.media_worker import _mp3_id3v1_boundary

    data = _FRAME * _LONG_FRAMES
    if mode == 'partial':
        data = data[:-1]
    stream = BytesIO(data + b'TAG' + bytes(125))
    offsets = []

    def cancelled():
        offsets.append(stream.tell())
        return mode == 'cancel' and len(offsets) == 35

    if mode == 'cancel':
        with pytest.raises(InterruptedError):
            _mp3_id3v1_boundary(stream, 0, len(data), cancelled=cancelled)
        assert len(offsets) == 35
        assert 32 * _FRAME_BYTES < offsets[-1] <= 3 * 32 * _FRAME_BYTES
    else:
        assert _mp3_id3v1_boundary(stream, 0, len(data), cancelled=cancelled) is (mode == 'exact')
        assert 159 <= len(offsets) <= 162
    assert all(b - a <= 32 * _FRAME_BYTES for a, b in zip(offsets, offsets[1:]))


@pytest.mark.parametrize('rate,channels,side', [(24000, 1, 13), (44100, 2, 36)])
@pytest.mark.parametrize('metadata', ['no-count-or-bytes', 'unknown-flags', 'zero-count', 'bytes-only'])
@pytest.mark.parametrize('partial', [False, True])
def test_real_mp3_with_unusable_xing_count_retains_frame_extent(tmp_path, rate, channels, side, metadata, partial):
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'local FFmpeg required for this test'
    ffprobe = Path(ffmpeg).with_name('ffprobe' + Path(ffmpeg).suffix)
    assert ffprobe.is_file()
    path = tmp_path / 'реальний потік Ω.mp3'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=2', '-ac', str(channels),
        '-c:a', 'libmp3lame', '-b:a', '64k', '-write_xing', '1', str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    assert original[:3] == b'ID3'
    tag_size = 0
    for b in original[6:10]:
        assert b < 128
        tag_size = (tag_size << 7) | b
    start = 10 + tag_size + (10 if original[3] == 4 and original[5] & 16 else 0)
    marker = start + side
    assert original[marker:marker + 4] in (b'Info', b'Xing')
    probe = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)],
        check=True, capture_output=True)
    packets = json.loads(probe.stdout)['packets']
    last = packets[-1]
    boundary, size = int(last['pos']), int(last['size'])
    assert size > 4 and boundary + size == len(original)
    data = bytearray(original[:boundary + size - 1] if partial else original)
    flags = {'no-count-or-bytes': 0, 'unknown-flags': 16, 'zero-count': 1, 'bytes-only': 2}[metadata]
    data[marker + 4:marker + 8] = flags.to_bytes(4, 'big')
    data[marker + 8:marker + 12] = (len(data) - start if flags == 2 else 0).to_bytes(4, 'big')
    path.write_bytes(data)
    if partial:
        with pytest.raises(AudioError, match='declared MP3 frame extent is truncated'):
            validate(path)
    else:
        validate(path)
    assert path.read_bytes() == data



@pytest.mark.parametrize('mode', ['damaged', 'valid'])
def test_saved_batch_resume_rejects_historical_truncated_xing_mp3_without_losing_first_result(
    tmp_path, mode
):
    """Replay the preserved APSTEP19-20 old-batch input through the real consumer."""
    from threading import Event
    from hashlib import sha256
    from carr_library.audio.media_conversion import MediaConversionService
    from carr_library.audio.media_types import (
        ConversionAllowance, ConversionPreset, MediaChoice,
    )

    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('the qualified FFmpeg runtime is unavailable')

    source = tmp_path / 'sources'
    library = tmp_path / 'Бібліотека'
    source.mkdir()
    library.mkdir()
    first = source / 'Перший.wav'
    second = source / 'Другий.mp3'
    subprocess.run([
        ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=444:sample_rate=44100:duration=1.5',
        '-ac', '2', '-c:a', 'pcm_s16le', '-y', str(first),
    ], check=True, capture_output=True)
    subprocess.run([
        ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=440:sample_rate=44100:duration=2',
        '-ac', '2', '-c:a', 'libmp3lame', '-b:a', '64k',
        '-write_xing', '1', '-y', str(second),
    ], check=True, capture_output=True)

    # Reproduce the saved old-data fixture: remove Xing's frame-count flags;
    # one case truncates the final byte, the control retains the complete file.
    damaged = bytearray(second.read_bytes())
    assert damaged[:3] == b'ID3'
    tag_size = 0
    for value in damaged[6:10]:
        assert value < 128
        tag_size = (tag_size << 7) | value
    marker = 10 + tag_size + (10 if damaged[3] == 4 and damaged[5] & 16 else 0) + 36
    assert damaged[marker:marker + 4] in (b'Info', b'Xing')
    damaged[marker + 4:marker + 8] = bytes(4)
    second.write_bytes(damaged[:-1] if mode == 'damaged' else damaged)
    subprocess.run([
        ffmpeg, '-v', 'error', '-xerror', '-i', str(second), '-f', 'null', '-',
    ], check=True, capture_output=True)

    def snapshot(root):
        return {
            str(path.relative_to(root)): path.read_bytes()
            for path in root.rglob('*') if path.is_file()
        }

    service = MediaConversionService(library, ffmpeg=ffmpeg)
    rows = service.inspect([first, second])
    choices = [
        MediaChoice(row, row.streams[0].index, ConversionPreset(channels=2))
        for row in rows
    ]
    job_id = service.prepare(
        choices,
        allowance=ConversionAllowance(
            disk_bytes=32 * 1024**2, timeout_seconds=30, threads=1,
        ),
    )
    stop = Event()

    def progress(done, total, message):
        if done == 1:
            stop.set()

    with pytest.raises(InterruptedError):
        service.run(job_id, cancelled=stop.is_set, progress=progress)

    check = service.verify(job_id)
    assert check['completed'] == 1 and check['status'] == 'cancelled'
    job = service.root / job_id
    inputs_before = snapshot(job / 'inputs')
    sources_before = snapshot(source)
    first_result_before = snapshot(job / 'results' / '000001')
    definition_before = (job / 'definition.json').read_bytes()
    assert first_result_before
    second_result_after_first_resume = None

    # The damaged legacy input must fail on two explicit resumes. Its valid
    # no-count Xing control must complete on the first resume and stay complete.
    for attempt in range(2):
        service = MediaConversionService(library, ffmpeg=ffmpeg)
        if mode == 'damaged':
            with pytest.raises(AudioError, match='declared MP3 frame extent is truncated'):
                service.run(job_id)
        else:
            service.run(job_id)

        state = service.verify(job_id)
        if mode == 'damaged':
            assert state['status'] == 'failed' and state['completed'] == 1
            assert not (job / 'results' / '000002').exists()
        else:
            assert state['status'] == 'complete' and state['completed'] == 2
            second_result = snapshot(job / 'results' / '000002')
            if attempt == 0:
                second_result_after_first_resume = second_result
            else:
                assert second_result == second_result_after_first_resume

        assert snapshot(job / 'inputs') == inputs_before
        assert snapshot(source) == sources_before
        assert snapshot(job / 'results' / '000001') == first_result_before
        assert (job / 'definition.json').read_bytes() == definition_before
        assert not list(job.glob('.work-*'))
        for row in state['outputs']:
            output = job / 'results' / f"{row['index']:06d}" / row['path']
            assert sha256(output.read_bytes()).hexdigest() == row['sha256']
            pcm = subprocess.check_output([
                ffmpeg, '-v', 'error', '-i', str(output),
                '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1',
            ])
            assert len(pcm) // (2 * row['channels']) == row['decoded_frames'] > 0


def test_mp3_extent_does_not_swallow_keyboard_interrupt_during_cursor_restore(
    tmp_path, monkeypatch
):
    path = tmp_path / 'mp3-restore-interrupt.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)
    primary = OSError('injected primary MP3 scan failure')
    interrupt = KeyboardInterrupt('user interrupted cursor restoration')

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(stream, 2, restore_error=interrupt)

        def fail_scan(*args, **kwargs):
            raise primary

        with monkeypatch.context() as patch:
            patch.setattr(media_worker, '_mp3_check_frame_count', fail_scan)
            with pytest.raises(KeyboardInterrupt) as caught:
                check_mp3_extent(wrapped, cancelled=lambda: False)

        assert caught.value is interrupt
        assert wrapped.restore_attempts == 1
        assert stream.tell() != 2

        # The one-shot interruption is gone; an explicit retry restores the cursor.
        stream.seek(2)
        check_mp3_extent(wrapped, cancelled=lambda: False)
        assert stream.tell() == 2

    assert path.read_bytes() == data



def test_mp3_extent_stop_during_cursor_restore_failure_preserves_stop_and_retries(tmp_path):
    path = tmp_path / 'mp3-stop-restore-failure.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(stream, 2, fail_restore=True, stop_on_restore=True)
        with pytest.raises(InterruptedError) as caught:
            check_mp3_extent(wrapped, cancelled=lambda: wrapped.stop_requested)

        assert str(caught.value) == 'Media conversion stopped; completed results are retained.'
        assert wrapped.stop_requested and wrapped.restore_attempts == 1
        assert any(
            'MP3 reader position restoration also failed: OSError' in note
            for note in getattr(caught.value, '__notes__', ())
        )
        assert stream.tell() != 2

        # Stop was the primary outcome; a clean explicit retry can restore the cursor.
        wrapped.stop_requested = False
        wrapped.stop_on_restore = False
        stream.seek(2)
        check_mp3_extent(wrapped, cancelled=lambda: wrapped.stop_requested)
        assert wrapped.restore_attempts == 2
        assert stream.tell() == 2

    assert path.read_bytes() == data

@pytest.mark.parametrize('restore_fails', [False, True], ids=['restore-success', 'restore-failure'])
def test_mp3_extent_late_stop_during_restore_wins_over_ordinary_primary_failure(
        tmp_path, monkeypatch, restore_fails):
    path = tmp_path / 'mp3-late-stop-primary.mp3'
    data = _minimal_mp3_with_id3()
    path.write_bytes(data)
    primary = OSError('injected primary MP3 scan failure')
    cleanup = OSError('injected MP3 cursor restoration failure') if restore_fails else None

    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _MP3RestoreProbe(
            stream, 2, stop_on_restore=True, restore_error=cleanup
        )

        def fail_scan(*args, **kwargs):
            raise primary

        with monkeypatch.context() as patch:
            patch.setattr(media_worker, '_mp3_check_frame_count', fail_scan)
            with pytest.raises(InterruptedError) as caught:
                check_mp3_extent(wrapped, cancelled=lambda: wrapped.stop_requested)

        notes = getattr(caught.value, '__notes__', ())
        assert any('MP3 reader operation also failed: OSError' in note for note in notes)
        if restore_fails:
            assert any(
                'MP3 reader position restoration also failed: OSError' in note
                for note in notes
            )
        else:
            assert not any('position restoration also failed' in note for note in notes)
        assert wrapped.restore_attempts == 1

        # Retry the same retained bytes after the caller handles Stop.
        stream.seek(2)
        check_mp3_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 2

    assert path.read_bytes() == data

