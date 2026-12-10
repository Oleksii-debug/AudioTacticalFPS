"""Shell folder navigation is not acceptance; exercise the real keyboard driver.

This source contract models Win32 dialog messages only. The separate Windows
probe still has to observe the real shell, native focus, NVDA and audio.
"""
import ast
from copy import deepcopy
import ctypes
from ctypes import wintypes
import os
from pathlib import Path, PureWindowsPath
import sys
from types import SimpleNamespace

import pytest


SOURCE = Path(__file__).resolve().parents[2] / 'windows_res08_native_picker_export.py'
TITLE = 'Choose the parent of a new export folder'
TARGET = r'C:\Owned\Експорт UI Ω'


class Function:
    """Python callable accepting the FFI signatures assigned by the driver."""
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class FolderDialog:
    """Enter navigates; only Space on the focused Select Folder accepts."""
    owner, hwnd, edit, accept = 100, 101, 102, 103

    def __init__(self, *, visible=True, enabled=True, foreign=False,
                 navigation=True, tab_moves=True):
        self.visible, self.enabled, self.foreign = visible, enabled, foreign
        self.navigation, self.tab_moves = navigation, tab_moves
        self.focus = self.edit
        self.open = True
        self.text = ''
        self.accepted = False
        self.closed_on_failure = False
        self.keyboard = []
        self.clock = 0.0
        self.api = SimpleNamespace(**{
            name: Function(getattr(self, name)) for name in (
                'GetForegroundWindow', 'GetWindow', 'GetWindowThreadProcessId',
                'GetGUIThreadInfo', 'GetWindowTextW', 'GetClassNameW', 'IsChild',
                'IsWindowVisible', 'IsWindowEnabled', 'GetDlgItem', 'GetDlgCtrlID',
                'PostMessageW', 'SendInput')})

    def GetForegroundWindow(self):
        return self.hwnd if self.open else self.owner

    def GetWindow(self, hwnd, relation):
        assert relation == 4
        return self.owner if hwnd == self.hwnd and self.open else 0

    def GetWindowThreadProcessId(self, hwnd, pid):
        pid._obj.value = os.getpid() + int(self.foreign and hwnd == self.accept)
        return 1

    def GetGUIThreadInfo(self, thread, info):
        assert thread == 1
        info._obj.hwndFocus = self.focus
        return 1

    def GetWindowTextW(self, hwnd, buffer, length):
        text = {self.hwnd: TITLE if self.open else '',
                self.edit: self.text, self.accept: 'Select &Folder'}.get(hwnd, '')
        assert len(text) < length
        buffer.value = text
        return len(text)

    def GetClassNameW(self, hwnd, buffer, length):
        text = {self.hwnd: '#32770', self.edit: 'Edit', self.accept: 'Button'}[hwnd]
        buffer.value = text
        return len(text)

    def IsChild(self, hwnd, child):
        return int(self.open and hwnd == self.hwnd and child in (self.edit, self.accept))

    def IsWindowVisible(self, hwnd):
        return int(self.open and (hwnd != self.accept or self.visible))

    def IsWindowEnabled(self, hwnd):
        return int(self.open and (hwnd != self.accept or self.enabled))

    def GetDlgItem(self, hwnd, identifier):
        return self.accept if self.open and hwnd == self.hwnd and identifier == 1 else 0

    def GetDlgCtrlID(self, hwnd):
        return 1 if hwnd == self.accept else 0

    def PostMessageW(self, hwnd, message, wparam, lparam):
        assert (hwnd, message, wparam, lparam) == (self.hwnd, 0x0010, 0, 0)
        self.closed_on_failure = True
        self.open = False
        return 1

    def SendInput(self, count, events, size):
        assert self.open and count == len(events) and size > 0
        for event in events:
            key = event.ki
            if key.dwFlags == 4:
                assert self.focus == self.edit
                self.text += chr(key.wScan)
            elif key.dwFlags == 0:
                if key.wVk == 0x0D:
                    assert self.focus == self.edit and self.text == TARGET
                    self.keyboard.append('ENTER_NAVIGATION')
                    if self.navigation:
                        self.text = PureWindowsPath(TARGET).name
                elif key.wVk == 0x09:
                    self.keyboard.append('TAB')
                    if self.tab_moves:
                        self.focus = self.accept
                elif key.wVk == 0x20:
                    self.keyboard.append('SPACE')
                    assert self.focus == self.accept and self.visible and self.enabled
                    assert not self.foreign and self.text == PureWindowsPath(TARGET).name
                    self.accepted = True
                    self.open = False
        return count

    def sleep(self, seconds):
        self.clock += seconds


def load_driver(dialog, source=SOURCE):
    tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
    definition = next(node for node in tree.body
                      if isinstance(node, ast.FunctionDef) and node.name == 'drive_owned_pickers')
    fake_ctypes = SimpleNamespace(**{name: getattr(ctypes, name) for name in (
        'c_size_t', 'c_ssize_t', 'c_int', 'Structure', 'Union', 'POINTER',
        'byref', 'sizeof', 'create_unicode_buffer')})
    fake_ctypes.WinDLL = lambda name, **kwargs: dialog.api

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    namespace = dict(ctypes=fake_ctypes, wintypes=wintypes, os=os,
                     Path=PureWindowsPath, require=require,
                     monotonic=lambda: dialog.clock, sleep=dialog.sleep)
    exec(compile(ast.Module(body=[definition], type_ignores=[]), str(source), 'exec'), namespace)
    return namespace['drive_owned_pickers']


