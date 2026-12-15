"""Playback command and cleanup boundaries; native wx/device proof is separate."""
from dataclasses import replace
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.audio.playback import PlaybackStatus
from carr_library.audio.playback_devices import PlaybackDevice
from carr_library.ui.audio_studio import AudioStudioDialog, LocalPlayback, _runtime_description


class Text:
    def __init__(self, value=''):
        self.value, self.changes = value, []

    def GetValue(self):
        return self.value

    def ChangeValue(self, value):
        self.value = value
        self.changes.append(value)


def _device_binding(index):
    if index is None:
        return None
    return PlaybackDevice(index, f'Synthetic output {index}',
                          f'synthetic-output-{index}', 1, 2, 3, 2)


def _set_playback_inventory(view, inventory):
    view.playback_device_ids = list(inventory)
    view.playback_device_bindings = [_device_binding(index) for index in inventory]


def studio(state='playing', position=40, total=80):
    view = AudioStudioDialog.__new__(AudioStudioDialog)
    view.closed = view.busy = False
    view.playback = Mock()
    view.playback.native = object()
    view.playback.poll.return_value = None
    view.playback.playlist_index = view.playback.ab_loop = view.playback.sleep_remaining_seconds = None
    view.playback.playlist = ()
    view._refresh_playback_choices = Mock()
    view.playback.status.return_value = PlaybackStatus(state=state,
        sample_rate=100, position_frames=position * 100, total_frames=total * 100,
        device_name='Selected synthetic output')
    view.playback_status, view.seek_seconds = Text(), Text('0')
    view._message, view._error = Mock(), Mock()
    view._last_playback_error = None
    return view


@pytest.mark.parametrize('state,method', [('playing', 'pause'), ('paused', 'resume')])
def test_pause_toggle_uses_the_current_worker_state(state, method):
    view = studio(state)
    view.controller = SimpleNamespace(result=None)
    view.playback.native = SimpleNamespace(_lock=RLock(), _thread=object(), _stop_generation=0)
    view.playback._queue = ()
    view.playback.path = view.playback.process = view.playback._device_id = None
    view.playback.segments = ()
    view.pause_resume()
    getattr(view.playback, method).assert_called_once_with()
    view._error.assert_not_called()


@pytest.mark.parametrize('position,delta,expected', [(4, -10, 0), (74, 10, 80), (40, -10, 30)])
def test_relative_navigation_clamps_to_the_real_audio_duration(position, delta, expected):
    view = studio(position=position)
    view.seek_relative(delta)
    view.playback.seek.assert_called_once_with(expected)
    assert float(view.seek_seconds.GetValue()) == expected


def test_invalid_seek_text_does_not_reach_the_player():
    view = studio()
    view.seek_seconds.ChangeValue('not a number')
    view.seek_playback()
    view.playback.seek.assert_not_called()
    assert isinstance(view._error.call_args.args[0], ValueError)


def test_timer_updates_position_without_focus_or_duplicate_error_announcements():
    view = studio()
    view.refresh_playback()
    view.refresh_playback()
    assert len(view.playback_status.changes) == 1
    assert '00:00:40 / 00:01:20' in view.playback_status.GetValue()
    assert 'Selected synthetic output' in view.playback_status.GetValue()
    view._message.assert_not_called()
    view.playback.status.return_value = replace(view.playback.status.return_value,
                                               state='error', error='Synthetic device disconnected')
    view.refresh_playback()
    view.refresh_playback()
    view._message.assert_called_once_with('Synthetic device disconnected')
    view.read_playback_status()
    assert view._message.call_args.kwargs == {'focus': True}


def test_failed_playback_cleanup_cannot_start_a_render_or_leave_the_ui_busy():
    view = studio()
    view.executor, view.cancelled = Mock(), Mock()
    view.playback.stop.side_effect = RuntimeError('Synthetic driver retained its buffers')
    action = Mock()
    view._run('Render', action, Mock())
    assert not view.busy and not view.closed
    view.executor.submit.assert_not_called()
    action.assert_not_called()
    view.cancelled.clear.assert_not_called()
    assert 'retained' in str(view._error.call_args.args[0])


