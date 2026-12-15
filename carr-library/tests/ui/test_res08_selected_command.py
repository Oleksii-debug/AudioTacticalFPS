"""Real Studio handlers, media requests and PCM workers; synthetic output only."""
import os
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.audio.player import WavePlayer
from carr_library.audio.playback import PCMPlayer
from carr_library.audio.playback_devices import PlaybackDevice
from carr_library.ui.audio_studio import AudioStudioDialog
from carr_library.ui.operation_progress import OperationProgress, _MediaRequest
from tests.audio.test_playback import SyntheticDevice, source, wait


class Choice:
    def __init__(self, index=0):
        self.index = index

    def GetSelection(self):
        return self.index


class Timer:
    def __init__(self, *args):
        self.stopped = False

    def Stop(self):
        self.stopped = True


@pytest.fixture
def scenario(tmp_path):
    paths = (source(tmp_path / 'requested-A.wav'),
             source(tmp_path / 'highlighted-B.wav'))
    devices, requested_devices, players, natives, errors, messages = [], [], [], [], [], []

    def factory(info, device_id):
        requested_devices.append(device_id)
        device = SyntheticDevice(info, device_id)
        devices.append(device)
        return device

    def make_native():
        native = PCMPlayer(_backend_factory=factory)
        natives.append(native)
        return native

    def make_player():
        player = WavePlayer()
        if player.native is not None:
            player.native.close()
        player.native = make_native()
        player.set_playlist(paths)
        players.append(player)
        return player

    library = object()
    progress = OperationProgress.__new__(OperationProgress)
    progress.frame = NS(library=library)
    progress.library, progress.closed = library, False
    progress._holds, progress._recording_holds, progress._requests = set(), set(), set()
    progress.notifications = NS(quiescent=False)
    progress.clock = lambda: 0
    progress.wx = NS(CallLater=Timer, IsMainThread=lambda: True)
    progress._environment = lambda: None  # Only notification/device readiness is controlled.

    owner = AudioStudioDialog.__new__(AudioStudioDialog)
    owner.parent = progress.frame
    owner.controller = NS(result=None, project_id='original', project_path=tmp_path / 'original.json')
    owner.closed = owner.busy = owner.close_pending = False
    owner.operation_progress, owner._content_request = progress, None
    owner.playback = make_player()
    owner.playlist_choice, owner.segment_choice = Choice(), Choice()
    selected_device = PlaybackDevice(42, 'Synthetic selected output', 'synthetic-selected-output', 1, 2, 3, 2)
    owner.playback_device, owner.playback_device_ids = Choice(1), [None, selected_device.index]
    owner.playback_device_bindings = [None, selected_device]
    owner._refresh_playback_choices = owner.refresh_playback = owner.read_playback_status = lambda: None
    owner._error = errors.append
    owner._message = lambda value, **kwargs: messages.append(value)
    owner._unsaved = lambda: True
    owner.cancelled, owner.timer, owner.playback_timer = Event(), Timer(), Timer()
    owner.executor = NS(shutdown=lambda **kwargs: None)
    owner.dialog = NS(IsModal=lambda: False, Hide=lambda: None)

    def prepare(command):
        if command == 'selected_segment':
            owner.playback.play(paths[0], device_id=selected_device,
                segment_frames=[(1600, 'Requested chapter A'), (5600, 'Highlighted chapter B')])
            wait(owner.playback.native, lambda state: state.state == 'playing')

    def issue(command):
        getattr(owner, command)()
        request = owner._content_request
        assert isinstance(request, _MediaRequest) and not request.closed
        return request

    def fire(request):
        progress.notifications.quiescent = True
        request._poll()
        assert request.closed and not progress._holds and not progress._requests

    try:
        yield NS(owner=owner, progress=progress, paths=paths, devices=devices,
                 requested_devices=requested_devices, selected_device=selected_device,
                 errors=errors, messages=messages,
                 make_player=make_player, make_native=make_native,
                 prepare=prepare, issue=issue, fire=fire)
    finally:
        owner._cancel_content_request()
        for player in players:
            player.close()
        for native in natives:
            native.close()