def test_folder_enter_navigates_then_owned_keyboard_accepts():
    dialog = FolderDialog()
    receipts = []
    load_driver(dialog)(dialog.owner, [('folder', TITLE, TARGET)], receipts, lambda: 10)
    assert dialog.keyboard == ['ENTER_NAVIGATION', 'TAB', 'SPACE']
    assert dialog.accepted and not dialog.closed_on_failure
    assert len(receipts) == 1 and receipts[0]['settled'] is True
    assert receipts[0]['edit_readback'] == TARGET
    assert receipts[0]['navigation_edit_readback'] == PureWindowsPath(TARGET).name
    assert receipts[0]['confirmation']['focused_hwnd'] == dialog.accept


@pytest.mark.parametrize('options,message', [
    ({'visible': False}, 'expected owned IDOK'),
    ({'enabled': False}, 'expected owned IDOK'),
    ({'foreign': True}, 'expected owned IDOK'),
    ({'navigation': False}, 'navigation did not settle'),
    ({'tab_moves': False}, 'Tab did not move owned focus'),
])
def test_folder_refuses_to_accept_without_native_navigation_and_owned_button(options, message):
    dialog = FolderDialog(**options)
    receipts = []
    with pytest.raises(AssertionError, match=message):
        load_driver(dialog)(dialog.owner, [('folder', TITLE, TARGET)], receipts, lambda: 10)
    assert not dialog.accepted and 'SPACE' not in dialog.keyboard
    assert dialog.closed_on_failure
    assert len(receipts) == 1 and receipts[0]['settled'] is False


def picker_command_fixture(*, failure=None):
    """Model two valid six-second admissions before a native modal opens."""
    clock, trace, pending, handlers = [0.0], [], [], []
    report = dict(actions=[], picker_receipts=[], picker_returns=[])
    sequence, pump_count, ownership = [0], [0], [True]
    dialog = SimpleNamespace(GetHandle=lambda: 100)
    control = SimpleNamespace(GetHandle=lambda: 110, GetId=lambda: 111,
        GetLabel=lambda: 'Add files...', GetName=lambda: 'Add files', IsEnabled=lambda: True,
        SetFocus=lambda: trace.append('focus'))
    control.Bind = lambda event, handler: handlers.append(handler)

    def unbind(event, *, handler):
        handlers.remove(handler)
        trace.append('unbound')

    control.Unbind = unbind

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    def read_events(path):
        return [dict(sequence=sequence[0])]

    def spoken(rows, after, pid, **kwargs):
        sequence[0] = max(sequence[0], after) + 1
        return dict(sequence=sequence[0], focus=dict(role='BUTTON', hwnd=110,
                    process_id=pid), text=['Add files...'])

    def pump(predicate, seconds=10, *, observation=None):
        started = clock[0]
        pump_count[0] += 1
        if pump_count[0] in (1, 2):
            # Each focus/speech wait is inside its own existing ten-second cap.
            clock[0] += 6
            trace.append('focus-ready' if pump_count[0] == 1 else 'speech-ready')
            if failure == ('focus' if pump_count[0] == 1 else 'speech'):
                if observation is not None:
                    observation.update(started=started, deadline=started + seconds,
                                       finished=clock[0], status='DEADLINE_EXPIRED')
                return False
        ready = predicate()
        if observation is not None:
            observation.update(started=started, deadline=started + seconds,
                               finished=clock[0], status='READY' if ready else 'DEADLINE_EXPIRED')
        return ready

    def driver(owner, stages, records, watermark):
        assert owner == 100
        records.append(dict(kind=stages[0][0], speech_before_enter=watermark(), settled=True))

    class Worker:
        def __enter__(self):
            return self

        def __exit__(self, *error):
            return False

        def submit(self, function, *args):
            trace.append('armed')
            if failure == 'submit':
                raise RuntimeError('Synthetic picker worker admission failed')
            future = SimpleNamespace(start=clock[0], deadline=clock[0] + 10,
                                     function=function, args=args, complete=False)

            def result(*, timeout):
                assert timeout == 45 and future.complete

            future.result = result
            pending.append(future)
            if failure == 'focus-after-arming':
                ownership[0] = False
            return future

    def space(key):
        assert key == 32
        trace.append('SPACE')
        for handler in list(handlers):
            handler(SimpleNamespace(GetId=lambda: 111, Skip=lambda: None))
        future, = pending
        if clock[0] >= future.deadline:
            raise RuntimeError('Native modal opened after its picker driver expired')
        future.function(*future.args)
        future.complete = True
        return True

    namespace = dict(require=require, support=SimpleNamespace(read_events=read_events, spoken=spoken,
        window_pid=lambda native, hwnd: 77 if hwnd == 100 else 88), sys=sys,
        native=SimpleNamespace(GetForegroundWindow=lambda: 100 if ownership[0] else 200),
        events=Path('synthetic-events'), pid=77, language='en', KEYS={},
        result=report, pump=pump, owned=lambda owner: owner is dialog and ownership[0],
        focused=lambda item: item is control,
        view=SimpleNamespace(dialog=dialog, buttons={'files': control}),
        ThreadPoolExecutor=lambda **kwargs: Worker(), drive_owned_pickers=driver,
        MEDIA={'en': {'files': 'Add files'}}, PICKER_CAPTIONS={'en': {'files': 'Add files...'}},
        wx=SimpleNamespace(EVT_BUTTON=object(), WXK_SPACE=32,
            Window=SimpleNamespace(FindFocus=lambda: control)), simulator=SimpleNamespace(Char=space))
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'), filename=str(SOURCE))
    definitions = []
    for name in ('button', 'picker_button'):
        node, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name]
        definitions.append(node)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return SimpleNamespace(run=lambda: namespace['picker_button'](
        'files', [('file', 'Choose local audio or video files', TARGET)]),
        trace=trace, clock=clock, pending=pending, handlers=handlers, report=report)


