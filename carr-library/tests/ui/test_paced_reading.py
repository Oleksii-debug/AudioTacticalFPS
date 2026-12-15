"""Actual pacing handlers, exact source ownership and timer cleanup."""
from types import SimpleNamespace

import pytest

from tests.ui.test_reader_appearance import view, Widget, Sizer
from carr_library.ui import paced_reading as ui


@pytest.fixture
def paced(view, monkeypatch, request):
    view.owner.ui_language = getattr(request, 'param', 'en')
    clock, focus = [0.0], [None]
    class FocusButton(Widget):
        def SetFocus(self):
            self.native()
            assert self.IsEnabled(), 'Focus moved to a disabled button.'
            focus[0] = self
        def HasFocus(self):
            self.native()
            return focus[0] is self
        def Enable(self, enabled=True):
            super().Enable(enabled)
            if not enabled and focus[0] is self:
                focus[0] = None
    view.wx.Button = FocusButton
    monkeypatch.setattr(ui, 'monotonic', lambda: clock[0])
    class Timer:
        def __init__(self, owner):
            self.owner, self.running, self.stops = owner, False, 0
            self.start_allowed = True
        def Start(self, milliseconds):
            self.owner.native()
            assert milliseconds == 25
            self.running = self.start_allowed
            return self.running
        def Stop(self):
            self.running = False
            self.stops += 1
    view.wx.Timer, view.wx.WrapSizer, view.wx.Choice = Timer, Sizer, Widget
    view.wx.EVT_CHOICE, view.wx.EVT_TIMER = 'choice', 'timer'
    source = '😀 first\r\nsecond  e\u0301 最後。'
    selection = (source.index('first'), len(source))
    initial = (2, 7)
    current, ranges, restored = [source], [], []
    revoked = [False]
    highlight_delay = [0.0]
    highlight_hook = [None]
    def guard():
        if revoked[0]:
            raise ValueError('Source scope closed.')
    def highlight(first, last):
        ranges.append((first, last))
        clock[0] += highlight_delay[0]
        if highlight_hook[0] is not None:
            callback, highlight_hook[0] = highlight_hook[0], None
            callback()
        view.control.selection = (first, last)
    def restore():
        restored.append(True)
        view.control.selection = initial
    dialog = ui.create_paced_reader(view.owner, view.state.root, source, selection,
        current_text=lambda: current[0], highlight=highlight, restore_selection=restore,
        guard=guard, wx_module=view.wx)
    result = SimpleNamespace(view=view, dialog=dialog, clock=clock, source=source,
        current=current, ranges=ranges, restored=restored, revoked=revoked, initial=initial,
        focus=focus, highlight_delay=highlight_delay, highlight_hook=highlight_hook)
    try:
        yield result
    finally:
        dialog.dispose()
        if dialog:
            dialog.Destroy()


def test_start_pause_delayed_tick_stop_and_close_preserve_original_text(paced):
    dialog = paced.dialog
    assert not dialog.timer.running and paced.ranges == []
    dialog.rate.SetValue(1200); dialog.group.SetValue(1)
    dialog.on_start()
    assert dialog.preview.GetValue() == 'first' and dialog.timer.running
    assert paced.source[paced.ranges[-1][0]:paced.ranges[-1][1]] == 'first'
    paced.clock[0] = 100
    dialog.on_tick()
    assert dialog.preview.GetValue() == 'second'
    dialog.on_pause()
    assert not dialog.timer.running and dialog.model.state == 'paused'
    dialog.on_step(1)
    assert dialog.preview.GetValue() == 'e\u0301'
    dialog.on_step(-1)
    assert dialog.preview.GetValue() == 'second'
    dialog.on_stop()
    assert dialog.model is None and not dialog.timer.running
    assert paced.view.control.selection == paced.initial
    assert paced.current == [paced.source]
    dialog.on_close()
    assert not dialog.alive and not dialog.timer.running


def test_changing_a_setting_invalidates_current_sequence_without_starting_again(paced):
    dialog = paced.dialog
    dialog.on_start()
    dialog.rate.SetValue(500)
    dialog.on_change()
    assert dialog.model is None and not dialog.timer.running
    assert 'Settings changed' in dialog.status.GetValue()
    assert paced.view.control.selection == paced.initial
    dialog.on_start()
    assert dialog.model.options.words_per_minute == 500
    assert dialog.preview.GetValue() == 'first'


