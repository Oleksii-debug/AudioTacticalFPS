"""Prepared playback ownership and native-handler policy, without a device claim."""
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import wave

import pytest

from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import file_identity, regular_file
from carr_library.audio.playback import PlaybackStatus
from carr_library.audio.playback_devices import PlaybackDevice
from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.audio.playback_processing import PlaybackControls, PreparedPlayback
from carr_library.audio.player import WavePlayer
from carr_library.ui import playback_controls as module


class _ImmediateInventoryExecutor:
    def submit(self, operation):
        future = Future()
        try:
            future.set_result(operation())
        except Exception as exc:
            future.set_exception(exc)
        return future

    def shutdown(self, wait=False, cancel_futures=True):
        return None


class _InventoryFocus:
    def __init__(self, top=None):
        self.top = top
        self.deleted = False

    def IsBeingDeleted(self):
        return self.deleted


def _prepare_inventory_ui(dialog, call_after):
    window = _InventoryFocus()
    state = [_InventoryFocus(window)]
    dialog.dialog = window
    dialog.wx = SimpleNamespace(
        CallAfter=call_after,
        Window=SimpleNamespace(FindFocus=lambda: state[0]),
        GetTopLevelParent=lambda focus: focus.top)
    return state


def _prepare_immediate_inventory(dialog):
    _prepare_inventory_ui(dialog, lambda callback: callback())
    dialog._playback_inventory_executor = _ImmediateInventoryExecutor()


def test_playback_inventory_worker_is_daemon_and_shutdown_does_not_wait():
    from carr_library.ui.audio_studio import _DaemonSingleWorkerExecutor

    started = threading.Event()
    release = threading.Event()
    executor = _DaemonSingleWorkerExecutor(thread_name_prefix='test-playback-inventory')
    future = executor.submit(lambda: (started.set(), release.wait(), 'finished')[-1])
    try:
        assert started.wait(timeout=2)
        assert executor._thread.daemon
        executor.shutdown(wait=False, cancel_futures=True)
        assert not future.done()
        release.set()
        assert future.result(timeout=2) == 'finished'
        executor._thread.join(timeout=2)
        assert not executor._thread.is_alive()
    finally:
        release.set()
        executor.shutdown(wait=False, cancel_futures=True)


def recording(path):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'PCM'))
        stream.writeframes(b'\x10\x00' * 8000)
    return path


class Device:
    def __init__(self):
        self.snapshot = PlaybackStatus()
        self.plays, self.stops = [], 0
        self.blocked = False
    def status(self):
        return self.snapshot
    def play(self, path, *, start_seconds=0, end_seconds=None, device_id=None):
        info = wav_info(path)
        self.plays.append((Path(path), start_seconds, device_id))
        self.snapshot = PlaybackStatus(state='playing', path=str(path),
            total_frames=info.frames, sample_rate=info.rate, channels=info.channels,
            position_frames=round(start_seconds * info.rate), position_accuracy='completed_buffers')
    def stop(self):
        self.stops += 1
        if self.blocked:
            raise RuntimeError('The actual owned player has not released its file.')
        self.snapshot = replace(self.snapshot, state='stopped', position_frames=0)
    def pause(self):
        self.snapshot = replace(self.snapshot, state='paused')
    def resume(self):
        self.snapshot = replace(self.snapshot, state='playing')


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    root.mkdir()
    source, other = recording(tmp_path / 'source.wav'), recording(tmp_path / 'other.wav')
    player = WavePlayer()
    player.native = Device()
    player.set_playlist([source, other])
    player.play_index(0)
    selected = [True]
    value = module.PlaybackWorkspace(player, source, library_root=root, current=lambda: selected[0])
    prepared = []
    def fake_prepare(path, controls, **kwargs):
        # UI lifecycle test only: actual filters are qualified separately by
        # test_playback_processing against the real local FFmpeg process.
        temporary = TemporaryDirectory(prefix='synthetic-playback-', dir=tmp_path)
        target = Path(temporary.name) / 'pcm.wav'
        shutil.copyfile(path, target)
        info = wav_info(path)
        result = PreparedPlayback(path, file_identity(regular_file(path)),
            sha256(Path(path).read_bytes()).hexdigest(), info.frames, info.rate, controls,
            target, file_identity(regular_file(target)), sha256(target.read_bytes()).hexdigest(),
            info.frames, {'test_only': True}, temporary)
        result.pin()
        prepared.append(result)
        return result
    monkeypatch.setattr(module, 'prepare_playback', fake_prepare)
    yield value, selected, prepared, (source, other)
    value.player.native.blocked = False
    value.close(restore=False)


def prepare(value):
    value.begin(AudioBudget(threads=1, reserve_disk_bytes=0))
    return value.prepare(PlaybackControls(speed=1.5, pitch_semitones=3, volume=.5, pan=-.2))


def test_close_without_preparation_does_not_change_existing_queue_or_playback(workspace):
    value, current, copies, paths = workspace
    before = value.player.native.stops
    assert value.close() == []
    assert value.player.playlist == paths and value.player.path == paths[0]
    assert value.player.native.stops == before and value.player.status().state == 'playing'


def test_prepared_file_and_source_readers_survive_until_same_player_confirms_stop(workspace):
    value, current, copies, paths = workspace
    derivative = prepare(value)
    assert not value.player.native.plays[-1][0] == derivative.audio
    value.play(.3)
    assert value.player.native.plays[-1][0] == derivative.audio
    value.player.native.blocked = True
    with pytest.raises(RuntimeError, match='owned player'):
        value.close()
    assert derivative.audio.is_file() and derivative._reader is not None
    assert value.selection.source_owner is not None
    value.player.native.blocked = False
    count = len(value.player.native.plays)
    assert value.close() == []
    assert not derivative.audio.exists() and len(value.player.native.plays) == count
    assert value.player.playlist == paths and value.player.playlist_index == 0


def test_revoked_source_scope_refuses_play_then_closes_without_restoring_or_resuming(workspace):
    value, current, copies, paths = workspace
    derivative = prepare(value)
    before = len(value.player.native.plays)
    current[0] = False
    with pytest.raises(InterruptedError, match='selected library'):
        value.play()
    warnings = value.close()
    assert warnings and value.player.playlist == ()
    assert len(value.player.native.plays) == before and not derivative.audio.exists()


def test_delayed_source_reader_protects_or_detects_the_selected_original(workspace):
    value, current, copies, paths = workspace
    derivative = prepare(value)
    offset = wav_info(paths[0]).data_offset
    if os.name == 'nt':
        with pytest.raises(PermissionError):
            with paths[0].open('r+b') as stream:
                stream.seek(offset)
                stream.write(b'\x30\x00')
        assert value.ready() == derivative.audio
        assert value.close() == []
    else:
        with paths[0].open('r+b') as stream:
            stream.seek(offset)
            stream.write(b'\x30\x00')
        with pytest.raises(ValueError, match='source recording changed'):
            value.ready()
        assert value.close()
    assert not derivative.audio.exists()