def test_picker_open_deadline_starts_after_owned_focus_and_fresh_speech():
    fixture = picker_command_fixture()
    fixture.run()
    assert fixture.trace.index('speech-ready') < fixture.trace.index('armed') < fixture.trace.index('SPACE')
    assert fixture.pending[0].start == 12 and fixture.pending[0].complete
    assert len(fixture.report['actions']) == len(fixture.report['picker_returns']) == 1
    assert fixture.report['actions'][0]['keyboard'] == 'SPACE'
    assert not fixture.handlers


@pytest.mark.parametrize('failure,message', [('focus', 'Owned native focus absent'),
                                            ('speech', 'Fresh actual NVDA speech absent')])
def test_failed_picker_admission_never_arms_a_worker_or_opens_a_modal(failure, message):
    fixture = picker_command_fixture(failure=failure)
    with pytest.raises(AssertionError, match=message):
        fixture.run()
    assert 'armed' not in fixture.trace and 'SPACE' not in fixture.trace
    assert not fixture.pending and not fixture.handlers


def test_picker_worker_admission_failure_keeps_the_native_modal_closed():
    fixture = picker_command_fixture(failure='submit')
    with pytest.raises(RuntimeError, match='Synthetic picker worker admission failed'):
        fixture.run()
    assert fixture.trace.index('speech-ready') < fixture.trace.index('armed')
    assert 'SPACE' not in fixture.trace and fixture.trace[-1] == 'unbound'
    assert not fixture.handlers


def test_picker_rechecks_owned_focus_after_arming_before_native_input():
    fixture = picker_command_fixture(failure='focus-after-arming')
    with pytest.raises(AssertionError, match='Focus changed before input'):
        fixture.run()
    assert 'armed' in fixture.trace and 'SPACE' not in fixture.trace
    assert not fixture.handlers


def test_missing_native_modal_still_fails_within_the_original_ten_seconds():
    dialog = FolderDialog()
    dialog.open = False
    with pytest.raises(AssertionError, match='Expected owned native modal did not open'):
        load_driver(dialog)(dialog.owner, [('folder', TITLE, TARGET)], [], lambda: 10)
    assert 10 <= dialog.clock < 10.1
    assert not dialog.keyboard and not dialog.closed_on_failure


def load_admission_pump(*, ready_at=None, yield_seconds=1, predicate_error=None,
                        predicate_seconds=0, poll_seconds=0, stopped=False):
    """Use the actual pump with an owned synthetic clock and dispatcher."""
    clock, calls = [100.0], []

    def tick(seconds):
        clock[0] += seconds

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    def predicate():
        calls.append(clock[0])
        tick(predicate_seconds)
        if predicate_error is not None:
            raise predicate_error
        return ready_at is not None and clock[0] >= ready_at

    def poll():
        tick(poll_seconds)
        return 0 if stopped else None

    namespace = dict(deadline=180.0, monotonic=lambda: clock[0], require=require,
        gui=SimpleNamespace(Yield=lambda: tick(yield_seconds)),
        wx=SimpleNamespace(MilliSleep=lambda milliseconds: tick(milliseconds / 1000)),
        nvda=SimpleNamespace(poll=poll))
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'), filename=str(SOURCE))
    node, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'pump']
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return SimpleNamespace(run=lambda receipt: namespace['pump'](predicate, observation=receipt),
                           clock=clock, calls=calls)


def test_admission_diagnostic_records_actual_fixed_deadline_and_dispatch():
    fixture, receipt = load_admission_pump(ready_at=103), {}
    assert fixture.run(receipt) is True
    assert receipt['started'] == 100 and receipt['deadline'] == 110 and receipt['seconds'] == 10
    assert receipt['status'] == 'READY' and receipt['dispatches'] == 3
    assert receipt['before_dispatch'] < receipt['after_dispatch'] == fixture.calls[-1]
    assert receipt['finished'] == fixture.clock[0] < receipt['deadline']


