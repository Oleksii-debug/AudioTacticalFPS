"""Windows source-only native policy qualification. No GPU or NVDA claim."""
import argparse
import ctypes
import json
from pathlib import Path
import sys
import time
import traceback

from windows_audio_effects_smoke import verify_implementation_origin

UUID = 'GPU-01234567-89ab-cdef-0123-456789abcdef'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--phase', choices=('save', 'reopen'), required=True)
    args = parser.parse_args()
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.operations_dialog import show_operations
    from carr_library.operations import ResourceBroker
    from carr_library.operations.thermal import ThermalPolicy
    assert wx.Platform == '__WXMSW__'
    checks, actions, failures = [], [], []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)
    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failures.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False
    gui = ProbeApp(False)
    library = LibraryApp(args.root)
    frame = DesktopFrame(library, ui_language=args.language)
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    def owned(dialog):
        focus = wx.Window.FindFocus()
        return focus is not None and wx.GetTopLevelParent(focus) == dialog and foreground() == dialog.GetHandle()
    def press(dialog, code, modifiers=wx.MOD_NONE):
        assert owned(dialog), 'Native foreground input is not owned.'
        assert simulator.Char(code, modifiers), 'Windows refused keyboard input.'
        actions.append({'key': code, 'modifiers': modifiers})
    def typed(dialog, value):
        assert owned(dialog)
        assert simulator.Text(value.encode('ascii'))
        actions.append({'typed_ascii': value})
    def focused(control):
        focus = wx.Window.FindFocus()
        while focus is not None:
            if focus == control:
                return True
            focus = focus.GetParent()
        return False
    def wait(predicate, label, timeout=15):
        yield predicate, label, timeout
    def sequence(dialog):
        yield from wait(lambda: not dialog.controller.busy and not frame.working and dialog.buttons['save'].IsEnabled(), 'loaded real broker policy')
        check('source implementation origins', verify_implementation_origin(source=True))
        check('native modal is real', dialog.IsModal())
        broker = ResourceBroker.for_app(library.root)
        prior = broker.limits
        expected = ThermalPolicy(UUID, 78)
        en = args.language == 'en'
        check('localized UUID control name', dialog.thermal_uuid.GetName() == (
            'Thermal sensor NVIDIA GPU UUID (nvidia-smi -L); blank with 0 disables' if en else
            'UUID датчика NVIDIA GPU (nvidia-smi -L); порожнє поле та 0 вимикають контроль'))
        check('localized temperature control name', dialog.thermal_celsius.GetName() == (
            'Selected GPU thermal limit in Celsius (0 disables with blank UUID)' if en else
            'Температурний ліміт вибраного GPU у градусах Цельсія (0 та порожній UUID вимикають контроль)'))
        check('correct native control types', isinstance(dialog.thermal_uuid, wx.TextCtrl) and isinstance(dialog.thermal_celsius, wx.SpinCtrl))
        check('initial durable thermal policy', prior.thermal == (None if args.phase == 'save' else expected))
        check('initial control values', (dialog.thermal_uuid.GetValue(), dialog.thermal_celsius.GetValue()) ==
              (('', 0) if args.phase == 'save' else (UUID, 78)))
        dialog.pages.SetSelection(1)
        dialog.maximum.SetFocus()
        yield from wait(lambda: focused(dialog.maximum) and owned(dialog), 'foreground resource tab focus')
        press(dialog, wx.WXK_TAB)
        yield from wait(lambda: focused(dialog.thermal_uuid), 'Tab reaches named thermal UUID')
        if args.phase == 'save':
            typed(dialog, UUID)
            yield from wait(lambda: dialog.thermal_uuid.GetValue() == UUID, 'UUID typed through native key events')
            # Reject the partial policy, keeping the previous saved policy byte-identical.
            before = broker.policy_path.read_bytes()
            dialog.buttons['save'].SetFocus()
            yield from wait(lambda: focused(dialog.buttons['save']), 'focus Save allowances')
            press(dialog, wx.WXK_SPACE)
            msg = ('Enter an exact NVIDIA GPU UUID and a temperature limit from 1 to 120 C.' if en else
                   'Введіть точний UUID NVIDIA GPU і температурний ліміт від 1 до 120 градусів Цельсія.')
            yield from wait(lambda: dialog.status.GetValue() == msg, 'localized invalid policy rejection')
            check('invalid save preserves policy bytes', broker.policy_path.read_bytes() == before)
            dialog.thermal_uuid.SetFocus()
            yield from wait(lambda: focused(dialog.thermal_uuid), 'restore UUID focus')
            press(dialog, wx.WXK_TAB)
            yield from wait(lambda: focused(dialog.thermal_celsius), 'Tab reaches temperature control')
            press(dialog, ord('A'), wx.MOD_CONTROL)
            typed(dialog, '78')
            yield from wait(lambda: dialog.thermal_celsius.GetValue() == 78, 'temperature entered via native keyboard')
            wanted = expected
        else:
            press(dialog, ord('A'), wx.MOD_CONTROL)
            press(dialog, wx.WXK_BACK)
            yield from wait(lambda: dialog.thermal_uuid.GetValue() == '', 'UUID cleared through native keyboard')
            press(dialog, wx.WXK_TAB)
            yield from wait(lambda: focused(dialog.thermal_celsius), 'Tab reaches temperature on reopened process')
            press(dialog, ord('A'), wx.MOD_CONTROL)
            typed(dialog, '0')
            yield from wait(lambda: dialog.thermal_celsius.GetValue() == 0, 'thermal limit disabled by native keyboard')
            wanted = None
        dialog.buttons['save'].SetFocus()
        yield from wait(lambda: focused(dialog.buttons['save']), 'focus final Save')
        press(dialog, wx.WXK_SPACE)
        yield from wait(lambda: not dialog.controller.busy and not frame.working and dialog.controller.policy.thermal == wanted
                        and broker.limits.thermal == wanted, 'actual controller saves durable thermal policy')
        check('all other policy limits unchanged', broker.limits.to_dict() == {
            **{k: v for k, v in prior.to_dict().items() if k != 'thermal'},
            **({'thermal': wanted.to_dict()} if wanted else {})})
        check('no hardware reservation or model operation created', broker.snapshot()['leases'] == [])
        dialog.buttons['close'].SetFocus()
        yield from wait(lambda: focused(dialog.buttons['close']), 'focus Close')
        press(dialog, wx.WXK_SPACE)
    timers = []
    def drive(dialog):
        gen = sequence(dialog)
        current = None
        deadline = 0
        def poll():
            nonlocal current, deadline
            try:
                if current is None:
                    current = next(gen)
                    deadline = time.monotonic() + current[2]
                if current[0]():
                    check(current[1], True)
                    current = None
                elif time.monotonic() >= deadline:
                    raise TimeoutError(current[1])
            except StopIteration:
                return
            except BaseException:
                failures.append(traceback.format_exc())
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
                return
            timers.append(wx.CallLater(50, poll))
        timers.append(wx.CallLater(50, poll))
    def run():
        try:
            result = show_operations(frame, on_ready=drive)
            check('ordinary modal close', result == wx.ID_CLOSE)
        except BaseException:
            failures.append(traceback.format_exc())
        finally:
            for timer in timers:
                timer.Stop()
            frame.Close()
            gui.ExitMainLoop()
    wx.CallAfter(run)
    gui.MainLoop()
    print(json.dumps({'status': 'FAIL' if failures else 'PASS', 'language': args.language,
                      'phase': args.phase, 'checks': checks, 'keyboard_events': actions,
                      'errors': failures, 'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
                      'actual_gpu': 'NOT_RUN', 'long_model_execution': 'NOT_RUN'}, ensure_ascii=False))
    if failures:
        raise SystemExit(1)

if __name__ == '__main__':
    main()
