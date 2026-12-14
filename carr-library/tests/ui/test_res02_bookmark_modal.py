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


@pytest.mark.parametrize('point', ['status', 'enable', 'focus'])
@pytest.mark.parametrize('retirement', ['cancel', 'close'])
def test_retired_admission_never_submits_worker(point, retirement):
    dialog, calls, _, _, _ = reader([])
    submitted = []
    original_submit = dialog.executor.submit
    dialog.executor.submit = lambda work: (submitted.append(True), original_submit(work))[1]
    fired = False

    def retire():
        nonlocal fired
        if not fired:
            fired = True
            dialog.cancelled.set()
            if retirement == 'close':
                dialog.closed = True

    if point == 'status':
        original = dialog.status.ChangeValue
        dialog.status.ChangeValue = lambda value: (original(value), retire())
    elif point == 'enable':
        original = dialog.cancel.Enable
        dialog.cancel.Enable = lambda: (original(), retire())
    else:
        dialog.focus = 'button'
        original = dialog.cancel.SetFocus
        dialog.cancel.SetFocus = lambda: (original(), retire())

    dialog._run('Opening source location', lambda: calls.append('work'), lambda _: calls.append('done'))
    assert fired
    assert submitted == calls == []
    assert not dialog.busy
    if retirement == 'cancel':
        assert dialog.status.value == 'Reading operation cancelled.'
        assert not dialog.cancel.enabled and dialog.buttons[0].enabled
        dialog._run('Retry', lambda: calls.append('retry'), lambda _: calls.append('accepted'))
        assert calls == ['retry', 'accepted']


@pytest.mark.parametrize('retirement', ['cancel', 'close'])
def test_retired_completion_cannot_be_revived_by_control_reentry(retirement):
    dialog, calls, _, _, _ = reader([])
    original = dialog.buttons[0].Enable
    fired = False

    def enable():
        nonlocal fired
        original()
        if not fired:
            fired = True
            dialog.cancelled.set()
            if retirement == 'close':
                dialog.closed = True
            # A queued command must not clear the old cancellation and run
            # before the previous operation has settled its controls.
            dialog._run('Competing command', lambda: calls.append('competing'), lambda _: None)

    dialog.buttons[0].Enable = enable
    dialog._run('Opening source location', lambda: calls.append('work'), lambda _: calls.append('old result'))
    assert fired
    assert calls == ['work']
    assert not dialog.busy
    if retirement == 'cancel':
        assert dialog.status.value == 'Reading operation cancelled.'
        dialog._run('Retry', lambda: calls.append('retry'), lambda _: calls.append('accepted'))
        assert calls == ['work', 'retry', 'accepted']


def test_settlement_blocks_competing_command_but_allows_next_explicit_command():
    dialog, calls, _, _, _ = reader([])
    original = dialog.buttons[0].Enable
    fired = False

    def enable():
        nonlocal fired
        original()
        if not fired:
            fired = True
            dialog._run('Competing command', lambda: calls.append('competing'), lambda _: None)

    dialog.buttons[0].Enable = enable
    dialog._run('Opening source location', lambda: calls.append('work'), lambda _: calls.append('accepted'))
    assert calls == ['work', 'accepted']
    assert not dialog.busy and not dialog.cancel.enabled
    dialog._run('Next', lambda: calls.append('next'), lambda _: calls.append('accepted next'))
    assert calls == ['work', 'accepted', 'next', 'accepted next']


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind, printed, verified, expected_en, expected_uk', [
    ('logical_segment', None, False, 'Segment 7 (unpaginated)',
     'Сегмент 7 (без поділу на сторінки)'),
    ('physical_page', None, False, 'PDF page 7 (printed page unverified)',
     'Сторінка PDF 7 (друковану сторінку не перевірено)'),
    ('physical_page', 'ix', False, 'PDF page 7 (printed page unverified)',
     'Сторінка PDF 7 (друковану сторінку не перевірено)'),
    ('physical_page', 'ix {exact}', True, 'p. ix {exact} (PDF page 7)',
     'с. ix {exact} (сторінка PDF 7)'),
    ('physical_page', '\ufdd0', True, 'PDF page 7 (printed page unverified)',
     'Сторінка PDF 7 (друковану сторінку не перевірено)'),
])
def test_location_caption_preserves_printed_authority_and_reader_locale(
        language, kind, printed, verified, expected_en, expected_uk):
    from carr_library.citations.anchors import Locator
    from carr_library.ui.reading_desk import location_text

    locator = Locator.from_persisted(kind, 7, printed, verified)
    before = (locator.kind, locator.index, locator.printed, locator.verified, locator.display())
    page = SimpleNamespace(title='Exact {title}', author='Автор {name}',
                           ordinal=2, total=9, locator=locator,
                           status='Source text verified. Reading does not create or change a quotation.')
    result = location_text(page, SimpleNamespace(ui_language=language))
    expected = expected_uk if language == 'uk' else expected_en
    assert result.splitlines()[1].endswith(expected + '.')
    assert 'Exact {title}' in result and 'Автор {name}' in result
    assert (locator.kind, locator.index, locator.printed, locator.verified, locator.display()) == before
    if not locator.has_verified_printed_label and printed:
        assert printed not in result
