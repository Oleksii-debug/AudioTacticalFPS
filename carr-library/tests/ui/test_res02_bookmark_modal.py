"""Exercise the production bookmark flow with synchronous UI/worker doubles."""
from concurrent.futures import Future
from types import SimpleNamespace
import threading

import pytest

from carr_library.ui.reading_desk import ReadingDialog


class Control:
    def __init__(self, owner, name):
        self.owner, self.name = owner, name
        self.value = ''
        self.enabled = True

    def ChangeValue(self, value):
        self.value = value

    def SetFocus(self):
        assert not self.owner.closed, 'must not focus a closed reader'
        self.owner.focus = self.name

    def HasFocus(self):
        return self.owner.focus == self.name

    def Enable(self):
        self.enabled = True

    def Disable(self):
        self.enabled = False


class ImmediateExecutor:
    def submit(self, work):
        future = Future()
        try:
            future.set_result(work())
        except Exception as exc:
            future.set_exception(exc)
        return future


def reader(responses, *, close_at=None, stale_at=None, cancel_at=None, empty=False):
    dialog = ReadingDialog.__new__(ReadingDialog)
    dialog.closed = dialog.busy = False
    dialog.cancelled = threading.Event()
    dialog.focus = 'initial'
    dialog.status = Control(dialog, 'status')
    dialog.text = Control(dialog, 'text')
    dialog.cancel = Control(dialog, 'cancel')
    dialog.buttons = [Control(dialog, 'button')]
    dialog.dialog = object()
    dialog.executor = ImmediateExecutor()
    item = SimpleNamespace(label='One', location=SimpleNamespace(kind='page', index=1, revision='a'*64))
    calls = []
    prompts = []
    destroyed = []
    stale = False
    responses = iter(responses)

    def check():
        if stale:
            raise RuntimeError('Library scope changed.')
        if dialog.cancelled.is_set():
            raise TimeoutError('Reading operation cancelled.')

    def respond(name):
        nonlocal stale
        prompts.append(name)
        value = next(responses)
        if len(prompts) == close_at:
            dialog.closed = True
            dialog.cancelled.set()
        if len(prompts) == stale_at:
            stale = True
        if len(prompts) == cancel_at:
            dialog.cancelled.set()
        return value

    dialog.controller = SimpleNamespace(
        check=check, bookmarks=lambda: [] if empty else [item],
        open_bookmark=lambda x: calls.append(('open', x)),
        rename_bookmark=lambda x, label: calls.append(('rename', x, label)),
        delete_bookmark=lambda x: calls.append(('delete', x)))
    dialog._page = lambda _: dialog.text.SetFocus()
    dialog.dialogs = SimpleNamespace(
        choose=lambda _, title, *_args: respond(title),
        text=lambda _, title, *_args: respond(title))
    dialog.wx = SimpleNamespace(
        CallAfter=lambda callback: callback(), YES_NO=1, NO_DEFAULT=2, ICON_QUESTION=4, ID_YES=1,
        MessageDialog=lambda *_args: SimpleNamespace(
            ShowModal=lambda: respond('Delete bookmark'), Destroy=lambda: destroyed.append(True)))
    return dialog, calls, prompts, destroyed, item


@pytest.mark.parametrize('responses', [[None], [0, None], [0, 1, None], [0, 2, 0]])
def test_cancelled_modal_restores_status_and_source_focus(responses):
    dialog, calls, prompts, destroyed, _ = reader(responses)
    dialog.manage_bookmarks()
    assert calls == []
    assert len(prompts) == len(responses)
    assert dialog.status.value == 'Bookmark management cancelled. No bookmark action was performed.'
    assert dialog.focus == 'text'
    assert not dialog.busy and not dialog.cancel.enabled and dialog.buttons[0].enabled
    assert bool(destroyed) == (responses[:2] == [0, 2])


@pytest.mark.parametrize('responses', [[0], [0, 1], [0, 1, 'New'], [0, 2, 1]])
def test_closed_reader_never_opens_next_modal_or_runs_action(responses):
    dialog, calls, prompts, destroyed, _ = reader(responses, close_at=len(responses))
    dialog.manage_bookmarks()
    assert calls == []
    assert len(prompts) == len(responses)
    assert dialog.focus == 'initial'
    assert bool(destroyed) == (responses[:2] == [0, 2])


@pytest.mark.parametrize('responses', [[0], [0, 1], [0, 1, 'New'], [0, 2, 1]])
@pytest.mark.parametrize('invalidated,expected', [('stale_at', 'Library scope changed.'),
                                                 ('cancel_at', 'Reading operation cancelled.')])
def test_invalidated_reader_never_opens_next_modal_or_runs_action(responses, invalidated, expected):
    dialog, calls, prompts, destroyed, _ = reader(responses, **{invalidated: len(responses)})
    dialog.manage_bookmarks()
    assert calls == []
    assert len(prompts) == len(responses)
    assert dialog.status.value == expected
    assert dialog.focus == 'status'
    assert bool(destroyed) == (responses[:2] == [0, 2])


@pytest.mark.parametrize('responses,action,tail', [([0, 0], 'open', ()),
                                                   ([0, 1, 'New'], 'rename', ('New',)),
                                                   ([0, 2, 1], 'delete', ())])
def test_successful_action_still_runs_once(responses, action, tail):
    dialog, calls, prompts, destroyed, item = reader(responses)
    dialog.manage_bookmarks()
    assert calls == [(action, item, *tail)]
    assert len(prompts) == len(responses)
    assert not dialog.busy and not dialog.cancel.enabled
    assert bool(destroyed) == (action == 'delete')
    assert dialog.focus == ('text' if action == 'open' else 'status')


def test_empty_bookmark_list_keeps_existing_guidance():
    dialog, calls, prompts, destroyed, _ = reader([], empty=True)
    dialog.manage_bookmarks()
    assert calls == prompts == destroyed == []
    assert 'no page bookmarks yet' in dialog.status.value
    assert dialog.focus == 'status'