@pytest.mark.parametrize('change', ['text', 'guard'])
def test_stale_source_stops_before_highlighting_or_restoring_an_unrelated_selection(paced, change):
    dialog = paced.dialog
    dialog.on_start()
    before = list(paced.ranges)
    if change == 'text':
        paced.current[0] = 'A newly selected unrelated source.'
    else:
        paced.revoked[0] = True
    paced.clock[0] = 100
    dialog.on_tick()
    assert paced.ranges == before and dialog.invalid and not dialog.timer.running
    assert not dialog.buttons['start'].IsEnabled()
    dialog.on_close()
    assert not paced.restored


def test_native_owner_destruction_stops_timer_before_late_callbacks(paced):
    dialog = paced.dialog
    dialog.on_start()
    dialog.on_destroy(SimpleNamespace(GetId=lambda: dialog._native_id, Skip=lambda: None))
    assert not dialog.alive and not dialog.timer.running
    before = list(paced.ranges)
    dialog.Destroy()
    paced.clock[0] = 100
    dialog.on_tick(); dialog.on_start(); dialog.on_pause(); dialog.on_step(1); dialog.on_stop()
    assert paced.ranges == before


def test_whole_range_is_an_explicit_selection_and_source_copy_stays_byte_exact(paced):
    dialog = paced.dialog
    dialog.range.SetSelection(2)
    dialog.group.SetValue(2)
    dialog.on_start()
    assert dialog.preview.GetValue() == '😀 first'
    paced.clock[0] = 100
    dialog.on_tick()
    assert dialog.preview.GetValue() == 'second  e\u0301'
    assert paced.current[0].encode('utf-8') == paced.source.encode('utf-8')



def test_start_pause_resume_moves_focus_before_disabling_focused_button(paced):
    dialog = paced.dialog
    assert paced.focus[0] is dialog.buttons['start']
    dialog.on_start()
    assert paced.focus[0] is dialog.buttons['pause'] and not dialog.buttons['start'].IsEnabled()
    dialog.on_pause()
    assert paced.focus[0] is dialog.buttons['start'] and not dialog.buttons['pause'].IsEnabled()
    dialog.on_start()
    assert paced.focus[0] is dialog.buttons['pause']


def test_completion_returns_focused_pause_to_start_without_skipping(paced):
    dialog = paced.dialog
    dialog.on_start()
    dialog.buttons['pause'].SetFocus()
    for value in (100, 200, 300, 400):
        paced.clock[0] = value
        dialog.on_tick()
    assert dialog.model.state == 'complete' and not dialog.timer.running
    assert paced.focus[0] is dialog.buttons['start']
    assert len(paced.ranges) == 4


def test_timer_start_failure_pauses_and_keeps_retry_reachable(paced):
    dialog = paced.dialog
    dialog.timer.start_allowed = False
    dialog.on_start()
    assert dialog.model.state == 'paused' and not dialog.timer.running
    assert 'timer could not start' in dialog.status.GetValue()
    assert paced.focus[0] is dialog.buttons['start'] and dialog.buttons['start'].IsEnabled()
    assert dialog.preview.GetValue() == 'first'
    dialog.timer.start_allowed = True
    dialog.on_start()
    assert dialog.timer.running and dialog.preview.GetValue() == 'first'


@pytest.mark.parametrize('action', ['stop', 'settings'])
def test_reset_clears_previous_group_and_restores_exact_selection(paced, action):
    dialog = paced.dialog
    dialog.on_start()
    assert dialog.preview.GetValue() == 'first'
    if action == 'stop':
        dialog.buttons['stop'].SetFocus()
        dialog.on_stop()
        assert paced.focus[0] is dialog.buttons['start']
    else:
        paced.focus[0] = dialog.rate
        dialog.on_change()
        assert paced.focus[0] is dialog.rate
    assert dialog.preview.GetValue() == 'Press Start or Next.'
    assert dialog.model is None and not dialog.timer.running
    assert paced.view.control.selection == paced.initial