@pytest.mark.parametrize('command', ['play_selected', 'selected_segment'])
@pytest.mark.parametrize('move_highlight', [False, True])
def test_original_explicit_choice_survives_later_highlight(scenario, command, move_highlight):
    s = scenario
    s.prepare(command)
    before = len(s.devices)
    request = s.issue(command)
    if move_highlight:
        s.owner.playlist_choice.index = s.owner.segment_choice.index = 1
        s.owner.playback_device.index = 0
    s.fire(request)
    current = wait(s.owner.playback.native, lambda state: state.state == 'playing')
    assert s.owner.playback.path == s.paths[0]
    assert current.position_frames == (1600 if command == 'selected_segment' else 0)
    assert s.requested_devices[-1] is s.selected_device
    assert len(s.devices) == before + 1 and not s.errors
    worker = s.owner.playback.native._thread
    request.action()  # A timer already delivered to wx cannot replay the command.
    assert s.owner.playback.native._thread is worker
    assert len(s.devices) == before + 1 and not s.errors


def _mutate_queued_source(path, change):
    """Keep the original rapid write and exercise independently observable changes."""
    before = path.stat()
    if change == 'source-removed':
        path.unlink()
    elif change == 'source-truncated':
        with path.open('r+b') as stream:
            stream.truncate(before.st_size - 4)
    elif change == 'source-replaced':
        other = path.with_name('replacement.wav')
        data = bytearray(path.read_bytes())
        data[-1] ^= 0x03
        other.write_bytes(data)
        # Replacement must be detected even when length and mtime agree.
        os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(other, path)
    else:
        with path.open('r+b') as stream:
            stream.seek(-1, 2)
            stream.write(b'\x03')
            if change == 'source-durable':
                stream.flush()
                os.fsync(stream.fileno())
        if change == 'source-timestamp':
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
            assert path.stat().st_mtime_ns != before.st_mtime_ns


@pytest.mark.parametrize('change', [
    'queue', 'device-inventory', 'binding-inventory', 'binding-replaced', 'player', 'backend', 'project',
    'source', 'source-durable', 'source-timestamp', 'source-replaced',
    'source-truncated', 'source-removed',
])
def test_changed_play_identity_cannot_dispatch(scenario, change):
    s = scenario
    original = s.owner.playback._queue[0]
    request = s.issue('play_selected')
    if change == 'queue':
        s.owner.playback.set_playlist(s.paths)  # Same filenames, new validated queue.
    elif change == 'device-inventory':
        s.owner.playback_device_ids = list(s.owner.playback_device_ids)
    elif change == 'binding-inventory':
        s.owner.playback_device_bindings = list(s.owner.playback_device_bindings)
    elif change == 'binding-replaced':
        # Same numeric slot, different stable identity: never redirect a queued command.
        s.owner.playback_device_bindings[1] = PlaybackDevice(
            s.selected_device.index, 'Replacement output', 'synthetic-replacement', 1, 2, 3, 2)
    elif change == 'player':
        s.owner.playback = s.make_player()
    elif change == 'backend':
        s.owner.playback.native = s.make_native()
    elif change == 'project':
        s.owner.controller.project_path = s.paths[1].parent / 'another-project.json'
    else:
        if os.name == 'nt':
            # A Windows retained payload reader denies writes and renames.
            # Do not silently downgrade protection to a timestamp-only check.
            original_bytes = s.paths[0].read_bytes()
            with pytest.raises(PermissionError):
                _mutate_queued_source(s.paths[0], change)
            assert s.paths[0].read_bytes() == original_bytes
            s.fire(request)
            wait(s.owner.playback.native, lambda state: state.state == 'playing')
            assert s.owner.playback.path == s.paths[0]
            assert len(s.requested_devices) == 1 and s.requested_devices[0] is s.selected_device
            assert len(s.devices) == 1
            assert not s.errors
            return
        _mutate_queued_source(s.paths[0], change)
    s.fire(request)
    if s.devices or not s.errors:
        # Keep the failing assertion; collect evidence only after dispatch,
        # so inspecting the file cannot delay or change the original race.
        from carr_library.audio.player import _queue_item
        try:
            observed = _queue_item(s.paths[0]).identity
        except Exception as exc:
            observed = type(exc).__name__ + ': ' + str(exc)
        pytest.fail(
            f'Changed selection was not rejected synchronously: {change}; '
            f'queued identity={original.identity!r}; observed identity={observed!r}; '
            f'worker status={s.owner.playback.native.status().state!r}; '
            f'requested output bindings={s.requested_devices!r}; errors={s.errors!r}'
        )
    if change in ('device-inventory', 'binding-inventory', 'binding-replaced'):
        assert len(s.errors) == 1 and isinstance(s.errors[0], ValueError)
        assert 'Playback changed' in str(s.errors[0])


