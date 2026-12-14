"""Exercise the actual native-dialog handlers with deterministic queued events."""
from datetime import datetime, timezone
import sys
from types import SimpleNamespace

import pytest

from carr_library.ui import assistant_schedule as schedule


@pytest.fixture
def native(monkeypatch):
    env = SimpleNamespace(script=None, errors=[])

    class Control:
        def __init__(self, parent, *, label='', value='', choices=(), **kwargs):
            self.name = self.label = label
            self.value, self.choices = value, choices
            self.enabled, self.selection, self.focused = True, -1, False
            self.bindings = {}
            parent.controls.append(self)

        def SetName(self, value): self.name = value
        def SetFocus(self): self.focused = True
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def SetSelection(self, value): self.selection = value
        def GetSelection(self): return self.selection
        def Enable(self, value=True): self.enabled = value
        def Disable(self): self.enabled = False
        def Bind(self, event, callback): self.bindings[event] = callback
        def emit(self, event='button'): self.bindings[event](None)

    class Dialog:
        def __init__(self, parent, *, title, **kwargs):
            self.controls, self.ends, self.title = [], [], title
            self.destroyed, self.escape = False, None
            env.dialog = self
        def SetName(self, name): self.name = name
        def SetSizer(self, layout): pass
        def SetEscapeId(self, code): self.escape = code
        def EndModal(self, code): self.ends.append(code)
        def ShowModal(self):
            env.script(self)
            return self.ends[-1] if self.ends else 0
        def Destroy(self): self.destroyed = True
        def find(self, name): return next(c for c in reversed(self.controls) if c.name == name)

    class Sizer:
        def __init__(self, *args): pass
        def Add(self, *args): pass

    wx = SimpleNamespace(Dialog=Dialog, BoxSizer=Sizer, StaticText=Control,
        TextCtrl=Control, Button=Control, ListBox=Control, EVT_BUTTON='button',
        EVT_LISTBOX='list', ID_OK=1, ID_CANCEL=0, OK=1, ICON_ERROR=2,
        DEFAULT_DIALOG_STYLE=0, RESIZE_BORDER=0, VERTICAL=0, HORIZONTAL=0,
        ALL=0, EXPAND=0, TE_MULTILINE=0, TE_READONLY=0, LB_SINGLE=0,
        MessageBox=lambda message, title, *args: env.errors.append((message, title)))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    env.parent = lambda lang: SimpleNamespace(GetParent=lambda: SimpleNamespace(ui_language=lang))
    return env


def row(identity, *, state='pending', binding=True, plan=None):
    view = SimpleNamespace(id=identity, state=state, job_status='queued',
        due='2026-12-03T07:00:00+00:00', expires='2026-12-03T08:00:00+00:00',
        plan_sha256='a'*64, schedule_sha256=identity*64, message='Raw journal message',
        local_binding_valid=binding)
    return view, {'text': 'Український текст & English'} if plan is None else plan


def schedule_controls(dialog):
    return (dialog.find('Saved concrete schedules'),
            dialog.find('Exact scheduled plan and permission scope'),
            dialog.find('Arm selected for this window'), dialog.find('Disable saved time'),
            dialog.find('Close review'))


@pytest.mark.parametrize('action_index, action', [(2, 'arm'), (3, 'disable')])
def test_queued_action_cannot_select_an_unreviewed_row(native, action_index, action):
    def script(dialog):
        controls = schedule_controls(dialog)
        choices, detail = controls[:2]
        choices.SetSelection(1)  # Deliberately omit the pending list event.
        controls[action_index].emit()
        assert dialog.ends == []
        assert 'Job: b' in detail.value
        controls[action_index].emit()
    native.script = script
    assert schedule.choose_schedule(native.parent('en'), [row('a'), row('b')]) == (action, 'b', 'b'*64)
    assert native.dialog.destroyed


@pytest.mark.parametrize('index', [-1, 2])
def test_invalid_selection_rejects_queued_action(native, index):
    def script(dialog):
        choices, detail, arm, disable, close = schedule_controls(dialog)
        choices.SetSelection(index)
        arm.emit()
        assert not arm.enabled and not disable.enabled and dialog.ends == []
        assert 'Choose a saved' in detail.value
        close.emit()
    native.script = script
    assert schedule.choose_schedule(native.parent('en'), [row('a'), row('b')]) is None


