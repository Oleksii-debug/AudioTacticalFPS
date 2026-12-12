"""Native Windows source probe, synthetic player/paths; no physical keyboard or NVDA."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace as N
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, str(Path.cwd() / 'tests' / 'ui'))
from probe_literature_matrix_providers import observe


@pytest.fixture
def native(tmp_path):
    if sys.platform != 'win32':
        pytest.fail('Native Windows required; do not credit a skipped probe')
    import wx
    from carr_library.ui import media_overlay_dialog as module
    from carr_library.ui import operation_progress
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic synchronized reading', size=(960, 820))
    frame.library = N(root=tmp_path)
    frame.Show()
    app.Yield()
    player = Mock()
    player.native = None
    registration = Mock()
    progress = N(register_player=lambda _: registration)
    try:
        with patch.object(module, 'WavePlayer', return_value=player), patch.object(
                operation_progress, 'operation_progress_for', return_value=progress):
            yield wx, app, frame, module, player, registration
    finally:
        frame.Destroy()
        app.Yield()


def released(app, hwnd):
    user32 = ctypes.windll.user32
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    deadline = time.monotonic() + 3
    while user32.IsWindow(hwnd) and time.monotonic() < deadline:
        app.Yield()
        time.sleep(.02)
    return not user32.IsWindow(hwnd)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_failed_constructor_releases_window_and_owners(native, monkeypatch, language):
    wx, app, frame, module, player, registration = native
    frame.ui_language = language
    original_dialog, original_timer = wx.Dialog, wx.Timer
    created = []
    primary = RuntimeError('synthetic native timer start failure')
    class TrackingDialog(original_dialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append((self, int(self.GetHandle())))
    class FailingTimer(original_timer):
        def Start(self, *args, **kwargs):
            raise primary
        def Stop(self):
            super().Stop()
            raise RuntimeError('synthetic secondary timer cleanup failure')
    monkeypatch.setattr(wx, 'Dialog', TrackingDialog)
    monkeypatch.setattr(wx, 'Timer', FailingTimer)
    try:
        with pytest.raises(RuntimeError) as caught:
            module.MediaOverlayDialog(frame)
        assert caught.value is primary
        assert any('secondary timer cleanup' in note for note in primary.__notes__)
        assert len(created) == 1 and created[0][1]
        assert released(app, created[0][1])
        player.close.assert_called_once_with()
        registration.assert_called_once_with()
        print(json.dumps(dict(language=language, hwnd_released=True, original_error=True, all_remaining_owners=True)))
    finally:
        for dialog, hwnd in created:
            if not released(app, hwnd):
                dialog.Destroy()
                app.Yield()


EXPECTED = {
    'en': ('Selected synchronized publication', 'Read-only measured publication text',
           'Recorded source mapping; quotation approval is separate', 'Publication reading status'),
    'uk': ('Вибране синхронізоване видання', 'Виміряний текст видання, лише для читання',
           'Прив’язка до джерела запису; цитата підтверджується окремо', 'Стан читання видання'),
}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_modal_reopen_and_independent_providers(native, monkeypatch, language):
    wx, app, frame, module, player, registration = native
    frame.ui_language = language
    records, focus, errors, nested = [], [], [], []
    original_dialog = wx.Dialog
    for attempt in range(2):
        reader = module.MediaOverlayDialog(frame)
        hwnd = int(reader.dialog.GetHandle())
        def inspect():
            try:
                assert reader.dialog.IsModal() and reader.dialog.IsShown()
                assert reader.controls['load'].IsEnabled()
                assert not reader.controls['play'].IsEnabled()
                if attempt == 0:
                    reader.text.ChangeValue('Synthetic text: Україна & source')
                    reader.mapping.ChangeValue('source: {literal}')
                    reader._say('Playback verification cancelled.')
                    expected_status = ('Перевірку відтворення скасовано.' if language == 'uk'
                                       else 'Playback verification cancelled.')
                    assert reader.status.GetValue() == expected_status
                    controls = (reader.path, reader.text, reader.mapping, reader.status)
                    targets = []
                    for i, (control, name) in enumerate(zip(controls, EXPECTED[language], strict=True)):
                        assert control.GetName() == name
                        target = dict(language=language, control=name, hwnd=int(control.GetHandle()),
                                      expected_names=[name], expected_uia_role=50004,
                                      expected_msaa_role=42, wx_enabled=bool(control.IsEnabled()))
                        if i:
                            target.update(value_pattern='multiline', expected_value=control.GetValue(),
                                          expected_readonly=True)
                        targets.append(target)
                    user32 = ctypes.windll.user32
                    user32.GetForegroundWindow.restype = wintypes.HWND
                    owns = int(user32.GetForegroundWindow() or 0) == hwnd
                    rows = observe(app, targets, 20)
                    records.extend(rows)
                    for target, result in zip(targets, rows, strict=True):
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
                    if owns and int(user32.GetForegroundWindow() or 0) == hwnd:
                        control = wx.Window.FindFocus()
                        while control is not None and control is not reader.dialog:
                            control = control.GetParent()
                        focus.append('PASS' if control is reader.dialog else 'FAIL')
                    else:
                        focus.append('NOT_RUN: foreground not retained')
                    # Real nested wx modal, synthetic file result. The actual OS
                    # file chooser remains a separate manual acceptance step.
                    reader.path.ChangeValue('prior.epub')
                    created = []
                    class Picker(original_dialog):
                        def __init__(self, parent, title, **kwargs):
                            super().__init__(parent, title=title)
                            created.append(int(self.GetHandle()))
                        def GetPath(self):
                            return 'synthetic.epub'
                        def ShowModal(self):
                            def settle():
                                reader.choose()
                                reader.load()
                                reader._cancel_media()  # revoke selection intent
                                self.EndModal(wx.ID_OK)
                            wx.CallAfter(settle)
                            return super().ShowModal()
                    with patch.object(wx, 'FileDialog', Picker):
                        reader.choose()
                    assert len(created) == 1
                    assert reader.path.GetValue() == 'prior.epub'
                    assert reader.future is None and not reader._choosing
                    assert released(app, created[0])
                    nested.append('PASS')
                button = reader.controls['close']
                button.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId()))
            except BaseException as exc:
                errors.append(repr(exc))
                reader.close()
        def abort():
            errors.append('native modal timeout')
            if reader.dialog.IsModal() and reader.dialog.IsShown():
                reader.dialog.EndModal(wx.ID_CANCEL)
        watchdog = wx.CallLater(45000, abort)
        try:
            reader.on_ready = lambda _: inspect()
            reader.show()
        finally:
            watchdog.Stop()
        assert reader.closed and reader.destroyed
        assert released(app, hwnd)
    print(json.dumps(dict(language=language, observations=records, focus=focus, nested=nested,
                          errors=errors, physical_keyboard='NOT_RUN', native_file_picker='NOT_RUN',
                          actual_nvda='NOT_RUN', independent_reader='NOT_RUN'), ensure_ascii=True))
    assert not errors, errors
    assert len(records) == 4 and nested == ['PASS']
    assert 'FAIL' not in focus
    assert player.close.call_count == 2 and registration.call_count == 2