@pytest.mark.parametrize('action', ['tick', 'stop'])
def test_revoked_scope_clears_stale_preview_and_keeps_close_reachable(paced, action):
    dialog = paced.dialog
    dialog.on_start()
    paced.revoked[0] = True
    if action == 'tick':
        dialog.buttons['pause'].SetFocus()
        paced.clock[0] = 100
        dialog.on_tick()
    else:
        dialog.buttons['stop'].SetFocus()
        dialog.on_stop()
    assert dialog.invalid and not dialog.timer.running
    assert dialog.preview.GetValue() == 'Reopen paced reading for the current source.'
    assert paced.focus[0] is dialog.buttons['close']
    assert not paced.restored


def test_preview_focus_is_not_stolen_on_pause_or_tick(paced):
    dialog = paced.dialog
    dialog.on_start()
    paced.focus[0] = dialog.preview
    paced.clock[0] = 100
    dialog.on_tick()
    dialog.on_pause()
    assert paced.focus[0] is dialog.preview


@pytest.mark.parametrize('paced', ['en', 'uk'], indirect=True)
def test_res13_paced_locale_preserves_canonical_choice_and_names(paced):
    uk = paced.view.owner.ui_language == 'uk'
    dialog = paced.dialog
    assert dialog.range.choices == (['Виділений текст', 'Від початкової позиції курсора',
        'Увесь поточний розділ тексту'] if uk else ['Selected text', 'From the initial cursor',
        'Whole current text section'])
    assert dialog.range.GetSelection() == 0
    assert dialog.range.GetName() == ('Діапазон джерела' if uk else 'Source range')
    assert dialog.rate.GetName() == ('Слів за хвилину' if uk else 'Words per minute')
    assert dialog.group.GetName() == ('Слів у групі' if uk else 'Words per group')
    assert dialog.buttons['start'].GetName() == ('Почати / продовжити' if uk else 'Start / resume')
    assert dialog.buttons['close'].GetName() == ('Закрити' if uk else 'Close')
    assert dialog.escape == paced.view.wx.ID_CANCEL
    assert paced.focus[0] is dialog.buttons['start']


@pytest.mark.parametrize('paced', ['en', 'uk'], indirect=True)
def test_res13_paced_locale_status_preserves_exact_unicode_and_focus(paced):
    uk = paced.view.owner.ui_language == 'uk'
    dialog = paced.dialog
    dialog.range.SetSelection(2)
    dialog.group.SetValue(2)
    dialog.on_start()
    assert dialog.preview.GetValue() == '😀 first'
    assert dialog.model.state == 'playing'
    assert dialog.status.GetValue() == ('Група 1 з 3; символи джерела 1–7. Відтворення.' if uk
        else 'Group 1 of 3; source characters 1–7. Playing.')
    assert paced.focus[0] is dialog.buttons['pause']
    dialog.on_pause()
    assert dialog.status.GetValue() == ('Призупинено на поточній точній групі джерела. Команда «Почати» продовжить звідси.' if uk
        else 'Paused at the current exact source group. Start resumes here.')
    assert paced.focus[0] is dialog.buttons['start']
    dialog.on_stop()
    assert dialog.preview.GetValue() == ('Натисніть «Почати» або «Далі».' if uk else 'Press Start or Next.')
    assert paced.view.control.selection == paced.initial
    assert paced.current == [paced.source]


@pytest.mark.parametrize('paced', ['en', 'uk'], indirect=True)
def test_res13_paced_locale_error_and_retry_keep_focus(paced):
    uk = paced.view.owner.ui_language == 'uk'
    dialog = paced.dialog
    dialog.timer.start_allowed = False
    dialog.on_start()
    assert dialog.status.GetValue() == ('Не вдалося запустити таймер. Натисніть «Почати», щоб повторити.' if uk
        else 'The pacing timer could not start. Press Start to retry.')
    assert paced.focus[0] is dialog.buttons['start']
    assert dialog.preview.GetValue() == 'first'
    dialog.report('RAW: user filename {original}.txt')
    assert dialog.status.GetValue() == 'RAW: user filename {original}.txt'