def test_expired_admission_diagnostic_does_not_repeat_or_retroactively_accept_speech():
    fixture, receipt = load_admission_pump(yield_seconds=6), {}
    assert fixture.run(receipt) is False
    assert receipt['deadline'] == 110 and receipt['dispatches'] == 2
    assert receipt['status'] == 'DEADLINE_EXPIRED' and receipt['finished'] > receipt['deadline']
    # A dispatch that crosses the original deadline must not inspect or admit
    # a newly available predicate result after that deadline.
    assert len(fixture.calls) == 1 and fixture.calls[-1] < receipt['deadline'] < receipt['after_dispatch']


@pytest.mark.parametrize('yield_seconds', [10, 11])
def test_ready_predicate_is_not_called_when_dispatch_reaches_or_crosses_deadline(yield_seconds):
    fixture, receipt = load_admission_pump(ready_at=100, yield_seconds=yield_seconds), {}
    assert fixture.run(receipt) is False
    assert not fixture.calls and receipt['dispatches'] == 1
    assert receipt['status'] == 'DEADLINE_EXPIRED'
    assert receipt['started'] == 100 and receipt['deadline'] == 110 and receipt['seconds'] == 10
    assert receipt['after_dispatch'] == receipt['finished'] == 100 + yield_seconds


@pytest.mark.parametrize('predicate_seconds', [9, 10])
def test_ready_predicate_cannot_finish_at_or_after_the_original_deadline(predicate_seconds):
    fixture, receipt = load_admission_pump(ready_at=100, predicate_seconds=predicate_seconds), {}
    assert fixture.run(receipt) is False
    assert fixture.calls == [101] and receipt['after_dispatch'] == 101
    assert receipt['status'] == 'DEADLINE_EXPIRED' and receipt['deadline'] == 110
    assert receipt['finished'] == 101 + predicate_seconds


def test_owned_process_poll_cannot_let_the_predicate_start_at_the_deadline():
    fixture, receipt = load_admission_pump(ready_at=100, poll_seconds=9), {}
    assert fixture.run(receipt) is False
    assert not fixture.calls and receipt['after_dispatch'] == 101
    assert receipt['status'] == 'DEADLINE_EXPIRED' and receipt['finished'] == receipt['deadline'] == 110


def test_late_dispatch_preserves_owned_nvda_liveness_failure():
    fixture, receipt = load_admission_pump(ready_at=100, yield_seconds=11, stopped=True), {}
    with pytest.raises(AssertionError, match='Owned NVDA stopped'):
        fixture.run(receipt)
    assert not fixture.calls and receipt['status'] == 'ERROR'
    assert receipt['deadline'] == 110 and receipt['finished'] == 111


def test_slow_predicate_preserves_its_primary_interruption_after_deadline():
    primary = KeyboardInterrupt('Synthetic predicate interrupted while crossing its deadline')
    fixture, receipt = load_admission_pump(predicate_error=primary, predicate_seconds=10), {}
    with pytest.raises(KeyboardInterrupt) as caught:
        fixture.run(receipt)
    assert caught.value is primary and fixture.calls == [101]
    assert receipt['status'] == 'ERROR' and receipt['deadline'] == 110 and receipt['finished'] == 111


def test_ready_predicate_still_passes_strictly_before_the_original_deadline():
    fixture, receipt = load_admission_pump(ready_at=100, predicate_seconds=8.99), {}
    assert fixture.run(receipt) is True
    assert fixture.calls == [101] and receipt['status'] == 'READY'
    assert receipt['finished'] == pytest.approx(109.99) and receipt['finished'] < receipt['deadline'] == 110


def test_admission_diagnostic_retains_primary_keyboard_interrupt():
    primary = KeyboardInterrupt('Synthetic owned dispatcher interruption')
    fixture, receipt = load_admission_pump(predicate_error=primary), {}
    with pytest.raises(KeyboardInterrupt) as caught:
        fixture.run(receipt)
    assert caught.value is primary
    assert receipt['status'] == 'ERROR' and receipt['finished'] == fixture.clock[0]
    assert receipt['deadline'] == 110 and receipt['dispatches'] == 1


def test_failed_fresh_speech_retains_watermark_focus_and_native_owner_without_arming():
    fixture = picker_command_fixture(failure='speech')
    with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
        fixture.run()
    admission, = fixture.report['action_admissions']
    assert admission['status'] == 'FAIL' and admission['diagnostic_only'] is True
    assert admission['native_acceptance'] == 'NOT_ESTABLISHED'
    assert admission['after'] == admission['last_observed_sequence'] == 0
    assert admission['owned_window'] == admission['final_native']['foreground_hwnd'] == 100
    assert admission['target_hwnd'] == admission['final_native']['focus_hwnd'] == 110
    assert admission['target_pid'] == admission['final_native']['foreground_pid'] == 77
    assert admission['speech_wait']['deadline'] - admission['speech_wait']['started'] == 10
    assert 'armed' not in fixture.trace and 'SPACE' not in fixture.trace