def test_failed_close_keeps_dialog_and_recovery_timer_available():
    view = studio()
    view._unsaved = Mock(return_value=True)
    view.timer, view.playback_timer, view.dialog = Mock(), Mock(), Mock()
    view.playback.close.side_effect = RuntimeError('Synthetic device did not close')
    event = Mock()
    event.CanVeto.return_value = True
    view.close(event)
    assert not view.closed
    event.Veto.assert_called_once_with()
    view.timer.Stop.assert_not_called()
    view.playback_timer.Stop.assert_not_called()
    view.dialog.Hide.assert_not_called()


def test_new_project_cannot_replace_context_while_the_previous_driver_is_busy():
    view = studio()
    view._unsaved = Mock(return_value=True)
    view.controller = Mock()
    view.playback.stop.side_effect = RuntimeError('Synthetic previous output is still active')
    view.new()
    view.controller.new.assert_not_called()
    assert 'still active' in str(view._error.call_args.args[0])


def test_play_uses_pcm_master_and_the_explicit_selected_output_device(tmp_path):
    view = studio()
    view.editing_dirty = False
    view.controller = SimpleNamespace(result={'output': str(tmp_path / 'book.mp3')})
    view.playback_device = Mock()
    view.playback_device.GetSelection.return_value = 1
    _set_playback_inventory(view, [None, 7])
    view.play()
    binding = view.playback_device_bindings[1]
    view.playback.play.assert_called_once_with(tmp_path / 'master.wav', device_id=binding, segment_frames=[])
    assert view.playback.play.call_args.kwargs['device_id'] is binding

@pytest.mark.parametrize('selection,inventory', [
    (-1, [None, 7]), (2, [None, 7]), (0, []), (True, [None, 7]),
    (0.0, [None, 7]), (None, [None, 7]),
])
def test_rendered_master_rejects_missing_or_invalid_output_choice(tmp_path, selection, inventory):
    view = studio()
    view.editing_dirty = False
    view.controller = SimpleNamespace(result={'output': str(tmp_path / 'master.wav')})
    view.playback_device = SimpleNamespace(GetSelection=lambda: selection)
    _set_playback_inventory(view, inventory)
    view.play()
    view.playback.play.assert_not_called()
    view.playback.stop.assert_not_called()
    view._message.assert_not_called()
    assert str(view._error.call_args.args[0]) == 'Choose an available playback output.'


@pytest.mark.parametrize('change', [
    'selection', 'inventory-value', 'inventory-owner', 'binding-value', 'binding-owner', 'selector-owner',
    'player-owner', 'native-owner', 'closed',
])
def test_deferred_rendered_master_never_retargets_output(tmp_path, change):
    view = studio()
    view.editing_dirty = False
    master = tmp_path / 'master.wav'
    view.controller = SimpleNamespace(result={'output': str(master)})
    view.playback_device = Mock()
    view.playback_device.GetSelection.return_value = 1
    _set_playback_inventory(view, [None, 7])
    pending = []
    view._with_quiet_output = pending.append
    original = view.playback
    view.play()
    assert len(pending) == 1
    original.play.assert_not_called()
    if change == 'selection':
        view.playback_device.GetSelection.return_value = 0
    elif change == 'inventory-value':
        view.playback_device_ids[1] = 9
    elif change == 'inventory-owner':
        view.playback_device_ids = [None, 7]
    elif change == 'binding-value':
        view.playback_device_bindings[1] = _device_binding(9)
    elif change == 'binding-owner':
        view.playback_device_bindings = list(view.playback_device_bindings)
    elif change == 'selector-owner':
        view.playback_device = SimpleNamespace(GetSelection=lambda: 1)
    elif change == 'player-owner':
        view.playback = Mock()
    elif change == 'native-owner':
        view.playback.native = object()
    else:
        view.closed = True
    pending[0]()
    original.play.assert_not_called()
    view.playback.play.assert_not_called()
    view._message.assert_not_called()
    assert 'Playback changed' in str(view._error.call_args.args[0])