def test_cancel_between_preparation_and_adoption_releases_both_readers_and_private_copy(
        workspace, monkeypatch):
    value, current, copies, paths = workspace
    cancelled = threading.Event()
    original = module.prepare_playback
    def stopped(*args, **kwargs):
        result = original(*args, **kwargs)
        cancelled.set()
        return result
    monkeypatch.setattr(module, 'prepare_playback', stopped)
    value.begin(AudioBudget(threads=1, reserve_disk_bytes=0))
    with pytest.raises(InterruptedError, match='cancelled'):
        value.prepare(PlaybackControls(), cancelled=cancelled.is_set)
    assert copies and not copies[-1].audio.exists() and value.selection is None
    offset = wav_info(paths[0]).data_offset
    with paths[0].open('r+b') as stream:
        stream.seek(offset)
        stream.write(b'\x40\x00')


def test_source_final_validation_error_does_not_leak_private_pcm(workspace, monkeypatch):
    value, current, copies, paths = workspace
    original = module.verified_reader
    @contextmanager
    def refuse(*args, **kwargs):
        with original(*args, **kwargs) as stream:
            yield stream
        raise RuntimeError('Injected source reader refusal.')
    monkeypatch.setattr(module, 'verified_reader', refuse)
    derivative = prepare(value)
    assert value.close()
    assert not derivative.audio.exists() and value.selection is None


def test_pending_close_owner_waits_for_actual_future_before_touching_player(workspace, monkeypatch):
    value, current, copies, paths = workspace
    window = module.PlaybackControlsDialog.__new__(module.PlaybackControlsDialog)
    window.workspace, window._retained, window._cleanup_lock = value, None, threading.Lock()
    future = window._future = Future()
    attempts, owners = [], []
    def retained(attempt, *, message):
        attempts.append(attempt)
        owners.append(SimpleNamespace(quiescent_event=threading.Event()))
        return SimpleNamespace(cleanup_owner=owners[-1])
    monkeypatch.setattr(module, 'pending_cleanup', retained)
    window._retain_cleanup()
    window._retain_cleanup()
    before = value.player.native.stops
    assert len(attempts) == 1 and attempts[0]() is False
    assert value.player.native.stops == before and not value.closed
    future.set_result(None)
    attempts[0]()
    assert value.closed


def test_observer_failure_does_not_replace_real_operation_exception():
    calls = []
    class Observer:
        def bind(self, token):
            class Bound:
                def __enter__(self):
                    calls.append('bound')
                def __exit__(self, *args):
                    calls.append('unbound')
                    raise RuntimeError('Observer ended.')
            return Bound()
    with pytest.raises(ValueError, match='actual operation'):
        with module._observed(Observer(), 'token'):
            raise ValueError('actual operation')
    assert calls == ['bound', 'unbound']


def test_delayed_media_action_rechecks_original_scope_and_keeps_selected_position(workspace):
    value, current, copies, paths = workspace
    prepare(value)
    queued, reports = [], []
    class Progress:
        def media_action(self, action, **kwargs):
            queued.append((action, kwargs))
            return SimpleNamespace(close=lambda: None)
    window = module.PlaybackControlsDialog.__new__(module.PlaybackControlsDialog)
    window.workspace, window.progress = value, Progress()
    window.busy = window.closed = window.close_requested = window._destroyed = False
    window.alive, window._content_request = lambda: current[0], None
    window.report = reports.append
    position = ['.25']
    window.position = SimpleNamespace(GetValue=lambda: position[0])
    window.play()
    position[0] = '.8'
    assert queued and queued[0][1]['alive']()
    queued[0][0]()
    assert value.player.native.plays[-1][1] == .25
    window.play()
    before = len(value.player.native.plays)
    current[0] = False
    assert not queued[-1][1]['alive']()
    queued[-1][0]()
    assert len(value.player.native.plays) == before


@pytest.mark.parametrize('device_index', [0, 1])
def test_actual_studio_hook_reuses_player_executor_and_preserves_timer_intervals(tmp_path, monkeypatch, device_index):
    from carr_library.ui.audio_studio import AudioStudioDialog
    source = recording(tmp_path / 'source.wav')
    root = tmp_path / 'library'; root.mkdir()
    player = WavePlayer(); player.native = Device(); player.set_playlist([source])
    events, calls = [], []
    class Timer:
        def __init__(self, interval): self.interval, self.running = interval, True
        def IsRunning(self): return self.running
        def GetInterval(self): return self.interval
        def Stop(self): self.running = False; events.append(('stop', self.interval))
        def Start(self, interval): self.running = True; events.append(('start', interval))
    frame = SimpleNamespace(library=object(), _closing=False)
    choice = SimpleNamespace(GetSelection=lambda: 0, SetSelection=lambda index: calls.append(('select', index)))
    selected_device = PlaybackDevice(7, 'Synthetic output', 'synthetic-output', 1, 2, 3, 2)
    expected_device = (None, selected_device)[device_index]
    owner = SimpleNamespace(
        busy=False, closed=False, close_pending=False, editing_dirty=False,
        controller=SimpleNamespace(private_root=root, ffmpeg=None, result=None),
        parent=frame, playback=player, playlist_choice=choice, playback_device=SimpleNamespace(GetSelection=lambda: device_index),
        playback_device_ids=[None, 7], playback_device_bindings=[None, selected_device],
        cancelled=threading.Event(), executor=object(),
        operation_progress=object(), dialog=object(), timer=Timer(30000), playback_timer=Timer(500),
        _cancel_content_request=lambda: calls.append('cancel-content'),
        _error=lambda error: pytest.fail(str(error)),
        _refresh_playback_choices=lambda: calls.append('refresh'), refresh_playback=lambda: calls.append('status'))
    owner._selected_playback_binding = AudioStudioDialog._selected_playback_binding.__get__(owner)
    def show(parent, workspace, **kwargs):
        assert parent is owner.dialog and workspace.player is player
        assert workspace.device_id is expected_device
        assert kwargs['executor'] is owner.executor and kwargs['progress'] is owner.operation_progress
        assert owner.busy and not owner.timer.running and not owner.playback_timer.running
        assert kwargs['alive']()
        calls.append('same-player')
        workspace.close()
    monkeypatch.setattr(module, 'show_playback_controls', show)
    AudioStudioDialog.independent_playback(owner)
    assert not owner.busy and events == [('stop', 30000), ('stop', 500), ('start', 30000), ('start', 500)]
    assert 'same-player' in calls and ('select', 0) in calls and player.playlist == (source,)


