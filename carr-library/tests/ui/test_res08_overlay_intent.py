"""One-shot recorded-reader playback admission; no device or acoustic claim."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.ui.media_overlay_dialog import MediaOverlayDialog


def dialog():
    view = MediaOverlayDialog.__new__(MediaOverlayDialog)
    player = SimpleNamespace(native=object())
    view.player = player
    view.session = SimpleNamespace(player=player, document=object(), play=Mock(), pause=Mock(),
        prepare_controls=Mock(), source_time_accuracy='measured_intervals')
    view.closed = view.close_pending = view.stop_pending = False
    view.future = view.media_request = None
    view.serial = 0
    view.cancelled = Event()
    view.device = SimpleNamespace(index=0)
    view.device.GetSelection = lambda: view.device.index
    view.device_ids = [None, 7]
    view.guard = Mock()
    for name, value in (('playback_speed', '1'), ('playback_pitch', '0'),
                        ('playback_volume', '1'), ('playback_pan', '0'),
                        ('max_mib', '2048'), ('minutes', '60')):
        setattr(view, name, SimpleNamespace(GetValue=Mock(return_value=value)))
    view._error = Mock()
    view._enable = Mock()
    view._say = Mock()
    view.where = Mock()
    view._tr = lambda value, **kwargs: value.format(**kwargs)
    view._state = str
    view.root = None
    view._stopped = view.cancelled.is_set
    view._report = Mock()
    def work(action, done):
        done(action())
        return True
    view._work = Mock(side_effect=work)
    callbacks = []
    def defer(begin, **kwargs):
        callbacks.append((begin, kwargs))
        return SimpleNamespace(close=Mock())
    view.progress = SimpleNamespace(media_action=defer)
    return view, callbacks


@pytest.mark.parametrize('replacement', ['player', 'session-player', 'native', 'document',
                                         'device-selection', 'device-list', 'pause'])
def test_queued_recorded_play_is_bound_to_original_intent(replacement):
    view, callbacks = dialog()
    session = view.session
    view.play()
    begin, kwargs = callbacks[0]
    assert kwargs['alive']()
    if replacement == 'player':
        view.player = SimpleNamespace(native=object())
    elif replacement == 'session-player':
        session.player = SimpleNamespace(native=object())
    elif replacement == 'native':
        view.player.native = object()
    elif replacement == 'document':
        session.document = object()
    elif replacement == 'device-selection':
        view.device.index = 1
    elif replacement == 'device-list':
        view.device_ids[0] = 9
    else:
        view.pause()
        session.pause.assert_called_once_with()
    assert not kwargs['alive']()
    begin()
    session.play.assert_not_called()


def test_recorded_play_callback_is_consumed_once():
    view, callbacks = dialog()
    view.play()
    begin, kwargs = callbacks[0]
    begin()
    assert not kwargs['alive']()
    begin()
    view.session.play.assert_called_once_with(device_id=None)


def test_recorded_play_rejects_bad_device_before_preparing():
    view, callbacks = dialog()
    view.device.index = -1
    view.play()
    view._work.assert_not_called()
    view.session.prepare_controls.assert_not_called()
    view._error.assert_called_once()
    assert not callbacks


def test_closed_recorded_reader_does_not_prepare():
    view, callbacks = dialog()
    view.closed = True
    view.play()
    view._work.assert_not_called()
    assert not callbacks


def test_recorded_play_still_accepts_current_device():
    view, callbacks = dialog()
    view.device.index = 1
    view.play()
    callbacks[0][0]()
    view.session.play.assert_called_once_with(device_id=7)


def test_new_play_supersedes_old_without_affecting_new():
    view, callbacks = dialog()
    view.play()
    view.play()
    assert not callbacks[0][1]['alive']()
    callbacks[0][0]()
    view.session.play.assert_not_called()
    callbacks[1][0]()
    view.session.play.assert_called_once_with(device_id=None)


def test_immediate_play_without_progress_is_supported():
    view, callbacks = dialog()
    view.progress = None
    view.play()
    view.session.play.assert_called_once_with(device_id=None)
    assert not callbacks


def test_cancelled_callback_never_starts():
    view, callbacks = dialog()
    view.play()
    view.cancelled.set()
    assert not callbacks[0][1]['alive']()
    callbacks[0][0]()
    view.session.play.assert_not_called()


@pytest.mark.parametrize('field,value', [
    ('playback_speed', '2'), ('playback_pitch', '3'),
    ('playback_volume', '0.5'), ('playback_pan', '-0.5'),
    ('max_mib', '16'), ('minutes', '10'),
    ('playback_speed', 'not a number'), ('playback_volume', 'nan'),
    ('max_mib', '0'),
])
def test_changed_playback_settings_invalidate_pending_request(field, value):
    view, callbacks = dialog()
    view.play()
    begin, kwargs = callbacks[0]
    assert kwargs['alive']()
    getattr(view, field).GetValue.return_value = value
    assert not kwargs['alive']()
    begin()
    view.session.play.assert_not_called()
    assert 'Choose Play again' in view._say.call_args.args[0]


def test_restoring_observed_stale_settings_does_not_revive_request():
    view, callbacks = dialog()
    view.play()
    begin, kwargs = callbacks[0]
    view.playback_speed.GetValue.return_value = '2'
    assert not kwargs['alive']()
    view.playback_speed.GetValue.return_value = '1'
    assert not kwargs['alive']()
    begin()
    view.session.play.assert_not_called()


def test_equivalent_numeric_settings_remain_current():
    view, callbacks = dialog()
    view.play()
    begin, kwargs = callbacks[0]
    view.playback_speed.GetValue.return_value = '1.0'
    view.minutes.GetValue.return_value = '60.00'
    assert kwargs['alive']()
    begin()
    begin()
    view.session.play.assert_called_once_with(device_id=None)


def test_settings_changed_before_preparation_completion():
    view, callbacks = dialog()
    pending = []
    view._work = Mock(side_effect=lambda action, done: pending.append((action, done)))
    view.play()
    action, done = pending[0]
    view.playback_speed.GetValue.return_value = '2'
    done(action())
    assert not callbacks
    view.session.play.assert_not_called()
    assert 'Choose Play again' in view._say.call_args.args[0]


def test_new_play_after_settings_change_uses_new_controls():
    view, callbacks = dialog()
    view.play()
    view.playback_speed.GetValue.return_value = '2'
    assert not callbacks[0][1]['alive']()
    view.play()
    callbacks[0][0]()
    callbacks[1][0]()
    view.session.play.assert_called_once_with(device_id=None)
    assert view.session.prepare_controls.call_args.args[0].speed == 2


def test_stale_settings_message_is_localized_without_losing_instruction():
    from carr_library.ui.publication_labels import publication_text
    message = 'Playback settings changed. Choose Play again to use the current settings.'
    assert publication_text('en', message) == message
    assert 'повторно' in publication_text('uk', message)
    assert 'поточні параметри' in publication_text('uk', message)
