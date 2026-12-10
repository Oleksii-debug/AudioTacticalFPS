from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui.live_reading import LiveReadingDialog


class Player:
    def __init__(self):
        self.native = object()
        self.calls = []
        self.state = 'stopped'

    def play(self, path, *, device_id):
        self.calls.append((path, device_id))
        self.state = 'playing'

    def status(self):
        return SimpleNamespace(state=self.state)

    def pause(self):
        self.state = 'paused'
        return True

    def resume(self):
        self.state = 'playing'
        return True

    def stop(self):
        self.state = 'stopped'


@pytest.fixture
def reader():
    value = object.__new__(LiveReadingDialog)
    value.native_alive = True
    excerpt = object()
    value.session = SimpleNamespace(current=excerpt, playback_path='fixture.wav',
        check_playback=lambda: None, pin_playback=lambda: excerpt, cancel=Event())
    value.future = value.media_request = None
    value.closed = value.close_pending = value.cleanup_pending = value.playing = False
    value.pause_requested = value.through_book = value.auto_advance = False
    value.cancelled = Event()
    value.player = Player()
    value.device = SimpleNamespace(index=0)
    value.device.GetSelection = lambda: value.device.index
    value.device_ids = [7, 8]
    value.messages, value.errors, value.callbacks, value.pins = [], [], [], []
    value._say, value._error = value.messages.append, value.errors.append
    value._enable = value.guard = value._cleanup = lambda: None
    def defer(begin, **kwargs):
        value.callbacks.append(SimpleNamespace(begin=begin, **kwargs))
        return SimpleNamespace(close=lambda: None)
    def work(action, done):
        value.pins.append(action)
        done(action())
    value.progress = SimpleNamespace(media_action=defer)
    value._work = work
    return value


@pytest.mark.parametrize('change', ['player', 'native', 'device', 'selection', 'inventory', 'progress', 'session', 'excerpt'])
def test_changed_owner_cannot_receive_deferred_audio(reader, change):
    reader.play()
    old = reader.player
    if change == 'player':
        reader.player = Player()
    elif change == 'native':
        reader.player.native = object()
    elif change == 'device':
        reader.device = SimpleNamespace(GetSelection=lambda: 0)
    elif change == 'selection':
        reader.device.index = 1
    elif change == 'inventory':
        reader.device_ids[0] = 9
    elif change == 'progress':
        reader.progress = None
    elif change == 'session':
        reader.session = SimpleNamespace(current=reader.session.current)
    else:
        reader.session.current = object()
    reader.callbacks[0].begin()
    assert not old.calls and not reader.player.calls
    assert not reader.playing


def test_second_play_supersedes_first(reader):
    reader.play()
    first = reader.callbacks[0]
    reader.play()
    first.begin()
    assert not reader.player.calls
    reader.callbacks[1].begin()
    assert reader.player.calls == [('fixture.wav', 7)]


def test_pause_then_resume_does_not_revive_old_intent(reader):
    reader.play()
    first = reader.callbacks[0]
    reader.pause()
    first.begin()
    assert not reader.player.calls
    reader.pause()
    first.begin()
    assert not reader.player.calls
    reader.callbacks[1].begin()
    assert reader.player.calls == [('fixture.wav', 7)]


def test_stop_and_restart_cannot_revive_old_intent(reader):
    reader.play()
    first = reader.callbacks[0]
    reader.stop()
    reader.cancelled.clear()
    reader.session.cancel.clear()
    reader.cleanup_pending = False
    reader.play()
    first.begin()
    assert not reader.player.calls
    reader.callbacks[1].begin()
    assert reader.player.calls == [('fixture.wav', 7)]


def test_duplicate_delivery_after_completion_is_ignored(reader):
    reader.play()
    request = reader.callbacks[0]
    request.begin()
    reader.playing = False
    request.begin()
    assert reader.player.calls == [('fixture.wav', 7)]


def test_stale_failure_does_not_overwrite_new_intent(reader):
    reader.play()
    first = reader.callbacks[0]
    reader.play()
    first.failed(RuntimeError('stale'))
    assert not reader.errors
    reader.callbacks[1].begin()
    assert reader.player.calls == [('fixture.wav', 7)]


def test_invalid_device_rejected_before_pin(reader):
    reader.device.index = -1
    reader.play()
    assert not reader.pins and not reader.callbacks
    assert 'device' in str(reader.errors[0])


def test_current_failure_consumes_request(reader):
    reader.play()
    request = reader.callbacks[0]
    request.failed(RuntimeError('busy'))
    request.begin()
    assert not reader.player.calls and str(reader.errors[0]) == 'busy'


def test_source_check_can_revoke_owner_before_device_call(reader):
    reader.play()
    reader.session.check_playback = lambda: setattr(reader.device, 'index', 1)
    reader.callbacks[0].begin()
    assert not reader.player.calls


def test_current_direct_play(reader):
    reader.progress = None
    reader.play()
    assert reader.playing and reader.player.calls == [('fixture.wav', 7)]


def test_current_deferred_play(reader):
    reader.play()
    reader.callbacks[0].begin()
    assert reader.playing and reader.player.calls == [('fixture.wav', 7)]


def test_source_failure_cannot_be_retried_by_same_callback(reader):
    reader.play()
    request = reader.callbacks[0]
    def fail():
        raise ValueError('source changed')
    reader.session.check_playback = fail
    request.begin()
    assert not reader.player.calls and str(reader.errors[0]) == 'source changed'
    reader.session.check_playback = lambda: None
    request.begin()
    assert not reader.player.calls
