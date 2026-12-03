"""Paced reader focus, timer, source authority and synchronous callback contracts.

Uses the production paced reader and ReaderAppearance binding with controlled
native widgets. It does not claim Windows keyboard or NVDA speech acceptance.
"""
from types import SimpleNamespace
import re

import pytest

from carr_library.ui import paced_reading as ui
from carr_library.ui import reader_appearance as appearance_ui
from tests.spelling._fixtures import Widget, Sizer


MATERIALS = (
    'Перша за́мок замо́к\r\nдруга ґанок число 42.',
    'English first\nsecond\tthird punctuation 42 final.',
    '😀 Україна\u00a0New York 2026 e\u0301 cuối 最後。',
    'a\r b\t c\n d\u2003 e f g h',
)


@pytest.fixture
def make_reader(tmp_path, monkeypatch):
    views = []
    def make(text=MATERIALS[2], *, mode=0, rate=240, group=1):
        focus = [None]
        clock = [0.0]
        class FocusWidget(Widget):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                if 'initial' in kwargs:
                    self.value = kwargs['initial']
            def SetFocus(self):
                self.native()
                assert self.IsEnabled(), 'Cannot focus a disabled peer.'
                focus[0] = self
            def HasFocus(self):
                self.native()
                return focus[0] is self
            def Enable(self, enabled=True):
                super().Enable(enabled)
                if not enabled and focus[0] is self:
                    focus[0] = None
            def SetEscapeId(self, value):
                self.native()
            def Destroy(self):
                if focus[0] is self:
                    focus[0] = None
                return super().Destroy()
        class Timer:
            def __init__(self, owner):
                self.owner, self.running, self.allowed = owner, False, True
                self.starts = self.stops = 0
            def Start(self, milliseconds):
                self.owner.native()
                assert milliseconds == 25
                self.starts += 1
                self.running = self.allowed
                return self.running
            def Stop(self):
                self.running = False
                self.stops += 1
        names = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VSCROLL', 'VERTICAL',
                 'HORIZONTAL', 'ALL', 'EXPAND', 'TE_READONLY', 'TE_MULTILINE',
                 'EVT_BUTTON', 'EVT_CLOSE', 'EVT_TEXT', 'EVT_SPINCTRL',
                 'EVT_SYS_COLOUR_CHANGED', 'EVT_WINDOW_DESTROY', 'EVT_CHOICE',
                 'EVT_TIMER', 'ID_CANCEL', 'ID_ANY')
        wx = SimpleNamespace(**{name: i + 10 for i, name in enumerate(names)})
        for name in ('Dialog', 'ScrolledWindow', 'TextCtrl', 'StaticText',
                     'SpinCtrl', 'Button', 'Choice'):
            setattr(wx, name, FocusWidget)
        wx.BoxSizer = wx.WrapSizer = Sizer
        wx.Timer = Timer
        tokens = list(re.finditer(r'\S+', text))
        selection = (tokens[1].start(), tokens[-2].end())
        owner = FocusWidget()
        state = SimpleNamespace(text=text, current=text, revoked=False, focus=focus,
            clock=clock, owner=owner, ranges=[], restores=0, on_highlight=None,
            on_restore=None, selection=selection)
        def guard():
            if state.revoked:
                raise ValueError('Source scope closed.')
        def highlight(start, end):
            state.ranges.append((start, end))
            if state.on_highlight:
                callback, state.on_highlight = state.on_highlight, None
                callback()
        def restore():
            state.restores += 1
            if state.on_restore:
                callback, state.on_restore = state.on_restore, None
                callback()
        monkeypatch.setattr(ui, 'monotonic', lambda: clock[0])
        # Exercise the actual binding's guard and event handling without loading
        # or changing a real user's appearance preferences.
        monkeypatch.setattr(appearance_ui, 'load_appearance', lambda root:
            appearance_ui.AppearanceSnapshot(appearance_ui.ReaderAppearancePreferences(), None))
        d = ui.create_paced_reader(owner, tmp_path, text, selection,
            current_text=lambda: state.current, highlight=highlight,
            restore_selection=restore, guard=guard, wx_module=wx)
        state.dialog = d
        d.range.SetSelection(mode)
        d.rate.SetValue(rate)
        d.group.SetValue(group)
        views.append(state)
        return state
    yield make
    for view in reversed(views):
        view.owner.destroyed = False
        view.dialog.dispose()
        if view.dialog:
            view.dialog.Destroy()
        if view.owner:
            view.owner.Destroy()


def expected_frames(v, mode, group):
    text = v.text
    first, last = (v.selection if mode == 0 else
                   (v.selection[0], len(text)) if mode == 1 else (0, len(text)))
    tokens = list(re.finditer(r'\S+', text[first:last]))
    return [(first + tokens[i].start(), first + tokens[min(i + group, len(tokens))-1].end())
            for i in range(0, len(tokens), group)]


