import struct
import wave

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def header(kind, extent):
    if kind == 'riff':
        return b'RIFF' + struct.pack('<I', extent) + b'WAVE'
    if kind == 'rifx':
        return b'RIFX' + struct.pack('>I', extent) + b'WAVE'
    if kind in ('rf64', 'bw64'):
        return kind.upper().encode() + b'\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, extent, 4, 2, 0)
    return b'FORM' + struct.pack('>I', extent) + (b'AIFF' if kind == 'aiff' else b'AIFC')


@pytest.mark.parametrize('kind', ['riff', 'rifx', 'rf64', 'bw64', 'aiff', 'aifc'])
@pytest.mark.parametrize('truncated', [False, True])
def test_known_extent_is_checked_without_consuming_reader(tmp_path, kind, truncated):
    container = 'aiff' if kind.startswith('aif') else 'wav'
    path = tmp_path / 'record.media'
    path.write_bytes(header(kind, 80 if truncated else 40).ljust(48, b'\0'))
    before = path.read_bytes()
    with path.open('rb') as stream:
        stream.seek(7)
        if truncated:
            with pytest.raises(AudioError, match='declared media container is truncated'):
                worker.check_declared_extent(stream, container)
        else:
            worker.check_declared_extent(stream, container)
        assert stream.tell() == 7
    assert path.read_bytes() == before


@pytest.mark.parametrize('kind', ['riff', 'rifx', 'rf64', 'bw64', 'aiff', 'aifc'])
@pytest.mark.parametrize('unknown', [0, -1])
def test_unknown_streaming_extent_does_not_invent_a_size(tmp_path, kind, unknown):
    container = 'aiff' if kind.startswith('aif') else 'wav'
    value = 0 if unknown == 0 else (2**64 - 1 if kind in ('rf64', 'bw64') else 2**32 - 1)
    path = tmp_path / 'stream.media'
    path.write_bytes(header(kind, value).ljust(48, b'\0'))
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, container)
        assert stream.tell() == 0


def test_real_pcm_wave_aligned_truncation(tmp_path):
    path = tmp_path / 'Запис.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((2, 2, 48000, 0, 'NONE', ''))
        out.writeframes(b'\x11\x22\x33\x44' * 48000)
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, 'wav')
    complete = path.read_bytes()
    path.write_bytes(complete[:-4 * 12000])
    with path.open('rb') as stream:
        with pytest.raises(AudioError, match='declared media container is truncated'):
            worker.check_declared_extent(stream, 'wav')
    assert path.read_bytes() == complete[:-4 * 12000]


def test_other_container_not_interpreted_as_riff(tmp_path):
    path = tmp_path / 'other.media'
    path.write_bytes(header('riff', 100000))
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, 'flac')
        assert stream.tell() == 0


def flac_header(rate, frames):
    return b'fLaC\x80\x00\x00\x22' + b'\0' * 10 + ((rate << 44) | frames).to_bytes(8, 'big') + b'\0' * 16


class _ExtentRestoreStream:
    """Use a real retained file while controlling only its final seek."""

    def __init__(self, stream, *, stop_on_restore=False, restore_error=None,
                 read_error=None, stop_on_read=False):
        self.stream = stream
        self.position = stream.tell()
        self.stop_on_restore = stop_on_restore
        self.restore_error = restore_error
        self.read_error = read_error
        self.stop_on_read = stop_on_read
        self.stopped = False
        self.restores = 0

    def tell(self):
        return self.stream.tell()

    def fileno(self):
        return self.stream.fileno()

    def read(self, size):
        data = self.stream.read(size)
        if self.stop_on_read:
            self.stopped = True
        if self.read_error is not None:
            raise self.read_error
        return data

    def seek(self, offset):
        result = self.stream.seek(offset)
        if offset == self.position:
            self.restores += 1
            if self.stop_on_restore:
                self.stopped = True
            if self.restore_error is not None:
                raise self.restore_error
        return result


@pytest.mark.parametrize('kind', ['flac-known', 'flac-unknown', 'flac-other',
                                  'avi-short', 'avi-finite'])
