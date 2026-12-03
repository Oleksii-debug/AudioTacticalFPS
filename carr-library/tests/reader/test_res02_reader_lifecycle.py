"""Source-level reader lifecycle tests; no wx window, voice, or audio device."""
import importlib.util
import os
import sys
import threading
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

# Isolated reproducer can use exact extracted methods when checkout is unavailable.
# Repository runs use the actual UI module.
if os.environ.get('RES02_UI_FRAGMENT'):
    spec = importlib.util.spec_from_file_location('carr_library.ui.live_reading',
                                                  os.environ['RES02_UI_FRAGMENT'])
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
else:
    from carr_library.ui import live_reading as ui


@pytest.fixture
def reader():
    r = object.__new__(ui.LiveReadingDialog)
    r.closed = r.close_pending = r.cleanup_pending = False
    r.playing = r.through_book = r.auto_advance = r.pause_requested = False
    r.future = r.session = r.media_request = None
    r.cancelled = threading.Event()
    r.source, r.location, r.ordinal, r.total = 'Український текст. English.', None, 1, 2
    r.text = Mock()
    r.text.GetSelection.return_value = (0, 0)
    r.text.GetValue.return_value = r.source
    r.dialog = r.root = None
    r.guard = Mock()
    r._say = Mock()
    r._error = Mock()
    r._enable = Mock()
    r._work = Mock()
    r._select = Mock()
    r._close_now = Mock()
    r.player = Mock()
    r.progress = Mock()
    r.device = Mock()
    r.device.GetSelection.return_value = 0
    r.device_ids = [None]
    r.voice_rows = ['previous voices']
    r.voice = Mock()
    r.voice.GetSelection.return_value = -1
    r.wx = SimpleNamespace(NOT_FOUND=-1)
    r.mode = Mock()
    r.modes = ['cursor']
    return r


@pytest.mark.parametrize('intent', ['auto_advance', 'through_book'])
def test_idle_pacing_ignores_stale_intent(reader, monkeypatch, intent):
    setattr(reader, intent, True)
    module = ModuleType('carr_library.ui.paced_reading')
    module.show_paced_reader = Mock()
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(ui, 'selected_source_offsets', lambda *args: (0, 0), raising=False)
    reader.show_pacing()
    module.show_paced_reader.assert_called_once()


def test_pacing_waits_for_cleanup(reader, monkeypatch):
    reader.cleanup_pending = True
    module = ModuleType('carr_library.ui.paced_reading')
    module.show_paced_reader = Mock()
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(ui, 'selected_source_offsets', lambda *args: (0, 0), raising=False)
    reader.show_pacing()
    module.show_paced_reader.assert_not_called()


@pytest.mark.parametrize('action', ['reload', 'restore_cursor'])
@pytest.mark.parametrize('busy', ['future', 'session', 'close_pending', 'cleanup_pending', 'closed'])
def test_busy_action_cannot_clear_cancel(reader, action, busy):
    setattr(reader, busy, True)
    reader.cancelled.set()
    getattr(reader, action)()
    assert reader.cancelled.is_set()
    reader._work.assert_not_called()


@pytest.mark.parametrize('state', ['cancelled', 'cleanup_pending', 'close_pending', 'closed'])
def test_discard_late_discovery(reader, state):
    reader.reload()
    _, discovered = reader._work.call_args.args
    if state == 'cancelled':
        reader.cancelled.set()
    else:
        setattr(reader, state, True)
    discovered(([], []))
    assert reader.voice_rows == ['previous voices']
    reader.voice.SetItems.assert_not_called()


def test_restore_focus_without_speech(reader):
    reader.restore_cursor()
    _, restored = reader._work.call_args.args
    restored({'cursor': 3})
    reader._select.assert_called_once_with((3, 3))
    reader.text.SetFocus.assert_called_once()
    reader.player.play.assert_not_called()


@pytest.mark.parametrize('state', ['cancelled', 'cleanup_pending', 'close_pending'])
def test_cancelled_finish_cannot_announce_success_or_load_next(reader, state):
    reader.session = Mock()
    reader.through_book = True
    reader._load_page = Mock()
    reader._finish_source(object(), 2)
    _, finished = reader._work.call_args.args
    if state == 'cancelled':
        reader.cancelled.set()
    else:
        setattr(reader, state, True)
    finished(None)
    assert reader.session is None
    reader._say.assert_not_called()
    reader._load_page.assert_not_called()


def test_finished_source_clears_intent(reader):
    reader.session = Mock()
    reader.through_book = reader.auto_advance = True
    reader._finish_source(object(), 3)
    reader._work.call_args.args[1](None)
    assert not reader.through_book and not reader.auto_advance
    assert 'completed' in reader._say.call_args.args[0]


def test_empty_last_source_clears_intent(reader):
    reader.through_book = reader.auto_advance = True
    reader._load_page(2, object(), True)
    reader._work.call_args.args[1](SimpleNamespace(raw_text='\n', location=None, ordinal=2, total=2))
    assert not reader.through_book and not reader.auto_advance
    assert 'no text' in reader._say.call_args.args[0]


def test_stop_without_session_has_terminal_status(reader):
    reader.auto_advance = True
    reader.stop()
    assert not reader.auto_advance and not reader.cleanup_pending
    assert reader._say.call_args.args[0].startswith('Reading stopped;')


def setup_play(reader):
    reader.session = Mock()
    reader.session.current = object()
    reader.session.playback_path = 'synthetic.wav'
    reader.play()
    _, pinned = reader._work.call_args.args
    pinned(reader.session.current)
    args, kwargs = reader.progress.media_action.call_args
    return args[0], kwargs['alive']


@pytest.mark.parametrize('state', ['cancelled', 'close_pending', 'cleanup_pending', 'closed', 'playing', 'excerpt', 'session', 'future', 'pause_requested'])
def test_deferred_playback_rejects_stale_owner(reader, state):
    begin, alive = setup_play(reader)
    if state == 'cancelled':
        reader.cancelled.set()
    elif state == 'excerpt':
        reader.session.current = object()
    elif state == 'session':
        reader.session = Mock()
    else:
        setattr(reader, state, True)
    assert not alive()
    begin()  # Even a late queued callback cannot bypass the admission guard.
    reader.player.play.assert_not_called()


def test_deferred_playback_current_owner_once(reader):
    begin, alive = setup_play(reader)
    assert alive()
    begin()
    assert reader.playing
    begin()
    reader.player.play.assert_called_once_with('synthetic.wav', device_id=None)


def test_current_whole_book_advances(reader):
    reader.session = Mock()
    reader.through_book = reader.auto_advance = True
    reader._load_page = Mock()
    settings = object()
    reader._finish_source(settings, 2)
    reader._work.call_args.args[1](None)
    reader._load_page.assert_called_once_with(2, settings, True)


def test_pause_before_pin_callback_cannot_schedule_media(reader):
    reader.session = Mock()
    reader.session.current = object()
    reader.play()
    _, pinned = reader._work.call_args.args
    reader.pause_requested = True
    pinned(reader.session.current)
    reader.progress.media_action.assert_not_called()
    reader.player.play.assert_not_called()


def test_explicit_play_clears_pause_intent(reader):
    reader.pause_requested = True
    begin, alive = setup_play(reader)
    assert not reader.pause_requested and alive()
    begin()
    reader.player.play.assert_called_once_with('synthetic.wav', device_id=None)
