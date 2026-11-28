"""Current live-reader handlers with genuine worker, PCM and source ownership.

Native controls/player progress are explicit observation boundaries here.
Installed wx/SAPI keyboard execution is qualified separately.
"""
from threading import Event
from time import monotonic
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.ui.live_reading import LiveReadingDialog, native_offset
from tests.ui.test_live_reading import NativeText, window, drain


class CursorText(NativeText):
    def __init__(self, source):
        super().__init__(source, 'utf16', '\r\n')
        self.selection = (0, 0)

    def GetInsertionPoint(self):
        return self.selection[1]

    def place(self, source, offset):
        point = native_offset(self, source, offset)
        self.selection = point, point


def field(value):
    return SimpleNamespace(GetValue=lambda: value)


@pytest.fixture
def navigation(window):
    view, registry, broker, queue, messages, selected, disposed = window
    view.session.close()
    view.session = None
    view.source = 'Prefix. Перший 😀 sentence. Druhá veta! Last suffix.'
    view.text = CursorText(view.source)
    view.registry = registry
    view.voice_rows = list(registry.voices(cancelled=lambda: False))
    view.voice = SimpleNamespace(GetSelection=lambda: 0)
    view.language, view.rate, view.pitch, view.volume = field('en'), field('0'), field('0'), field('.8')
    view.playback_speed, view.playback_pitch = field('1'), field('0')
    view.playback_volume, view.playback_pan = field('1'), field('0')
    view.playback_mib, view.playback_timeout = field('64'), field('120')
    view.sleep_seconds = field('0')
    view.modes = ['cursor']
    view.mode = SimpleNamespace(GetSelection=lambda: 0, SetSelection=lambda index: None)
    spoken, resumed = [], []
    synthesize = registry.synthesize
    def observed(text, output, **kwargs):
        spoken.append(text)
        return synthesize(text, output, **kwargs)
    registry.synthesize = observed
    play, stop = view.player.play, view.player.stop
    def playing(path, **kwargs):
        play(path, **kwargs)
        view.player.state = 'playing'
    def stopped():
        stop()
        view.player.state = 'stopped'
    def resume():
        resumed.append(True)
        view.player.state = 'playing'
    view.player.play, view.player.stop, view.player.resume = playing, stopped, resume
    try:
        yield view, registry, broker, queue, messages, selected, disposed, spoken, resumed
    finally:
        view.player.refuse_stop = False
        if view.native_alive and not view.closed:
            view.close()
            drain(view, queue, predicate=lambda item: item.closed)
        elif view._native_cleanup is not None:
            view._native_cleanup.close()
            assert view._native_cleanup.quiescent_event.wait(5)
        view.executor.shutdown(wait=True, cancel_futures=True)


def mark(view):
    first = view.source.index('Перший')
    last = view.source.index(' Last suffix.')
    view.text.place(view.source, first)
    view.mark_range('a')
    view.text.place(view.source, last)
    view.mark_range('b')
    assert (view.range_a, view.range_b) == (first, last)
    return first, last