def modal_command_fixture(*, language='en', fault=None, batch=False, entry_focus=110,
                          intro_seconds=9.4, button_seconds=None):
    """Use the real bounded pump and speech matcher with a delayed modal intro."""
    title = {'en': 'Audio and video conversion', 'uk': 'Перетворення аудіо й відео'}[language]
    name = {'en': 'Add files', 'uk': 'Додати файли'}[language]
    caption = {'en': 'Add files...', 'uk': 'Додати файли... (F)'}[language]
    clock, trace, child_checks = [0.0], [], [0]
    focus_hwnd, extra, on_focus, scheduled = [entry_focus], [], [], []
    start = 1_000_000_000
    first_seconds = (intro_seconds if batch else 10.06) if button_seconds is None else button_seconds
    arrival = dict(status='PENDING', after=4, clock='time.perf_counter_ns',
                   started_ns=start, deadline_ns=start + 15_000_000_000, timeout_seconds=15)
    intro = dict(sequence=5, kind='speech', target_pid=77, nvda_pid=88,
        perf_counter_ns=start + int(intro_seconds * 1_000_000_000),
        focus=dict(process_id=77, hwnd=120, role='UNKNOWN', name=None),
        text=[title + '  ', 'dialog  ', 'Initial modal description.'])
    first = dict(sequence=6, kind='speech', target_pid=77, nvda_pid=88,
        perf_counter_ns=start + int(first_seconds * 1_000_000_000),
        focus=dict(process_id=77, hwnd=110, role='BUTTON', name=caption), text=[caption, 'button'])
    if fault == 'stale-intro':
        intro['sequence'] = arrival['after']
    elif fault == 'pre-open-intro':
        intro['perf_counter_ns'] = start - 1
    elif fault == 'foreign-product':
        intro['target_pid'] = 999
    elif fault == 'foreign-focus':
        intro['focus']['process_id'] = 999
    elif fault == 'foreign-nvda':
        intro['nvda_pid'] = 999
    elif fault == 'wrong-title':
        intro['text'][0] = 'Other modal'
    elif fault == 'wrong-role':
        intro['text'][1] = 'button'
    elif fault == 'pre-modal-button':
        first['sequence'] = arrival['after']
    elif fault == 'foreign-button-pid':
        first['target_pid'] = 999
    elif fault == 'foreign-button-nvda':
        first['nvda_pid'] = 999
    elif fault == 'wrong-button-window':
        first['focus']['hwnd'] = 999
    elif fault == 'wrong-button-role':
        first['focus']['role'] = 'EDITABLETEXT'

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    def read_events(path):
        rows = [dict(sequence=4)]
        if fault != 'absent-intro' and clock[0] >= intro_seconds:
            rows.append(intro)
        if fault != 'absent-button' and clock[0] >= first_seconds:
            rows.append(first)
        if clock[0] >= intro_seconds:
            rows.extend(extra)
            rows.extend(row for when, row in scheduled if clock[0] >= when)
        return sorted(rows, key=lambda row: row['sequence'])

    def window_pid(native, hwnd):
        if hwnd == 120:
            child_checks[0] += 1
            if fault == 'late-final-check' and child_checks[0] == 2:
                clock[0] = 15.0
            return 999 if fault == 'foreign-native-child' else 77
        return 77

    dialog = SimpleNamespace(GetHandle=lambda: 100, GetTitle=lambda: title, IsModal=lambda: True)
    view = SimpleNamespace(dialog=dialog)

    def set_focus():
        trace.append('focus')
        focus_hwnd[0] = 110
        extra.extend(on_focus)

    control = SimpleNamespace(GetHandle=lambda: 110, GetLabel=lambda: caption,
        GetName=lambda: name, IsEnabled=lambda: True, SetFocus=set_focus)
    native = SimpleNamespace(GetForegroundWindow=lambda: 999 if fault == 'foreign-foreground' else 100,
        IsChild=Function(lambda owner, child: owner == 100 and child in (110, 120)
                         and fault != 'outside-modal'))
    support_path = SOURCE.with_name('windows_nvda_reader_smoke.py')
    support_tree = ast.parse(support_path.read_text(encoding='utf-8'), filename=str(support_path))
    spoken = next(node for node in support_tree.body
                  if isinstance(node, ast.FunctionDef) and node.name == 'spoken')
    support_namespace = {}
    exec(compile(ast.Module(body=[spoken], type_ignores=[]), str(support_path), 'exec'), support_namespace)
    report = dict(actions=[])
    namespace = dict(require=require, sys=sys, wintypes=wintypes, MEDIA_TITLES={language: title},
        perf_counter_ns=lambda: start + int(clock[0] * 1_000_000_000),
        monotonic=lambda: clock[0], deadline=180, events=Path('synthetic-events'),
        support=SimpleNamespace(read_events=read_events, spoken=support_namespace['spoken'],
                                window_pid=window_pid),
        nvda=SimpleNamespace(pid=88, poll=lambda: 9 if fault == 'stopped-nvda' else None), native=native,
        frame=SimpleNamespace(IsEnabled=lambda: False), language=language, pid=77,
        gui=SimpleNamespace(Yield=lambda: trace.append('yield')),
        wx=SimpleNamespace(MilliSleep=lambda ms: clock.__setitem__(0, clock[0] + ms / 1000),
                           Window=SimpleNamespace(FindFocus=lambda: SimpleNamespace(
                               GetHandle=lambda: focus_hwnd[0]))),
        result=report, KEYS={}, focused=lambda item: item is control and focus_hwnd[0] == 110)
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'), filename=str(SOURCE))
    route = next(node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == 'extra_route')
    definitions = [node for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == 'INITIAL_MODAL_READY_SECONDS'
                           for target in node.targets)]
    assert len(definitions) == 1
    for function in ('modal_announcement', 'button_focus_continuous', 'verify_modal_arrival', 'pump', 'owned',
                     'button', 'admit_media_arrival'):
        definition, = [node for node in tree.body + route.body
                       if isinstance(node, ast.FunctionDef) and node.name == function]
        definitions.append(definition)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(SOURCE), 'exec'), namespace)

    def command(*, modal_bound=True):
        namespace['button'](dialog, control, name, 'converter', 'files', provider=caption,
                            activate=False, speech_after=arrival['speech_sequence'] if modal_bound else None)

    def verify(receipt=None, action=None, row=None, admission=None):
        namespace['verify_modal_arrival'](receipt or arrival, row or intro,
            action or report['actions'][0], pid=77, nvda_pid=88, title=title,
            admission=admission or report['action_admissions'][0],
            transcript=read_events(Path('synthetic-events')))

    return SimpleNamespace(admit=lambda: namespace['admit_media_arrival'](view, arrival),
        command=command, verify=verify, clock=clock, trace=trace, arrival=arrival,
        report=report, intro=intro, first=first, extra=extra, on_focus=on_focus,
        scheduled=scheduled)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_owned_modal_introduction_precedes_the_independent_button_budget(language):
    fixture = modal_command_fixture(language=language)
    fixture.admit()
    assert 9.4 <= fixture.clock[0] < 9.5
    assert fixture.arrival['focus']['role'] == 'UNKNOWN'
    assert fixture.arrival['announced_role'] == 'dialog'
    fixture.command()
    assert 10.06 <= fixture.clock[0] < 10.1
    assert fixture.report['actions'][0]['after'] == fixture.intro['sequence']
    fixture.verify()


