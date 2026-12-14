"""Actual independent playback transforms, source-time mapping and cleanup."""
from array import array
from contextlib import contextmanager
import math
import os
from pathlib import Path
import sys
from threading import Event
import wave

import pytest

from carr_library.audio import playback_processing as module
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations import ResourceBroker, ResourceLimits


@pytest.fixture
def ffmpeg():
    value = resolve_ffmpeg()
    if value is None:
        pytest.fail('Independent playback acceptance requires the prepared local FFmpeg runtime.')
    return value


def tone(path, *, frames=16000, rate=8000, channels=2):
    values = array('h', (round(4000 * math.sin(2 * math.pi * (311 + 176 * channel) * i / rate))
                        for i in range(frames) for channel in range(channels)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    return path


def channel(path, which=0):
    info = wav_info(path)
    values = array('h')
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        values.frombytes(stream.read(info.data_size))
    if sys.byteorder != 'little':
        values.byteswap()
    return values[which::info.channels]


def frequency(values, rate=8000):
    # The fixture is a sustained sine. Exclude boundary/analysis windows; count
    # only observed positive crossings, independently of FFmpeg metadata.
    values = values[len(values) // 4:len(values) * 3 // 4]
    crossings = [i for i in range(1, len(values)) if values[i - 1] <= 0 < values[i]]
    assert len(crossings) > 20
    return (len(crossings) - 1) * rate / (crossings[-1] - crossings[0])


def rms(values):
    return math.sqrt(sum(value * value for value in values) / len(values))


@contextmanager
def prepared(tmp_path, ffmpeg, controls, *, frames=16000, channels=2, **options):
    source = tone(tmp_path / 'original.wav', frames=frames, channels=channels)
    original = source.read_bytes()
    root = tmp_path / 'library'
    root.mkdir(exist_ok=True)
    scratch = tmp_path / 'scratch'
    scratch.mkdir(exist_ok=True)
    value = module.prepare_playback(source, controls, library_root=root,
        ffmpeg=ffmpeg, temporary_parent=scratch, budget=AudioBudget(
            threads=1, max_output_bytes=16 * 1024**2, reserve_disk_bytes=0), **options)
    try:
        yield value
    finally:
        try:
            value.release()
        finally:
            value.close()
        assert source.read_bytes() == original
        assert not list(scratch.iterdir())


@pytest.mark.parametrize('slots,expected_threads', [(1, 1), (4, 2)])
def test_default_budget_honors_cpu_policy_and_keeps_actual_playback_controls(
        tmp_path, ffmpeg, monkeypatch, slots, expected_threads):
    source = tone(tmp_path / 'original.wav')
    original = source.read_bytes()
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir()
    scratch.mkdir()
    broker = ResourceBroker(tmp_path / 'coordinator', limits=ResourceLimits(cpu_slots=slots))
    budget = AudioBudget(max_output_bytes=16 * 1024**2, reserve_disk_bytes=0)
    observed = []
    run_process = module.run_process

    def observe(command, *, budget, **kwargs):
        leases = broker.snapshot()['leases']
        assert len(leases) == 1
        observed.append((leases[0]['request']['cpu_slots'], budget.threads,
                         command[command.index('-threads') + 1],
                         command[command.index('-filter_threads') + 1]))
        return run_process(command, budget=budget, **kwargs)

    monkeypatch.setattr(module, 'run_process', observe)
    value = None
    try:
        value = module.prepare_playback(source,
            module.PlaybackControls(speed=1.5, pitch_semitones=3, volume=.6, pan=-.25),
            library_root=root, budget=budget, broker=broker, ffmpeg=ffmpeg,
            temporary_parent=scratch)
        assert observed == [(expected_threads, expected_threads,
                             str(expected_threads), str(expected_threads))]
        assert budget.threads == 2
        info = wav_info(value.audio)
        assert (info.frames, info.rate, info.channels) == (round(16000 / 1.5), 8000, 2)
        assert abs(frequency(channel(value.audio)) - 311 * 2 ** .25) < 4
        assert value.ready() == value.audio
        assert value.source_to_audio(value.source_duration) == value.audio_duration
    finally:
        if value is not None:
            value.release()
            value.close()
        assert broker.snapshot()['leases'] == []
        assert source.read_bytes() == original
        assert not list(scratch.iterdir())


@pytest.mark.parametrize('speed,pitch,expected', [
    (1, 0, 311), (2, 0, 311), (.5, 0, 311), (1, 12, 622), (1, -12, 155.5),
    (1.5, 7, 311 * 2 ** (7 / 12)),
], ids=['original', 'double-speed', 'half-speed', 'octave-up', 'octave-down', 'independent-combined'])
def test_real_pitch_and_speed_are_independent_and_keep_declared_pcm_duration(
        tmp_path, ffmpeg, speed, pitch, expected):
    with prepared(tmp_path, ffmpeg, module.PlaybackControls(speed=speed, pitch_semitones=pitch)) as value:
        info = wav_info(value.audio)
        assert info.frames == round(value.source_frames / speed) and info.rate == 8000 and info.channels == 2
        assert abs(frequency(channel(value.audio)) - expected) < 4
        right = frequency(channel(value.audio, 1))
        assert abs(right - 487 * 2 ** (pitch / 12)) < 4
        assert value.ready() == value.audio
        assert value.source_to_audio(value.source_duration) == value.audio_duration
        assert value.audio_to_source(value.audio_duration) == value.source_duration
        assert value.source_time_accuracy == ('sample_frames' if (speed, pitch) == (1, 0)
                                              else 'estimated_after_time_stretch')


@pytest.mark.parametrize('volume,pan', [(1, 0), (.25, 0), (0, 0), (1, -1), (1, 1)])
def test_real_volume_mute_and_balance_keep_stereo_source_timing(tmp_path, ffmpeg, volume, pan):
    with prepared(tmp_path, ffmpeg, module.PlaybackControls(volume=volume, pan=pan)) as value:
        before = [channel(value.source, n) for n in (0, 1)]
        after = [channel(value.audio, n) for n in (0, 1)]
        gains = (volume * math.cos(max(0, pan) * math.pi / 2),
                 volume * math.cos(max(0, -pan) * math.pi / 2))
        assert value.audio_frames == value.source_frames
        for original, actual, gain in zip(before, after, gains):
            assert len(original) == len(actual)
            assert abs(rms(actual) - rms(original) * gain) < 2
        if volume == 0:
            assert not any(after[0]) and not any(after[1])


@pytest.mark.parametrize('frames', [1, 17, 79])
def test_short_recordings_stay_valid_bounded_pcm_with_independent_controls(tmp_path, ffmpeg, frames):
    with prepared(tmp_path, ffmpeg, module.PlaybackControls(speed=2, pitch_semitones=3),
                  frames=frames, channels=1) as value:
        assert wav_info(value.audio).frames == max(1, round(frames / 2))
        assert value.audio_frames > 0


@pytest.mark.parametrize('values', [
    {'speed': True}, {'speed': 0}, {'speed': 4.01}, {'speed': float('nan')},
    {'pitch_semitones': 13}, {'volume': 1.01}, {'volume': -1}, {'pan': -1.1},
], ids=['bool-speed', 'zero-speed', 'fast-speed', 'nan-speed', 'pitch', 'loud', 'negative-volume', 'pan'])
def test_control_bounds_do_not_become_arbitrary_filters(values):
    with pytest.raises(ValueError):
        module.PlaybackControls(**values)


def test_source_position_mapping_is_inclusive_monotonic_and_rejects_outside_ranges(tmp_path, ffmpeg):
    with prepared(tmp_path, ffmpeg, module.PlaybackControls(speed=1.7)) as value:
        assert value.source_to_audio(0) == value.audio_to_source(0) == 0
        sequence = [value.source_to_audio(value.source_duration * i / 100) for i in range(101)]
        assert sequence == sorted(sequence)
        for source in [0, .1, .7, 1.5, value.source_duration]:
            actual = value.audio_to_source(value.source_to_audio(source))
            assert abs(actual - source) <= 3 / value.sample_rate
        for bad in (True, -1, float('inf'), value.source_duration + .01):
            with pytest.raises(ValueError):
                value.source_to_audio(bad)
        for bad in (True, -1, float('nan'), value.audio_duration + .01):
            with pytest.raises(ValueError):
                value.audio_to_source(bad)


def test_pinned_derivative_cannot_be_discarded_before_player_release(tmp_path, ffmpeg):
    with prepared(tmp_path, ffmpeg, module.PlaybackControls()) as value:
        with pytest.raises(RuntimeError, match='Stop'):
            value.close()
        assert value.audio.is_file()
        value.release()
        with pytest.raises(ValueError, match='changed'):
            value.ready()
        value.pin()
        assert value.ready().is_file()


def test_delayed_play_checks_pinned_pcm_before_a_native_action(tmp_path, ffmpeg):
    source = tone(tmp_path / 'source.wav')
    root = tmp_path / 'library'
    root.mkdir()
    value = module.prepare_playback(source, module.PlaybackControls(speed=1.5),
        library_root=root, ffmpeg=ffmpeg, budget=AudioBudget(threads=1, reserve_disk_bytes=0))
    offset = wav_info(value.audio).data_offset + 20
    try:
        if os.name == 'nt':
            with pytest.raises(PermissionError):
                with value.audio.open('r+b') as stream:
                    stream.seek(offset)
                    stream.write(b'\x01\x00')
            assert value.ready() == value.audio
            value.release()
        else:
            with value.audio.open('r+b') as stream:
                stream.seek(offset)
                stream.write(b'\x01\x00')
            with pytest.raises(ValueError, match='changed'):
                value.ready()
            with pytest.raises(RuntimeError, match='changed'):
                value.release()
            assert value.invalid
    finally:
        value.release()
        value.close()



@pytest.mark.parametrize('phase', ['late-hash', 'last-progress'])
def test_prepared_pcm_admission_rejects_late_native_change(tmp_path, ffmpeg, monkeypatch, phase):
    source = tone(tmp_path / 'Аудіо – č.wav')
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir()
    scratch.mkdir()
    # Model the native ChangeTime changing at the exact admission boundary.
    # The real verified reader and FFmpeg still run; only this module's
    # observation is injected, so this is not physical device acceptance.
    original_change = module.stream_change_time
    changed = False
    observed = []

    def stamp(stream):
        nonlocal changed
        observed.append(stream)
        if phase == 'late-hash' and len(observed) == 2:
            changed = True
        value = original_change(stream)
        return ('changed', value) if changed else value

    def progress(message):
        nonlocal changed
        if phase == 'last-progress' and message.startswith('Playback controls prepared.'):
            changed = True

    monkeypatch.setattr(module, 'stream_change_time', stamp)
    with pytest.raises(ValueError, match='Prepared playback PCM changed'):
        module.prepare_playback(source, module.PlaybackControls(speed=1.5),
            library_root=root, ffmpeg=ffmpeg, temporary_parent=scratch,
            budget=AudioBudget(threads=1, reserve_disk_bytes=0), progress=progress)
    assert changed and observed and all(stream.closed for stream in observed)
    assert not list(scratch.iterdir())


if os.name != 'nt':
    def test_pin_refuses_same_size_pcm_rewrite_after_hash(tmp_path):
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        temporary = TemporaryDirectory(dir=tmp_path)
        path = tone(Path(temporary.name) / 'Аудіо.wav', frames=17)
        identity = module.file_identity(module.regular_file(path))
        digest = sha256(path.read_bytes()).hexdigest()
        value = module.PreparedPlayback(path, identity, digest, 17, 8000,
            module.PlaybackControls(), path, identity, digest, 17, {}, temporary)
        calls = 0

        def cancelled():
            nonlocal calls
            calls += 1
            # After the payload hash and EOF read, before final identity checks.
            if calls == 5:
                with path.open('r+b') as stream:
                    stream.seek(-2, os.SEEK_END)
                    sample = stream.read(2)
                    stream.seek(-2, os.SEEK_END)
                    stream.write(bytes([sample[0] ^ 1, sample[1]]))
            return False

        try:
            with pytest.raises((ValueError, RuntimeError), match='changed'):
                value.pin(cancelled=cancelled)
            assert calls == 5 and value._reader is None and value._stream is None
        finally:
            value.release()
            value.close()
        assert not path.exists()

def test_final_original_refusal_finishes_before_a_prepared_result_can_escape(tmp_path, ffmpeg, monkeypatch):
    source = tone(tmp_path / 'source.wav')
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir(); scratch.mkdir()
    original, entered = module.verified_reader, []
    @contextmanager
    def verify(path, **kwargs):
        if Path(path) == source:
            entered.append(path)
        refuse = Path(path) == source and len(entered) == 2
        with original(path, **kwargs) as stream:
            yield stream
        if refuse:
            raise RuntimeError('Injected final source refusal')
    monkeypatch.setattr(module, 'verified_reader', verify)
    with pytest.raises(RuntimeError, match='final source refusal'):
        module.prepare_playback(source, module.PlaybackControls(), library_root=root,
            ffmpeg=ffmpeg, temporary_parent=scratch, budget=AudioBudget(threads=1, reserve_disk_bytes=0))
    assert not list(scratch.iterdir())


def test_cancel_after_actual_native_processing_retains_no_private_derivative(tmp_path, ffmpeg, monkeypatch):
    source = tone(tmp_path / 'source.wav')
    before = source.read_bytes()
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir(); scratch.mkdir()
    native, stopped, observed = module.run_process, Event(), []
    def run(*args, **kwargs):
        result = native(*args, **kwargs)
        observed.append(True)
        stopped.set()
        return result
    monkeypatch.setattr(module, 'run_process', run)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.prepare_playback(source, module.PlaybackControls(), library_root=root,
            ffmpeg=ffmpeg, cancelled=stopped.is_set, temporary_parent=scratch,
            budget=AudioBudget(threads=1, reserve_disk_bytes=0))
    assert observed == [True] and source.read_bytes() == before and not list(scratch.iterdir())


def test_pending_owned_cleanup_keeps_inputs_stage_and_admission_until_quiescent(tmp_path, ffmpeg, monkeypatch):
    source = tone(tmp_path / 'source.wav')
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir(); scratch.mkdir()
    broker = ResourceBroker(tmp_path / 'coordinator')
    reserve, held, cleanup = broker.reserve, [False], []
    @contextmanager
    def admitted(*args, **kwargs):
        with reserve(*args, **kwargs) as lease:
            held[0] = True
            try:
                yield lease
            finally:
                held[0] = False
    monkeypatch.setattr(broker, 'reserve', admitted)
    class Owner:
        quiescent_event = Event()
        def close(self):
            assert held[0] and len(list(scratch.iterdir())) == 1
            cleanup.append(True)
            self.quiescent_event.set()
    owner = Owner()
    def pending(*args, **kwargs):
        raise AudioCleanupPending('Injected native cleanup wait', cleanup_owner=owner)
    monkeypatch.setattr(module, 'run_process', pending)
    with pytest.raises(AudioCleanupPending):
        module.prepare_playback(source, module.PlaybackControls(), library_root=root,
            ffmpeg=ffmpeg, broker=broker, temporary_parent=scratch,
            budget=AudioBudget(threads=1, reserve_disk_bytes=0))
    assert cleanup == [True] and not held[0] and not list(scratch.iterdir())


def test_byte_allowance_refuses_before_native_processing(tmp_path, monkeypatch):
    source = tone(tmp_path / 'source.wav')
    root = tmp_path / 'library'; root.mkdir()
    monkeypatch.setattr(module, 'resolve_ffmpeg', lambda *a, **k: pytest.fail('Budget refusal must precede runtime.'))
    with pytest.raises(ValueError, match='byte allowance'):
        module.prepare_playback(source, module.PlaybackControls(speed=.25), library_root=root,
                                budget=AudioBudget(max_output_bytes=4096))


@pytest.mark.parametrize('already_pinned', [False, True], ids=['new-pin', 'existing-pin'])
def test_stop_during_final_prepared_pcm_identity_check(tmp_path, monkeypatch, already_pinned):
    from hashlib import sha256
    from tempfile import TemporaryDirectory
    temporary = TemporaryDirectory(dir=tmp_path)
    path = tone(Path(temporary.name) / 'Аудіо.wav', frames=17)
    original = path.read_bytes()
    identity = module.file_identity(module.regular_file(path))
    digest = sha256(original).hexdigest()
    value = module.PreparedPlayback(path, identity, digest, 17, 8000,
        module.PlaybackControls(), path, identity, digest, 17, {}, temporary)
    stamp = module.stream_change_time
    stopped = Event()
    observed = []
    try:
        if already_pinned:
            value.pin()
        prior_reader, prior_stream = value._reader, value._stream

        def observe(stream):
            result = stamp(stream)
            observed.append(stream)
            if len(observed) == (1 if already_pinned else 2):
                stopped.set()
            return result

        monkeypatch.setattr(module, 'stream_change_time', observe)
        with pytest.raises(InterruptedError, match='Playback preparation cancelled'):
            value.pin(cancelled=stopped.is_set)
        assert stopped.is_set() and observed
        assert value._reader is prior_reader and value._stream is prior_stream
        assert all(stream.closed is (not already_pinned) for stream in observed)
        assert path.read_bytes() == original
        # A fresh explicit request may reuse the unchanged, still-owned PCM.
        stopped.clear()
        monkeypatch.setattr(module, 'stream_change_time', stamp)
        assert value.pin(cancelled=stopped.is_set) is value
        assert value.ready() == path
        assert path.read_bytes() == original
    finally:
        value.release()
        value.close()
    assert not path.exists()


def test_stop_during_final_preparation_readiness_releases_and_can_retry(tmp_path, ffmpeg, monkeypatch):
    source = tone(tmp_path / 'source.wav')
    original = source.read_bytes()
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir(); scratch.mkdir()
    broker = ResourceBroker(tmp_path / 'coordinator')
    stopped, observed = Event(), []
    ready = module.PreparedPlayback.ready

    def stop_after_ready(value):
        result = ready(value)
        observed.append(value)
        stopped.set()
        return result

    monkeypatch.setattr(module.PreparedPlayback, 'ready', stop_after_ready)
    options = dict(library_root=root, ffmpeg=ffmpeg, broker=broker,
        temporary_parent=scratch, budget=AudioBudget(threads=1, reserve_disk_bytes=0),
        cancelled=stopped.is_set)
    try:
        with pytest.raises(InterruptedError, match='Playback preparation cancelled'):
            module.prepare_playback(source, module.PlaybackControls(), **options)
        assert len(observed) == 1 and stopped.is_set()
        assert observed[0]._reader is None and observed[0]._temporary is None
        assert not list(scratch.iterdir()) and broker.snapshot()['leases'] == []
        assert source.read_bytes() == original
    finally:
        for value in observed:
            value.release()
            value.close()
    stopped.clear()
    monkeypatch.setattr(module.PreparedPlayback, 'ready', ready)
    value = module.prepare_playback(source, module.PlaybackControls(), **options)
    try:
        assert value.ready().is_file()
        assert value.audio_frames == value.source_frames
        assert source.read_bytes() == original
    finally:
        value.release()
        value.close()
    assert not list(scratch.iterdir()) and broker.snapshot()['leases'] == []


@contextmanager
def failed_pin_observation(monkeypatch, primary_kind, cleanup_kind):
    """Fault peers around the real verified-reader and real open file."""
    from carr_library import native_file_metadata
    from carr_library.audio import jobs

    failed = Event()
    primary = PermissionError(13, 'Synthetic prepared PCM read failure.')
    cleanup = OSError(5, 'Synthetic prepared PCM cleanup failure.')
    opened, closed, pin_stamps = [], [], []
    open_file = jobs._open_payload_file
    native_stamp = native_file_metadata.stream_change_time
    pin_stamp = module.stream_change_time

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            if primary_kind == 'read':
                failed.set()
                raise primary
            return self.stream.read(size)

        def close(self):
            self.stream.close()
            closed.append(self)
            if failed.is_set() and cleanup_kind == 'close':
                raise cleanup

    def opening(path):
        value = Stream(open_file(path))
        opened.append(value)
        return value

    def final_stamp(stream):
        if failed.is_set() and cleanup_kind == 'revalidate':
            raise cleanup
        return native_stamp(stream)

    def stop_after_final_stamp(stream):
        stamp = pin_stamp(stream)
        pin_stamps.append(stream)
        if primary_kind == 'stop' and len(pin_stamps) == 2:
            failed.set()
        return stamp

    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_open_payload_file', opening)
        patch.setattr(native_file_metadata, 'stream_change_time', final_stamp)
        patch.setattr(module, 'stream_change_time', stop_after_final_stamp)
        yield failed, primary, opened, closed


@pytest.mark.parametrize('primary_kind', ['stop', 'read'])
@pytest.mark.parametrize('cleanup_kind', ['none', 'revalidate', 'close'])
def test_failed_prepared_pin_preserves_primary_through_real_reader_exit(
        tmp_path, monkeypatch, primary_kind, cleanup_kind):
    from hashlib import sha256
    from tempfile import TemporaryDirectory

    temporary = TemporaryDirectory(dir=tmp_path)
    path = tone(Path(temporary.name) / 'prepared.wav', frames=17)
    raw = path.read_bytes()
    identity = module.file_identity(module.regular_file(path))
    digest = sha256(raw).hexdigest()
    value = module.PreparedPlayback(path, identity, digest, 17, 8000,
        module.PlaybackControls(), path, identity, digest, 17, {}, temporary)
    try:
        with failed_pin_observation(monkeypatch, primary_kind, cleanup_kind) as faults:
            stopped, primary, opened, closed = faults
            expected = InterruptedError if primary_kind == 'stop' else PermissionError
            with pytest.raises(expected) as caught:
                value.pin(cancelled=stopped.is_set if primary_kind == 'stop' else lambda: False)
            if primary_kind == 'read':
                assert caught.value is primary
            else:
                assert str(caught.value) == 'Playback preparation cancelled.'
            if cleanup_kind == 'close':
                assert any('Payload reader close also failed (errno=5)' in note
                           for note in caught.value.__notes__)
            assert stopped.is_set() and len(opened) == 1 and opened == closed
            assert opened[0].stream.closed
        assert value._reader is None and value._stream is None
        assert path.read_bytes() == raw
        # A failed admission did not poison the still-owned temporary PCM.
        assert value.pin() is value and value.ready() == path
        assert path.read_bytes() == raw
    finally:
        value.release()
        value.close()
    assert not path.exists()


def test_prepare_playback_failed_pin_keeps_stop_and_allows_fresh_preparation(
        tmp_path, ffmpeg, monkeypatch):
    from hashlib import sha256

    source = tone(tmp_path / 'original.wav', frames=8000)
    original = source.read_bytes()
    original_identity = module.file_identity(module.regular_file(source))
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir(); scratch.mkdir()
    broker = ResourceBroker(tmp_path / 'coordinator')
    pin = module.PreparedPlayback.pin
    attempted = []

    def stopped_pin(value, *, cancelled):
        attempted.append(value)
        with failed_pin_observation(monkeypatch, 'stop', 'revalidate') as faults:
            stopped, _, opened, closed = faults
            try:
                return pin(value, cancelled=lambda: stopped.is_set() or cancelled())
            finally:
                assert stopped.is_set() and len(opened) == 1 and opened == closed
                assert opened[0].stream.closed

    options = dict(library_root=root, ffmpeg=ffmpeg, broker=broker,
        temporary_parent=scratch, budget=AudioBudget(threads=1, reserve_disk_bytes=0))
    with monkeypatch.context() as patch:
        patch.setattr(module.PreparedPlayback, 'pin', stopped_pin)
        with pytest.raises(InterruptedError, match='Playback preparation cancelled'):
            module.prepare_playback(source, module.PlaybackControls(speed=1.25), **options)
    assert len(attempted) == 1
    assert attempted[0]._reader is None and attempted[0]._temporary is None
    assert not list(scratch.iterdir()) and broker.snapshot()['leases'] == []
    assert source.read_bytes() == original
    assert module.file_identity(module.regular_file(source)) == original_identity

    value = module.prepare_playback(source, module.PlaybackControls(speed=1.25), **options)
    try:
        assert value.ready().is_file()
        assert value.source_sha256 == sha256(original).hexdigest()
        assert (value.source_frames, value.audio_frames) == (8000, 6400)
        info = wav_info(value.audio)
        assert (info.frames, info.rate, info.channels) == (6400, 8000, 2)
    finally:
        value.release()
        value.close()
    assert not list(scratch.iterdir()) and broker.snapshot()['leases'] == []
    assert source.read_bytes() == original
    assert module.file_identity(module.regular_file(source)) == original_identity


@pytest.mark.parametrize('phase,replacement,expected_reads', [
    (1, None, 1), (1, b'', 1), (2, None, 2), (2, b'!', 2),
], ids=['payload-data', 'payload-empty', 'tail-eof', 'tail-extra'])
def test_stop_at_prepared_pcm_reads_keeps_primary_and_allows_retry(
        tmp_path, monkeypatch, phase, replacement, expected_reads):
    from hashlib import sha256
    from tempfile import TemporaryDirectory
    from carr_library.audio import jobs

    temporary = TemporaryDirectory(dir=tmp_path)
    path = tone(Path(temporary.name) / 'prepared.wav', frames=17)
    raw = path.read_bytes()
    identity = module.file_identity(module.regular_file(path))
    digest = sha256(raw).hexdigest()
    value = module.PreparedPlayback(path, identity, digest, 17, 8000,
        module.PlaybackControls(), path, identity, digest, 17, {}, temporary)
    stopped = Event()
    reads, opened, closed = [], [], []
    real_open = jobs._open_payload_file

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            reads.append(size)
            if len(reads) == phase:
                stopped.set()
                if replacement is not None:
                    return replacement
            return data

        def close(self):
            self.stream.close()
            closed.append(self)

    def opening(selected):
        stream = Stream(real_open(selected))
        opened.append(stream)
        return stream

    try:
        with monkeypatch.context() as patch:
            patch.setattr(jobs, '_open_payload_file', opening)
            with pytest.raises(InterruptedError, match='Playback preparation cancelled'):
                value.pin(cancelled=stopped.is_set)
            assert stopped.is_set()
            assert reads == ([len(raw)] if expected_reads == 1 else [len(raw), 1])
            assert len(opened) == 1 and opened == closed and opened[0].stream.closed
            assert value._reader is None and value._stream is None
            assert path.read_bytes() == raw

        stopped.clear()
        assert value.pin(cancelled=stopped.is_set) is value
        assert value.ready() == path
        assert path.read_bytes() == raw
    finally:
        value.release()
        value.close()
    assert not path.exists()