@pytest.mark.parametrize('parent_destroyed', [False, True], ids=['studio-open', 'studio-destroyed'])
def test_forced_child_destroy_keeps_parent_player_and_timers_owned_until_real_future_quiescence(
        tmp_path, monkeypatch, parent_destroyed):
    from concurrent.futures import ThreadPoolExecutor
    from carr_library.ui.audio_studio import AudioStudioDialog
    source = recording(tmp_path / 'source.wav')
    root = tmp_path / 'library'; root.mkdir()
    player = WavePlayer(); player.native = Device(); player.set_playlist([source])
    started, release, posted = threading.Event(), threading.Event(), threading.Event()
    queued, events, errors, futures = [], [], [], []
    class Timer:
        def __init__(self, interval): self.interval, self.running = interval, True
        def IsRunning(self): return self.running
        def GetInterval(self): return self.interval
        def Stop(self): self.running = False; events.append(('stop', self.interval))
        def Start(self, interval): self.running = True; events.append(('start', interval))
    def post(action):
        queued.append(action)
        posted.set()
    choice = SimpleNamespace(GetSelection=lambda: 0, SetSelection=lambda index: events.append(('select', index)))
    frame = SimpleNamespace(library=object(), _closing=False)
    with ThreadPoolExecutor(max_workers=1) as executor:
        owner = SimpleNamespace(
            busy=False, closed=False, close_pending=False, editing_dirty=False,
            controller=SimpleNamespace(private_root=root, ffmpeg=None, result=None),
            parent=frame, playback=player, playlist_choice=choice, playback_device=choice,
            playback_device_ids=[None], playback_device_bindings=[None],
            cancelled=threading.Event(), executor=executor,
            wx=SimpleNamespace(CallAfter=post), operation_progress=None, dialog=object(),
            timer=Timer(30000), playback_timer=Timer(500), _cancel_content_request=lambda: None,
            _error=errors.append, _refresh_playback_choices=lambda: events.append('refresh'),
            refresh_playback=lambda: events.append('status'))
        owner._selected_playback_binding = AudioStudioDialog._selected_playback_binding.__get__(owner)
        def forced_show(parent, workspace, **kwargs):
            def work():
                workspace.begin(AudioBudget(threads=1, reserve_disk_bytes=0))
                started.set()
                if not release.wait(5):
                    raise AssertionError('Test did not release the actual background operation.')
            future = executor.submit(work)
            futures.append(future)
            assert started.wait(3)
            child = module.PlaybackControlsDialog.__new__(module.PlaybackControlsDialog)
            child.workspace, child._future, child._retained = workspace, future, None
            child._cleanup_lock = threading.Lock()
            child.busy, child.closed, child._destroyed = True, False, False
            child.cancelled = threading.Event()
            child.report = lambda message: None
            child._cancel_content = lambda: None
            child.timer = SimpleNamespace(Stop=lambda: None)
            child.dialog = SimpleNamespace(ShowModal=lambda: 0, Destroy=lambda: None)
            # This executes the actual forced-return finally and hands out the
            # existing retained cleanup owner, not a fabricated completion flag.
            return child.show()
        monkeypatch.setattr(module, 'show_playback_controls', forced_show)
        try:
            AudioStudioDialog.independent_playback(owner)
            assert errors and owner._playback_cleanup_owner is errors[-1].cleanup_owner
            assert owner.busy and not owner.timer.running and not owner.playback_timer.running
            assert not owner._playback_cleanup_owner.quiescent_event.is_set()
            # Re-entry must not borrow/restart the same player while cleanup owns it.
            monkeypatch.setattr(module, 'show_playback_controls',
                lambda *a, **k: pytest.fail('Parent reused an owned player before quiescence.'))
            AudioStudioDialog.independent_playback(owner)
            assert len(futures) == 1 and not futures[0].done()
            owner.closed = parent_destroyed
            release.set()
            assert posted.wait(5)
            assert futures[0].done() and owner.busy
            assert owner._playback_cleanup_owner.quiescent_event.is_set()
            assert not any(event[0] == 'start' for event in events if isinstance(event, tuple))
            for action in tuple(queued):
                action()
                action()  # A repeated notification cannot restart timers twice.
            assert not owner.busy and owner._playback_cleanup_owner is None
            starts = [event for event in events if isinstance(event, tuple) and event[0] == 'start']
            assert starts == ([] if parent_destroyed else [('start', 30000), ('start', 500)])
        finally:
            release.set()
            for future in futures:
                future.result(timeout=5)
            pending = getattr(owner, '_playback_cleanup_owner', None)
            if pending is not None:
                assert pending.quiescent_event.wait(5)


@pytest.mark.parametrize('stage', ['before', 'during'])
@pytest.mark.parametrize('replacement', [False, True], ids=['missing', 'replaced'])
def test_close_revalidates_library_identity_through_playlist_restore(
        workspace, monkeypatch, stage, replacement):
    value, current, copies, paths = workspace
    derivative = prepare(value)
    value.play(.3)
    count = len(value.player.native.plays)
    original = value.player.restore_configuration
    calls = []

    def change_root():
        value.root.rename(value.root.with_name('old-library'))
        if replacement:
            value.root.mkdir()

    def restore(saved, *, cancelled):
        def checked():
            result = cancelled()
            calls.append(result)
            if stage == 'during' and len(calls) == 1:
                change_root()
            return result
        return original(saved, cancelled=checked)

    monkeypatch.setattr(value.player, 'restore_configuration', restore)
    if stage == 'before':
        change_root()
    assert current[0]  # The UI selection alone cannot identify the directory.
    warnings = value.close()
    assert warnings and 'original playlist' in warnings[-1]
    assert value.closed and value.snapshot is None
    assert value.player.playlist == () and value.player.path is None
    assert len(value.player.native.plays) == count
    assert not derivative.audio.exists()
    assert value.close() == []
    if stage == 'during':
        assert calls  # At least one successful guard preceded replacement.


def test_new_stage_admission_refusal_cleans_actual_temporary_directory(tmp_path, monkeypatch):
    from carr_library.audio import playback_processing as processing
    from carr_library.audio.runtime import resolve_ffmpeg

    binary = resolve_ffmpeg()
    assert binary is not None, 'Playback acceptance requires the reviewed local FFmpeg runtime.'
    root, scratch = tmp_path / 'library', tmp_path / 'scratch'
    root.mkdir()
    scratch.mkdir()
    source = recording(tmp_path / 'original.wav')
    original = source.read_bytes()
    checked, refused = processing.checked_directory, []

    def refuse_new_stage(path, **kwargs):
        candidate = Path(path)
        if candidate.name.startswith('.carr-playback-'):
            assert candidate.is_dir() and candidate.parent == scratch.resolve()
            refused.append(candidate)
            raise ValueError('Injected newly owned stage refusal.')
        return checked(path, **kwargs)

    def unexpected_processor(*args, **kwargs):
        pytest.fail('A refused staging directory must not reach native processing.')

    monkeypatch.setattr(processing, 'checked_directory', refuse_new_stage)
    monkeypatch.setattr(processing, 'run_process', unexpected_processor)
    with pytest.raises(ValueError, match='Injected newly owned stage refusal'):
        processing.prepare_playback(source, PlaybackControls(speed=1.25), library_root=root,
            ffmpeg=binary, temporary_parent=scratch,
            budget=AudioBudget(threads=1, max_output_bytes=16 * 1024**2, reserve_disk_bytes=0))
    assert len(refused) == 1 and not refused[0].exists()
    assert not list(scratch.iterdir())
    assert source.read_bytes() == original