@pytest.mark.parametrize('command', ['play_selected', 'selected_segment'])
def test_same_file_restart_is_a_new_session(scenario, command):
    s = scenario
    s.prepare('selected_segment')
    old_worker = s.owner.playback.native._thread
    request = s.issue(command)
    s.owner.playback.play_index(0)
    wait(s.owner.playback.native, lambda state: state.state == 'playing')
    replacement = s.owner.playback.native._thread
    assert replacement is not old_worker
    before = len(s.devices)
    s.fire(request)
    assert s.owner.playback.native._thread is replacement
    assert len(s.devices) == before and s.errors


def test_replaced_segment_mapping_cannot_redirect_old_choice(scenario):
    s = scenario
    s.prepare('selected_segment')
    request = s.issue('selected_segment')
    s.owner.playback.set_segments([(.3, 'New A'), (.8, 'New B')])
    worker, before = s.owner.playback.native._thread, len(s.devices)
    s.fire(request)
    assert s.owner.playback.native._thread is worker
    assert len(s.devices) == before and s.errors


@pytest.mark.parametrize('command', ['play_selected', 'selected_segment'])
@pytest.mark.parametrize('cancel', ['stop_playback', 'close'])
def test_stop_or_close_revokes_even_delivered_action(scenario, command, cancel):
    s = scenario
    s.prepare(command)
    request = s.issue(command)
    getattr(s.owner, cancel)()
    before = len(s.devices)
    assert request.closed and not s.progress._holds and not s.progress._requests
    request.action()
    assert len(s.devices) == before
    assert s.owner.playback.status().state in ('stopped', 'closed')
    assert not s.errors


@pytest.mark.parametrize('command', ['play_selected', 'selected_segment'])
def test_new_command_supersedes_old_command_without_early_dispatch(scenario, command):
    s = scenario
    s.prepare(command)
    old = s.issue(command)
    s.owner.playlist_choice.index = s.owner.segment_choice.index = 1
    latest = s.issue(command)
    before = len(s.devices)
    assert old.closed and latest is not old
    old.action()
    assert len(s.devices) == before and not s.progress.notifications.quiescent
    s.fire(latest)
    current = wait(s.owner.playback.native, lambda state: state.state == 'playing')
    assert s.owner.playback.path == s.paths[1 if command == 'play_selected' else 0]
    assert current.position_frames == (5600 if command == 'selected_segment' else 0)
    assert len(s.devices) == before + 1 and not s.errors


def test_position_updates_do_not_revoke_the_same_native_session(scenario):
    s = scenario
    s.prepare('selected_segment')
    request = s.issue('selected_segment')
    worker = s.owner.playback.native._thread
    s.devices[-1].advance()
    wait(s.owner.playback.native, lambda state: state.position_frames > 0)
    assert s.owner.playback.native._thread is worker
    s.fire(request)
    current = wait(s.owner.playback.native, lambda state: state.state == 'playing')
    assert current.position_frames == 1600 and not s.errors


@pytest.mark.parametrize('command', ['play_selected', 'selected_segment'])
def test_immediate_handoff_is_one_shot_and_leaves_no_pending_request(scenario, command):
    s = scenario
    s.prepare(command)
    before = len(s.devices)
    s.progress.notifications.quiescent = True
    getattr(s.owner, command)()
    current = wait(s.owner.playback.native, lambda state: state.state == 'playing')
    assert s.owner._content_request is None
    assert not s.progress._holds and not s.progress._requests
    assert current.position_frames == (1600 if command == 'selected_segment' else 0)
    assert len(s.devices) == before + 1 and not s.errors


def test_synchronous_completion_cannot_overwrite_a_reentrant_new_request(scenario):
    s = scenario
    s.progress.notifications.quiescent = True
    pending = []

    def first_action():
        s.progress.notifications.quiescent = False
        pending.append(s.issue('play_selected'))

    s.owner._with_quiet_output(first_action)
    assert s.owner._content_request is pending[0]
    assert not pending[0].closed and not s.devices
    assert len(s.progress._holds) == len(s.progress._requests) == 1
    s.fire(pending[0])
    wait(s.owner.playback.native, lambda state: state.state == 'playing')
    assert s.owner.playback.path == s.paths[0] and len(s.devices) == 1 and not s.errors


