"""Real Windows wx modal lifetimes. Programmatic events, no NVDA or keyboard claim."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import platform
import sys
import time
import traceback
from types import SimpleNamespace
from unittest.mock import patch


def run(output):
    if sys.platform != 'win32':
        print('NOT_RUN: Windows desktop required')
        return 77
    import wx
    from carr_library.audio.models import Clip, Marker, ProductionPlan
    from carr_library.ui.audio_clips import show_clip_editor
    from carr_library.ui.audio_markers import show_marker_editor

    app = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = wx.Frame(None, title='Synthetic clip/marker modal acceptance')
    app.SetTopWindow(frame)
    frame.Show()
    app.Yield()
    is_window = ctypes.WinDLL('user32', use_last_error=True).IsWindow
    is_window.argtypes = [wintypes.HWND]
    is_window.restype = wintypes.BOOL
    original_dialog, original_choice = wx.Dialog, wx.Choice
    results = []

    def fixture(kind):
        if kind == 'clip':
            clip = Clip('clip-one', 'retained.wav', title='Original {A}&', duration=.5)
            return SimpleNamespace(scenes=(SimpleNamespace(
                id='scene-a', title='Scene', clips=(clip,), minimum_duration=1),))
        plan = object.__new__(ProductionPlan)
        for key, value in dict(input_kind='script', sample_rate=48000,
                               scenes=(SimpleNamespace(id='scene-a', title='Scene'),),
                               markers=(Marker('marker-a', 'scene-a', .5, 'Original {A}&'),)).items():
            object.__setattr__(plan, key, value)
        return plan

    def send(control, binder):
        event = wx.CommandEvent(binder.typeId, control.GetId())
        event.SetEventObject(control)
        assert control.GetEventHandler().ProcessEvent(event), 'Native event not handled'

    def probe(language, kind, scenario):
        frame.ui_language = language
        receipts, errors, dialogs = [], [], []
        fault = RuntimeError('synthetic native setup fault: ' + scenario)
        armed = False

        class TrackedDialog(original_dialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.receipt = dict(handle=int(self.GetHandle()), destroyed=0, shown=0,
                                    end_calls=[], hide_observations=[])
                self.receipt['initial_handle_live'] = bool(is_window(self.receipt['handle']))
                receipts.append(self.receipt)

            def fail(self, stage):
                if hasattr(self, 'receipt') and scenario == stage:
                    raise fault

            def SetName(self, *args, **kwargs):
                self.fail('SetName')
                return super().SetName(*args, **kwargs)

            def SetSizer(self, *args, **kwargs):
                self.fail('SetSizer')
                return super().SetSizer(*args, **kwargs)

            def Bind(self, *args, **kwargs):
                self.fail('Bind')
                return super().Bind(*args, **kwargs)

            def ShowModal(self):
                self.receipt['shown'] += 1
                def timeout():
                    errors.append('Modal watchdog fired')
                    if self.IsModal() and self.IsShown():
                        self.EndModal(wx.ID_CANCEL)
                timer = wx.CallLater(5000, timeout)
                try:
                    return super().ShowModal()
                finally:
                    timer.Stop()

            def EndModal(self, value):
                self.receipt['end_calls'].append(int(value))
                answer = super().EndModal(value)
                self.receipt['hide_observations'].append(
                    dict(is_modal=bool(self.IsModal()), is_shown=bool(self.IsShown())))
                return answer

            def Destroy(self):
                self.receipt['destroyed'] += 1
                return super().Destroy()

        class TrackedChoice(original_choice):
            def Bind(self, *args, **kwargs):
                # The clip editor binds its choice/button controls, not the dialog.
                if scenario == 'Bind':
                    raise fault
                return super().Bind(*args, **kwargs)

            def SetFocus(self):
                if scenario == 'SetFocus':
                    raise fault
                return super().SetFocus()

        def current():
            if armed and dialogs[0].IsShown():
                dialogs[0].EndModal(wx.ID_CANCEL)
                if scenario == 'current-error':
                    raise InterruptedError('Cancelled')

        def ready(dialog, controls, buttons, status):
            nonlocal armed
            try:
                dialogs.append(dialog)
                assert dialog.IsModal() and dialog.IsShown()
                focus = wx.Window.FindFocus()
                dialog.receipt['initial_focus'] = int(focus.GetHandle()) if focus else None
                dialog.receipt['expected_focus'] = int(controls['scene'].GetHandle())
                assert dialog.receipt['initial_focus'] == dialog.receipt['expected_focus']
                key = 'title' if kind == 'clip' else 'label'
                controls[key].ChangeValue('Sentinel {A}&')
                before = status.GetValue()
                if scenario == 'duplicate':
                    send(buttons['edit'], wx.EVT_BUTTON)
                    assert not dialog.IsShown()
                    send(buttons['remove'], wx.EVT_BUTTON)
                    assert dialog.receipt['end_calls'] == [wx.ID_OK]
                elif scenario in ('current-cancel', 'current-error'):
                    armed = True
                    send(buttons['edit'], wx.EVT_BUTTON)
                    assert dialog.receipt['end_calls'] == [wx.ID_CANCEL]
                else:
                    dialog.EndModal(wx.ID_CANCEL)
                    assert not dialog.IsShown()
                    if scenario == 'late-action':
                        send(buttons['remove'], wx.EVT_BUTTON)
                    elif scenario == 'late-selection':
                        send(controls['clip' if kind == 'clip' else 'marker'], wx.EVT_CHOICE)
                        assert controls[key].GetValue() == 'Sentinel {A}&'
                    assert dialog.receipt['end_calls'] == [wx.ID_CANCEL]
                assert status.GetValue() == before
            except BaseException:
                errors.append(traceback.format_exc())
            finally:
                if dialog.IsModal() and dialog.IsShown():
                    dialog.EndModal(wx.ID_CANCEL)

        def invoke():
            plan = fixture(kind)
            if kind == 'clip':
                return show_clip_editor(frame, plan, selected_id='clip-one', on_ready=ready)
            return show_marker_editor(frame, plan, selected_id='marker-a', current=current,
                                      on_ready=ready)

        setup_fault = scenario in ('SetName', 'SetSizer', 'Bind', 'SetFocus')
        actual = None
        with patch.object(wx, 'Dialog', TrackedDialog), patch.object(wx, 'Choice', TrackedChoice):
            if setup_fault:
                try:
                    invoke()
                except RuntimeError as exc:
                    assert exc is fault, exc
                else:
                    raise AssertionError('Expected injected setup fault')
            else:
                actual = invoke()
        assert len(receipts) == 1, receipts
        receipt = receipts[0]
        deadline = time.monotonic() + 5
        while is_window(receipt['handle']) and time.monotonic() < deadline:
            app.ProcessPendingEvents()
            loop.ProcessIdle()
            app.Yield()
            time.sleep(.01)
        assert receipt['initial_handle_live'] and receipt['destroyed'] == 1, receipt
        assert not is_window(receipt['handle']), receipt
        receipt['handle_released'] = True
        assert not errors, errors
        if setup_fault:
            assert receipt['shown'] == 0 and not receipt['end_calls'], receipt
        elif scenario == 'duplicate':
            assert actual['action'] == 'edit', actual
            assert actual['clip_id' if kind == 'clip' else 'marker_id'] == (
                'clip-one' if kind == 'clip' else 'marker-a'), actual
            actual_title = actual['values']['title'] if kind == 'clip' else actual['label']
            assert actual_title == 'Sentinel {A}&', actual
            assert receipt['end_calls'] == [wx.ID_OK], receipt
        else:
            assert actual is None and receipt['end_calls'] == [wx.ID_CANCEL], receipt
        return receipt

    def execute(language, kind, scenario):
        entry = dict(language=language, kind=kind, scenario=scenario)
        try:
            entry['receipt'] = probe(language, kind, scenario)
            entry['result'] = 'PASS'
        except BaseException:
            entry['result'] = 'FAIL'
            entry['error'] = traceback.format_exc()
            for window in list(wx.GetTopLevelWindows()):
                if window is not frame:
                    if window.IsModal() and window.IsShown():
                        window.EndModal(wx.ID_CANCEL)
                    window.Destroy()
            app.ProcessPendingEvents()
            loop.ProcessIdle()
            app.Yield()
        results.append(entry)
    try:
        for language in ('en', 'uk'):
            for kind in ('clip', 'marker'):
                for scenario in ('late-action', 'late-selection', 'duplicate'):
                    execute(language, kind, scenario)
            for scenario in ('current-cancel', 'current-error'):
                execute(language, 'marker', scenario)
            for scenario in ('SetName', 'SetSizer', 'Bind', 'SetFocus'):
                execute(language, 'clip', scenario)
                execute(language, 'clip', 'reopen')
    finally:
        frame.Destroy()
        app.ProcessPendingEvents()
        loop.ProcessIdle()
        app.Yield()
    result = dict(platform=platform.platform(), python=sys.version, wx=wx.version(),
                  passed=sum(case['result'] == 'PASS' for case in results),
                  failed=sum(case['result'] == 'FAIL' for case in results), cases=results,
                  physical_keyboard='NOT_RUN', nvda='NOT_RUN', braille='NOT_RUN',
                  actual_file_picker='NOT_RUN', independent_reader='NOT_RUN')
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'},
                     ensure_ascii=False), flush=True)
    for entry in results:
        if entry['result'] != 'PASS':
            print(json.dumps(entry, ensure_ascii=False), flush=True)
    return int(result['failed'] != 0 or len(results) != 32)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    raise SystemExit(run(parser.parse_args().output))