def _status_window(workspace, *, language='en', progress=None):
    value, current, copies, paths = workspace
    prepare(value)
    value.play(.2)

    class Text:
        def __init__(self, value=''):
            self.value = value
        def GetValue(self):
            return self.value
        def ChangeValue(self, value):
            self.value = value

    window = module.PlaybackControlsDialog.__new__(module.PlaybackControlsDialog)
    window.workspace, window.progress, window.language = value, progress, language
    window.busy = window.closed = window.close_requested = window._destroyed = False
    window._close_failed = False
    window.alive, window._content_request = lambda: current[0], None
    window.position, window.status = Text('2'), Text()
    window.cancelled = threading.Event()
    window._generation = 1
    window.controls = lambda: None
    return window


@pytest.mark.parametrize('action', ['play', 'seek'])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_invalid_position_stays_readable_while_position_updates_until_success(
        workspace, action, language):
    window = _status_window(workspace, language=language)
    player = window.workspace.player
    before = len(player.native.plays)
    getattr(window, action)()
    error = window.status.GetValue()
    assert error and len(player.native.plays) == before
    for frame in (2400, 4000, 4800):
        player.native.snapshot = replace(player.native.snapshot, position_frames=frame)
        window.tick()
        assert error in window.status.GetValue()
        assert window._state('playing').capitalize() in window.status.GetValue()
        assert str(frame / 8000) in window.status.GetValue()
    window.position.ChangeValue('.3')
    getattr(window, action)()
    assert len(player.native.plays) == before + 1
    window.tick()
    assert error not in window.status.GetValue()


@pytest.mark.parametrize('action', ['pause_resume', 'stop'])
def test_native_action_failure_survives_ticks_until_that_action_succeeds(
        workspace, monkeypatch, action):
    window = _status_window(workspace)
    native = window.workspace.player.native
    method = 'pause' if action == 'pause_resume' else 'stop'

    def fail():
        raise RuntimeError('Synthetic output device refused the requested action.')

    with monkeypatch.context() as failure:
        failure.setattr(native, method, fail)
        getattr(window, action)()
        error = window.status.GetValue()
        assert error == 'Synthetic output device refused the requested action.'
        for _ in range(3):
            window.tick()
            assert error in window.status.GetValue()
    getattr(window, action)()
    window.tick()
    assert error not in window.status.GetValue()


def test_deferred_failed_action_remains_readable_until_queued_retry_actually_runs(workspace):
    queued = []

    class Progress:
        def media_action(self, action, **kwargs):
            queued.append((action, kwargs))
            return SimpleNamespace(close=lambda: None)

    def dispatch(index):
        action, callbacks = queued[index]
        assert callbacks['alive']()
        try:
            action()
        except Exception as exc:
            callbacks['failed'](exc)

    window = _status_window(workspace, progress=Progress())
    window.play()
    dispatch(0)
    error = window.status.GetValue()
    assert error
    window.tick()
    assert error in window.status.GetValue()
    window.position.ChangeValue('.3')
    before = len(window.workspace.player.native.plays)
    window.play()
    window.tick()
    assert len(window.workspace.player.native.plays) == before
    assert error in window.status.GetValue()
    dispatch(1)
    window.tick()
    assert len(window.workspace.player.native.plays) == before + 1
    assert error not in window.status.GetValue()


def test_worker_failure_remains_readable_until_successful_operation_arrives(workspace):
    window = _status_window(workspace)
    failed, succeeded = Future(), Future()
    failed.set_exception(RuntimeError('Synthetic playback worker failed.'))
    succeeded.set_result('accepted')
    received = []
    window._arrived(failed, 1, received.append, None, False)
    error = window.status.GetValue()
    assert error == 'Synthetic playback worker failed.'
    window.tick()
    assert error in window.status.GetValue()
    window._arrived(succeeded, 1, received.append, None, False)
    window.tick()
    assert received == ['accepted']
    assert error not in window.status.GetValue()


def test_deferred_resume_that_no_longer_applies_cannot_clear_a_previous_failure(workspace):
    window = _status_window(workspace)
    window.play()
    error = window.status.GetValue()
    queued = []

    class Progress:
        def media_action(self, action, **kwargs):
            queued.append((action, kwargs))
            return SimpleNamespace(close=lambda: None)

    player = window.workspace.player
    window.progress = Progress()
    player.native.snapshot = replace(player.native.snapshot, state='paused')
    window.pause_resume()
    player.native.snapshot = replace(player.native.snapshot, state='playing')
    action, callbacks = queued[0]
    assert callbacks['alive']()
    action()
    window.tick()
    assert error in window.status.GetValue()
    assert player.status().state == 'playing'


@pytest.mark.parametrize('action', ['play', 'seek'])
def test_invalid_new_position_retires_older_queued_playback(workspace, action):
    queued, retired = [], []

    class Progress:
        def media_action(self, command, **kwargs):
            queued.append((command, kwargs))
            return SimpleNamespace(close=lambda: retired.append('closed'))

    window = _status_window(workspace, progress=Progress())
    player = window.workspace.player
    window.position.ChangeValue('.3')
    window.play()
    pending, callbacks = queued[0]
    assert callbacks['alive']()
    before = len(player.native.plays)

    window.position.ChangeValue('not a position')
    getattr(window, action)()
    error = window.status.GetValue()
    assert error
    # Even a callback already posted before cancellation must not play the
    # superseded position or clear the newer validation error.
    pending()
    window.tick()
    assert len(player.native.plays) == before
    assert error in window.status.GetValue()
    assert retired == ['closed']
    assert not callbacks['alive']()
    assert window._content_request is None and len(queued) == 1