def test_stop_during_media_request_construction_revokes_unassigned_request(scenario):
    s = scenario
    once = [True]

    def environment():
        if once[0]:
            once[0] = False
            assert s.owner._content_request is None
            s.owner.stop_playback()

    s.progress._environment = environment
    s.owner.play_selected()
    assert s.owner._content_request is None and not s.devices
    assert not s.progress._holds and not s.progress._requests and not s.errors


def test_quiet_output_timeout_cannot_be_replayed_after_failure(scenario):
    s = scenario
    request = s.issue('play_selected')
    s.progress.clock = lambda: 10
    request._poll()
    assert request.closed and len(s.errors) == 1 and not s.devices
    s.progress.notifications.quiescent = True
    request.action()
    assert not s.devices and not s.progress._holds and not s.progress._requests


def test_immediate_action_failure_reaches_existing_error_callback(scenario):
    s = scenario
    error = RuntimeError('Synthetic content action failure')
    s.progress.notifications.quiescent = True

    def fail():
        raise error

    s.owner._with_quiet_output(fail)
    assert s.errors == [error]
    assert s.owner._content_request is None
    assert not s.progress._holds and not s.progress._requests


@pytest.mark.parametrize('finish', [
    'stop', 'close', 'timeout', 'scope', 'supersede', 'dispatch',
    'immediate', 'recording', 'construction-error', 'timer-error',
    'no-progress', 'reentrant-stop',
])
def test_selected_source_guard_lifetime(scenario, finish):
    s = scenario
    retained = []
    original = s.owner.playback.retain_playlist_recording

    def retain(index):
        stream = original(index)
        retained.append(stream)
        return stream

    s.owner.playback.retain_playlist_recording = retain

    def fail(*args):
        raise RuntimeError('Synthetic request construction failure')

    if finish == 'immediate':
        s.progress.notifications.quiescent = True
        s.owner.play_selected()
        wait(s.owner.playback.native, lambda state: state.state == 'playing')
    elif finish == 'no-progress':
        s.owner.operation_progress = None
        s.owner.play_selected()
        wait(s.owner.playback.native, lambda state: state.state == 'playing')
    elif finish == 'recording':
        s.progress._recording_holds.add(object())
        s.owner.play_selected()
        s.progress._recording_holds.clear()
        assert s.errors and not s.devices
    elif finish == 'construction-error':
        s.progress._environment = fail
        s.owner.play_selected()
        assert s.errors and not s.devices
    elif finish == 'timer-error':
        s.progress.wx.CallLater = fail
        s.owner.play_selected()
        assert s.errors and not s.devices
    elif finish == 'reentrant-stop':
        once = [True]

        def environment():
            if once[0]:
                once[0] = False
                s.owner.stop_playback()

        s.progress._environment = environment
        s.owner.play_selected()
        assert not s.errors and not s.devices
    else:
        request = s.issue('play_selected')
        assert len(retained) == 1 and not retained[0].closed
        if finish == 'stop':
            s.owner.stop_playback()
        elif finish == 'close':
            s.owner.close()
        elif finish == 'timeout':
            s.progress.clock = lambda: 10
            request._poll()
            assert s.errors
        elif finish == 'scope':
            s.progress.frame.library = object()
            request._poll()
        elif finish == 'supersede':
            latest = s.issue('play_selected')
            assert request.closed and not latest.closed
            assert len(retained) == 2 and retained[0].closed and not retained[1].closed
            s.owner.stop_playback()
        elif finish == 'dispatch':
            s.fire(request)
            wait(s.owner.playback.native, lambda state: state.state == 'playing')
        assert request.closed
    assert retained and all(stream.closed for stream in retained)
    assert not s.progress._requests and not s.progress._holds
    if finish not in ('immediate', 'dispatch', 'no-progress'):
        assert not s.devices
        # The request no longer prevents a legitimate local writer.
        with s.paths[0].open('r+b') as stream:
            assert stream.writable()


def test_guard_rejects_changed_source_before_request(scenario):
    s = scenario
    _mutate_queued_source(s.paths[0], 'source-timestamp')
    s.owner.play_selected()
    assert s.owner._content_request is None and s.errors
    assert not s.devices and not s.progress._requests and not s.progress._holds
    with s.paths[0].open('r+b') as stream:
        assert stream.writable()


_RELATIVE_COMMANDS = [
    ('previous_recording', 'previous_track'),
    ('next_recording', 'next_track'),
    ('previous_segment', 'previous_segment'),
    ('next_segment', 'next_segment'),
]


