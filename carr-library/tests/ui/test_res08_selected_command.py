"""Real Studio handlers, media requests and PCM workers; synthetic output only."""
from threading import Event
from types import SimpleNamespace as NS

import pytest

from carr_library.audio.player import WavePlayer
from carr_library.audio.playback import PCMPlayer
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
    owner.playback_device, owner.playback_device_ids = Choice(1), [None, 42]
    owner._refresh_playback_choices = owner.refresh_playback = owner.read_playback_status = lambda: None
    owner._error = errors.append
    owner._message = lambda value, **kwargs: messages.append(value)
    owner._unsaved = lambda: True
    owner.cancelled, owner.timer, owner.playback_timer = Event(), Timer(), Timer()
    owner.executor = NS(shutdown=lambda **kwargs: None)
    owner.dialog = NS(IsModal=lambda: False, Hide=lambda: None)

    def prepare(command):
        if command == 'selected_segment':
            owner.playback.play(paths[0], device_id=42,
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
                 requested_devices=requested_devices, errors=errors, messages=messages,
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
    assert s.requested_devices[-1] == 42
    assert len(s.devices) == before + 1 and not s.errors
    worker = s.owner.playback.native._thread
    request.action()  # A timer already delivered to wx cannot replay the command.
    assert s.owner.playback.native._thread is worker
    assert len(s.devices) == before + 1 and not s.errors


@pytest.mark.parametrize('change', ['queue', 'device-inventory', 'player', 'backend', 'project', 'source'])
def test_changed_play_identity_cannot_dispatch(scenario, change):
    s = scenario
    request = s.issue('play_selected')
    if change == 'queue':
        s.owner.playback.set_playlist(s.paths)  # Same filenames, new validated queue.
    elif change == 'device-inventory':
        s.owner.playback_device_ids = list(s.owner.playback_device_ids)
    elif change == 'player':
        s.owner.playback = s.make_player()
    elif change == 'backend':
        s.owner.playback.native = s.make_native()
    elif change == 'project':
        s.owner.controller.project_path = s.paths[1].parent / 'another-project.json'
    else:
        # A valid PCM file with changed source identity must still be rejected
        # by WavePlayer.play_index's ordinary source verification.
        with s.paths[0].open('r+b') as stream:
            stream.seek(-1, 2)
            stream.write(b'\x03')
    s.fire(request)
    assert not s.devices and s.errors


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