if os.name == 'nt':
    def test_real_short_temp_alias_keeps_prepared_player_controls_current(tmp_path, monkeypatch, request):
        import ctypes
        from ctypes import wintypes
        import tempfile
        from carr_library.audio.runtime import resolve_ffmpeg

        binary = resolve_ffmpeg()
        assert binary is not None, 'Playback acceptance requires the reviewed local FFmpeg runtime.'
        kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
        short_path = kernel.GetShortPathNameW
        short_path.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
        short_path.restype = wintypes.DWORD

        # Installed bulk workspaces may be on a volume that does not generate
        # 8.3 names. Prefer the normal fixture, then try existing user scratch
        # roots; a real short-name ancestor is sufficient. Never change volume
        # settings, mock the Win32 API, or accept an unchanged path.
        roots = [tmp_path, Path(tempfile.gettempdir())]
        local_appdata = os.environ.get('LOCALAPPDATA')
        if local_appdata:
            roots.append(Path(local_appdata) / 'Temp')
        seen = set()
        for root in roots:
            if not root.is_dir():
                continue
            root = root.resolve(strict=True)
            if root in seen:
                continue
            seen.add(root)
            owner = tempfile.TemporaryDirectory(prefix='Prepared Playback Alias Parent ', dir=root)
            try:
                parent = Path(owner.name)
                canonical_parent = parent.resolve(strict=True)
                capacity = short_path(str(canonical_parent), None, 0)
                assert 1 < capacity <= 32768, f'GetShortPathNameW size failed: {ctypes.get_last_error()}'
                buffer = ctypes.create_unicode_buffer(capacity)
                written = short_path(str(canonical_parent), buffer, capacity)
                assert 0 < written < capacity and len(buffer.value) == written
                short_parent = Path(buffer.value)
                if short_parent == canonical_parent:
                    owner.cleanup()
                    continue
                assert short_parent.samefile(canonical_parent)
                assert short_parent.resolve(strict=True) == canonical_parent
            except BaseException:
                owner.cleanup()
                raise
            request.addfinalizer(owner.cleanup)
            break
        else:
            raise AssertionError('Playback acceptance requires a distinct real Windows short path in an owned temporary directory.')
        assert short_parent != canonical_parent
        monkeypatch.setattr(tempfile, 'tempdir', str(short_parent))

        class SourceDevice(Device):
            # Only the device backend is doubled in this source regression.
            # Actual endpoint playback remains in windows_nvda_player_smoke.
            def play(self, *args, start_paused=False, **kwargs):
                super().play(*args, **kwargs)
                if start_paused:
                    self.pause()

        root = tmp_path / 'library'
        root.mkdir()
        source = recording(tmp_path / 'original.wav')
        original = source.read_bytes()
        player = WavePlayer()
        player.native = SourceDevice()
        player.set_playlist([source])
        value = module.PlaybackWorkspace(player, source, library_root=root, ffmpeg=binary)
        try:
            value.begin(AudioBudget(threads=1, max_output_bytes=16 * 1024**2, reserve_disk_bytes=0))
            derivative = value.prepare(PlaybackControls(speed=1.25))
            raw_stage = Path(derivative._temporary.name)
            assert raw_stage.parent == short_parent
            assert raw_stage != derivative.audio.parent
            assert raw_stage.samefile(derivative.audio.parent)
            assert derivative.audio == derivative.audio.resolve(strict=True)
            info = wav_info(derivative.audio)
            assert (info.frames, info.rate, info.channels) == (6400, 8000, 2)
            assert derivative.source_sha256 == sha256(original).hexdigest()
            value.play()
            assert player.path == value.ready() == derivative.audio
            assert player.status().state == 'playing'
            value.pause_resume()
            assert player.status().state == 'paused'
            value.seek(.5)
            assert player.status().state == 'paused' and player.status().position_frames == 3200
            assert player.native.plays[-1][1] == .4
            value.pause_resume()
            assert player.status().state == 'playing'
            value.stop()
            assert player.status().state == 'stopped' and derivative.ready() == derivative.audio
            assert value.close() == []
            assert value.closed and player.playlist == (source.resolve(),)
            assert player.status().state == 'stopped'
            assert not raw_stage.exists() and not derivative.audio.parent.exists()
            assert not list(parent.iterdir())
            assert source.read_bytes() == original
        finally:
            value.close()


@pytest.mark.parametrize('fault', ['cancel', 'scope', 'timeout'])
@pytest.mark.parametrize('cleanup_fails', [False, True])
def test_unadmitted_playback_copy_retains_failed_cleanup_until_reset(workspace, monkeypatch, fault, cleanup_fails):
    value, current, copies, paths = workspace
    original = module.prepare_playback
    original_bytes = paths[0].read_bytes()
    cancelled = threading.Event()
    calls = []

    def interrupted(*args, **kwargs):
        result = original(*args, **kwargs)
        close = result.close

        def close_once():
            calls.append(result)
            if cleanup_fails and len(calls) == 1:
                raise OSError('Injected private PCM cleanup failure.')
            close()

        monkeypatch.setattr(result, 'close', close_once)
        if fault == 'cancel':
            cancelled.set()
        elif fault == 'scope':
            current[0] = False
        else:
            value._deadline = 0
        return result

    monkeypatch.setattr(module, 'prepare_playback', interrupted)
    value.begin(AudioBudget(threads=1, reserve_disk_bytes=0))
    before = len(value.player.native.plays)
    error = TimeoutError if fault == 'timeout' else InterruptedError
    with pytest.raises(error) as caught:
        value.prepare(PlaybackControls(speed=1.5), cancelled=cancelled.is_set)
    derivative = copies[-1]
    assert derivative._reader is None
    assert value.preferred_controls == PlaybackControls()
    assert len(value.player.native.plays) == before
    assert paths[0].read_bytes() == original_bytes
    current[0] = True
    cancelled.clear()
    value._deadline = None

    if cleanup_fails:
        assert isinstance(caught.value.__cause__, OSError)
        assert value.selection.prepared is derivative and derivative.audio.is_file()
        assert value.selection.source_owner is value.selection.source_stream is None
        with pytest.raises(ValueError, match='cleanup still owns'):
            value.ready()
        with pytest.raises(ValueError, match='cleanup still owns'):
            value.play()
        with pytest.raises(ValueError, match='Discard the prepared'):
            value.begin(AudioBudget())
        # Only the existing Reset/Close actions may own this incomplete copy.
        enabled = {}
        def control(name):
            return SimpleNamespace(Enable=lambda flag: enabled.__setitem__(name, bool(flag)))
        window = module.PlaybackControlsDialog.__new__(module.PlaybackControlsDialog)
        window.workspace = value
        window._destroyed = window.busy = window.closed = window._close_failed = False
        window.fields = {'speed': control('speed')}
        window.position = control('position')
        window.buttons = {name: control(name) for name in
                          ('prepare', 'reset', 'play', 'pause', 'seek', 'stop', 'close', 'cancel')}
        window.controls()
        assert enabled['reset'] and enabled['close']
        assert not any(enabled[name] for name in ('prepare', 'play', 'pause', 'seek', 'stop', 'position', 'speed'))
        assert value.reset() == []
        assert calls == [derivative, derivative]
    else:
        assert value.selection is None
        assert calls == [derivative]
    assert value.selection is None and not derivative.audio.exists()
    assert len(value.player.native.plays) == before

    # A subsequent ordinary preparation can reopen, play and close again.
    monkeypatch.setattr(module, 'prepare_playback', original)
    replacement = prepare(value)
    assert replacement is not derivative and value.ready() == replacement.audio
    value.play(.1)
    assert value.player.native.plays[-1][0] == replacement.audio
    value.close()
    assert not replacement.audio.exists() and paths[0].read_bytes() == original_bytes