@pytest.mark.parametrize('settlement', ['normal', 'stop', 'restore-error'])
def test_declared_extent_settles_success_after_reader_restore(tmp_path, kind, settlement):
    payload, container, expected = {
        'flac-known': (flac_header(48000, 48001), 'flac', (48000, 48001)),
        'flac-unknown': (flac_header(48000, 0), 'flac', None),
        'flac-other': (b'other prefix', 'flac', None),
        'avi-short': (b'RIFF', 'avi', None),
        'avi-finite': (b'RIFF' + struct.pack('<I', 8) + b'AVI ' + b'\0' * 4,
                       'avi', None),
    }[kind]
    path = tmp_path / 'Звук Ω.media'
    path.write_bytes(payload)
    failure = OSError('position restoration failed')
    with path.open('rb') as raw:
        raw.seek(7)
        stream = _ExtentRestoreStream(raw, stop_on_restore=settlement == 'stop',
                                      restore_error=failure if settlement == 'restore-error' else None)
        invoke = lambda: worker.check_declared_extent(stream, container,
                                                       cancelled=lambda: stream.stopped)
        if settlement == 'stop':
            with pytest.raises(InterruptedError):
                invoke()
        elif settlement == 'restore-error':
            with pytest.raises(OSError) as exc:
                invoke()
            assert exc.value is failure
        else:
            assert invoke() == expected
        assert stream.restores == 1 and raw.tell() == 7
        assert worker.check_declared_extent(raw, container) == expected
        assert raw.tell() == 7
    assert path.read_bytes() == payload


@pytest.mark.parametrize('fault', ['invalid-header', 'read-error', 'stop-on-read'])
@pytest.mark.parametrize('cleanup_fails', [False, True])
@pytest.mark.parametrize('late_stop', [False, True])
def test_declared_extent_preserves_primary_during_reader_restore(tmp_path, fault, cleanup_fails, late_stop):
    payload = b'fLaC' if fault == 'invalid-header' else flac_header(48000, 48001)
    path = tmp_path / 'Запис Ω.flac'
    path.write_bytes(payload)
    primary = OSError('retained header read failed')
    secondary = OSError('position restoration failed')
    expected_type, message = {
        'invalid-header': (AudioError, 'incomplete FLAC STREAMINFO'),
        'read-error': (OSError, 'retained header read failed'),
        'stop-on-read': (InterruptedError, 'Media conversion stopped'),
    }[fault]
    with path.open('rb') as raw:
        raw.seek(7)
        stream = _ExtentRestoreStream(raw, stop_on_restore=late_stop,
            restore_error=secondary if cleanup_fails else None,
            read_error=primary if fault == 'read-error' else None,
            stop_on_read=fault == 'stop-on-read')
        # An ordinary primary remains authoritative unless Stop arrives during
        # restoration. An existing InterruptedError remains authoritative.
        superseded = late_stop and fault != 'stop-on-read'
        outcome_type = InterruptedError if superseded else expected_type
        outcome_message = 'Media conversion stopped' if superseded else message
        with pytest.raises(outcome_type, match=outcome_message) as exc:
            worker.check_declared_extent(stream, 'flac', cancelled=lambda: stream.stopped)
        if superseded:
            assert 'Media reader operation also failed: ' + expected_type.__name__ in exc.value.__notes__
            assert isinstance(exc.value.__context__, expected_type)
            if fault == 'read-error' and not cleanup_fails:
                assert exc.value.__context__ is primary
        elif fault == 'read-error':
            assert exc.value is primary
        if cleanup_fails:
            assert 'Media reader position restoration also failed: OSError' in exc.value.__notes__
        assert stream.restores == 1 and raw.tell() == 7
        if fault == 'invalid-header':
            with pytest.raises(AudioError, match=message):
                worker.check_declared_extent(raw, 'flac')
        else:
            assert worker.check_declared_extent(raw, 'flac') == (48000, 48001)
        assert raw.tell() == 7
    assert path.read_bytes() == payload



@pytest.mark.parametrize('rate,frames', [(8000, 1), (44100, 48001), (192000, 2**35 + 17), (48000, 0)])
def test_flac_streaminfo_frame_extent(tmp_path, rate, frames):
    path = tmp_path / 'record.flac'
    path.write_bytes(flac_header(rate, frames))
    with path.open('rb') as stream:
        stream.seek(5)
        assert worker.check_declared_extent(stream, 'flac') == ((rate, frames) if frames else None)
        assert stream.tell() == 5


