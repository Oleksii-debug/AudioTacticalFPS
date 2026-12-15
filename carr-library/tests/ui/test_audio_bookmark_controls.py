"""Ordinary bookmark actions use actual retained queues and current UI authority."""
from types import SimpleNamespace

import pytest

from carr_library.audio.playlist import PlaylistStore
from carr_library.ui.playback_queue import bookmark_frame
from carr_library.ui.studio_labels import studio_text
from tests.audio.test_managed_playback_queue import project
from tests.ui.test_managed_playback_queue import window, measured


class Prompt:
    def __init__(self, value, *, accepted=True, show=lambda: None):
        self.value, self.accepted, self.show = value, accepted, show
        self.names, self.destroyed = [], False

    def SetName(self, value):
        self.names.append(value)

    def GetChildren(self):
        return [self]

    def SetMaxLength(self, maximum):
        self.maximum = maximum

    def ShowModal(self):
        self.show()
        return int(self.accepted)

    def GetValue(self):
        return self.value

    def GetSelection(self):
        return self.value

    def Destroy(self):
        self.destroyed = True


def prompts(owner, responses):
    observed, dialogs = [], []
    owner.dialog = SimpleNamespace()
    owner.wx.ID_OK = 1
    owner.wx.TextCtrl = Prompt
    def create(parent, message, caption, *args, **kwargs):
        observed.append((message, caption, args, kwargs))
        dialog = responses.pop(0)
        dialogs.append(dialog)
        return dialog
    owner.wx.TextEntryDialog = owner.wx.SingleChoiceDialog = create
    return observed, dialogs


def settle(window):
    owner, _, _, drain, _ = window
    owner.executor.complete()
    drain()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_ordinary_add_defaults_measured_time_then_lists_and_deletes_after_restart(window, language):
    owner, queue, _, _, errors = window
    owner.parent = SimpleNamespace(ui_language=language)
    measured(window)
    owner.playlist_choice.SetSelection(1)
    before_sources = [path.read_bytes() for path in queue.store.paths(queue.review)]
    seen, dialogs = prompts(owner, [Prompt('Повернення'), Prompt('0,375')])
    queue.add_bookmark()
    assert owner.busy and not queue.review.state.bookmarks
    assert seen[1][3]['value'] == '0.5'  # Actual measured frame4000 at8000Hz.
    assert seen[0][1] == studio_text(language, 'Audio bookmark name')
    assert all(dialog.destroyed for dialog in dialogs)
    assert all(dialog.maximum == 256 for dialog in dialogs)
    assert all(dialog.names == [shown[1], shown[0]]
               for dialog, shown in zip(dialogs, seen))
    settle(window)
    bookmark = queue.review.state.bookmarks[0]
    assert (bookmark.label, bookmark.index, bookmark.frame) == ('Повернення', 1, 3000)
    assert queue.review.state.frame == 4000
    assert [path.read_bytes() for path in queue.store.paths(queue.review)] == before_sources

    other = PlaylistStore(queue.store.managed.library, queue.store.project_id)
    queue.store = other
    queue._apply(other.review(), install=True)
    seen, _ = prompts(owner, [Prompt(0)])
    queue.choose_bookmark(delete=True)
    assert 'Повернення' in seen[0][2][0][0] and '0.375000' in seen[0][2][0][0]
    assert queue.review.state.bookmarks == (bookmark,)
    settle(window)
    assert not errors and queue.review.state.bookmarks == () and other.review().state.bookmarks == ()