def test_audio_studio_keeps_stable_output_bindings_and_rejects_invalid_selection(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    selected = PlaybackDevice(3, "Headphones", "opaque-headphones", 1, 2, 3, 2)
    unselectable = PlaybackDevice(4, "Legacy output", "", 1, 2, 3, 2)

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    messages = []
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    _prepare_inventory_ui(dialog, lambda callback: callback())
    dialog._playback_inventory_executor = _ImmediateInventoryExecutor()
    dialog._playback_device_generation = 0
    dialog._playback_inventory_future = None
    dialog.closed = False
    dialog.close_pending = False
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows identity inventory must not enumerate capabilities separately"))
    calls = []

    def inventory():
        calls.append("identity")
        return (unselectable, selected)

    monkeypatch.setattr(devices_module, "output_devices", inventory)
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert calls == ["identity"]
    assert dialog.playback_device_bindings == [None, selected]
    assert dialog.playback_device_ids == [None, 3]
    assert dialog.playback_device.items == ["Windows default output", "Output 4: Headphones"]
    assert dialog.playback_device.selection == 0
    assert messages and messages[-1][1] is True
    assert dialog._selected_playback_binding(0) is None
    assert dialog._selected_playback_binding(1) is selected
    for invalid in (-1, 2, True, None):
        with pytest.raises(ValueError, match="available playback output"):
            dialog._selected_playback_binding(invalid)


def test_audio_studio_hides_explicit_outputs_when_identity_enumeration_fails(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    messages = []
    dialog = object.__new__(AudioStudioDialog)
    _prepare_immediate_inventory(dialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append(message)
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows identity failure must not enumerate capabilities separately"))

    def failed():
        raise RuntimeError("device identity query failed")

    monkeypatch.setattr(devices_module, "output_devices", failed)
    dialog.reload_playback_devices(event=object())
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert "default output remains available" in messages[-1]


def test_audio_studio_reports_no_windows_outputs_from_one_identity_inventory(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    calls = []
    messages = []
    dialog = object.__new__(AudioStudioDialog)
    _prepare_immediate_inventory(dialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows no-device path must not enumerate capabilities separately"))

    def empty_inventory():
        calls.append("identity")
        return ()

    monkeypatch.setattr(devices_module, "output_devices", empty_inventory)
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert calls == ["identity"]
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert messages[-1] == ("Windows reports no audio output device.", True)


def test_audio_studio_keeps_non_windows_capability_path(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    messages = []
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", False)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: {"available": False, "reason": "WinMM is not available here", "devices": []})
    monkeypatch.setattr(devices_module, "output_devices",
                        lambda: pytest.fail("Non-Windows UI must not load the WinMM identity enumerator"))
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert messages[-1] == ("WinMM is not available here", True)


def test_audio_studio_runs_windows_inventory_off_gui_and_discards_stale_generation(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    class DeferredExecutor:
        def __init__(self):
            self.submissions = []

        def submit(self, operation):
            future = Future()
            self.submissions.append((operation, future))
            return future

        def shutdown(self, wait=False, cancel_futures=True):
            return None

    newer = PlaybackDevice(3, "New output", "new-interface", 1, 2, 3, 2)
    older = PlaybackDevice(4, "Old output", "old-interface", 1, 2, 3, 2)
    calls, callbacks, messages = [], [], []
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    dialog.playback_device_bindings = [None]
    dialog.playback_device_ids = [None]
    _prepare_inventory_ui(dialog, callbacks.append)
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    dialog._playback_inventory_executor = DeferredExecutor()
    dialog._playback_device_generation = 0
    dialog._playback_inventory_future = None
    dialog.closed = False
    dialog.close_pending = False
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows inventory must not enumerate capabilities separately"))

    def inventory():
        calls.append(len(calls) + 1)
        return (newer,) if len(calls) == 1 else (older,)

    monkeypatch.setattr(devices_module, "output_devices", inventory)
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    first_operation, first = dialog._playback_inventory_executor.submissions[0]
    assert first.set_running_or_notify_cancel()
    dialog.reload_playback_devices(event=object())
    second_operation, second = dialog._playback_inventory_executor.submissions[1]
    assert calls == []  # neither WinMM inventory ran on the GUI caller
    assert dialog.playback_device.items == ["Windows default output"]

    assert second.set_running_or_notify_cancel()
    second.set_result(second_operation())
    assert len(callbacks) == 1
    callbacks.pop(0)()
    assert dialog.playback_device_bindings == [None, newer]
    assert dialog.playback_device_ids == [None, 3]

    # The older request completes later; its generation must not overwrite
    # the newer inventory or its accessible status message.
    first.set_result(first_operation())
    assert len(callbacks) == 1
    callbacks.pop(0)()
    assert dialog.playback_device_bindings == [None, newer]
    assert dialog.playback_device_ids == [None, 3]
    assert calls == [1, 2]
    assert messages[-1][1] is True


def test_audio_studio_ignores_inventory_completion_after_close(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    class DeferredExecutor:
        def __init__(self):
            self.operation = None
            self.future = Future()
            self.shutdown_calls = 0

        def submit(self, operation):
            self.operation = operation
            return self.future

        def shutdown(self, wait=False, cancel_futures=True):
            self.shutdown_calls += 1

    selected = PlaybackDevice(3, "Headphones", "opaque-headphones", 1, 2, 3, 2)
    callbacks = []
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    dialog.playback_device_bindings = [None]
    dialog.playback_device_ids = [None]
    dialog.wx = SimpleNamespace(CallAfter=callbacks.append)
    dialog._message = lambda *args, **kwargs: pytest.fail("closed dialog must not receive inventory messages")
    dialog._playback_inventory_executor = DeferredExecutor()
    dialog._playback_device_generation = 0
    dialog._playback_inventory_future = None
    dialog.closed = False
    dialog.close_pending = False
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows inventory must not enumerate capabilities separately"))
    monkeypatch.setattr(devices_module, "output_devices", lambda: (selected,))

    dialog.reload_playback_devices(event=object())
    future = dialog._playback_inventory_executor.future
    assert future.set_running_or_notify_cancel()
    dialog.closed = True
    dialog._shutdown_playback_inventory()
    future.set_result(dialog._playback_inventory_executor.operation())
    assert len(callbacks) == 1
    callbacks.pop(0)()
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert dialog._playback_inventory_executor.shutdown_calls == 1


def test_stable_output_identity_survives_borrowed_configuration_and_legacy_numeric_restore(tmp_path):
    first = recording(tmp_path / 'first.wav')
    second = recording(tmp_path / 'second.wav')
    player = WavePlayer()
    player.native = Device()
    player.set_playlist([first, second])

    selected = PlaybackDevice(3, 'Headphones', 'opaque-headphones', 1, 2, 3, 2)
    player.play_index(1, device_id=selected)
    snapshot = player.capture_configuration()
    assert snapshot.device is selected

    derivative = recording(tmp_path / 'derivative.wav')
    player.play(derivative)
    before = len(player.native.plays)

    # An output without a stable interface must fail before mutating the
    # currently selected playlist or starting another device.
    unselectable = PlaybackDevice(0, 'Legacy output', '', 1, 2, 3, 2)
    with pytest.raises(ValueError, match='Invalid saved playback output'):
        player.restore_configuration(replace(snapshot, device=unselectable))
    assert player.path == derivative and player._device_id is None

    # Older in-memory configurations that carry the original numeric ID
    # remain valid, while new configurations retain the stable identity.
    player.restore_configuration(replace(snapshot, device=7))
    assert player._device_id == 7 and len(player.native.plays) == before
    player.restore_configuration(snapshot)
    assert player._device_id is selected and len(player.native.plays) == before

    # Subsequent playlist navigation must keep the same stable binding.
    player.play_index(0)
    assert player.native.plays[-1][2] is selected


def test_audio_studio_keeps_default_output_when_windows_identity_inventory_times_out(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    calls = []
    messages = []
    dialog = object.__new__(AudioStudioDialog)
    _prepare_immediate_inventory(dialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows timeout must not trigger a second inventory"))
    
    def timed_out():
        calls.append("identity")
        raise TimeoutError("Playback output discovery exceeded its time budget. Reload devices.")

    monkeypatch.setattr(devices_module, "output_devices", timed_out)
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert calls == ["identity"]
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert dialog.playback_device.selection == 0
    assert messages[-1] == (
        "Explicit output selection is unavailable. Windows default output remains available. "
        "Playback output discovery exceeded its time budget. Reload devices.",
        True,
    )


def test_audio_studio_reports_windows_inventory_oserror_without_second_enumeration(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    calls = []
    messages = []
    dialog = object.__new__(AudioStudioDialog)
    _prepare_immediate_inventory(dialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows OSError must not trigger a second inventory"))

    def unavailable():
        calls.append("identity")
        raise OSError("WinMM inventory unavailable")

    monkeypatch.setattr(devices_module, "output_devices", unavailable)
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert calls == ["identity"]
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert dialog.playback_device.selection == 0
    assert messages[-1] == ("WinMM inventory unavailable", True)


def test_audio_studio_keeps_default_output_when_windows_identity_validation_fails(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    messages = []
    dialog = object.__new__(AudioStudioDialog)
    _prepare_immediate_inventory(dialog)
    dialog.playback_device = Choice()
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows identity validation must not enumerate capabilities separately"))
    monkeypatch.setattr(devices_module, "output_devices",
                        lambda: (_ for _ in ()).throw(ValueError("invalid playback identity")))
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert dialog.playback_device.selection == 0
    assert messages[-1] == (
        "Explicit output selection is unavailable. Windows default output remains available. invalid playback identity",
        True,
    )

def test_audio_studio_async_inventory_reports_missing_device_and_keeps_default(monkeypatch):
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    class DeferredExecutor:
        def __init__(self):
            self.operation = None
            self.future = Future()

        def submit(self, operation):
            self.operation = operation
            return self.future

        def shutdown(self, wait=False, cancel_futures=True):
            return None

    calls, callbacks, messages = [], [], []
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    dialog.playback_device_bindings = [None]
    dialog.playback_device_ids = [None]
    _prepare_inventory_ui(dialog, callbacks.append)
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    dialog._playback_inventory_executor = DeferredExecutor()
    dialog._playback_device_generation = 0
    dialog._playback_inventory_future = None
    dialog.closed = False
    dialog.close_pending = False
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(playback_module, "playback_capabilities",
                        lambda: pytest.fail("Windows no-device path must not enumerate capabilities separately"))
    monkeypatch.setattr(devices_module, "output_devices", lambda: (calls.append("inventory"), ())[1])
    monkeypatch.setattr(studio_module, "_studio_text",
                        lambda _studio, message, **values: message.format(**values))

    dialog.reload_playback_devices(event=object())
    operation, future = dialog._playback_inventory_executor.operation, dialog._playback_inventory_executor.future
    assert calls == []  # the GUI caller never executes the native inventory
    assert future.set_running_or_notify_cancel()
    future.set_result(operation())
    assert len(callbacks) == 1
    callbacks.pop(0)()

    assert calls == ["inventory"]
    assert dialog.playback_device_bindings == [None]
    assert dialog.playback_device_ids == [None]
    assert dialog.playback_device.items == ["Windows default output"]
    assert dialog.playback_device.selection == 0
    assert messages[-1] == ("Windows reports no audio output device.", True)


def test_audio_studio_inventory_callback_does_not_retain_closed_dialog(monkeypatch):
    import gc
    import weakref
    import carr_library.audio.playback_devices as devices_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    class DeferredExecutor:
        def __init__(self):
            self.operation = None
            self.future = Future()

        def submit(self, operation):
            self.operation = operation
            return self.future

        def shutdown(self, wait=False, cancel_futures=True):
            return None

    callbacks = []
    executor = DeferredExecutor()
    dialog = object.__new__(AudioStudioDialog)
    dialog.playback_device = Choice()
    dialog.wx = SimpleNamespace(CallAfter=callbacks.append)
    dialog._message = lambda *args, **kwargs: None
    dialog._playback_inventory_executor = executor
    dialog._playback_device_generation = 0
    dialog._playback_inventory_future = None
    dialog.closed = False
    dialog.close_pending = False
    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(devices_module, "output_devices", lambda: ())

    dialog.reload_playback_devices(event=object())
    future = executor.future
    assert future.set_running_or_notify_cancel()
    dialog.closed = True
    dialog._shutdown_playback_inventory()
    dialog_ref = weakref.ref(dialog)
    del dialog
    gc.collect()
    assert dialog_ref() is None

    future.set_result(())
    assert callbacks == []

def test_audio_studio_inventory_single_flight_is_shared_across_dialogs(monkeypatch):
    import gc
    import weakref
    from queue import Queue
    import carr_library.audio.playback as playback_module
    import carr_library.audio.playback_devices as devices_module
    import carr_library.ui.audio_studio as studio_module
    from carr_library.ui.audio_studio import _DaemonSingleWorkerExecutor

    selected = PlaybackDevice(3, "Headphones", "opaque-headphones", 1, 2, 3, 2)
    library = SimpleNamespace(rows=(selected,))
    first_entered = threading.Event()
    release_first = threading.Event()
    state_lock = threading.Lock()
    calls = []
    active = 0
    peak_active = 0

    def inventory(native, *, check):
        nonlocal active, peak_active
        with state_lock:
            calls.append(threading.get_ident())
            call_number = len(calls)
            active += 1
            peak_active = max(peak_active, active)
        try:
            check()
            if call_number == 1:
                first_entered.set()
                if not release_first.wait(timeout=5):
                    raise AssertionError("first inventory was not released by the test")
            check()
            return tuple(native.rows)
        finally:
            with state_lock:
                active -= 1

    class Choice:
        def SetItems(self, values):
            self.items = list(values)

        def SetSelection(self, index):
            self.selection = index

    executors = []

    def make_dialog(name):
        dialog = object.__new__(AudioStudioDialog)
        dialog.playback_device = Choice()
        dialog.playback_device_bindings = [None]
        dialog.playback_device_ids = [None]
        dialog._playback_device_generation = 0
        dialog._playback_inventory_future = None
        dialog.closed = False
        dialog.close_pending = False
        messages = []
        message_applied = threading.Event()

        def show_message(message, **kwargs):
            messages.append(message)
            message_applied.set()

        dialog._message = show_message
        callbacks = Queue()
        dialog.wx = SimpleNamespace(CallAfter=callbacks.put)
        executor = _DaemonSingleWorkerExecutor(thread_name_prefix=name)
        dialog._playback_inventory_executor = executor
        executors.append(executor)
        return dialog, messages, message_applied, executor, callbacks

    monkeypatch.setattr(devices_module, "IS_WINDOWS", True)
    monkeypatch.setattr(devices_module, "_INVENTORY_LOCK", threading.Lock())
    # The real deadline is covered independently. The concurrency test uses
    # a deterministic clock so runner scheduling cannot exhaust that budget.
    monkeypatch.setattr(devices_module, "time", SimpleNamespace(monotonic=lambda: 0.0))
    monkeypatch.setattr(devices_module, "_winmm", lambda: library)
    monkeypatch.setattr(devices_module, "_inventory", inventory)
    monkeypatch.setattr(
        playback_module, "playback_capabilities",
        lambda: pytest.fail("Windows inventory must not enumerate capabilities separately"))
    monkeypatch.setattr(
        studio_module, "_studio_text",
        lambda _studio, message, **values: message.format(**values))

    first_dialog = second_dialog = third_dialog = None
    try:
        # The first UI request enters the shared native-enumerator boundary.
        first_dialog, _, _, first_executor, _ = make_dialog("test-inventory-first")
        first_dialog.reload_playback_devices(event=object())
        first_future = first_dialog._playback_inventory_future
        assert first_entered.wait(timeout=1)
        assert first_dialog.playback_device.items == ["Windows default output"]

        # Closing the first dialog must not retain it while WinMM is blocked.
        first_ref = weakref.ref(first_dialog)
        first_dialog._shutdown_playback_inventory()
        del first_dialog
        first_dialog = None
        gc.collect()
        assert first_ref() is None

        # A second dialog must be rejected by output_devices() before another
        # _inventory call, while Windows default remains usable.
        second_dialog, second_messages, second_applied, _, second_callbacks = make_dialog(
            "test-inventory-second")
        second_dialog.reload_playback_devices(event=object())
        second_future = second_dialog._playback_inventory_future
        with pytest.raises(TimeoutError, match="already running"):
            second_future.result(timeout=1)
        second_callbacks.get(timeout=2)()
        assert second_dialog._playback_inventory_future is None
        assert second_applied.wait(timeout=1)
        assert second_dialog.playback_device.items == ["Windows default output"]
        assert second_dialog.playback_device.selection == 0
        assert second_dialog.playback_device_bindings == [None]
        assert second_dialog.playback_device_ids == [None]
        assert any("already running" in message for message in second_messages)
        assert any("Windows default output remains available" in message
                   for message in second_messages)
        assert len(calls) == 1
        assert peak_active == 1

        # Once the original two-pass inventory completes, a third dialog retries.
        release_first.set()
        assert first_future.result(timeout=2) == (selected,)
        first_executor._thread.join(timeout=2)
        assert not first_executor._thread.is_alive()

        third_dialog, _, third_applied, _, third_callbacks = make_dialog("test-inventory-third")
        third_dialog.reload_playback_devices(event=object())
        third_future = third_dialog._playback_inventory_future
        assert third_future.result(timeout=2) == (selected,)
        third_callbacks.get(timeout=2)()
        assert third_dialog._playback_inventory_future is None
        assert third_applied.wait(timeout=1)
        assert third_dialog.playback_device_bindings == [None, selected]
        assert third_dialog.playback_device_ids == [None, 3]
        assert third_dialog.playback_device.items == [
            "Windows default output", "Output 4: Headphones"]
        # Each successful request performs two stable-inventory passes; the
        # rejected second dialog performs no native inventory call.
        assert len(calls) == 4
        assert peak_active == 1
    finally:
        release_first.set()
        for dialog in (second_dialog, third_dialog):
            if dialog is not None:
                dialog._shutdown_playback_inventory()
        for executor in executors:
            executor.shutdown(wait=False, cancel_futures=True)
        for executor in executors:
            thread = executor._thread
            if thread is not None:
                thread.join(timeout=2)
                assert not thread.is_alive()



@pytest.mark.parametrize('change', ['same', 'tab', 'outside', 'none', 'deleted', 'startup', 'reentrant'])
def test_delayed_inventory_status_preserves_current_keyboard_focus(monkeypatch, change):
    import carr_library.audio.playback_devices as devices_module

    class Choice:
        def SetItems(self, values):
            self.items = list(values)
            if change == 'reentrant' and len(values) > 1:
                focus[0] = _InventoryFocus(dialog.dialog)

        def SetSelection(self, index):
            self.selection = index

    callbacks, messages = [], []
    dialog = object.__new__(AudioStudioDialog)
    focus = _prepare_inventory_ui(dialog, callbacks.append)
    original = focus[0]
    dialog.playback_device = Choice()
    dialog.closed = dialog.close_pending = False
    future = Future()
    dialog._playback_inventory_executor = SimpleNamespace(submit=lambda operation: future)
    dialog._message = lambda message, focus=False: messages.append((message, focus))
    selected = PlaybackDevice(3, 'Headphones', 'opaque-headphones', 1, 2, 3, 2)
    monkeypatch.setattr(devices_module, 'IS_WINDOWS', True)

    dialog.reload_playback_devices(event=None if change == 'startup' else object())
    assert dialog.playback_device_bindings == [None]
    assert future.set_running_or_notify_cancel()
    future.set_result((selected,))
    assert len(callbacks) == 1
    assert messages == []
    if change == 'tab':
        focus[0] = _InventoryFocus(dialog.dialog)
    elif change == 'outside':
        focus[0] = _InventoryFocus(_InventoryFocus())
    elif change == 'none':
        focus[0] = None
    elif change == 'deleted':
        original.deleted = True
    callbacks.pop(0)()
    assert dialog._playback_inventory_future is None
    assert dialog.playback_device_bindings == [None, selected]
    assert dialog.playback_device_ids == [None, 3]
    assert dialog.playback_device.selection == 0
    if change == 'startup':
        assert messages == []
    else:
        assert messages == [('Playback devices refreshed. Select an output before Play.',
                             change == 'same')]