@pytest.mark.parametrize('paced', ['en', 'uk'], indirect=True)
def test_res13_paced_locale_stale_source_never_restores_unrelated_selection(paced):
    uk = paced.view.owner.ui_language == 'uk'
    dialog = paced.dialog
    dialog.on_start()
    paced.current[0] = 'Different source.'
    paced.clock[0] = 100
    dialog.on_tick()
    assert dialog.preview.GetValue() == ('Відкрийте темпове читання заново для поточного джерела.' if uk
        else 'Reopen paced reading for the current source.')
    assert dialog.status.GetValue() == ('Текст джерела змінився. Відкрийте темпове читання заново.' if uk
        else 'The source text changed. Reopen paced reading.')
    assert dialog.invalid and not dialog.timer.running
    assert paced.focus[0] is dialog.buttons['close']
    assert not paced.restored


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('text,selection,english,ukrainian', [
    ('', (0, 0), 'Choose a current text section of at most 200,000 characters.',
     'Виберіть поточний розділ тексту обсягом не більше 200 000 символів.'),
    ('bad\0text', (0, 1), 'Choose a current text section of at most 200,000 characters.',
     'Виберіть поточний розділ тексту обсягом не більше 200 000 символів.'),
    ('\ud800', (0, 1), 'Paced reading requires valid Unicode source text.',
     'Темпове читання потребує коректного тексту Unicode.'),
    ('valid', (0, 6), 'Paced reading requires the current exact reader selection.',
     'Темпове читання потребує точного поточного виділення читалки.'),
    ('valid', (False, 1), 'Paced reading requires the current exact reader selection.',
     'Темпове читання потребує точного поточного виділення читалки.'),
])
def test_res13_paced_preflight_localized_before_native_construction(language, text, selection,
                                                                    english, ukrainian):
    parent = SimpleNamespace(ui_language=language)
    def unexpected(*args):
        pytest.fail('Invalid input must not invoke a host callback or native control.')
    with pytest.raises(ValueError) as error:
        ui.create_paced_reader(parent, None, text, selection, current_text=unexpected,
            highlight=unexpected, restore_selection=unexpected, guard=unexpected, wx_module=object())
    assert str(error.value) == (ukrainian if language == 'uk' else english)


@pytest.mark.parametrize('paced', ['en', 'uk'], indirect=True)
@pytest.mark.parametrize('english,ukrainian', [
    ('The source reader is closing.', 'Читалка джерела закривається.'),
    ('The visible source changed. Reopen paced reading.',
     'Відображене джерело змінилося. Відкрийте темпове читання заново.'),
    ('The source changed. Reopen paced reading.',
     'Джерело змінилося. Відкрийте темпове читання заново.'),
    ('The source changed. The current selection was kept.',
     'Джерело змінилося. Поточне виділення збережено.'),
    ('The reading editor is closed.', 'Редактор читання закрито.'),
    ('The visible reading copy changed. Reopen paced reading.',
     'Відображена копія для читання змінилася. Відкрийте темпове читання заново.'),
    ('The source text changed. The current selection was kept.',
     'Текст джерела змінився. Поточне виділення збережено.'),
])
def test_res13_paced_host_callback_status_uses_interface_locale(paced, english, ukrainian):
    dialog = paced.dialog
    dialog.on_start()
    dialog.invalid = True
    dialog._error(ValueError(english))
    assert dialog.status.GetValue() == (ukrainian if paced.view.owner.ui_language == 'uk' else english)
    assert not dialog.timer.running and dialog.model is None
    assert paced.focus[0] is dialog.buttons['close'] and not paced.restored
    dialog.report('RAW: name {literal}.txt')
    assert dialog.status.GetValue() == 'RAW: name {literal}.txt'


@pytest.mark.parametrize('action', ['stop', 'replace', 'pause'])
def test_due_tick_does_not_advance_changed_pacing_owner(paced, monkeypatch, action):
    dialog = paced.dialog
    dialog.on_start()
    prior = dialog.model
    before = list(paced.ranges)
    original_check = dialog._check

    def change():
        monkeypatch.setattr(dialog, '_check', original_check)
        original_check()
        if action == 'stop':
            dialog.on_stop()
        elif action == 'replace':
            dialog.on_stop()
            dialog.on_start()
        else:
            dialog.on_pause()

    monkeypatch.setattr(dialog, '_check', change)
    paced.clock[0] = 100
    dialog.on_tick()
    if action == 'replace':
        assert dialog.model is not prior and dialog.model.current.index == 0
        assert paced.ranges == before + [before[0]]
        assert dialog.timer.running
    else:
        assert paced.ranges == before and not dialog.timer.running
        if action == 'stop':
            assert dialog.model is None
        else:
            assert dialog.model is prior and prior.state == 'paused'