@pytest.mark.parametrize('selection,device', [(0, None), (1, 7)])
def test_deferred_rendered_master_honors_unchanged_explicit_output(tmp_path, selection, device):
    view = studio()
    view.editing_dirty = False
    master = tmp_path / 'master.wav'
    view.controller = SimpleNamespace(result={'output': str(master)})
    view.playback_device = SimpleNamespace(GetSelection=lambda: selection)
    _set_playback_inventory(view, [None, 7])
    pending = []
    view._with_quiet_output = pending.append
    view.play()
    view.playback.play.assert_not_called()
    assert len(pending) == 1
    pending[0]()
    binding = view.playback_device_bindings[selection]
    assert (binding.index if binding is not None else None) == device
    view.playback.play.assert_called_once_with(master, device_id=binding, segment_frames=[])
    assert view.playback.play.call_args.kwargs['device_id'] is binding
    view._error.assert_not_called()



@pytest.mark.parametrize('rendered', [False, True])
@pytest.mark.parametrize('selection,inventory', [
    (-1, [None, 7]), (2, [None, 7]), (0, []), (True, [None, 7]),
    (0.0, [None, 7]), (None, [None, 7]),
])
def test_independent_studio_rejects_invalid_output_before_borrowing_player(
        tmp_path, monkeypatch, rendered, selection, inventory):
    from carr_library.ui import playback_controls

    view = studio()
    path = tmp_path / 'master.wav'
    view.controller = SimpleNamespace(result={'output': str(path)})
    view.editing_dirty = view.close_pending = False
    view.parent = SimpleNamespace(library=None)
    view.playback.playlist = (path,)
    view.playlist_choice = SimpleNamespace(GetSelection=lambda: 0, SetSelection=Mock())
    view.playback_device = SimpleNamespace(GetSelection=lambda: selection)
    _set_playback_inventory(view, inventory)
    view.cancelled = Mock()
    view._cancel_content_request = Mock()
    view.refresh_playback = Mock()
    workspace, show = Mock(), Mock()
    monkeypatch.setattr(playback_controls, 'PlaybackWorkspace', workspace)
    monkeypatch.setattr(playback_controls, 'show_playback_controls', show)
    view.independent_playback(rendered=rendered)
    workspace.assert_not_called()
    show.assert_not_called()
    view.cancelled.clear.assert_not_called()
    view._cancel_content_request.assert_not_called()
    view.playback.stop.assert_not_called()
    assert not view.busy
    assert str(view._error.call_args.args[0]) == 'Choose an available playback output.'



def test_play_passes_sorted_chapters_and_markers_as_atomic_frame_navigation(tmp_path):
    view = studio()
    view.editing_dirty = False
    master = tmp_path / 'master.wav'
    view.controller = SimpleNamespace(result={
        'output': str(master),
        'chapters': [{'start_frame': 320, 'title': 'Second'},
                     {'start_frame': 0, 'title': 'First'}],
        'playback_markers': [{'frame': 320, 'label': 'Cue'},
                             {'frame': 17, 'label': 'Початок'}],
    })
    view.playback_device = Mock()
    view.playback_device.GetSelection.return_value = 1
    _set_playback_inventory(view, [None, 7])
    view.play()
    view.playback.play.assert_called_once_with(
        master, device_id=view.playback_device_bindings[1],
        segment_frames=[(0, 'First'), (17, 'Marker: Початок'),
                        (320, 'Second — Marker: Cue')])
    assert view.playback.play.call_args.kwargs['device_id'] is view.playback_device_bindings[1]
    view.playback.set_segments.assert_not_called()
    view._error.assert_not_called()


@pytest.mark.parametrize('chapter,marker', [
    ({'start_frame': True, 'title': 'Invalid'}, None),
    ({'start_frame': 0, 'title': '   '}, None),
    ({'start_frame': 0, 'title': 'Valid'}, {'frame': 1.5, 'label': 'Invalid'}),
    ({'start_frame': 0, 'title': 'Valid'}, {'frame': 1, 'label': 'Invalid\x00label'}),
])
def test_invalid_navigation_metadata_never_starts_playback(tmp_path, chapter, marker):
    view = studio()
    view.editing_dirty = False
    view.controller = SimpleNamespace(result={
        'output': str(tmp_path / 'master.wav'),
        'chapters': [chapter],
        'playback_markers': [] if marker is None else [marker],
    })
    view.playback_device = Mock()
    view.playback_device.GetSelection.return_value = 0
    _set_playback_inventory(view, [None])
    view.play()
    view.playback.play.assert_not_called()
    view.playback.set_segments.assert_not_called()
    assert isinstance(view._error.call_args.args[0], ValueError)