@pytest.mark.parametrize('payload', [b'fLaC', b'fLaC\x81\0\0\x22' + b'\0' * 34, flac_header(0, 10)])
def test_invalid_native_flac_streaminfo(tmp_path, payload):
    path = tmp_path / 'bad.flac'
    path.write_bytes(payload)
    with path.open('rb') as stream:
        with pytest.raises(AudioError, match='Local audio worker failed'):
            worker.check_declared_extent(stream, 'flac')


@pytest.mark.parametrize('observed,passes', [(None, False), (0, False), (1.000021, True), (1.0, False), (1.000042, False)])
def test_flac_extent_rejects_missing_or_wrong_final_progress(monkeypatch, observed, passes):
    from types import SimpleNamespace
    monkeypatch.setattr(worker, 'input_options', lambda fmt: ['-f', fmt])
    def run(command, *, cancelled, budget, progress):
        assert command[-3:] == ['-f', 'null', '-']
        assert command[command.index('-map')+1] == '0:3'
        if observed is not None:
            progress(observed)
    monkeypatch.setattr(worker, '_run', run)
    kwargs = dict(cancelled=lambda: False, budget=SimpleNamespace(threads=1))
    if passes:
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 3, (48000, 48001), **kwargs)
    else:
        with pytest.raises(AudioError, match='declared frame count'):
            worker.verify_flac_extent(['ffmpeg'], 'in.flac', 3, (48000, 48001), **kwargs)


def test_flac_extent_honors_cancel_after_decode(monkeypatch):
    from types import SimpleNamespace
    stop = [False]
    monkeypatch.setattr(worker, 'input_options', lambda fmt: ['-f', fmt])
    def run(command, *, cancelled, budget, progress):
        progress(1)
        stop[0] = True
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(InterruptedError):
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, (48000, 48000),
                                  cancelled=lambda: stop[0], budget=SimpleNamespace(threads=1))


def test_flac_precancel_and_unknown_extent_do_not_launch(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(worker, '_run', lambda *a, **k: pytest.fail('unexpected launch'))
    budget = SimpleNamespace(threads=1)
    worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, None, cancelled=lambda: False, budget=budget)
    with pytest.raises(InterruptedError):
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, (48000, 48000),
                                  cancelled=lambda: True, budget=budget)


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('outer', ['finite', 'zero', 'max'])
@pytest.mark.parametrize('mode', ['valid', 'valid-table', 'short-chunk', 'short-table'])
def test_ds64_payload_and_optional_table_bounds(tmp_path, signature, outer, mode):
    table = b'JUNK' + struct.pack('<Q', 16) if mode == 'valid-table' else b''
    size = 40 if mode in ('valid-table', 'short-chunk') else 28
    entries = 1 if mode in ('valid-table', 'short-table') else 0
    data = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<IQQQI', size, 0, 0, 0, entries) + table
    if outer == 'finite':
        data = data[:20] + struct.pack('<Q', len(data)-8) + data[28:]
    elif outer == 'max':
        data = data[:20] + b'\xff'*8 + data[28:]
    path = tmp_path / 'Україна Ω.wav'
    path.write_bytes(data)
    with path.open('rb') as stream:
        stream.seek(7)
        if mode.startswith('short'):
            with pytest.raises(AudioError, match='declared ds64 chunk or table is truncated'):
                worker.check_declared_extent(stream, 'wav')
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert path.read_bytes() == data


@pytest.mark.parametrize('rate,frames', [(8000, 1), (44100, 48001), (192000, 2**35+17), (48000, 0)])
@pytest.mark.parametrize('mode', ['initial', 'late'])
def test_flac_extent_cancellation_precedes_admission(tmp_path, rate, frames, mode):
    path = tmp_path / 'record.flac'
    path.write_bytes(flac_header(rate, frames))
    with path.open('rb') as stream:
        stream.seek(5)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, 'flac',
                cancelled=lambda: mode == 'initial' or stream.tell() > 5)
        assert stream.tell() == 5