@pytest.mark.parametrize('command, method', _RELATIVE_COMMANDS)
@pytest.mark.parametrize('change', ['queue', 'recording', 'segments', 'player', 'project', 'session'])
def test_relative_navigation_cannot_retarget_pending_command(scenario, command, method, change):
    from unittest.mock import Mock

    s = scenario
    player = s.owner.playback
    # WavePlayer.play() replaces the queue with one item. Keep the two-item
    # fixture queue so the recording-change case really changes selection.
    player.play_index(0, device_id=42)
    wait(player.native, lambda state: state.state == 'playing')
    player.set_segments([(.1, 'Requested chapter A'), (.35, 'Highlighted chapter B')])
    assert tuple(player.playlist) == s.paths and player.playlist_index == 0
    action = Mock(return_value=False)
    setattr(player, method, action)
    request = s.issue(command)
    if change == 'queue':
        player.set_playlist(s.paths)
    elif change == 'recording':
        player.play_index(1)
        wait(player.native, lambda state: state.state == 'playing')
    elif change == 'segments':
        player.set_segments([(.3, 'Replacement A'), (.8, 'Replacement B')])
    elif change == 'player':
        s.owner.playback = s.make_player()
    elif change == 'project':
        s.owner.controller.project_id = 'replacement'
    else:
        player.play_index(0)
        wait(player.native, lambda state: state.state == 'playing')
    before = len(s.devices)
    s.fire(request)
    action.assert_not_called()
    assert len(s.devices) == before
    assert len(s.errors) == 1 and 'Playback changed' in str(s.errors[0])
    request.action()
    action.assert_not_called()


@pytest.mark.parametrize('command, method', _RELATIVE_COMMANDS)
def test_relative_navigation_preserves_boundary_feedback_and_dispatches_once(scenario, command, method):
    from unittest.mock import Mock

    s = scenario
    s.prepare('selected_segment')
    action = Mock(return_value=None if method.endswith('segment') else False)
    setattr(s.owner.playback, method, action)
    request = s.issue(command)
    s.fire(request)
    action.assert_called_once_with()
    assert not s.errors
    assert s.messages == ['No further recording or segment in that direction.']
    request.action()
    action.assert_called_once_with()


_SESSION_SETTINGS = [
    ('apply_loop', 'set_ab_loop', (.1, .6)),
    ('clear_loop', 'clear_ab_loop', ()),
    ('apply_sleep', 'set_sleep_timer', (120.0,)),
]


def _setting_controls(owner):
    owner.loop_start = NS(GetValue=lambda: '0.1')
    owner.loop_end = NS(GetValue=lambda: '0.6')
    owner.sleep_minutes = NS(GetValue=lambda: '2')


@pytest.mark.parametrize('command, method, expected', _SESSION_SETTINGS)
@pytest.mark.parametrize('change', ['queue', 'recording', 'player', 'project', 'session', 'backend'])
def test_deferred_settings_do_not_retarget(scenario, command, method, expected, change):
    from unittest.mock import Mock

    s = scenario
    _setting_controls(s.owner)
    player = s.owner.playback
    player.play_index(0, device_id=42)
    wait(player.native, lambda state: state.state == 'playing')
    action = Mock(return_value=None)
    setattr(player, method, action)
    request = s.issue(command)
    replacement_action = Mock(return_value=None)
    if change == 'queue':
        player.set_playlist(s.paths)
    elif change == 'recording':
        player.play_index(1)
        wait(player.native, lambda state: state.state == 'playing')
    elif change == 'player':
        s.owner.playback = s.make_player()
        setattr(s.owner.playback, method, replacement_action)
    elif change == 'project':
        s.owner.controller.project_id = 'replacement'
    elif change == 'session':
        player.play_index(0)
        wait(player.native, lambda state: state.state == 'playing')
    else:
        player.native = s.make_native()
    before = len(s.devices)
    s.fire(request)
    action.assert_not_called()
    replacement_action.assert_not_called()
    assert len(s.devices) == before
    assert len(s.errors) == 1 and 'Playback changed' in str(s.errors[0])
    request.action()
    action.assert_not_called()
    replacement_action.assert_not_called()