def test_invalid_runtime_is_explained_without_blocking_the_runtime_chooser(monkeypatch):
    def invalid(_):
        raise ValueError('Synthetic runtime checksum mismatch')
    monkeypatch.setattr('carr_library.ui.audio_studio.resolve_ffmpeg', invalid)
    message = _runtime_description(None)
    assert 'checksum mismatch' in message and 'Choose a verified local executable' in message


def test_existing_external_player_reports_playing_completion_and_failure_truthfully():
    player = LocalPlayback.__new__(LocalPlayback)
    player.native = None
    player._external_status = PlaybackStatus(state='playing', position_accuracy='external_player')
    player.process = Mock()
    player.process.poll.return_value = None
    assert player.status().state == 'playing'
    player.process.poll.return_value = 0
    player.process.returncode = 0
    assert player.status().state == 'completed'
    player.process.returncode = 5
    assert player.status().state == 'error'
    assert 'code 5' in player.status().error


def test_timer_polls_queue_and_exposes_repeat_and_sleep_without_taking_focus():
    view = studio()
    view.playback.poll.return_value = 'next'
    view.playback.playlist_index = 1
    view.playback.playlist = (Path('first.wav'), Path('second.wav'))
    view.playback.ab_loop = (20, 50)
    view.playback.sleep_remaining_seconds = 12
    view.refresh_playback()
    text = view.playback_status.GetValue()
    assert 'Playlist 2 of 2' in text and 'Repeating 20.00 to 50.00' in text and 'Sleep in 12' in text
    view._refresh_playback_choices.assert_called_once_with()
    view._message.assert_not_called()


def test_playlist_poll_failure_is_visible_once_without_escaping_timer():
    view = studio()
    view.playback.poll.side_effect = ValueError('The queued recording changed')
    view.refresh_playback()
    view.refresh_playback()
    assert 'queued recording changed' in view.playback_status.GetValue()
    view._message.assert_called_once_with('The queued recording changed')


class SegmentChoice:
    """Model the native choice's loss of selection when its items are rebuilt."""
    def __init__(self):
        self.items, self.selection, self.rebuilds = [], -1, 0

    def SetItems(self, items):
        self.items, self.selection = list(items), -1
        self.rebuilds += 1

    def GetItems(self):
        return self.items[:]

    def GetSelection(self):
        return self.selection

    def SetSelection(self, index):
        assert 0 <= index < len(self.items)
        self.selection = index


@pytest.fixture
def segment_view():
    path = Path('source.wav')
    player = SimpleNamespace(path=path, playlist=(path,), playlist_index=0,
        segments=((0.0, 'Початок'), (1 / 48000, 'Мітка'), (2 / 48000, 'Мітка')))
    view = SimpleNamespace(playback=player, playlist_choice=SegmentChoice(),
                           segment_choice=SegmentChoice())
    AudioStudioDialog._refresh_playback_choices(view)
    return view


@pytest.mark.parametrize('selected', [1, 2])
def test_refresh_preserves_exact_segment_selection_without_rebuilding(segment_view, selected):
    choice = segment_view.segment_choice
    # Distinct PCM frame starts must remain distinguishable in the native choice.
    assert choice.GetItems()[1].startswith('2. ')
    assert choice.GetItems()[2].startswith('3. ')
    assert choice.GetItems()[1] != choice.GetItems()[2]
    choice.SetSelection(selected)
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetSelection() == selected
    assert choice.rebuilds == 1


@pytest.mark.parametrize('change', ['recording', 'segment_authority', 'empty'])
def test_refresh_resets_selection_only_for_a_new_segment_binding(segment_view, change):
    choice, player = segment_view.segment_choice, segment_view.playback
    choice.SetSelection(2)
    if change == 'recording':
        player.path = Path('replacement.wav')
    elif change == 'segment_authority':
        player.segments = tuple(list(player.segments))
    else:
        player.segments = ()
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetSelection() == (-1 if change == 'empty' else 0)
    assert choice.rebuilds == 2