@pytest.mark.parametrize('container', ['wav', 'aiff', 'flac', 'avi', 'asf'])
def test_declared_extent_precancel_does_not_read_or_stat(container):
    class Unreadable:
        def tell(self):
            pytest.fail('Cancelled extent must not touch the stream.')
        def read(self, size):
            pytest.fail('Cancelled extent must not read.')
        def fileno(self):
            pytest.fail('Cancelled extent must not stat.')
        def seek(self, offset):
            pytest.fail('Cancelled extent must not seek.')
    with pytest.raises(InterruptedError):
        worker.check_declared_extent(Unreadable(), container, cancelled=lambda: True)


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('declared_size', [20, 39])
def test_ds64_must_fit_finite_outer_even_with_physical_trailing_bytes(
        tmp_path, signature, declared_size):
    # A complete physical ds64 prefix does not expand the finite container.
    data = signature + b'\xff'*4 + b'WAVEds64' + struct.pack(
        '<IQQQI', 28, declared_size, 0, 0, 0)
    path = tmp_path / 'outer.wav'
    path.write_bytes(data)
    with path.open('rb') as stream:
        stream.seek(7)
        with pytest.raises(AudioError, match='declared ds64 chunk or table is truncated'):
            worker.check_declared_extent(stream, 'wav')
        assert stream.tell() == 7
    assert path.read_bytes() == data


@pytest.mark.parametrize('kind', ['riff', 'rifx', 'rf64', 'bw64', 'aiff', 'aifc'])
@pytest.mark.parametrize('mode', ['complete', 'truncated', 'unknown'])
def test_stop_during_last_media_chunk_header(tmp_path, kind, mode):
    is_aiff = kind.startswith('aif')
    order = '>' if is_aiff or kind == 'rifx' else '<'
    if is_aiff:
        common = struct.pack('>HIH', 1, 2, 16) + bytes.fromhex('400eac44000000000000')
        if kind == 'aifc':
            common += b'NONE'
        fmt = b'COMM' + struct.pack('>I', len(common)) + common
        payload = b'\0' * 8 + b'\x11\x00' * 2
        tag = b'SSND'
    else:
        fmt = b'fmt ' + struct.pack(order + 'IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
        payload = b'\x11\x00' * 2
        tag = b'data'
    size = {'complete': len(payload), 'truncated': len(payload) + 4,
            'unknown': 0xffffffff}[mode]
    body = fmt + tag + struct.pack(order + 'I', size) + payload
    prefix = header(kind, len(header(kind, 0)) + len(body) - 8)
    original = prefix + body
    source = tmp_path / 'Україна Ω.media'
    source.write_bytes(original)
    trigger = len(prefix) + len(fmt)
    container = 'aiff' if is_aiff else 'wav'

    class StopOnHeaderRead:
        stopped = False
        armed = True

        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            position = self.stream.tell()
            result = self.stream.read(size)
            if self.armed and position == trigger and size == 8:
                assert result[:4] == tag
                self.stopped = True
            return result

    with source.open('rb') as raw:
        raw.seek(7)
        stream = StopOnHeaderRead(raw)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, container, cancelled=lambda: stream.stopped)
        assert stream.stopped and raw.tell() == 7
        stream.armed = False
        stream.stopped = False
        if mode == 'truncated':
            with pytest.raises(AudioError, match='truncated'):
                worker.check_declared_extent(stream, container, cancelled=lambda: stream.stopped)
        else:
            assert worker.check_declared_extent(stream, container, cancelled=lambda: stream.stopped) is None
        assert raw.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('kind', ['aiff', 'aifc'])
@pytest.mark.parametrize('invalid_offset', [False, True])
def test_stop_during_aiff_sound_prefix_before_validation(tmp_path, kind, invalid_offset):
    common = struct.pack('>HIH', 1, 2, 16) + bytes.fromhex('400eac44000000000000')
    if kind == 'aifc':
        common += b'NONE'
    fmt = b'COMM' + struct.pack('>I', len(common)) + common
    sound = struct.pack('>II', 5 if invalid_offset else 0, 0) + b'\x11\x00' * 2
    body = fmt + b'SSND' + struct.pack('>I', len(sound)) + sound
    prefix = header(kind, len(header(kind, 0)) + len(body) - 8)
    original = prefix + body
    source = tmp_path / 'Україна Ω.aiff'
    source.write_bytes(original)
    trigger = len(prefix) + len(fmt) + 8
    stopped = False
    armed = True

    class StopOnSoundRead:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            nonlocal stopped
            position = self.stream.tell()
            result = self.stream.read(size)
            if armed and position == trigger and size == 8:
                stopped = True
            return result

    with source.open('rb') as raw:
        raw.seek(7)
        stream = StopOnSoundRead(raw)
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(stream, 'aiff', cancelled=lambda: stopped)
        assert stopped and raw.tell() == 7
        armed = False
        stopped = False
        if invalid_offset:
            with pytest.raises(AudioError, match='invalid AIFF sound offset'):
                worker.check_declared_extent(stream, 'aiff', cancelled=lambda: stopped)
        else:
            assert worker.check_declared_extent(stream, 'aiff', cancelled=lambda: stopped) is None
        assert raw.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('primary_read_failure', [False, True])