@pytest.mark.parametrize('fault', [
    'absent-intro', 'stale-intro', 'pre-open-intro', 'foreign-product', 'foreign-focus',
    'foreign-nvda', 'wrong-title', 'wrong-role', 'foreign-native-child', 'outside-modal',
    'foreign-foreground',
])
def test_modal_admission_refuses_absent_stale_or_unowned_announcements(fault):
    fixture = modal_command_fixture(fault=fault)
    with pytest.raises(AssertionError, match='Fresh owned native modal announcement absent'):
        fixture.admit()
    assert 15 <= fixture.clock[0] < 15.1
    assert fixture.arrival['status'] == 'PENDING'
    wait = fixture.arrival['wait']
    assert wait['status'] == 'DEADLINE_EXPIRED' and wait['seconds'] == 15
    assert wait['started'] == 0 and wait['deadline'] == 15
    assert wait['finished'] >= wait['deadline'] and wait['dispatches'] > 0
    assert not fixture.report['actions'] and 'focus' not in fixture.trace


def test_modal_deadline_cannot_restart_when_the_ready_callback_is_late():
    fixture = modal_command_fixture()
    fixture.clock[0] = 15.0
    with pytest.raises(AssertionError, match='Fresh owned native modal announcement absent'):
        fixture.admit()
    assert fixture.clock[0] == 15.0 and not fixture.trace
    assert fixture.arrival['status'] == 'PENDING'
    assert fixture.arrival['wait'] == {'clock': 'time.monotonic', 'status': 'NOT_STARTED'}
    assert fixture.arrival['callback_ns'] == fixture.arrival['deadline_ns']
    assert fixture.arrival['remaining_seconds_before_wait'] == 0


def test_modal_final_owner_check_cannot_accept_at_the_deadline():
    fixture = modal_command_fixture(fault='late-final-check')
    with pytest.raises(AssertionError, match='Native modal admission expired'):
        fixture.admit()
    assert fixture.clock[0] == 15.0 and fixture.arrival['status'] == 'PENDING'


def test_first_button_already_in_the_modal_read_batch_keeps_its_fresh_bound_receipt():
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    assert fixture.report['actions'][0]['speech_sequence'] == fixture.first['sequence']
    assert fixture.report['actions'][0]['after'] == fixture.intro['sequence']
    assert fixture.first['sequence'] > fixture.intro['sequence']
    admission, = fixture.report['action_admissions']
    assert admission['after'] == fixture.intro['sequence']
    assert admission['last_observed_sequence'] == admission['matching_speech_sequence'] == fixture.first['sequence']
    assert admission['status'] == 'READY' and admission['diagnostic_only'] is True
    assert admission['native_acceptance'] == 'NOT_ESTABLISHED'
    for wait in (admission['focus_wait'], admission['speech_wait']):
        assert wait['seconds'] == 10 and wait['deadline'] == wait['started'] + 10
        assert wait['status'] == 'READY' and wait['finished'] < wait['deadline']
    fixture.verify()


def test_current_tail_watermark_would_discard_the_already_recorded_first_button():
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    started = fixture.clock[0]
    with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
        fixture.command(modal_bound=False)
    assert 10 <= fixture.clock[0] - started < 10.1
    assert not fixture.report['actions']