@pytest.mark.parametrize('command, method, expected', _SESSION_SETTINGS)
@pytest.mark.parametrize('move_controls', [False, True])
def test_deferred_settings_keep_admitted_values_and_dispatch_once(
        scenario, command, method, expected, move_controls):
    from unittest.mock import Mock

    s = scenario
    s.prepare('selected_segment')
    _setting_controls(s.owner)
    action = Mock(return_value=None)
    setattr(s.owner.playback, method, action)
    request = s.issue(command)
    if move_controls:
        s.owner.loop_start.GetValue = lambda: '0.3'
        s.owner.loop_end.GetValue = lambda: '0.9'
        s.owner.sleep_minutes.GetValue = lambda: '4'
    s.fire(request)
    action.assert_called_once_with(*expected)
    assert not s.errors
    request.action()
    action.assert_called_once_with(*expected)


def test_deferred_sleep_off_remains_off_after_control_edit(scenario):
    from unittest.mock import Mock

    s = scenario
    s.prepare('selected_segment')
    _setting_controls(s.owner)
    s.owner.sleep_minutes.GetValue = lambda: '0'
    action = Mock(return_value=None)
    s.owner.playback.set_sleep_timer = action
    request = s.issue('apply_sleep')
    s.owner.sleep_minutes.GetValue = lambda: '3'
    s.fire(request)
    action.assert_called_once_with(None)
    assert not s.errors


@pytest.mark.parametrize('command, control', [('apply_loop', 'loop_start'),
                                             ('apply_loop', 'loop_end'),
                                             ('apply_sleep', 'sleep_minutes')])
def test_invalid_setting_never_queues_a_media_request(scenario, command, control):
    s = scenario
    _setting_controls(s.owner)
    getattr(s.owner, control).GetValue = lambda: 'invalid'
    getattr(s.owner, command)()
    assert len(s.errors) == 1
    assert s.owner._content_request is None
    assert not s.progress._requests and not s.progress._holds and not s.devices



@pytest.mark.parametrize('change', ['same-file-restart', 'paused-seek', 'queue-replacement',
                                     'project', 'segment-mapping', 'different-recording'])
def test_deferred_studio_resume_rejects_replaced_paused_session(scenario, change):
    from unittest.mock import Mock

    s = scenario
    player = s.owner.playback
    player.play_index(0, device_id=42)
    wait(player.native, lambda state: state.state == 'playing')
    assert player.pause()
    wait(player.native, lambda state: state.state == 'paused')
    request = s.issue('pause_resume')
    if change == 'paused-seek':
        player.seek(.25)
    elif change == 'project':
        s.owner.controller.project_id = 'replacement'
    elif change == 'segment-mapping':
        player.set_segments([(.3, 'Replacement')])
    else:
        if change == 'queue-replacement':
            player.set_playlist(s.paths)
        player.play_index(1 if change == 'different-recording' else 0, device_id=42)
        wait(player.native, lambda state: state.state == 'playing')
        assert player.pause()
    wait(player.native, lambda state: state.state == 'paused')
    replacement = player.native._thread
    action = Mock(wraps=player.resume)
    player.resume = action
    s.fire(request)
    action.assert_not_called()
    assert player.native._thread is replacement
    assert player.status().state == 'paused'
    assert len(s.errors) == 1 and 'Playback changed' in str(s.errors[0])
    request.action()
    action.assert_not_called()


def test_deferred_studio_resume_dispatches_original_session_once(scenario):
    from unittest.mock import Mock

    s = scenario
    player = s.owner.playback
    player.play_index(0, device_id=42)
    wait(player.native, lambda state: state.state == 'playing')
    assert player.pause()
    wait(player.native, lambda state: state.state == 'paused')
    original = player.native._thread
    action = Mock(wraps=player.resume)
    player.resume = action
    request = s.issue('pause_resume')
    s.fire(request)
    wait(player.native, lambda state: state.state == 'playing')
    assert player.native._thread is original and not s.errors
    action.assert_called_once_with()
    request.action()
    action.assert_called_once_with()


def test_deferred_studio_resume_never_turns_into_pause(scenario):
    from unittest.mock import Mock

    s = scenario
    player = s.owner.playback
    player.play_index(0, device_id=42)
    wait(player.native, lambda state: state.state == 'playing')
    assert player.pause()
    wait(player.native, lambda state: state.state == 'paused')
    request = s.issue('pause_resume')
    assert player.resume()
    wait(player.native, lambda state: state.state == 'playing')
    player.resume = Mock(wraps=player.resume)
    player.pause = Mock(wraps=player.pause)
    s.fire(request)
    player.resume.assert_not_called()
    player.pause.assert_not_called()
    assert not s.errors
