"""Native wx ownership probe; fault injection and programmatic events, no NVDA claim."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import platform
import sys
import time
import traceback
from unittest.mock import patch


def run(output):
    if sys.platform != 'win32':
        print('NOT_RUN: Windows desktop required')
        return 77
    import wx
    from carr_library.audio import publishing
    from carr_library.ui.audio_publication import show_publication_options

    app = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = wx.Frame(None, title='Synthetic publication lifetime acceptance')
    app.SetTopWindow(frame)
    frame.Show()
    app.Yield()
    is_window = ctypes.WinDLL('user32', use_last_error=True).IsWindow
    is_window.argtypes = [wintypes.HWND]
    is_window.restype = wintypes.BOOL
    original_dialog, original_text = wx.Dialog, wx.TextCtrl
    all_cases, failures = [], []

    def probe(language, kind, stage=None, invalid=None):
        frame.ui_language = language
        created, fields_touched, callback_errors = [], [], []
        fault = RuntimeError('synthetic native setup fault: ' + str(stage))

        class TrackedDialog(original_dialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.receipt = dict(handle=int(self.GetHandle()), destroyed=0,
                                    destroy_events=0, shown=0, end_calls=[],
                                    initial_handle_live=bool(is_window(int(self.GetHandle()))),
                                    validation_cancel_observations=[])
                created.append(self.receipt)
                original_dialog.Bind(self, wx.EVT_WINDOW_DESTROY, self.on_destroy)

            def on_destroy(self, event):
                if event.GetEventObject() is self:
                    self.receipt['destroy_events'] += 1
                event.Skip()

            def fail(self, name):
                if hasattr(self, 'receipt') and stage == name:
                    raise fault

            def SetName(self, *args, **kwargs):
                self.fail('SetName')
                return super().SetName(*args, **kwargs)

            def CreateStdDialogButtonSizer(self, *args, **kwargs):
                self.fail('CreateStdDialogButtonSizer')
                return super().CreateStdDialogButtonSizer(*args, **kwargs)

            def SetSizer(self, *args, **kwargs):
                self.fail('SetSizer')
                return super().SetSizer(*args, **kwargs)

            def Bind(self, *args, **kwargs):
                self.fail('Bind')
                return super().Bind(*args, **kwargs)

            def ShowModal(self):
                self.receipt['shown'] += 1
                return super().ShowModal()

            def EndModal(self, value):
                self.receipt['end_calls'].append(int(value))
                return super().EndModal(value)

            def Destroy(self):
                self.receipt['destroyed'] += 1
                return super().Destroy()

        class TrackedText(original_text):
            def SetFocus(self):
                if stage == 'SetFocus':
                    raise fault
                fields_touched.append(('focus', self.GetName()))
                return super().SetFocus()

            def ChangeValue(self, value):
                fields_touched.append(('value', self.GetName()))
                return super().ChangeValue(value)

        def release():
            assert len(created) == 1, created
            receipt = created[0]
            assert receipt['handle'] and receipt['initial_handle_live'], receipt
            deadline = time.monotonic() + 5
            while is_window(receipt['handle']) and time.monotonic() < deadline:
                app.ProcessPendingEvents()
                loop.ProcessIdle()
                app.Yield()
                time.sleep(.01)
            assert receipt['destroyed'] == 1 and not is_window(receipt['handle']), receipt
            receipt['handle_released'] = not bool(is_window(receipt['handle']))
            # Native HWND release is the ownership oracle; the Python wrapper's
            # destroy event may not identify itself during deferred teardown.
            receipt['wx_destroy_event_observed'] = bool(receipt['destroy_events'])
            return receipt

        dialog_ref = []
        original_validator = publishing._text

        def cancel_during_validation(value, *args, **kwargs):
            if invalid is not None and dialog_ref:
                dialog = dialog_ref[0]
                if not dialog.receipt['validation_cancel_observations']:
                    dialog.EndModal(wx.ID_CANCEL)
                    dialog.receipt['validation_cancel_observations'].append(
                        dict(is_modal=bool(dialog.IsModal()), is_shown=bool(dialog.IsShown())))
                if invalid:
                    raise ValueError('Creator cannot be represented faithfully in XML.')
            return original_validator(value, *args, **kwargs)

        def ready(dialog, controls, status):
            try:
                assert stage is None, 'failed setup must never dispatch ready'
                dialog_ref.append(dialog)
                assert dialog.IsModal() and dialog.GetParent() is frame
                controls['language'].ChangeValue('uk')
                controls['creator'].ChangeValue('Author')
                if kind == 'daisy-2.02':
                    controls['publisher'].ChangeValue('Publisher')
                focus = wx.Window.FindFocus()
                assert focus and focus.GetHandle() == controls['language'].GetHandle(), 'Initial native focus differs'
                before = status.GetValue()
                touched = list(fields_touched)
                if invalid is None:
                    dialog.EndModal(wx.ID_CANCEL)
                else:
                    button = dialog.FindWindow(wx.ID_OK)
                    assert isinstance(button, wx.Button) and button.IsEnabled()
                    event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
                    event.SetEventObject(button)
                    assert button.GetEventHandler().ProcessEvent(event), 'Native button event was not handled'
                    assert dialog.receipt['validation_cancel_observations'], 'Validator hook not called'
                    assert dialog.receipt['end_calls'] == [wx.ID_CANCEL], dialog.receipt
                    assert status.GetValue() == before and fields_touched == touched, (status.GetValue(), fields_touched, touched)
            except BaseException as exc:
                callback_errors.append(traceback.format_exc())
            finally:
                if dialog.IsShown() and dialog.IsModal() and not dialog.receipt['end_calls']:
                    dialog.EndModal(wx.ID_CANCEL)

        with (patch.object(wx, 'Dialog', TrackedDialog),
              patch.object(wx, 'TextCtrl', TrackedText),
              patch.object(publishing, '_text', cancel_during_validation)):
            if stage is not None:
                try:
                    show_publication_options(frame, kind, on_ready=ready)
                except RuntimeError as exc:
                    assert exc is fault, exc
                else:
                    raise AssertionError('Expected injected setup failure')
                receipt = release()
                assert receipt['shown'] == 0 and not receipt['end_calls'], receipt
            else:
                actual = show_publication_options(frame, kind, on_ready=ready)
                receipt = release()
                assert actual is None and not callback_errors, (actual, receipt, callback_errors)
                assert receipt['shown'] == 1 and receipt['end_calls'] == [wx.ID_CANCEL], receipt
            assert not callback_errors, callback_errors
        return receipt

    def execute(language, kind, stage=None, invalid=None):
        entry = dict(language=language, format=kind, stage=stage, invalid=invalid)
        try:
            entry['receipt'] = probe(language, kind, stage, invalid)
            entry['result'] = 'PASS'
        except BaseException as exc:
            entry['result'] = 'FAIL'
            entry['error'] = traceback.format_exc()
            failures.append(entry)
            # Clean only windows owned by this isolated test process before continuing.
            for window in list(wx.GetTopLevelWindows()):
                if window is not frame:
                    if window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                    window.Destroy()
            app.ProcessPendingEvents()
            loop.ProcessIdle()
            app.Yield()
        all_cases.append(entry)

    try:
        for language in ('en', 'uk'):
            for kind in ('epub', 'daisy-2.02'):
                for stage in ('SetName', 'CreateStdDialogButtonSizer', 'SetSizer', 'Bind', 'SetFocus'):
                    execute(language, kind, stage=stage)
                    execute(language, kind)
                for invalid in (False, True):
                    execute(language, kind, invalid=invalid)
    finally:
        frame.Destroy()
        app.ProcessPendingEvents()
        loop.ProcessIdle()
        app.Yield()

    result = dict(platform=platform.platform(), python=sys.version, wx=wx.version(),
                  passed=sum(case['result'] == 'PASS' for case in all_cases),
                  failed=len(failures), cases=all_cases,
                  physical_keyboard='NOT_RUN', nvda='NOT_RUN', independent_reader='NOT_RUN',
                  braille='NOT_RUN', actual_export='NOT_RUN')
    Path(output).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'},
                     ensure_ascii=False), flush=True)
    for case in failures:
        print(json.dumps(case, ensure_ascii=False), flush=True)
    return int(bool(failures) or len(all_cases) != 48)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    raise SystemExit(run(parser.parse_args().output))
