"""Windows source-only native policy qualification. No GPU or NVDA claim."""
import argparse
import ctypes
import json
from pathlib import Path
import sys
import time
import traceback

from windows_audio_effects_smoke import verify_implementation_origin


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
        expected = 3600 if args.phase == 'reopen' else 0
        wanted = 0 if args.phase == 'reopen' else 3600
        en = args.language == 'en'
        control = dialog.production_seconds
        check('localized time control name', control.GetName() == (
            'Whole audio production time limit in seconds (0 disables)' if en else
            'Часовий ліміт усієї аудіопостановки в секундах (0 вимикає)'))
        check('native spin control and range', isinstance(control, wx.SpinCtrl)
              and control.GetMin() == 0 and control.GetMax() == 86400)
        check('initial durable time policy', prior.production_seconds == expected)
        check('initial control value', control.GetValue() == expected)
        check('initial serialized policy', broker.limits.to_dict().get('production_seconds', 0) == expected)
        before = broker.policy_path.read_bytes()
        dialog.pages.SetSelection(1)
        dialog.maximum.SetFocus()
        yield from wait(lambda: focused(dialog.maximum) and owned(dialog), 'foreground resource tab focus')
        press(dialog, wx.WXK_TAB)
        yield from wait(lambda: focused(control), 'Tab reaches named whole production time control')
        press(dialog, ord('A'), wx.MOD_CONTROL)
        typed(dialog, str(wanted))
        yield from wait(lambda: control.GetValue() == wanted, 'time policy entered through native keyboard')
        press(dialog, wx.WXK_TAB)
        yield from wait(lambda: focused(dialog.thermal_uuid), 'Tab proceeds to existing thermal control')
        press(dialog, wx.WXK_TAB, wx.MOD_SHIFT)
        yield from wait(lambda: focused(control), 'Shift+Tab returns to time control')
        check('unsaved edit does not alter durable policy', broker.limits.production_seconds == expected
              and broker.policy_path.read_bytes() == before)
        dialog.buttons['save'].SetFocus()
        yield from wait(lambda: focused(dialog.buttons['save']), 'focus Save allowances')
        press(dialog, wx.WXK_SPACE)
        yield from wait(lambda: not dialog.controller.busy and not frame.working
                        and dialog.controller.policy.production_seconds == wanted
                        and broker.limits.production_seconds == wanted, 'actual controller saves durable time policy')
        check('all other policy limits unchanged', broker.limits.to_dict() == {
            **{k: v for k, v in prior.to_dict().items() if k != 'production_seconds'},
            **({'production_seconds': wanted} if wanted else {})})
        saved = json.loads(broker.policy_path.read_text(encoding='utf-8'))
        # The broker owns serialization. Check a fresh broker read plus exact portable representation.
        check('durable JSON equals the exact expected portable policy', saved == {
            'schema': 'carr-resource-policy/1', 'limits': broker.limits.to_dict()})
        check('disabled field omitted from portable policy', ('production_seconds' in saved['limits']) == bool(wanted))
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