@pytest.mark.parametrize('phase', ['start', 'tick'])
def test_slow_highlight_does_not_consume_visible_group_duration(paced, phase):
    dialog = paced.dialog
    dialog.rate.SetValue(60)
    if phase == 'tick':
        dialog.on_start()
        paced.clock[0] = 10
    paced.highlight_delay[0] = 4
    getattr(dialog, 'on_' + phase)()
    assert dialog.model.deadline == paced.clock[0] + 1
    current = dialog.model.current
    dialog.on_tick()
    assert dialog.model.current == current
    paced.clock[0] = dialog.model.deadline
    dialog.on_tick()
    assert dialog.model.current.index == current.index + 1


@pytest.mark.parametrize('action', ['stop', 'replace'])
def test_pacing_highlight_rechecks_model_after_initial_source_check(paced, monkeypatch, action):
    dialog = paced.dialog
    dialog.on_start()
    frame = dialog.model.current
    before = list(paced.ranges)
    original_check = dialog._check

    def change():
        monkeypatch.setattr(dialog, '_check', original_check)
        original_check()
        dialog.on_stop()
        if action == 'replace':
            dialog.on_start()

    monkeypatch.setattr(dialog, '_check', change)
    assert dialog._show(frame) is False
    assert paced.ranges == before + ([before[0]] if action == 'replace' else [])


@pytest.mark.parametrize('phase', ['start', 'tick'])
def test_nested_timer_during_highlight_cannot_skip_unpublished_group(paced, phase):
    dialog = paced.dialog
    dialog.rate.SetValue(60)
    if phase == 'tick':
        dialog.on_start()
        paced.clock[0] = 10
    before = len(paced.ranges)
    paced.highlight_delay[0] = 4
    paced.highlight_hook[0] = dialog.on_tick
    getattr(dialog, 'on_' + phase)()
    assert dialog.model.current.index == (0 if phase == 'start' else 1)
    assert len(paced.ranges) == before + 1
    assert dialog.preview.GetValue() == ('first' if phase == 'start' else 'second')
    assert dialog.model.deadline == paced.clock[0] + 1
    assert dialog._timed_display_depth == 0 and dialog.timer.running


@pytest.mark.parametrize('primary_kind', [None, 'modal', 'schedule'])
@pytest.mark.parametrize('dispose_fails', [False, True])
@pytest.mark.parametrize('destroy_fails', [False, True])
def test_paced_modal_cleanup_keeps_first_failure_and_attempts_both(
        monkeypatch, primary_kind, dispose_fails, destroy_fails):
    primary = RuntimeError('primary') if primary_kind else None
    disposal = OSError('dispose') if dispose_fails else None
    destruction = ValueError('destroy') if destroy_fails else None
    calls = []

    def act(label, error):
        calls.append(label)
        if error is not None:
            raise error

    dialog = SimpleNamespace(
        wx=SimpleNamespace(CallAfter=lambda *a: act(
            'schedule', primary if primary_kind == 'schedule' else None)),
        ShowModal=lambda: act('modal', primary if primary_kind == 'modal' else None),
        dispose=lambda: act('dispose', disposal),
        Destroy=lambda: act('destroy', destruction))
    monkeypatch.setattr(ui, 'create_paced_reader', lambda *a, **k: dialog)
    kwargs = {'on_ready': lambda _: None} if primary_kind == 'schedule' else {}
    expected = primary or disposal or destruction
    if expected is None:
        ui.show_paced_reader(None, None, 'Текст', (0, 5), **kwargs)
    else:
        with pytest.raises(type(expected)) as caught:
            ui.show_paced_reader(None, None, 'Текст', (0, 5), **kwargs)
        assert caught.value is expected
        if primary and disposal:
            assert any('disposal also failed' in n for n in caught.value.__notes__)
        if (primary or disposal) and destruction:
            assert any('destruction also failed' in n for n in caught.value.__notes__)
    assert calls[-2:] == ['dispose', 'destroy']


