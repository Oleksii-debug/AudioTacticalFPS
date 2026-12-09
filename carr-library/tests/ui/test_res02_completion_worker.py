"""Real reader source validation and cursor publication behind the UI worker.

Uses real SQLite, retained originals, source sessions and executor threads with
the existing controllable player. It does not claim native device/NVDA use.
"""
from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.playback_processing import PlaybackControls
from carr_library.reader.live_speech import SpeechPositionStore, SpeechSelection
from carr_library.reader.reading_desk import ReadingDesk
from tests.ui.test_live_reading import window, drain


@pytest.fixture
def source_window(window):
    view, registry, broker, queue, messages, selected, disposed = window
    app = LibraryApp(view.root)
    workspace = app.create_workspace('Completed source authority')
    book = app.add_text(workspace, 'Synthetic source', view.source)
    assert book['state'] == 'complete'
    desk = ReadingDesk(app, workspace, book['edition'])
    page = desk.page(1)
    assert page.raw_text == view.source
    view.location = page.location

    def load(ordinal, cancelled):
        prior = desk.cancelled
        desk.cancelled = cancelled
        try:
            return desk.page(ordinal)
        finally:
            desk.cancelled = prior

    view.source_loader = load
    session = view.session
    session.location = page.location
    session.validate_source = view._source_guard
    session.checkpoint_source = lambda: view._source_guard(allow_stopped=True)
    return SimpleNamespace(view=view, session=session, app=app, workspace=workspace,
        book=book, desk=desk, page=page, registry=registry, broker=broker, queue=queue,
        messages=messages)


@pytest.mark.parametrize('change', ['archive', 'metadata', 'original'])
def test_source_changed_after_pin_never_advances_or_replaces_saved_cursor(source_window, change):
    state = source_window
    view, session = state.view, state.session
    excerpt = session.render_next()
    session.pin_playback()
    store = SpeechPositionStore(view.root)
    session.checkpoint()
    before = store.path.read_bytes()
    if change == 'archive':
        state.app.archive_workspace(state.workspace)
    elif change == 'metadata':
        state.app.update_metadata(state.workspace, state.book['edition'], title='New revision')
    else:
        state.app.assets.resolve(state.book['asset']).write_bytes(b'Changed source!')
    view.player.path, view.playing = excerpt.path, True
    view.tick()
    drain(view, state.queue)
    assert session.cursor == 0 and session.current is excerpt
    assert store.path.read_bytes() == before
    assert state.messages and not view.playing
    view.stop()
    drain(view, state.queue, predicate=lambda window: window.session is None)
    assert store.path.read_bytes() == before
    assert not excerpt.path.exists()
    assert state.broker.snapshot()['leases'] == []


def test_normal_completed_stop_revalidates_source_and_keeps_last_completed_cursor(source_window):
    state = source_window
    view, session = state.view, state.session
    excerpt = session.render_next()
    session.pin_playback()
    view.player.path, view.playing = excerpt.path, True
    view.tick()
    drain(view, state.queue, predicate=lambda window: window.session is None)
    saved = SpeechPositionStore(view.root).load(view.source, state.page.location)
    assert saved['cursor'] == excerpt.selection.end == 6
    assert view.cancelled.is_set() and session.cancel.is_set()
    assert not view.warning and session.closed
    assert not excerpt.path.exists()
    assert state.desk.validate(state.page.location) == state.page


def test_blocked_completion_validation_runs_off_ui_and_stop_retains_unfinished_cursor(source_window):
    state = source_window
    view, session = state.view, state.session
    excerpt = session.render_next()
    session.pin_playback()
    entered, finish = Event(), Event()
    threads = []
    original = view.source_loader

    def blocked(ordinal, cancelled):
        if not entered.is_set():
            threads.append(get_ident())
            entered.set()
            if not finish.wait(5):
                raise TimeoutError('Completion source validation barrier was not released.')
        return original(ordinal, cancelled)

    view.source_loader = blocked
    view.player.path, view.playing = excerpt.path, True
    try:
        view.tick()
        assert entered.wait(5)
        assert entered.is_set() and threads[0] != get_ident()
        assert view.future is not None and session.cursor == 0
        view.stop()
        assert view.cleanup_pending and view.cancelled.is_set() and session.cancel.is_set()
        assert excerpt.path.exists()
    finally:
        finish.set()
    drain(view, state.queue, predicate=lambda window: window.session is None)
    assert SpeechPositionStore(view.root).load(view.source, state.page.location)['cursor'] == 0
    assert session.closed and not excerpt.path.exists() and not view.warning
    assert state.broker.snapshot()['leases'] == []


def test_new_session_uses_same_source_validator_for_stopped_checkpoint(source_window):
    state = source_window
    view = state.view
    view.session.close()
    view.session = None
    view.registry = state.registry
    view._playback_settings = lambda: (PlaybackControls(), AudioBudget())
    view._automatic_settings = lambda settings: ()
    view._prepare = lambda play: None
    view._new_session(state.session.settings, SpeechSelection(0, len(view.source)), False)
    created = view.session
    try:
        view.cancelled.set()
        created.cancel.set()
        with pytest.raises(TimeoutError, match='cancelled'):
            created.validate_source()
        assert created.checkpoint()['cursor'] == 0
        state.app.archive_workspace(state.workspace)
        with pytest.raises(ValueError):
            created.checkpoint()
    finally:
        created.close()