def test_declared_extent_restore_propagates_process_control(tmp_path, signal, primary_read_failure):
    payload = b'RIFF' + struct.pack('<I', 8) + b'AVI ' + b'\0' * 4
    path = tmp_path / 'Запис Ω.avi'
    path.write_bytes(payload)
    control = signal('restore interrupted')
    primary = OSError('header read failed') if primary_read_failure else None
    with path.open('rb') as raw:
        raw.seek(7)
        stream = _ExtentRestoreStream(raw, restore_error=control, read_error=primary)
        with pytest.raises(signal) as exc:
            worker.check_declared_extent(stream, 'avi', cancelled=lambda: stream.stopped)
        assert exc.value is control
        assert stream.restores == 1 and raw.tell() == 7
        assert worker.check_declared_extent(raw, 'avi') is None
        assert raw.tell() == 7
    assert path.read_bytes() == payload


@pytest.mark.parametrize('late_stop', [False, True])
def test_declared_extent_restore_failure_settles_new_stop(tmp_path, late_stop):
    payload = b'RIFF' + struct.pack('<I', 8) + b'AVI ' + b'\0' * 4
    path = tmp_path / 'Звук Ω.avi'
    path.write_bytes(payload)
    cleanup = OSError('position restoration failed')
    with path.open('rb') as raw:
        raw.seek(7)
        stream = _ExtentRestoreStream(raw, stop_on_restore=late_stop, restore_error=cleanup)
        if late_stop:
            with pytest.raises(InterruptedError, match='Media conversion stopped') as exc:
                worker.check_declared_extent(stream, 'avi', cancelled=lambda: stream.stopped)
            assert 'Media reader position restoration also failed: OSError' in exc.value.__notes__
        else:
            with pytest.raises(OSError) as exc:
                worker.check_declared_extent(stream, 'avi', cancelled=lambda: stream.stopped)
            assert exc.value is cleanup
        assert stream.restores == 1 and raw.tell() == 7
        assert worker.check_declared_extent(raw, 'avi') is None
        assert raw.tell() == 7
    assert path.read_bytes() == payload

@pytest.mark.parametrize('restore_fails', [False, True], ids=['restore-success', 'restore-failure'])
def test_declared_extent_late_stop_during_restore_wins_over_primary_read_failure(
        tmp_path, restore_fails):
    payload = b'RIFF' + struct.pack('<I', 8) + b'AVI ' + b'\0' * 4
    assert len(payload) == 16
    path = tmp_path / 'Звук Ω.avi'
    path.write_bytes(payload)
    primary = OSError('header read failed')
    cleanup = OSError('position restoration failed') if restore_fails else None
    with path.open('rb') as raw:
        raw.seek(7)
        stream = _ExtentRestoreStream(
            raw, stop_on_restore=True, restore_error=cleanup, read_error=primary
        )
        with pytest.raises(InterruptedError, match='Media conversion stopped') as exc:
            worker.check_declared_extent(stream, 'avi', cancelled=lambda: stream.stopped)
        notes = getattr(exc.value, '__notes__', ())
        assert any('Media reader operation also failed: OSError' in note for note in notes)
        if restore_fails:
            assert any(
                'Media reader position restoration also failed: OSError' in note
                for note in notes
            )
        else:
            assert not any('position restoration also failed' in note for note in notes)
        assert stream.restores == 1 and raw.tell() == 7

        # Retry the exact retained input after the caller handles Stop.
        raw.seek(7)
        assert worker.check_declared_extent(raw, 'avi') is None
        assert raw.tell() == 7
    assert path.read_bytes() == payload