def test_refresh_rebuilds_changed_labels_without_losing_exact_selection(segment_view, monkeypatch):
    choice = segment_view.segment_choice
    choice.SetSelection(2)
    monkeypatch.setattr('carr_library.ui.audio_studio._studio_text',
                        lambda self, message, **values: 'Localized: ' + message.format(**values))
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetSelection() == 2
    assert choice.rebuilds == 2
    assert choice.GetItems()[0].startswith('Localized: ')
    assert choice.GetItems()[1].startswith('2. Localized: ')
    assert choice.GetItems()[2].startswith('3. Localized: ')



@pytest.mark.parametrize('rate', [8000, 44100, 48000, 96000, 192000])
@pytest.mark.parametrize('language', ['uk', 'en'])
def test_rounded_segment_labels_are_distinguishable_without_changing_unique_labels(segment_view, rate, language, monkeypatch):
    template = '{seconds:.2f} с — {title}' if language == 'uk' else '{seconds:.2f} seconds — {title}'
    monkeypatch.setattr('carr_library.ui.audio_studio._studio_text',
                        lambda self, message, **values: template.format(**values))
    player, choice = segment_view.playback, segment_view.segment_choice
    player.segments = ((0.0, 'Початок'), (1 / rate, 'Мітка'), (2 / rate, 'Мітка'), (1.0, 'End'))
    raw = [template.format(seconds=seconds, title=title) for seconds, title in player.segments]
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetItems() == [raw[0], '2. ' + raw[1], '3. ' + raw[2], raw[3]]
    rebuilds = choice.rebuilds
    for index in (1, 2):
        choice.SetSelection(index)
        AudioStudioDialog._refresh_playback_choices(segment_view)
        assert choice.GetSelection() == index
        assert choice.rebuilds == rebuilds
    player.segments = ((1 / rate, 'Мітка'),)
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetItems() == [raw[1]]
    assert choice.GetSelection() == 0


@pytest.mark.parametrize('active,selected,change,expected,rebuilds', [
    (None, 1, 'unchanged', 1, 1),
    (None, 2, 'unchanged', 2, 1),
    (0, 1, 'unchanged', 1, 1),
    (0, 2, 'unchanged', 2, 1),
    (0, 2, 'active-change', 1, 2),
    (0, 2, 'replacement', 0, 2),
    (0, 2, 'reorder', 0, 2),
    (0, 2, 'new-owner', 0, 2),
    (0, 2, 'empty', -1, 2),
    (0, 2, 'changed-labels', 2, 2),
    (0, 2, 'invalid-selection', 0, 1),
    (0, 2, 'invalid-active', 0, 2),
])
def test_refresh_preserves_pending_recording_only_for_same_queue(
        segment_view, active, selected, change, expected, rebuilds):
    player = segment_view.playback
    paths = (Path('a/Одна.wav'), Path('b/Одна.wav'), Path('c/Третя.wav'))
    player.playlist = paths
    player._queue = tuple(object() for _ in paths)
    player.playlist_index = active
    # Start with a fresh native-list model, keeping the segment control intact.
    choice = segment_view.playlist_choice = SegmentChoice()
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetItems() == ['1. Одна.wav', '2. Одна.wav', '3. Третя.wav']
    choice.SetSelection(selected)
    if change == 'active-change':
        player.playlist_index = 1
    elif change == 'replacement':
        player._queue = tuple(object() for _ in paths)
    elif change == 'reorder':
        player.playlist = tuple(reversed(paths))
        player._queue = tuple(reversed(player._queue))
    elif change == 'new-owner':
        segment_view.playback = SimpleNamespace(**vars(player))
    elif change == 'empty':
        player.playlist, player._queue, player.playlist_index = (), (), None
    elif change == 'changed-labels':
        choice.items[1] = 'Stale displayed label'
    elif change == 'invalid-selection':
        choice.selection = -1
    elif change == 'invalid-active':
        player.playlist_index = 99
    AudioStudioDialog._refresh_playback_choices(segment_view)
    assert choice.GetSelection() == expected
    assert choice.rebuilds == rebuilds
    assert choice.GetItems() == [
        f'{index + 1}. {path.name}' for index, path in enumerate(segment_view.playback.playlist)]
