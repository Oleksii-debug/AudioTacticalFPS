"""Native citation window lifetime and independent UIA/MSAA; synthetic input only."""
import ctypes
from ctypes import wintypes
import json
import sys
import time
from types import SimpleNamespace as N
from unittest.mock import Mock

import pytest

from probe_literature_matrix_providers import observe

@pytest.fixture
def native(tmp_path):
    if sys.platform != 'win32':
        pytest.skip('Native Windows required')
    import wx
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic CSL acceptance host', size=(960, 820))
    frame.Show()
    app.Yield()
    try:
        yield wx, app, frame, N(workspace='synthetic', library=N(root=tmp_path))
    finally:
        frame.Destroy()
        app.Yield()

def release_window(app, hwnd):
    user32 = ctypes.windll.user32
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    deadline = time.monotonic() + 3
    while user32.IsWindow(hwnd) and time.monotonic() < deadline:
        app.Yield()
        time.sleep(.02)
    return not user32.IsWindow(hwnd)

@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('point', ['name', 'focus'])
@pytest.mark.parametrize('owned', [False, True])
def test_native_failed_constructor_releases_window(native, monkeypatch, language, point, owned):
    wx, app, frame, controller = native
    from carr_library.ui import citation_styles_dialog as module
    frame.ui_language = language
    original_dialog, original_choice = wx.Dialog, wx.Choice
    created = []
    executor = Mock()
    monkeypatch.setattr(module, 'ThreadPoolExecutor', lambda **kwargs: executor)
    class TrackingDialog(original_dialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append((self, int(self.GetHandle())))
        def SetName(self, value):
            if point == 'name':
                raise RuntimeError('synthetic native name fault')
            return super().SetName(value)
    class TrackingChoice(original_choice):
        def SetFocus(self):
            if point == 'focus':
                raise RuntimeError('synthetic native focus fault')
            return super().SetFocus()
    monkeypatch.setattr(wx, 'Dialog', TrackingDialog)
    monkeypatch.setattr(wx, 'Choice', TrackingChoice)
    try:
        with pytest.raises(RuntimeError, match='synthetic native ' + point + ' fault'):
            module.create_citation_styles_dialog(frame, controller, executor=None if owned else executor)
        assert len(created) == 1 and created[0][1]
        assert release_window(app, created[0][1]), 'Native window survived failed construction'
        if owned:
            executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
        else:
            executor.shutdown.assert_not_called()
        print(json.dumps(dict(language=language, point=point, owned=owned, hwnd_released=True)))
    finally:
        for dialog, hwnd in created:
            if not release_window(app, hwnd):
                dialog.Destroy()
                app.Yield()

LABELS = {
    'en': ('Citation style', 'Formatted bibliography and citation examples',
           'Citation formatting status', 'Preview formatting', 'Close'),
    'uk': ('Стиль цитування', 'Оформлена бібліографія та приклади посилань',
           'Стан бібліографічного оформлення', 'Переглянути оформлення', 'Закрити'),
}

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_modal_provider_and_reopen(native, language):
    wx, app, frame, controller = native
    from carr_library.ui.citation_styles_dialog import create_citation_styles_dialog
    frame.ui_language = language
    errors, records, focus = [], [], []
    for attempt in range(2):
        dialog = create_citation_styles_dialog(frame, controller)
        hwnd = int(dialog.GetHandle())
        def inspect():
            try:
                assert dialog.IsModal() and dialog.IsShown()
                if attempt == 0:
                    controls = (dialog.style_choice, dialog.output, dialog.status,
                                dialog.generate, dialog.close_button)
                    roles = ((50003, 46), (50004, 42), (50004, 42), (50000, 43), (50000, 43))
                    targets = []
                    for i, (control, name, role) in enumerate(zip(controls, LABELS[language], roles, strict=True)):
                        assert control.GetName() == name
                        accepted = [name]
                        if language == 'uk' and i >= 3:
                            accepted.append(name + (' (P)' if i == 3 else ' (C)'))
                        target = dict(language=language, control=name, hwnd=int(control.GetHandle()),
                            expected_names=accepted, expected_uia_role=role[0],
                            expected_msaa_role=role[1], wx_enabled=bool(control.IsEnabled()))
                        if i in (1, 2):
                            target.update(value_pattern='multiline', expected_value=control.GetValue(),
                                          expected_readonly=True)
                        targets.append(target)
                    user32 = ctypes.windll.user32
                    user32.GetForegroundWindow.restype = wintypes.HWND
                    owned = int(user32.GetForegroundWindow() or 0) == hwnd
                    records.extend(observe(app, targets, 20))
                    for target, result in zip(targets, records, strict=True):
                        for provider in ('uia', 'msaa'):
                            p = result[provider]
                            enabled = p.get('enabled') if provider == 'uia' else not bool(int(p.get('state', 1)) & 1)
                            assert p.get('result') == 'OBSERVED', (target, provider, p)
                            assert p.get('name') in target['expected_names'], (target, provider, p)
                            assert p.get('role') == target[f'expected_{provider}_role'], (target, provider, p)
                            assert enabled == target['wx_enabled'], (target, provider, p)
                            if 'expected_value' in target:
                                value = p.get('value_observation', {})
                                assert value.get('result') == 'OBSERVED' and value.get('complete') is True, (target, p)
                                assert value.get('value', '').replace('\r\n', '\n') == target['expected_value'], (target, p)
                    if owned and int(user32.GetForegroundWindow() or 0) == hwnd:
                        first = records[0]
                        focus.append('PASS' if first['uia'].get('has_focus') and int(first['msaa'].get('state', 0)) & 4 else 'FAIL')
                    else:
                        focus.append('NOT_RUN: foreground not retained')
                button = dialog.close_button
                button.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId()))
                assert not dialog.IsShown() and not dialog.alive
                dialog.on_close()
                dialog.on_preview()
                assert dialog.pending is None and dialog.cancelled.is_set()
            except BaseException as exc:
                errors.append(repr(exc))
            finally:
                if dialog.IsModal() and dialog.IsShown():
                    dialog.EndModal(wx.ID_CANCEL)
        def abort():
            errors.append('native modal timeout')
            if dialog.IsModal() and dialog.IsShown():
                dialog.EndModal(wx.ID_CANCEL)
        watchdog = wx.CallLater(45000, abort)
        try:
            wx.CallAfter(inspect)
            assert dialog.ShowModal() == wx.ID_CANCEL
        finally:
            watchdog.Stop()
            dialog.Destroy()
            assert release_window(app, hwnd)
    print(json.dumps(dict(language=language, observations=records, focus=focus, errors=errors,
                          programmatic_close='PASS' if not errors else 'FAIL',
                          physical_keyboard='NOT_RUN', nvda='NOT_RUN'), ensure_ascii=True))
    assert not errors, errors
    assert len(records) == 5
    assert 'FAIL' not in focus