def other_control_row(fixture, *, kind='speech', sequence=7):
    row = deepcopy(fixture.first)
    row.update(sequence=sequence, kind=kind, text=['Other control', 'button'])
    row['focus'].update(hwnd=130, name='Other control')
    return row


@pytest.mark.parametrize('kind', ['focus', 'speech'])
@pytest.mark.parametrize('entry_focus', [110, 130])
def test_initial_button_cannot_reuse_speech_before_another_control(kind, entry_focus):
    fixture = modal_command_fixture(batch=True, entry_focus=entry_focus)
    fixture.extra.append(other_control_row(fixture, kind=kind))
    fixture.admit()
    started = fixture.clock[0]
    with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
        fixture.command()
    admission, = fixture.report['action_admissions']
    assert admission['initial_native']['focus_hwnd'] == entry_focus
    assert admission['final_native']['focus_hwnd'] == 110
    assert admission['after'] == admission['entry_tail'] == 7
    assert admission['speech_basis'] == 'current_tail'
    assert admission['speech_wait']['deadline'] == admission['speech_wait']['started'] + 10
    assert 10 <= fixture.clock[0] - started < 10.1
    assert not fixture.report['actions']


def test_native_focus_transition_requires_new_speech_even_if_old_nvda_focus_matches():
    fixture = modal_command_fixture(batch=True, entry_focus=130)
    fixture.admit()
    with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
        fixture.command()
    admission, = fixture.report['action_admissions']
    assert admission['after'] == admission['entry_tail'] == fixture.first['sequence']
    assert admission['speech_basis'] == 'current_tail' and not fixture.report['actions']


@pytest.mark.parametrize('new_speech', [False, True])
def test_focus_change_during_admission_revokes_reuse_without_restarting_its_deadline(new_speech):
    fixture = modal_command_fixture(batch=True)
    fixture.on_focus.append(other_control_row(fixture))
    if new_speech:
        later = deepcopy(fixture.first)
        later['sequence'] = 8
        fixture.scheduled.append((9.8, later))
    fixture.admit()
    started = fixture.clock[0]
    if new_speech:
        fixture.command()
        action, = fixture.report['actions']
        assert action['after'] == action['entry_tail'] == 6
        assert action['entry_speech_sequence'] == 6
        assert action['speech_sequence'] == action['observed_tail'] == 8
        assert action['speech_basis'] == 'current_tail'
        assert 9.8 <= fixture.clock[0] < 9.9
        fixture.verify()
    else:
        with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
            fixture.command()
        assert 10 <= fixture.clock[0] - started < 10.1
        assert not fixture.report['actions']
    admission, = fixture.report['action_admissions']
    assert admission['after'] == admission['entry_tail'] == 6
    assert admission['entry_speech_sequence'] == 6
    assert admission['speech_basis'] == 'current_tail'
    assert admission['speech_wait']['started'] == started
    assert admission['speech_wait']['deadline'] == started + 10


def test_fresh_speech_after_a_real_focus_transition_has_a_bound_current_tail_receipt():
    fixture = modal_command_fixture(batch=True, entry_focus=130)
    fixture.extra.append(other_control_row(fixture))
    later = deepcopy(fixture.first)
    later['sequence'] = 8
    fixture.scheduled.append((9.8, later))
    fixture.admit()
    fixture.command()
    action, = fixture.report['actions']
    assert action['speech_basis'] == 'current_tail'
    assert action['after'] == action['entry_tail'] == 7
    assert action['speech_sequence'] == action['observed_tail'] == 8
    assert action['entry_native']['focus_hwnd'] == 130
    fixture.verify()


def test_later_picker_focus_does_not_retroactively_invalidate_an_accepted_speech_prefix():
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    fixture.extra.append(other_control_row(fixture))
    assert fixture.report['actions'][0]['observed_tail'] == 6
    fixture.verify()


@pytest.mark.parametrize('field,value', [
    ('entry_tail', 5), ('observed_tail', 7), ('entry_speech_sequence', 5),
])
def test_modal_receipt_verifier_binds_the_entry_and_success_transcript_tails(field, value):
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    action = deepcopy(fixture.report['actions'][0])
    action[field] = value
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(action=action)


@pytest.mark.parametrize('field,value', [
    ('foreground_hwnd', 999), ('foreground_pid', 999), ('focus_hwnd', 130), ('focus_pid', 999),
])
def test_modal_reuse_verifier_requires_the_actual_owned_target_at_entry(field, value):
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    action = deepcopy(fixture.report['actions'][0])
    admission = deepcopy(fixture.report['action_admissions'][0])
    action['entry_native'][field] = admission['initial_native'][field] = value
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(action=action, admission=admission)


def test_modal_reuse_verifier_rejects_a_later_other_control_inside_its_observed_prefix():
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    fixture.extra.append(other_control_row(fixture))
    action = deepcopy(fixture.report['actions'][0])
    admission = deepcopy(fixture.report['action_admissions'][0])
    action['observed_tail'] = admission['last_observed_sequence'] = 7
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(action=action, admission=admission)


