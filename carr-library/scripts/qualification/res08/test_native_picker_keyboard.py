"""Shell folder navigation is not acceptance; exercise the real keyboard driver.

This source contract models Win32 dialog messages only. The separate Windows
probe still has to observe the real shell, native focus, NVDA and audio.
"""
import ast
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


def load_admission_pump(*, ready_at=None, yield_seconds=1, predicate_error=None):
    """Use the actual pump with an owned synthetic clock and dispatcher."""
    clock, calls = [100.0], []

    def tick(seconds):
        clock[0] += seconds

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    def predicate():
        calls.append(clock[0])
        if predicate_error is not None:
            raise predicate_error
        return ready_at is not None and clock[0] >= ready_at

    namespace = dict(deadline=180.0, monotonic=lambda: clock[0], require=require,
        gui=SimpleNamespace(Yield=lambda: tick(yield_seconds)),
        wx=SimpleNamespace(MilliSleep=lambda milliseconds: tick(milliseconds / 1000)),
        nvda=SimpleNamespace(poll=lambda: None))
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
    assert len(fixture.calls) == 2 and fixture.calls[-1] == receipt['after_dispatch']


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