def advance(v):
    v.clock[0] += 100
    v.dialog.on_tick()


def show_expected(v, span):
    assert v.ranges[-1] == span
    assert v.dialog.preview.GetValue() == v.text[slice(*span)]


@pytest.mark.parametrize('text', MATERIALS)
@pytest.mark.parametrize('mode', [0, 1, 2])
@pytest.mark.parametrize('group', [1, 3, 5])
@pytest.mark.parametrize('rate', [40, 1200])
@pytest.mark.parametrize('route', ['timed', 'manual'])
def test_exact_groups_focus_pause_and_restore_matrix(make_reader, text, mode, group, rate, route):
    v = make_reader(text, mode=mode, rate=rate, group=group)
    d = v.dialog
    spans = expected_frames(v, mode, group)
    assert v.focus[0] is d.buttons['start']
    if route == 'timed':
        d.on_start()
        assert v.focus[0] is d.buttons['pause'] and d.timer.running
        show_expected(v, spans[0])
        d.on_pause()
        assert v.focus[0] is d.buttons['start'] and not d.timer.running
        assert d.model.state == 'paused'
        d.on_start()
        assert v.focus[0] is d.buttons['pause']
        for span in spans[1:]:
            advance(v)
            show_expected(v, span)
        advance(v)
        assert d.model.state == 'complete' and not d.timer.running
        assert v.focus[0] is d.buttons['start']
        assert v.ranges == [spans[0], *spans]
    else:
        d.buttons['next'].SetFocus()
        for span in spans:
            d.on_step(1)
            show_expected(v, span)
            assert not d.timer.running and d.model.state == 'paused'
            assert v.focus[0] is d.buttons['next']
        for span in reversed(spans[:-1]):
            d.on_step(-1)
            show_expected(v, span)
    d.buttons['stop'].SetFocus()
    d.on_stop()
    assert v.focus[0] is d.buttons['start']
    assert d.model is None and not d.timer.running
    assert d.preview.GetValue() == 'Press Start or Next.'
    assert v.restores == 1 and v.current == text
    assert v.text.encode('utf-8') == text.encode('utf-8')


@pytest.mark.parametrize('text', MATERIALS)
@pytest.mark.parametrize('mode', [0, 1, 2])
@pytest.mark.parametrize('group', [1, 5])
def test_timer_start_refusal_keeps_exact_group_and_retry(make_reader, text, mode, group):
    v = make_reader(text, mode=mode, group=group)
    d = v.dialog
    d.timer.allowed = False
    d.on_start()
    assert d.model.state == 'paused' and not d.timer.running
    assert v.focus[0] is d.buttons['start'] and d.buttons['start'].IsEnabled()
    show_expected(v, expected_frames(v, mode, group)[0])
    assert 'timer could not start' in d.status.GetValue()
    d.timer.allowed = True
    d.on_start()
    assert d.model.state == 'playing' and d.timer.running
    show_expected(v, expected_frames(v, mode, group)[0])
    assert d.timer.starts == 2


def lose_authority(v, cause):
    if cause == 'text':
        v.current = 'Unrelated reader text.'
    elif cause == 'guard':
        v.revoked = True
    else:
        v.owner.destroyed = True


def restore_authority(v):
    v.current = v.text
    v.revoked = False
    v.owner.destroyed = False


def dispatch(v, action):
    d = v.dialog
    if action == 'next':
        d.on_step(1)
    elif action == 'previous':
        d.on_step(-1)
    elif action == 'settings':
        d.on_change()
    elif action == 'tick':
        advance(v)
    elif action == 'appearance':
        skipped = []
        d.appearance.on_colours(SimpleNamespace(Skip=lambda: skipped.append(True)))
        assert skipped == [True]
    else:
        getattr(d, 'on_' + action)()


def assert_invalid(v):
    d = v.dialog
    assert d.invalid and d.model is None and not d.timer.running
    assert d.preview.GetValue() == 'Reopen paced reading for the current source.'
    assert all(not button.IsEnabled() for key, button in d.buttons.items() if key != 'close')
    assert d.buttons['close'].IsEnabled()
    assert v.focus[0] is not None and v.focus[0].IsEnabled()


AUTHORITY_ROUTES = [(state, action) for state in ('playing', 'paused', 'complete')
    for action in ('start', 'pause', 'next', 'previous', 'stop', 'settings', 'appearance')]
AUTHORITY_ROUTES += [('playing', 'tick')]