def test_modal_receipt_verifier_rejects_an_agreed_tail_absent_from_the_raw_transcript():
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    action = deepcopy(fixture.report['actions'][0])
    admission = deepcopy(fixture.report['action_admissions'][0])
    action['observed_tail'] = admission['last_observed_sequence'] = 7
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(action=action, admission=admission)


@pytest.mark.parametrize('fault', ['absent-button', 'pre-modal-button', 'foreign-button-pid',
                                 'foreign-button-nvda', 'wrong-button-window', 'wrong-button-role'])
def test_modal_admission_does_not_weaken_the_first_button_or_its_ten_second_gate(fault):
    fixture = modal_command_fixture(fault=fault, batch=True)
    fixture.admit()
    started = fixture.clock[0]
    with pytest.raises(AssertionError, match='Fresh actual NVDA speech absent'):
        fixture.command()
    assert fixture.arrival['status'] == 'PASS'
    assert 10 <= fixture.clock[0] - started < 10.1
    assert not fixture.report['actions']
    admission, = fixture.report['action_admissions']
    assert admission['status'] == 'FAIL'
    assert admission['speech_wait']['status'] == 'DEADLINE_EXPIRED'
    assert admission['speech_wait']['seconds'] == 10


@pytest.mark.parametrize('field,value', [
    ('after', 5), ('pid', 999), ('nvda_pid', 999), ('owned_window', 999),
    ('foreground_window', 999), ('focus_window_pid', 999), ('focus_in_modal', False),
    ('parent_disabled', False), ('modal', False), ('title', 'Other dialog'),
    ('announced_role', 'button'), ('observed_ns', 16_000_000_000), ('timeout_seconds', 10),
    ('deadline_ns', 12_000_000_000), ('speech_sequence', 4),
])
def test_modal_receipt_verifier_rejects_relabelled_owner_time_or_speech(field, value):
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    receipt = deepcopy(fixture.arrival)
    receipt[field] = value
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(receipt=receipt)


@pytest.mark.parametrize('field,value', [('after', 4), ('speech_sequence', 5),
                                       ('owned_window', 999), ('control_hwnd', 999),
                                       ('speech_basis', 'current_tail')])
def test_modal_receipt_verifier_requires_the_exact_following_first_button(field, value):
    fixture = modal_command_fixture(batch=True)
    fixture.admit()
    fixture.command()
    action = deepcopy(fixture.report['actions'][0])
    action[field] = value
    with pytest.raises(AssertionError, match='native modal-arrival speech'):
        fixture.verify(action=action)

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_initial_modal_budget_admits_observed_c90_arrival_before_fresh_command(language):
    fixture = modal_command_fixture(language=language, intro_seconds=10.0280641,
                                    button_seconds=10.6)
    original_deadline = fixture.arrival['deadline_ns']
    fixture.admit()
    arrival = fixture.arrival
    assert 10.0280641 <= fixture.clock[0] < 10.1
    assert arrival['timeout_seconds'] == 15
    assert arrival['deadline_ns'] == original_deadline == arrival['started_ns'] + 15_000_000_000
    assert arrival['wait']['status'] == 'READY'
    assert arrival['wait']['started'] == 0 and arrival['wait']['deadline'] == 15
    assert arrival['wait']['finished'] < arrival['wait']['deadline']
    assert arrival['last_observed_sequence'] == fixture.intro['sequence']
    fixture.command()
    admission, = fixture.report['action_admissions']
    assert 10.6 <= fixture.clock[0] < 10.7
    assert admission['speech_basis'] == 'current_tail'
    assert admission['matching_speech_sequence'] == fixture.first['sequence']
    for wait in (admission['focus_wait'], admission['speech_wait']):
        assert wait['seconds'] == 10 and wait['deadline'] == wait['started'] + 10
        assert wait['status'] == 'READY' and wait['finished'] < wait['deadline']
    fixture.verify()


@pytest.mark.parametrize('intro_seconds', [15.0, 15.02])
def test_initial_modal_budget_refuses_arrival_at_or_after_its_fixed_deadline(intro_seconds):
    fixture = modal_command_fixture(intro_seconds=intro_seconds, button_seconds=15.5)
    original_deadline = fixture.arrival['deadline_ns']
    with pytest.raises(AssertionError, match='Fresh owned native modal announcement absent'):
        fixture.admit()
    assert 15 <= fixture.clock[0] < 15.1
    assert fixture.arrival['deadline_ns'] == original_deadline
    assert fixture.arrival['wait']['status'] == 'DEADLINE_EXPIRED'
    assert fixture.arrival['wait']['deadline'] == 15
    assert not fixture.report['actions'] and 'focus' not in fixture.trace


def test_modal_readiness_diagnostic_preserves_owned_nvda_exit_failure():
    fixture = modal_command_fixture(fault='stopped-nvda')
    with pytest.raises(AssertionError, match='Owned NVDA stopped'):
        fixture.admit()
    wait = fixture.arrival['wait']
    assert wait['status'] == 'ERROR'
    assert wait['error'] == 'AssertionError: Owned NVDA stopped.'
    assert wait['started'] == wait['finished'] == 0 and wait['deadline'] == 15
    assert fixture.arrival['last_observed_sequence'] == fixture.arrival['after']
    assert not fixture.report['actions'] and 'focus' not in fixture.trace