def test_paced_dispose_latches_retirement_and_attempts_every_resource(paced, monkeypatch):
    dialog = paced.dialog
    dialog.on_start()
    calls = []
    error = OSError('timer stop failed')

    def failed_timer():
        assert not dialog.alive
        calls.append('timer')
        raise error

    def failed_model():
        assert not dialog.alive
        calls.append('model')
        raise ValueError('model stop failed')

    def appearance_close():
        assert not dialog.alive
        calls.append('appearance')

    monkeypatch.setattr(dialog.timer, 'Stop', failed_timer)
    monkeypatch.setattr(dialog.model, 'stop', failed_model)
    monkeypatch.setattr(dialog.appearance, 'close', appearance_close)
    with pytest.raises(OSError) as caught:
        dialog.dispose()
    assert caught.value is error
    assert any('model stop also failed' in n for n in error.__notes__)
    assert calls == ['timer', 'model', 'appearance']
    dialog.dispose()
    assert calls == ['timer', 'model', 'appearance']


def test_paced_destroy_attempts_native_destruction_when_dispose_fails(paced, monkeypatch):
    dialog = paced.dialog
    error = OSError('timer stop failed')
    calls = []

    def fail():
        calls.append(True)
        raise error

    monkeypatch.setattr(dialog.timer, 'Stop', fail)
    with pytest.raises(OSError) as caught:
        dialog.Destroy()
    assert caught.value is error
    assert not dialog.alive and not dialog
    assert calls == [True]
    assert dialog.Destroy() is False
    assert calls == [True]


def test_paced_cleanup_same_exception_is_bounded():
    failure = RuntimeError('same exception')
    failure.add_note('original note')

    def fail():
        raise failure

    with pytest.raises(RuntimeError) as caught:
        ui._cleanup_paced_actions((('first', fail), ('second', fail)))
    assert caught.value is failure
    assert failure.__notes__ == [
        'original note', 'Paced reading second also failed (RuntimeError).']


@pytest.mark.parametrize('faults,reenter', [
    ((), False), (('stop',), False), (('dispose',), False),
    (('end',), False), (('stop', 'dispose', 'end'), False), ((), True),
])
def test_close_settles_all_owners_preserves_first_failure_and_allows_retry(
        paced, monkeypatch, faults, reenter):
    dialog = paced.dialog
    dialog.on_start()
    calls = []
    errors = {name: OSError(name) for name in faults}
    modal = [True]
    nested = [reenter]
    original_stop, original_dispose = dialog.on_stop, dialog.dispose

    def stop():
        calls.append('stop')
        if nested[0]:
            nested[0] = False
            dialog.on_close()
        if 'stop' in errors:
            raise errors['stop']
        original_stop()

    def dispose():
        if not dialog.alive:
            return original_dispose()
        calls.append('dispose')
        original_dispose()
        if 'dispose' in errors:
            raise errors['dispose']

    def end_modal(value):
        assert value == dialog.wx.ID_CANCEL
        calls.append('end')
        if 'end' in errors:
            raise errors['end']
        modal[0] = False

    # The shared nonmodal Widget double has no EndModal; install it only here.
    # Restore fault injection before the paced fixture's independent teardown.
    with monkeypatch.context() as patch:
        patch.setattr(dialog, 'on_stop', stop)
        patch.setattr(dialog, 'dispose', dispose)
        patch.setattr(dialog, 'IsModal', lambda: modal[0])
        patch.setattr(dialog, 'EndModal', end_modal, raising=False)
        if faults:
            with pytest.raises(OSError) as caught:
                dialog.on_close()
            assert caught.value is errors[faults[0]]
            if len(faults) > 1:
                assert len(caught.value.__notes__) == len(faults) - 1
        else:
            dialog.on_close()
        assert calls == ['stop', 'dispose', 'end']
        assert not dialog.alive and not dialog.timer.running
        assert modal[0] == ('end' in faults)
        assert paced.current == [paced.source]
        if 'stop' not in faults:
            assert paced.restored == [True]
        errors.clear()
        dialog.on_close()
        assert not modal[0]
        assert calls == ['stop', 'dispose', 'end'] + (['end'] if 'end' in faults else [])