@pytest.mark.parametrize('bad_plan', [{'x': 'x'*(schedule.MAX_REVIEW_CHARACTERS+1)}, {'x': float('nan')}])
def test_failed_review_does_not_authorize_disable_or_arm(native, bad_plan):
    def script(dialog):
        choices, detail, arm, disable, close = schedule_controls(dialog)
        choices.SetSelection(1)
        disable.emit()
        assert dialog.ends == [] and not arm.enabled and not disable.enabled
        arm.emit()
        assert dialog.ends == []
        close.emit()
    native.script = script
    assert schedule.choose_schedule(native.parent('en'), [row('a'), row('b', plan=bad_plan)]) is None


@pytest.mark.parametrize('state,binding', [('disabled', True), ('pending', False)])
def test_arm_policy_does_not_block_explicit_disable(native, state, binding):
    def script(dialog):
        _, _, arm, disable, _ = schedule_controls(dialog)
        assert not arm.enabled and disable.enabled
        arm.emit()
        assert dialog.ends == []
        disable.emit()
    native.script = script
    assert schedule.choose_schedule(native.parent('en'), [row('a', state=state, binding=binding)]) == ('disable', 'a', 'a'*64)


@pytest.mark.parametrize('first', ['arm', 'close'])
def test_schedule_settles_only_once(native, first):
    def script(dialog):
        choices, _, arm, disable, close = schedule_controls(dialog)
        (arm if first == 'arm' else close).emit()
        choices.SetSelection(1)
        choices.emit('list')
        disable.emit()
        close.emit()
        assert len(dialog.ends) == 1
    native.script = script
    expected = ('arm', 'a', 'a'*64) if first == 'arm' else None
    assert schedule.choose_schedule(native.parent('en'), [row('a'), row('b')]) == expected


def test_uk_schedule_preserves_plan_and_hash_and_focus(native):
    def script(dialog):
        choices = dialog.find('Збережені конкретні розклади')
        detail = dialog.find('Точний запланований план і область дозволів')
        assert choices.focused and 'запуск дозволено в цьому вікні' in choices.choices[0]
        assert 'Український текст & English' in detail.value
        assert 'Raw journal message' in detail.value and 'a'*64 in detail.value
        dialog.find('Дозволити запуск вибраного в цьому вікні').emit()
    native.script = script
    assert schedule.choose_schedule(native.parent('uk'), [row('a')], armed=('a',)) == ('arm', 'a', 'a'*64)
    assert native.dialog.escape == 0 and native.dialog.destroyed


def test_uk_empty_schedule_error(native):
    with pytest.raises(ValueError, match='Локальних розкладів не збережено'):
        schedule.choose_schedule(native.parent('uk'), [])


@pytest.mark.parametrize('field,value,expected', [
    ('Час початку в UTC із Z або +00:00', 'invalid', 'Введіть коректний час'),
    ('Допустиме вікно запуску в секундах; від 1 до 86400', '0', 'Виберіть допустиме вікно'),
    ('Допустиме вікно запуску в секундах; від 1 до 86400', '86401', 'Виберіть допустиме вікно'),
])
def test_uk_time_validation(native, field, value, expected):
    def script(dialog):
        assert dialog.find('Точний переглянутий план і область дозволів').focused
        dialog.find(field).value = value
        dialog.find('Зберегти лише час').emit()
        assert dialog.ends == [] and expected in native.errors[-1][0]
        assert native.errors[-1][1] == 'Перевірте час розкладу'
        dialog.find('Скасувати').emit()
    native.script = script
    assert schedule.choose_time(native.parent('uk'), {'text': 'unchanged'}, 'a'*64) is None