@pytest.mark.parametrize('state,action', AUTHORITY_ROUTES)
@pytest.mark.parametrize('cause', ['text', 'guard', 'parent'])
def test_source_revocation_is_latched_across_actions(make_reader, state, action, cause):
    v = make_reader()
    d = v.dialog
    d.on_start()
    if state == 'paused':
        d.on_pause()
    elif state == 'complete':
        for _ in range(len(d.model.groups)):
            advance(v)
        assert d.model.state == 'complete'
    button = d.buttons.get(action)
    if button is not None and button.IsEnabled():
        button.SetFocus()
    elif action == 'settings':
        d.rate.SetFocus()
    elif action == 'appearance':
        d.preview.SetFocus()
    before = list(v.ranges)
    lose_authority(v, cause)
    dispatch(v, action)
    assert_invalid(v)
    assert v.ranges == before and v.restores == 0
    # A same-text reload or a recovered guard does not authorize stale offsets.
    restore_authority(v)
    d.on_start(); d.on_step(1); d.on_stop()
    assert_invalid(v)
    assert v.ranges == before and v.restores == 0
    d.on_close()
    assert not d.alive and v.restores == 0


@pytest.mark.parametrize('cause', ['text', 'guard', 'parent'])
@pytest.mark.parametrize('action', ['start', 'next', 'tick'])
def test_highlight_callback_revokes_before_preview_publication(make_reader, cause, action):
    v = make_reader()
    d = v.dialog
    if action == 'tick':
        d.on_start()
    v.on_highlight = lambda: lose_authority(v, cause)
    dispatch(v, action)
    assert_invalid(v)
    assert v.restores == 0


@pytest.mark.parametrize('action', ['start', 'tick'])
@pytest.mark.parametrize('nested', ['stop', 'pause', 'next', 'close'])
def test_highlight_callback_does_not_overwrite_newer_action(make_reader, action, nested):
    v = make_reader()
    d = v.dialog
    if action == 'tick':
        d.on_start()
    if nested == 'close':
        v.on_highlight = d.Destroy
    else:
        v.on_highlight = lambda: dispatch(v, nested)
    dispatch(v, action)
    assert not d.timer.running
    if nested == 'close':
        assert not d.alive and not d
    elif nested == 'stop':
        assert d.model is None and d.preview.GetValue() == 'Press Start or Next.'
    elif nested == 'pause':
        assert d.model.state == 'paused' and d.preview.GetValue() == d.model.current.text
    else:
        assert d.model.state == 'paused' and d.preview.GetValue() == d.model.current.text
        assert d.model.current.index == (1 if action == 'start' else 2)


@pytest.mark.parametrize('cause', ['text', 'guard', 'parent'])
@pytest.mark.parametrize('action', ['stop', 'settings'])
def test_restore_callback_revocation_cannot_report_success(make_reader, cause, action):
    v = make_reader()
    d = v.dialog
    d.on_start()
    v.on_restore = lambda: lose_authority(v, cause)
    dispatch(v, action)
    assert_invalid(v)
    assert 'restored' not in d.status.GetValue()
    restore_authority(v)
    d.on_close()
    assert v.restores == 1


@pytest.mark.parametrize('text', MATERIALS)
@pytest.mark.parametrize('rate', [40, 240, 1200])
@pytest.mark.parametrize('group', [1, 5])
def test_queued_duplicate_start_keeps_deadline_and_single_timer(make_reader, text, rate, group):
    v = make_reader(text, rate=rate, group=group)
    d = v.dialog
    d.on_start()
    deadline = d.model.deadline
    v.clock[0] += 0.01
    d.on_start()
    assert d.model.deadline == deadline and d.timer.starts == 1 and len(v.ranges) == 1


@pytest.mark.parametrize('text', MATERIALS)
@pytest.mark.parametrize('group', [1, 5])
def test_queued_pause_does_not_turn_completed_range_into_pause_status(make_reader, text, group):
    v = make_reader(text, group=group)
    d = v.dialog
    d.on_start()
    for _ in range(len(d.model.groups)):
        advance(v)
    assert d.model.state == 'complete'
    status = d.status.GetValue()
    d.on_pause()
    assert d.model.state == 'complete' and d.status.GetValue() == status


@pytest.mark.parametrize('focus_name', ['preview', 'status', 'rate', 'group', 'range'])
def test_appearance_and_transport_do_not_steal_unrelated_focus(make_reader, focus_name):
    v = make_reader()
    d = v.dialog
    d.on_start()
    control = getattr(d, focus_name)
    control.SetFocus()
    dispatch(v, 'appearance')
    advance(v)
    d.on_pause()
    assert v.focus[0] is control
    d.on_start()
    d.on_change()
    assert v.focus[0] is control


def test_reentrant_restore_closes_without_native_access_after_dispose(make_reader):
    v = make_reader()
    d = v.dialog
    d.on_start()
    v.on_restore = d.Destroy
    d.on_stop()
    assert not d.alive and not d.timer.running and not d
    d.on_start(); d.on_pause(); d.on_step(1); d.on_stop(); d.on_tick()