@pytest.mark.parametrize('change', ['project', 'source', 'queue'])
def test_add_rejects_replaced_authority_while_name_dialog_is_open(window, change):
    owner, queue, _, _, errors = window
    before = queue.store.path.read_bytes()
    def revoke():
        if change == 'project':
            owner.controller.project_path = owner.controller.project_path.with_name('other.json')
        elif change == 'source':
            path = queue.store.paths(queue.review)[0]
            with path.open('r+b') as stream:
                stream.seek(-2, 2)
                stream.write(b'\x11\x01')
        else:
            queue.store.checkpoint(queue.review)
    prompts(owner, [Prompt('Never saved', show=revoke)])
    queue.add_bookmark()
    assert errors and not owner.executor.pending
    if change == 'queue':
        assert not queue.store.review().state.bookmarks
    if change != 'queue':
        assert queue.store.path.read_bytes() == before


@pytest.mark.parametrize('change', [None, 'device', 'project', 'source', 'bookmark'])
def test_go_to_revalidates_exact_source_device_and_bookmark_after_worker(window, change):
    owner, queue, _, _, errors = window
    queue._apply(queue.store.add_bookmark(queue.review, label='Target', index=1, frame=2345))
    prompts(owner, [Prompt(0)])
    deferred = []
    owner._playback_action = lambda action, **kwargs: deferred.append((action, kwargs['retained']))
    queue.choose_bookmark()
    settle(window)
    assert len(deferred) == 1 and not owner.playback.native.plays and not errors
    action, pin = deferred.pop()
    assert not pin.closed
    if change == 'device':
        owner.playback_device.SetSelection(1)
    elif change == 'project':
        owner.controller.project_id = 'f' * 32
    elif change == 'source':
        # POSIX pins still require identity validation; Windows denies this write.
        path = queue.store.paths(queue.review)[1]
        try:
            with path.open('r+b') as stream:
                stream.seek(-2, 2)
                stream.write(b'\x23\x01')
        except PermissionError:
            pin.close()
            return
    elif change == 'bookmark':
        queue.store.delete_bookmark(queue.review, queue.review.state.bookmarks[0])
    try:
        if change:
            with pytest.raises((ValueError, InterruptedError)):
                action()
            assert not owner.playback.native.plays
        else:
            action()
            assert owner.playback.native.plays == [
                (queue.store.paths(queue.review)[1], 2345 / 8000, None)]
    finally:
        pin.close()


def test_end_bookmark_stays_stopped_without_inventing_measured_cursor(window):
    owner, queue, _, _, errors = window
    queue._apply(queue.store.add_bookmark(queue.review, label='End', index=1, frame=8000))
    prompts(owner, [Prompt(0)])
    queue.choose_bookmark()
    settle(window)
    assert not errors and not owner.playback.native.plays
    assert queue.cursor == (1, 8000, 'historical_cursor')
    assert owner.playlist_choice.GetSelection() == 1
    queue.save_now()
    assert queue.store.review().state.frame == 8000
    assert queue.store.review().state.accuracy == 'historical_cursor'


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-0.1', '1.0001', 'not a time'])
def test_invalid_time_is_never_an_audio_frame(value):
    with pytest.raises(ValueError):
        bookmark_frame(value, SimpleNamespace(frames=8000, sample_rate=8000))


def test_decimal_time_uses_sample_frames_and_captions_are_available_in_both_languages():
    assert bookmark_frame('0,0001875', SimpleNamespace(frames=8000, sample_rate=8000)) == 2
    for caption in ('Add audio bookmark...', 'Go to audio bookmark...', 'Delete audio bookmark...',
                    'Audio bookmark saved.', 'Audio bookmark deleted.', 'Audio bookmarks'):
        assert studio_text('en', caption) == caption
        assert studio_text('uk', caption) != caption


def test_native_text_dialog_cleanup_covers_configuration_failure(window):
    owner, queue, *_ = window

    class BrokenPrompt(Prompt):
        def SetMaxLength(self, maximum):
            raise RuntimeError('Native text setup failed')

    dialog = BrokenPrompt('')
    prompts(owner, [dialog])
    with pytest.raises(RuntimeError, match='Native text setup failed'):
        queue._bookmark_text('Audio bookmark name', 'Name this audio bookmark.', '')
    assert dialog.destroyed


