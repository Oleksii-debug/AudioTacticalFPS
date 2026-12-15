"""Exact Unicode selection and real worker/cursor lifetime without native wx.

The controllable player is an ownership observer, not an audio-device or voice
quality claim. Actual wx/SAPI execution has its own installed Windows probe.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import monotonic, sleep
from types import SimpleNamespace
import os

import pytest

from carr_library.audio.engines import Voice
from carr_library.audio.ffmpeg import silence
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.reader.live_speech import SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings
from carr_library.ui.live_reading import (LiveReadingDialog, native_offset, source_offset,
                                        selected_source_offsets, validate_input)


class NativeText:
    def __init__(self, source, units, newline):
        self.value = source.replace('\r\n', '\n').replace('\r', '\n').replace('\n', newline)
        self.units = units
        self.selection = (0, self.GetLastPosition())

    def GetLastPosition(self):
        return len(self.value) if self.units == 'characters' else len(self.value.encode('utf-16-le')) // 2

    def GetRange(self, first, last):
        if self.units == 'characters':
            return self.value[first:last]
        return self.value.encode('utf-16-le')[2 * first:2 * last].decode('utf-16-le')

    def GetValue(self):
        return self.value.replace('\r\n', '\n').replace('\r', '\n')

    def GetSelection(self):
        return self.selection


@pytest.mark.parametrize('units', ['characters', 'utf16'])
@pytest.mark.parametrize('newline', ['\n', '\r', '\r\n'])
def test_every_native_boundary_roundtrips_emoji_combining_text_and_line_endings(units, newline):
    text = 'А😀 e\u0301\r\nOther 🦉 line\n最後。'
    control = NativeText(text, units, newline)
    for offset in range(len(text) + 1):
        if 0 < offset < len(text) and text[offset - 1:offset + 1] == '\r\n':
            with pytest.raises(ValueError, match='exact source offset'):
                native_offset(control, text, offset)
            continue
        position = native_offset(control, text, offset)
        assert source_offset(text, control.GetRange(0, position)) == offset
    first, last = text.index('😀'), text.index('🦉') + 1
    control.selection = native_offset(control, text, first), native_offset(control, text, last)
    assert selected_source_offsets(control, text) == (first, last)


def test_selected_visible_text_cannot_borrow_offsets_from_different_source():
    control = NativeText('Source replaced.', 'utf16', '\r\n')
    control.selection = (0, 6)
    with pytest.raises(ValueError, match='changed'):
        selected_source_offsets(control, 'Source original.')


@pytest.mark.parametrize('changes', [
    {'cursor': True}, {'cursor': -1}, {'selection': (3, 2)}, {'selection': (0, True)},
    {'ordinal': 0}, {'total': 1_000_001}, {'source_loader': 'command'},
    {'text': '\ud800'}, {'text': 'bad\0source'}, {'text': ''},
])
def test_invalid_input_is_rejected_before_native_or_worker_owners_are_created(changes):
    values = dict(text='Exact source.', cursor=0, selection=None, location=None,
                  source_loader=None, ordinal=1, total=1)
    values.update(changes)
    with pytest.raises(ValueError):
        validate_input(**values)


def test_automatic_routes_use_their_own_voice_controls_and_require_current_catalog():
    dialog = LiveReadingDialog.__new__(LiveReadingDialog)
    shared = Voice('fixture:default', 'Default', ('en', 'en-GB'), 'fixture', controls=('rate', 'pitch', 'volume'))
    local = Voice('fixture:limited', 'OmniVoice-style controls', ('uk',), 'fixture', controls=('volume',))
    dialog.voice_rows = [shared, local]
    dialog.language_voices = ((shared.id, 'en-GB'), (local.id, 'uk'))
    default = SpeechSettings(shared.id, 'en', rate=2, pitch=-1, volume=.6)
    automatic, = dialog._automatic_settings(default)
    assert automatic == SpeechSettings(local.id, 'uk', volume=.6)
    automatic.check_voice(local)
    default.check_voice(shared)
    dialog.voice_rows = [shared]
    with pytest.raises(ValueError, match='choose the automatic voice again for uk'):
        dialog._automatic_settings(default)


class PcmRegistry:
    def __init__(self):
        self.hook = lambda: None

    def voices(self, *, cancelled):
        cancelled()
        return (Voice('fixture:voice', 'Synthetic PCM', ('en',), 'fixture'),)

    def cache_identity(self, voice, *, cancelled):
        cancelled()
        return {'voice': voice, 'fixture': 1}

    def synthesize(self, text, output, *, cancelled, **settings):
        silence(output, 800, sample_rate=8000)
        self.hook()
        cancelled()
        return output


class Player:
    def __init__(self):
        self.native = object()
        self.path = None
        self.closed = self.stopped = False
        self.refuse_stop = False
        self.state = 'completed'
        self.calls = []

    def play(self, path, *, device_id=None):
        self.calls.append(path)
        self.path = path

    def status(self):
        return SimpleNamespace(state=self.state, error='', position_seconds=.1,
                               duration_seconds=.1, position_accuracy='observed synthetic completion')

    def stop(self):
        if self.refuse_stop:
            raise RuntimeError('The native audio owner has not released its handle.')
        self.stopped = True
        self.path = None

    def close(self):
        self.stop()
        self.closed = True

    def pause(self):
        raise RuntimeError('Pause refused by the selected player.')


def drain(window, queue, *, predicate=lambda window: window.future is None):
    deadline = monotonic() + 5
    while not predicate(window):
        if monotonic() >= deadline:
            raise AssertionError('The actual worker did not reach its UI completion boundary.')
        if queue:
            queue.popleft()()
        else:
            sleep(.001)
    while queue:
        queue.popleft()()


@pytest.fixture
def window(tmp_path):
    value = object.__new__(LiveReadingDialog)
    queue, messages, selected, disposed = deque(), [], [], []
    value.wx = SimpleNamespace(CallAfter=queue.append, ID_CLOSE=1)
    value.dialog = SimpleNamespace(IsModal=lambda: True, EndModal=lambda code: disposed.append(code),
                                   Destroy=lambda: disposed.append('destroy'))
    value.root, value.source, value.location = tmp_path, 'First. Second!', None
    value.source_loader, value.ordinal, value.total = None, 1, 1
    value.guard = lambda: None
    value.executor = ThreadPoolExecutor(max_workers=1)
    value.cancelled = Event()
    value.future = value.media_request = None
    value.progress = None
    value.device = SimpleNamespace(GetSelection=lambda: 0)
    value.device_ids = [None]
    value.closed = value.close_pending = value.playing = value.through_book = False
    value.native_alive = True
    value._native_cleanup = None
    value._native_cleanup_lock = Lock()
    value._native_id = 123
    value.appearance = None
    value.parent = SimpleNamespace(ui_language='en')
    value.showing, value.destroyed = True, False
    value.auto_advance = value.pause_requested = value.cleanup_pending = False
    value.warning = ''
    value.player = Player()
    value.unregister_player = lambda: disposed.append('unregister')
    value.timer = SimpleNamespace(Stop=lambda: disposed.append('timer stopped'))
    value._say, value._select, value._enable = messages.append, selected.append, lambda: None
    value.modes = ['cursor']
    value.mode = SimpleNamespace(SetSelection=lambda index: None)
    registry = PcmRegistry()
    broker = ResourceBroker.for_app(tmp_path, limits=ResourceLimits(cpu_slots=1, memory_bytes=64*1024**2))
    session = SpeechSession(tmp_path, value.source, SpeechSettings('fixture:voice', 'en'),
                            SpeechSelection(0, len(value.source)), registry=registry, broker=broker)
    value.session = session
    yield value, registry, broker, queue, messages, selected, disposed
    value.executor.shutdown(wait=True, cancel_futures=True)
    session.close()


def test_close_waits_for_real_synthesis_worker_before_destroying_utterance(window):
    value, registry, broker, queue, messages, selected, disposed = window
    entered, release = Event(), Event()
    def barrier():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('Speech barrier was not released.')
    registry.hook = barrier
    session = value.session
    value._work(session.render_next, lambda result: pytest.fail('Cancelled speech became playable.'))
    try:
        assert entered.wait(5)
        value.close()
        assert not value.closed and value.close_pending and session.directory.exists()
        assert disposed == []
    finally:
        release.set()
    drain(value, queue, predicate=lambda window: window.closed)
    assert value.player.closed and value.session is None and not session.directory.exists()
    assert broker.snapshot()['leases'] == []
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == 0
    assert disposed == ['unregister', 'timer stopped', 1]


def test_stop_refusal_preserves_pcm_until_actual_owner_release(window):
    value, registry, broker, queue, messages, selected, disposed = window
    session = value.session
    excerpt = session.render_next()
    value.player.path, value.player.refuse_stop = excerpt.path, True
    value.close()
    assert not value.closed and excerpt.path.exists() and value.future is None
    assert 'has not released' in messages[-1]
    value.player.refuse_stop = False
    value.close()
    drain(value, queue, predicate=lambda window: window.closed)
    assert not excerpt.path.exists() and value.session is None


def test_session_key_cleanup_refusal_keeps_reader_open_and_exact_owner_for_retry(window):
    value, registry, broker, queue, messages, selected, disposed = window
    releases = []
    def release():
        releases.append(True)
        return len(releases) > 1
    owner = value._background_controls = SimpleNamespace(close=release)
    value.close()
    drain(value, queue)
    assert value.session is None and not value.closed and not value.close_pending
    assert value._background_controls is owner and releases == [True]
    assert 'native cleanup is pending' in messages[-1]
    assert disposed == []
    value.close()
    assert value.closed and releases == [True, True]
    assert broker.snapshot()['leases'] == []
    assert disposed == ['unregister', 'timer stopped', 1]


@pytest.mark.parametrize('completed_before_delete', [False, True])
def test_forced_native_deletion_retains_real_worker_pcm_and_rejects_late_widget_access(window, completed_before_delete):
    value, registry, broker, queue, messages, selected, disposed = window
    session = value.session
    entered, release = Event(), Event()
    def barrier():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('Speech barrier was not released.')
    registry.hook = barrier
    value._work(session.render_next, lambda result: pytest.fail('A deleted reader applied its worker result.'))
    assert entered.wait(5)
    if completed_before_delete:
        release.set()
        value.future.result(timeout=5)
    background = []
    value._background_controls = SimpleNamespace(detach=lambda: background.append('detached'))
    skipped = []
    value._native_destroyed(SimpleNamespace(GetId=lambda: value._native_id, Skip=lambda: skipped.append(True)))
    try:
        assert background == ['detached'] and skipped == [True] and not value.native_alive
        if not completed_before_delete:
            assert not value.closed and session.directory.exists()
        def deleted_widget(*args, **kwargs):
            pytest.fail('A late callback touched a deleted native peer.')
        value.status = SimpleNamespace(ChangeValue=deleted_widget)
        value.text = SimpleNamespace(SetSelection=deleted_widget)
        value.device = SimpleNamespace(GetSelection=deleted_widget)
        for name in ('_say', '_select', '_enable'):
            setattr(value, name, getattr(LiveReadingDialog, name).__get__(value))
        value._say('late')
        value._select((0, 1))
        value._enable()
        value.play()
        value.pause()
        value.where()
        assert value._stopped() is True
        assert value._work(deleted_widget, deleted_widget) is False
    finally:
        release.set()
    assert value._native_cleanup.quiescent_event.wait(5)
    while queue:
        queue.popleft()()
    assert value.closed and value.destroyed and value.player.closed and value.session is None
    assert not session.directory.exists() and broker.snapshot()['leases'] == []
    assert disposed == ['timer stopped', 'unregister']
    assert SpeechPositionStore(value.root).load(value.source) is None


def test_forced_native_delete_retains_pcm_when_output_handle_refuses_close(window):
    value, registry, broker, queue, messages, selected, disposed = window
    session = value.session
    excerpt = session.render_next()
    value.player.path, value.player.refuse_stop = excerpt.path, True
    value._native_destroyed(SimpleNamespace(GetId=lambda: value._native_id, Skip=lambda: None))
    try:
        assert not value._native_cleanup.close()
        assert not value.closed and excerpt.path.exists() and session.directory.exists()
        assert not value.player.closed
    finally:
        value.player.refuse_stop = False
    assert value._native_cleanup.quiescent_event.wait(5)
    assert value.closed and value.player.closed and not excerpt.path.exists()
    assert broker.snapshot()['leases'] == []


def test_completed_playback_stops_its_owner_before_advancing_and_saving_cursor(window):
    value, registry, broker, queue, messages, selected, disposed = window
    session = value.session
    excerpt = session.render_next()
    value.player.path, value.playing = excerpt.path, True
    release = session.release
    def observed_release(*, completed=False):
        if completed:
            assert value.player.stopped
        release(completed=completed)
    session.release = observed_release
    value.tick()
    drain(value, queue, predicate=lambda window: window.session is None)
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == 6
    assert not excerpt.path.exists() and session.cursor == 6


def test_failed_pause_does_not_lose_active_playback_completion_observer(window):
    value, registry, broker, queue, messages, selected, disposed = window
    value.playing = True
    value.player.state = 'playing'
    value.pause()
    assert value.playing and 'Pause refused' in messages[-1]


@pytest.mark.parametrize('revoked_at', ['before', 'after'])
def test_resume_revalidates_source_on_each_side_of_saved_state_read(window, monkeypatch, revoked_at):
    value, registry, broker, queue, messages, selected, disposed = window
    value.session.close()
    value.session = None
    SpeechPositionStore(value.root).remember(value.source, 6, SpeechSettings('fixture:voice', 'en'))
    revoked = [revoked_at == 'before']
    def guard():
        if revoked[0]:
            raise PermissionError('Source access was revoked.')
    value.guard = guard
    original = SpeechPositionStore.load
    def load(store, text, location):
        result = original(store, text, location)
        revoked[0] = True
        return result
    monkeypatch.setattr(SpeechPositionStore, 'load', load)
    value.restore_cursor()
    drain(value, queue)
    assert not selected and 'revoked' in messages[-1]


def test_guard_failure_before_show_releases_every_created_native_owner(window):
    value, registry, broker, queue, messages, selected, disposed = window
    value.session.close()
    value.session = None
    value.on_ready = None
    value.dialog.IsModal = lambda: False
    def revoked():
        raise PermissionError('Source access was revoked.')
    value.guard = revoked
    with pytest.raises(PermissionError, match='revoked'):
        value.show()
    assert value.closed and value.destroyed and value.player.closed
    assert disposed == ['unregister', 'timer stopped', 'destroy']


def alter_pcm(path):
    from carr_library.audio.ffmpeg import wav_info
    offset = wav_info(path).data_offset
    with path.open('r+b') as stream:
        stream.seek(offset)
        stream.write(b'\x01\x00')


def test_replaced_valid_pcm_is_rejected_before_any_player_receives_it(window):
    value, registry, broker, queue, messages, selected, disposed = window
    excerpt = value.session.render_next()
    alter_pcm(excerpt.path)
    value.play()
    drain(value, queue)
    assert not value.player.calls and not value.playing and value.session.cursor == 0
    assert 'changed' in messages[-1]


def test_verified_pcm_stays_owned_through_delayed_media_handoff(window):
    value, registry, broker, queue, messages, selected, disposed = window
    callbacks = []
    def defer(begin, **kwargs):
        callbacks.append(begin)
        return SimpleNamespace(close=lambda: callbacks.clear())
    value.progress = SimpleNamespace(media_action=defer)
    excerpt = value.session.render_next()
    value.play()
    drain(value, queue)
    assert len(callbacks) == 1 and not value.player.calls
    assert value.session._playback_reader is not None
    if os.name == 'nt':
        with pytest.raises(OSError):
            alter_pcm(excerpt.path)
        callbacks[0]()
        assert value.player.calls == [excerpt.path]
    else:
        alter_pcm(excerpt.path)
        callbacks[0]()
        assert not value.player.calls and 'changed' in messages[-1]
    value.close()
    drain(value, queue, predicate=lambda window: window.closed)
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == 0
    assert not excerpt.path.exists()


def _assert_idle_pacing_opens(value, monkeypatch):
    from carr_library.ui import paced_reading
    value.text = NativeText(value.source, 'utf16', '\r\n')
    opened = []
    monkeypatch.setattr(paced_reading, 'show_paced_reader',
                        lambda *args, **kwargs: opened.append(args[2]))
    value.show_pacing()
    assert opened == [value.source], 'A settled speech owner must not block other reader controls.'


@pytest.mark.parametrize('whole_book', [False, True])
def test_completed_speech_releases_sequence_state_and_idle_reader_controls(window, monkeypatch, whole_book):
    value, registry, broker, queue, messages, selected, disposed = window
    session = value.session
    while session.render_next() is not None:
        session.release(completed=True)
    value.auto_advance = True
    value.through_book = whole_book
    value._prepare(True)
    drain(value, queue, predicate=lambda item: item.session is None)

    assert not value.auto_advance and not value.through_book and not value.pause_requested
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == len(value.source)
    _assert_idle_pacing_opens(value, monkeypatch)


def test_stop_releases_sequence_state_and_idle_reader_controls(window, monkeypatch):
    value, registry, broker, queue, messages, selected, disposed = window
    value.session.render_next()
    value.auto_advance = value.through_book = value.pause_requested = True
    value.stop()
    drain(value, queue, predicate=lambda item: item.session is None)

    assert not value.auto_advance and not value.through_book and not value.pause_requested
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == 0
    _assert_idle_pacing_opens(value, monkeypatch)


@pytest.mark.parametrize('failed', [False, True], ids=['empty-final-source', 'source-load-error'])
def test_unreadable_final_source_returns_to_idle_without_an_unstoppable_sequence(window, failed):
    value, registry, broker, queue, messages, selected, disposed = window
    settings = value.session.settings
    value.session.close()
    value.session = None
    value.auto_advance = value.through_book = value.pause_requested = True
    changed = []
    value.text = SimpleNamespace(ChangeValue=changed.append)
    def load(ordinal, cancelled):
        if failed:
            raise ValueError('Synthetic source cannot be opened.')
        return SimpleNamespace(raw_text='\r\n', location=None, ordinal=1, total=1)
    value.source_loader = load
    value._load_page(1, settings, True)
    drain(value, queue)

    assert value.session is None and value.future is None
    assert not value.auto_advance and not value.through_book and not value.pause_requested
    assert ('cannot be opened' if failed else 'no text to speak') in messages[-1]


@pytest.mark.parametrize('completion', ['before-control', 'during-native-command'])
def test_pause_at_natural_end_prepares_but_never_plays_next_utterance_until_resumed(window, completion):
    value, registry, broker, queue, messages, selected, disposed = window
    first = value.session.render_next()
    value.player.path = first.path
    def pause():
        value.player.state = 'completed'
        if completion == 'during-native-command':
            raise RuntimeError('The completed native stream no longer accepts commands.')
        return False
    value.player.pause = pause
    if completion == 'during-native-command':
        value.player.state = 'playing'
    value.playing = value.auto_advance = True
    value.pause()
    value.tick()
    drain(value, queue)

    following = value.session.current
    assert value.pause_requested and not value.playing and not value.player.calls
    assert value.session.cursor == first.selection.end
    assert following.selection.start >= first.selection.end
    assert 'paused' in messages[-1].lower()
    value.pause()
    drain(value, queue)
    assert not value.pause_requested and value.playing
    assert value.player.calls == [following.path]
    assert value.session.cursor == first.selection.end


def test_pause_during_completion_checkpoint_defers_next_playback(window):
    value, registry, broker, queue, messages, selected, disposed = window
    first = value.session.render_next()
    value.player.path = first.path
    value.playing = value.auto_advance = True
    entered, release = Event(), Event()
    checkpoint = value.session.checkpoint
    def held_checkpoint():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('Completion checkpoint was not released.')
        return checkpoint()
    value.session.checkpoint = held_checkpoint
    value.tick()
    try:
        assert entered.wait(5)
        value.pause()
    finally:
        release.set()
    drain(value, queue)

    assert value.pause_requested and not value.playing and not value.player.calls
    assert value.session.current is not None
    assert value.session.cursor == first.selection.end
    assert SpeechPositionStore(value.root).load(value.source)['cursor'] == first.selection.end


def test_native_pause_refusal_keeps_boundary_intent_and_completion_observer(window):
    value, registry, broker, queue, messages, selected, disposed = window
    first = value.session.render_next()
    value.player.path = first.path
    value.player.state = 'playing'
    value.playing = value.auto_advance = True
    # A native stream can close its command admission before it publishes its
    # final completed status; an actual device failure must also stay visible.
    value.pause()
    assert value.pause_requested and value.playing
    assert 'Pause refused' in messages[-1] and 'next utterance will wait' in messages[-1]
    value.player.state = 'completed'
    value.tick()
    drain(value, queue)

    assert value.pause_requested and not value.playing and not value.player.calls
    assert value.session.current is not None and value.session.cursor == first.selection.end


def test_pause_before_deferred_media_handoff_cannot_start_late_audio(window):
    value, registry, broker, queue, messages, selected, disposed = window
    callbacks = []
    def defer(begin, **kwargs):
        callbacks.append(begin)
        return SimpleNamespace(close=lambda: callbacks.clear())
    value.progress = SimpleNamespace(media_action=defer)
    excerpt = value.session.render_next()
    value.auto_advance = True
    value.play()
    drain(value, queue)
    assert len(callbacks) == 1 and not value.player.calls
    value.pause()
    callbacks[0]()

    assert value.pause_requested and not value.playing and not value.player.calls
    assert value.session._playback_reader is not None and excerpt.path.exists()
    value.pause()
    drain(value, queue)
    assert len(callbacks) == 1
    callbacks[0]()
    assert not value.pause_requested and value.playing and value.player.calls == [excerpt.path]


def test_native_resume_refusal_is_not_reported_as_success(window):
    value, registry, broker, queue, messages, selected, disposed = window
    value.session.render_next()
    value.session.pin_playback()
    value.playing = value.auto_advance = value.pause_requested = True
    value.player.state = 'paused'
    value.player.resume = lambda: False
    value.pause()

    assert value.pause_requested and value.playing
    assert 'resumed' not in messages[-1].lower()
    assert value.session.current is not None and value.session.cursor == 0

