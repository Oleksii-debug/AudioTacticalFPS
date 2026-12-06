"""Windows source-only OCR options lifetime and independent provider checks."""
import ctypes
from ctypes import wintypes
import json
import sys
from unittest.mock import Mock

import pytest

from probe_literature_matrix_providers import observe
from probe_native_word_review import released


@pytest.fixture
def native(monkeypatch, tmp_path):
    if sys.platform != 'win32':
        pytest.skip('Native Windows required')
    import wx
    from carr_library.extract.ocr_languages import LanguageCatalog
    from carr_library.ui import ocr_language_dialog as module
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic OCR options host', size=(960, 820))
    frame.Show()
    app.Yield()
    discovery = Mock(return_value=LanguageCatalog(('eng', 'ukr'), 'Synthetic OCR', 'system_installation'))
    monkeypatch.setattr(module, 'discover_languages', discovery)
    try:
        yield wx, app, frame, module, discovery, tmp_path
    finally:
        frame.Destroy()
        app.Yield()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('point', ['controls', 'focus', 'queued_scan'])
def test_native_constructor_releases_window(native, monkeypatch, language, point):
    wx, app, frame, module, discovery, root = native
    frame.ui_language = language
    original_dialog, original_text, original_after = wx.Dialog, wx.TextCtrl, wx.CallAfter
    created = []
    fault = RuntimeError('synthetic OCR constructor ' + point)
    class TrackingDialog(original_dialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append((self, int(self.GetHandle())))
    class FaultText(original_text):
        def SetFocus(self):
            raise fault
    def queue_then_raise(callback, *args, **kwargs):
        original_after(callback, *args, **kwargs)
        if getattr(callback, '__name__', '') == 'rescan':
            raise fault
    monkeypatch.setattr(wx, 'Dialog', TrackingDialog)
    if point == 'controls':
        monkeypatch.setattr(wx, 'BoxSizer', Mock(side_effect=fault))
    elif point == 'focus':
        monkeypatch.setattr(wx, 'TextCtrl', FaultText)
    else:
        monkeypatch.setattr(wx, 'CallAfter', queue_then_raise)
    try:
        with pytest.raises(RuntimeError) as caught:
            module.create_ocr_dialog(frame, preset_root=root)
        assert caught.value is fault
        assert len(created) == 1 and created[0][1]
        assert released(app, created[0][1])
        app.Yield()
        discovery.assert_not_called()
        print(json.dumps(dict(language=language, point=point, hwnd_released=True,
                              late_scan_admitted=False), ensure_ascii=True))
    finally:
        for dialog, hwnd in created:
            if not released(app, hwnd):
                dialog.Destroy()
                app.Yield()


LABELS = {
    'en': ('Filter installed languages and scripts',
           'Manual OCR rotation (clockwise degrees)',
           'OCR model status and validation'),
    'uk': ('Фільтрувати встановлені мови й писемності',
           'Ручний поворот OCR за годинниковою стрілкою, градуси',
           'Стан і перевірка моделей OCR'),
}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_options_reopen_providers_and_single_acceptance(native, language):
    wx, app, frame, module, discovery, root = native
    frame.ui_language = language
    errors, records, focus = [], [], []
    for attempt in range(2):
        dialog = module.create_ocr_dialog(frame, preset_root=root)
        hwnd = int(dialog.GetHandle())
        def inspect():
            if not dialog.IsModal():
                return
            if dialog.busy or dialog.catalog is None:
                wx.CallLater(30, inspect)
                return
            try:
                assert dialog.IsShown() and dialog.ok.IsEnabled()
                if attempt == 0:
                    dialog.status.SetValue('Synthetic OCR status: Тест & source')
                    targets = []
                    controls = (dialog.filter, dialog.rotation, dialog.status)
                    roles = ((50004, 42), (50003, 46), (50004, 42))
                    for i, (control, name, role) in enumerate(zip(controls, LABELS[language], roles, strict=True)):
                        assert control.GetName() == name
                        accepted = [name]
                        if language == 'uk' and i < 2:
                            accepted.append(name + (' (F)' if i == 0 else ' (M)'))
                        target = dict(language=language, control=name, hwnd=int(control.GetHandle()),
                                      expected_names=accepted, expected_uia_role=role[0],
                                      expected_msaa_role=role[1], wx_enabled=bool(control.IsEnabled()))
                        if i == 2:
                            target.update(value_pattern='multiline', expected_value=control.GetValue(),
                                          expected_readonly=True)
                        targets.append(target)
                    dialog.filter.SetFocus()
                    user32 = ctypes.windll.user32
                    user32.GetForegroundWindow.restype = wintypes.HWND
                    owns = int(user32.GetForegroundWindow() or 0) == hwnd
                    rows = observe(app, targets, 20)
                    records.extend(rows)
                    for target, row in zip(targets, rows, strict=True):
                        for provider in ('uia', 'msaa'):
                            p = row[provider]
                            enabled = p.get('enabled') if provider == 'uia' else not bool(int(p.get('state', 1)) & 1)
                            assert p.get('result') == 'OBSERVED', (target, provider, p)
                            assert p.get('name') in target['expected_names'], (target, provider, p)
                            assert p.get('role') == target[f'expected_{provider}_role'], (target, provider, p)
                            assert enabled == target['wx_enabled'], (target, provider, p)
                            if 'expected_value' in target:
                                value = p.get('value_observation', {})
                                assert value.get('result') == 'OBSERVED' and value.get('complete') is True, (target, p)
                                assert value.get('value', '').replace('\r\n', '\n') == target['expected_value'], (target, p)
                    if owns and int(user32.GetForegroundWindow() or 0) == hwnd:
                        first = rows[0]
                        focus.append('PASS' if first['uia'].get('has_focus') and int(first['msaa'].get('state', 0)) & 4 else 'FAIL')
                    else:
                        focus.append('NOT_RUN: foreground not retained')
                button = dialog.ok
                button.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId()))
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
            outcome = dialog.ShowModal()
            assert not errors, errors
            assert outcome == wx.ID_OK and dialog.result is not None
            first_result = dialog.result
            dialog.accept()
            assert dialog.result is first_result
        finally:
            watchdog.Stop()
            dialog.Destroy()
            assert released(app, hwnd)
    assert discovery.call_count == 2
    print(json.dumps(dict(language=language, observations=records, focus=focus, errors=errors,
                          physical_keyboard='NOT_RUN', real_ocr='NOT_RUN', nvda='NOT_RUN'), ensure_ascii=True))
    assert len(records) == 3 and 'FAIL' not in focus