@pytest.mark.parametrize('lang,labels', [('en', ('Start time in UTC with Z or +00:00', 'Start-window allowance in seconds; 1 to 86400', 'Save time only', 'Cancel')), ('uk', ('Час початку в UTC із Z або +00:00', 'Допустиме вікно запуску в секундах; від 1 до 86400', 'Зберегти лише час', 'Скасувати'))])
def test_time_confirmation_is_exact_and_single_settlement(native, lang, labels):
    def script(dialog):
        due, late, save, cancel = (dialog.find(label) for label in labels)
        due.value, late.value = '2026-12-03T07:00:00Z', '86400'
        save.emit()
        due.value, late.value = '2026-12-03T08:00:00Z', '1'
        save.emit()
        cancel.emit()
        assert len(dialog.ends) == 1
    native.script = script
    assert schedule.choose_time(native.parent(lang), {'text': 'unchanged'}, 'a'*64) == (datetime(2026, 12, 3, 7, tzinfo=timezone.utc), 86400)


@pytest.mark.parametrize('route', ['time', 'schedule'])
@pytest.mark.parametrize('boundary', ['SetName', 'SetSizer', 'SetEscapeId'])
def test_partial_schedule_dialog_is_destroyed_and_can_reopen(native, monkeypatch, route, boundary):
    selected = row('a')
    view, plan = selected
    before_view, before_plan = vars(view).copy(), plan.copy()
    parent = native.parent('uk')
    wx = sys.modules['wx']
    choose = (lambda: schedule.choose_time(parent, plan, view.plan_sha256)) if route == 'time' else (
        lambda: schedule.choose_schedule(parent, [selected]))

    def fail(*args):
        raise RuntimeError('synthetic dialog construction failure')

    with monkeypatch.context() as patch:
        patch.setattr(wx.Dialog, boundary, fail)
        native.script = lambda dialog: pytest.fail('A partially constructed dialog must not open')
        with pytest.raises(RuntimeError, match='synthetic dialog construction failure'):
            choose()
        failed = native.dialog
        assert failed.destroyed and failed.ends == []
    assert vars(view) == before_view and plan == before_plan

    def retry(dialog):
        assert dialog is not failed
        if route == 'time':
            assert plan['text'] in dialog.find('Точний переглянутий план і область дозволів').value
            dialog.find('Час початку в UTC із Z або +00:00').value = '2026-12-03T07:00:00Z'
            dialog.find('Допустиме вікно запуску в секундах; від 1 до 86400').value = '60'
            dialog.find('Зберегти лише час').emit()
        else:
            detail = dialog.find('Точний запланований план і область дозволів')
            assert view.plan_sha256 in detail.value and view.schedule_sha256 in detail.value
            assert plan['text'] in detail.value
            dialog.find('Дозволити запуск вибраного в цьому вікні').emit()
    native.script = retry
    expected = (datetime(2026, 12, 3, 7, tzinfo=timezone.utc), 60) if route == 'time' else (
        'arm', view.id, view.schedule_sha256)
    assert choose() == expected
    assert native.dialog.destroyed and vars(view) == before_view and plan == before_plan


def test_uk_reopened_schedule_displays_localized_restored_state(native):
    selected = row('a', state='attention')
    view, plan = selected
    view.job_status = 'paused'
    view.message = 'This schedule was restored or moved. Review and submit a new plan in the current library.'
    before_view, before_plan = vars(view).copy(), plan.copy()
    opened = []

    def script(dialog):
        choices = dialog.find('Збережені конкретні розклади')
        detail = dialog.find('Точний запланований план і область дозволів')
        assert 'потребує уваги' in choices.choices[0]
        assert 'Стан: потребує уваги; журнал: призупинено' in detail.value
        assert 'Цей розклад відновлено або перенесено.' in detail.value
        assert view.plan_sha256 in detail.value and view.schedule_sha256 in detail.value
        assert plan['text'] in detail.value
        arm = dialog.find('Дозволити запуск вибраного в цьому вікні')
        assert not arm.enabled
        opened.append((choices.choices[0], detail.value))
        dialog.find('Закрити перегляд').emit()

    native.script = script
    for _ in range(2):
        assert schedule.choose_schedule(native.parent('uk'), [selected]) is None
        assert native.dialog.destroyed
    assert opened[0] == opened[1]
    assert vars(view) == before_view and plan == before_plan