def _bookmark_command(queue, command):
    if command == 'add':
        queue.add_bookmark()
    else:
        queue.choose_bookmark(delete=command == 'delete')


@pytest.mark.parametrize('outer', ['add', 'go', 'delete'])
@pytest.mark.parametrize('inner', ['add', 'go', 'delete'])
def test_nested_bookmark_request_keeps_outer_modal_and_autosave_exclusive(window, monkeypatch, outer, inner):
    owner, queue, _, _, errors = window
    queue._apply(queue.store.add_bookmark(queue.review, label='Existing', index=0, frame=100))
    before = queue.store.path.read_bytes()
    source_bytes = tuple(path.read_bytes() for path in queue.store.paths(queue.review))
    nested, autosaves, observed_open = [], [], []

    def reenter():
        def create(*args, **kwargs):
            nested.append(args)
            return Prompt(0, accepted=False)
        with monkeypatch.context() as m:
            m.setattr(owner.wx, 'TextEntryDialog', create)
            m.setattr(owner.wx, 'SingleChoiceDialog', create)
            m.setattr(queue, '_save', lambda *args, **kwargs: autosaves.append(kwargs))
            _bookmark_command(queue, inner)
            observed_open.append(queue._bookmark_dialog_open)
            queue.cursor = (0, 200, 'historical_cursor')
            queue.autosave()

    first = Prompt(0, accepted=False, show=reenter)
    prompts(owner, [first])
    _bookmark_command(queue, outer)
    assert first.destroyed and not queue._bookmark_dialog_open
    assert nested == [] and observed_open == [True] and autosaves == []
    assert not errors and not owner.executor.pending and queue.store.path.read_bytes() == before

    prompts(owner, [Prompt('After cancel'), Prompt('0.25')])
    queue.add_bookmark()
    settle(window)
    reopened = PlaylistStore(queue.store.managed.library, queue.store.project_id)
    state = reopened.review().state
    assert [(row.label, row.index, row.frame) for row in state.bookmarks] == [
        ('Existing', 0, 100), ('After cancel', 0, 2000)]
    assert tuple(path.read_bytes() for path in reopened.paths(reopened.review())) == source_bytes
    assert not errors


@pytest.mark.parametrize('command', ['add', 'go', 'delete'])
def test_pending_close_does_not_open_bookmark_dialog(window, command):
    owner, queue, _, _, errors = window
    queue._apply(queue.store.add_bookmark(queue.review, label='Existing', index=0, frame=100))
    before = queue.store.path.read_bytes()
    owner.close_pending = True
    seen, _ = prompts(owner, [Prompt(0, accepted=False)])
    _bookmark_command(queue, command)
    assert seen == [] and not getattr(queue, '_bookmark_dialog_open', False)
    assert not errors and not owner.executor.pending and queue.store.path.read_bytes() == before


def test_choice_setup_failure_destroys_native_dialog_and_allows_next_request(window):
    owner, queue, _, _, errors = window
    queue._apply(queue.store.add_bookmark(queue.review, label='Existing', index=0, frame=100))
    before = queue.store.path.read_bytes()

    class BrokenPrompt(Prompt):
        def SetName(self, value):
            raise RuntimeError('Native bookmark choice setup failed')

    broken = BrokenPrompt(0)
    prompts(owner, [broken])
    queue.choose_bookmark(delete=True)
    assert broken.destroyed and not queue._bookmark_dialog_open
    assert len(errors) == 1 and 'Native bookmark choice setup failed' in str(errors[0])
    assert not owner.executor.pending and queue.store.path.read_bytes() == before
    errors.clear()
    prompts(owner, [Prompt(0)])
    queue.choose_bookmark(delete=True)
    settle(window)
    reopened = PlaylistStore(queue.store.managed.library, queue.store.project_id)
    assert not errors and not reopened.review().state.bookmarks