def test_actual_mark_repeat_wrap_and_next_ordinary_read_keep_one_worker_player(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    first, last = mark(view)
    executor, player, source = view.executor, view.player, view.source
    view.read(repeat=True)
    drain(view, queue)
    session = view.session
    assert session.repeat and session.selection.start == first and session.selection.end == last
    first_path = session.current.path
    assert view.playing and first_path.exists() and session._playback_reader is not None
    for _ in range(2):
        view.player.state = 'completed'
        view.tick()
        drain(view, queue)
    assert session.navigation_status().pass_number == 2
    assert spoken == ['Перший 😀 sentence.', 'Druhá veta!', 'Перший 😀 sentence.']
    assert view.session is session and view.executor is executor and view.player is player
    assert not first_path.exists()
    assert all(first <= a < b <= last for a, b in selected)
    view.stop()
    drain(view, queue, predicate=lambda item: item.session is None)
    assert session.closed and not session.directory.exists() and not player.path
    assert not session.repeat and session.navigation_status().sleep_remaining is None
    assert view.source == source and broker.snapshot()['leases'] == []
    view.text.place(view.source, 0)
    view.read(play=False)
    drain(view, queue)
    assert view.session is not session and not view.session.repeat
    assert view.session.navigation_status().pass_number == 1
    assert view.executor is executor and view.player is player and not view.playing


def test_stale_source_markers_refuse_before_new_worker_or_audio_admission(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    mark(view)
    view.source = view.source.replace('Prefix', 'PREFIX')
    view.text = CursorText(view.source)
    view.read(repeat=True)
    assert view.session is None and view.future is None and not spoken and not view.player.calls
    assert 'Set A and B in this exact source' in messages[-1]
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('value', ['nan', 'inf', '-1', '86401'])
def test_invalid_sleep_is_refused_before_reading(navigation, value):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    view.sleep_seconds = field(value)
    view.read()
    assert view.session is None and view.future is None and not spoken
    assert not view.player.calls and 'sleep timer' in messages[-1]


def test_paused_sleep_stops_actual_current_utterance_and_preserves_completed_cursor(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    view.read()
    drain(view, queue)
    session, excerpt = view.session, view.session.current
    view.player.state = 'paused'
    view.sleep_seconds = field('.02')
    view.apply_sleep()
    Event().wait(.05)
    view.tick()
    drain(view, queue, predicate=lambda item: item.session is None)
    assert view.sleep_expired and session.cancel.is_set() and not session.repeat
    assert session.closed and session.cursor == 0
    assert not excerpt.path.exists() and not session.directory.exists() and view.player.path is None
    assert resumed == [] and len(spoken) == 1
    assert broker.snapshot()['leases'] == []


def test_timer_reaches_sleep_deadline_while_actual_synthesis_future_is_held(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    entered, release = Event(), Event()
    def hold():
        entered.set()
        if not release.wait(5):
            raise TimeoutError('Held real PCM was not released.')
    registry.hook = hold
    view.read()
    try:
        assert entered.wait(5)
        session, future = view.session, view.future
        view.sleep_seconds = field('.02')
        view.apply_sleep()
        Event().wait(.05)
        view.tick()
        assert view.sleep_expired and view.cleanup_pending and not future.done()
        assert session.directory.exists() and list(session.directory.glob('*.wav'))
        assert not view.player.calls
    finally:
        release.set()
    drain(view, queue, predicate=lambda item: item.session is None)
    assert session.closed and session.cursor == 0 and not session.directory.exists()
    assert broker.snapshot()['leases'] == [] and resumed == []


def test_paused_resume_reads_actual_current_original_before_reusing_owned_pcm(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    app = LibraryApp(view.root)
    workspace = app.create_workspace('Paused source proof')
    book = app.add_text(workspace, 'Actual paused text', view.source)
    desk = ReadingDesk(app, workspace, book['edition'])
    page = desk.page(1)
    view.location = page.location
    def load(ordinal, cancelled):
        desk.cancelled = cancelled
        return desk.page(ordinal)
    view.source_loader = load
    view.read()
    drain(view, queue)
    session, excerpt = view.session, view.session.current
    view.player.state = 'paused'
    original = app.assets.resolve(book['asset'])
    old = original.read_bytes()
    original.write_bytes(old.replace(b'Prefix', b'PREFIX', 1))
    view.pause()
    drain(view, queue)
    assert resumed == [] and session.current is excerpt and session.cursor == 0
    assert excerpt.path.exists() and session._playback_reader is not None
    assert any('digest' in str(message) or 'original' in str(message) for message in messages)
    view.close()
    drain(view, queue, predicate=lambda item: item.closed)
    assert not excerpt.path.exists() and broker.snapshot()['leases'] == []
    if hasattr(app, 'close_search'):
        assert app.close_search()


@pytest.mark.parametrize('boundary', ['worker-held', 'callback-queued'])
def test_native_death_retains_real_completed_result_without_using_dead_widgets(navigation, boundary):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    view.read(play=False)
    drain(view, queue)
    session = view.session
    excerpt = session.current
    session.release(completed=False)
    entered, release = Event(), Event()
    completions = []
    def work():
        result = session.render_next()
        entered.set()
        if boundary == 'worker-held' and not release.wait(5):
            raise TimeoutError('The actual returned result was not released.')
        return result
    view._work(work, completions.append)
    try:
        assert entered.wait(5)
        if boundary == 'callback-queued':
            deadline = monotonic() + 5
            while not queue:
                if monotonic() >= deadline:
                    raise AssertionError('The genuine completion did not queue.')
                Event().wait(.001)
        current = session.current
        assert current is not None and current.path.exists()
        skipped = []
        view._native_destroyed(SimpleNamespace(GetId=lambda: 9999, Skip=lambda: skipped.append('foreign')))
        assert view.native_alive and view._native_cleanup is None
        view._native_destroyed(SimpleNamespace(GetId=lambda: view._native_id,
                                               Skip=lambda: skipped.append('owned')))
        assert not view.native_alive and view.close_pending and view.destroyed
        assert session.cancel.is_set() and view._native_cleanup is not None
        if boundary == 'worker-held':
            assert not view._native_cleanup.quiescent and current.path.exists()
        assert skipped == ['foreign', 'owned']
    finally:
        release.set()
    assert view._native_cleanup.quiescent_event.wait(5)
    while queue:
        queue.popleft()()
    assert view.closed and view.player.closed and view.session is None and view.future is None
    assert completions == [] and not current.path.exists() and not session.directory.exists()
    assert broker.snapshot()['leases'] == []
    assert disposed.count('timer stopped') == 1


def test_failed_native_audio_close_retains_same_cleanup_owner_and_pcm_until_real_retry(navigation):
    view, registry, broker, queue, messages, selected, disposed, spoken, resumed = navigation
    view.read()
    drain(view, queue)
    session, path = view.session, view.session.current.path
    view.player.refuse_stop = True
    view._native_destroyed(SimpleNamespace(GetId=lambda: view._native_id, Skip=lambda: None))
    owner = view._native_cleanup
    assert owner is not None and not owner.close()
    assert not owner.quiescent and not view.closed and path.exists()
    view.player.refuse_stop = False
    owner.close()
    assert owner.quiescent_event.wait(5)
    assert view._native_cleanup is owner and view.closed and view.player.closed
    assert not path.exists() and not session.directory.exists()
    assert broker.snapshot()['leases'] == []