@pytest.mark.parametrize('lang,action,label', [
    ('en', 'time', 'Save time only'), ('uk', 'time', 'Зберегти лише час'),
    ('en', 'arm', 'Arm selected for this window'), ('uk', 'arm', 'Дозволити запуск вибраного в цьому вікні'),
    ('en', 'disable', 'Disable saved time'), ('uk', 'disable', 'Вимкнути збережений розклад'),
])
@pytest.mark.parametrize('failure', ['false', 'raise'])
def test_schedule_unconfirmed_cleanup_withholds_action_and_allows_retry(native, monkeypatch, lang, action, label, failure):
    selected = row('a')
    view, plan = selected
    before_view, before_plan = vars(view).copy(), plan.copy()
    parent = native.parent(lang)
    choose = (lambda: schedule.choose_time(parent, plan, view.plan_sha256)) if action == 'time' else (
        lambda: schedule.choose_schedule(parent, [selected]))
    def script(dialog):
        if action == 'time':
            dialog.find('Start time in UTC with Z or +00:00' if lang == 'en' else 'Час початку в UTC із Z або +00:00').value = '2026-12-03T07:00:00Z'
            dialog.find('Start-window allowance in seconds; 1 to 86400' if lang == 'en' else 'Допустиме вікно запуску в секундах; від 1 до 86400').value = '60'
        dialog.find(label).emit()
    native.script = script
    calls = []
    def fail(dialog):
        calls.append(dialog)
        if failure == 'raise':
            raise RuntimeError('synthetic cleanup failure')
        return False
    with monkeypatch.context() as patch:
        patch.setattr(sys.modules['wx'].Dialog, 'Destroy', fail)
        expected_error = ('synthetic cleanup failure' if failure == 'raise' else
                          'did not confirm closure' if lang == 'en' else 'не підтверджено')
        with pytest.raises(RuntimeError, match=expected_error):
            choose()
        failed = native.dialog
        assert calls == [failed] and failed.ends == [1]
    expected = (datetime(2026, 12, 3, 7, tzinfo=timezone.utc), 60) if action == 'time' else (
        action, view.id, view.schedule_sha256)
    assert choose() == expected
    assert native.dialog is not failed and native.dialog.destroyed
    assert vars(view) == before_view and plan == before_plan


@pytest.mark.parametrize('lang,action,label', [
    ('en', 'time', 'Save time only'), ('uk', 'time', 'Зберегти лише час'),
    ('en', 'arm', 'Arm selected for this window'), ('uk', 'arm', 'Дозволити запуск вибраного в цьому вікні'),
    ('en', 'disable', 'Disable saved time'), ('uk', 'disable', 'Вимкнути збережений розклад'),
])
def test_native_cancel_rejects_late_button_during_schedule_teardown(native, monkeypatch, lang, action, label):
    selected = row('a')
    view, plan = selected
    parent = native.parent(lang)
    choose = (lambda: schedule.choose_time(parent, plan, view.plan_sha256)) if action == 'time' else (
        lambda: schedule.choose_schedule(parent, [selected]))
    native.script = lambda dialog: None  # Native close returns CANCEL without an explicit button callback.
    dialog_type = sys.modules['wx'].Dialog
    original = dialog_type.Destroy
    def teardown(dialog):
        dialog.find(label).emit()
        return original(dialog)
    monkeypatch.setattr(dialog_type, 'Destroy', teardown)
    assert choose() is None
    assert native.dialog.destroyed and native.dialog.ends == []


@pytest.mark.parametrize('route', ['time', 'schedule'])
@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('failure', ['false', 'raise'])
def test_schedule_primary_error_survives_cleanup_failure(native, monkeypatch, route, lang, failure):
    parent = native.parent(lang)
    choose = (lambda: schedule.choose_time(parent, {'text': 'unchanged'}, 'a'*64)) if route == 'time' else (
        lambda: schedule.choose_schedule(parent, [row('a')]))
    calls = []
    def fail(dialog):
        calls.append(dialog)
        if failure == 'raise':
            raise OSError('synthetic cleanup failure')
        return False
    def script(dialog):
        raise ValueError('primary modal error')
    native.script = script
    monkeypatch.setattr(sys.modules['wx'].Dialog, 'Destroy', fail)
    with pytest.raises(ValueError, match='primary modal error') as caught:
        choose()
    assert calls == [native.dialog]
    assert any(('cleanup also failed' if lang == 'en' else 'Також не вдалося') in note
               for note in caught.value.__notes__)
