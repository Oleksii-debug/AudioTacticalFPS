"""Windows source-only Word review UI: no live Office, NVDA or user files."""
import ctypes
from ctypes import wintypes
from hashlib import sha256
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
    from carr_library.application import LibraryApp
    from carr_library.ui.academic_library_dialog import AcademicController
    from carr_library.citations.bibliography_workbench import BibliographyWorkbench, StylePreview
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic Word review host', size=(960, 820))
    frame.Show()
    app.Yield()
    library = LibraryApp(tmp_path / 'synthetic')
    workspace = library.create_workspace('Synthetic Word sources')
    controller = AcademicController(library, workspace)
    row = controller.create(dict(title='Тестова книга', authors=('Smith, Jane',), year='2020'))
    snapshot = controller.export(identity=row.id, format='csl-json', include_notes=False)
    preview = StylePreview(workspace, row.id, sha256(snapshot.encode('utf-8')).hexdigest(),
                           'apa', 'en-US', 'literal', ('Тестова книга',), None)
    worker = Mock()
    try:
        yield wx, app, frame, BibliographyWorkbench(controller), preview, worker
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
@pytest.mark.parametrize('point', ['name', 'focus'])
def test_word_native_constructor_failure(native, monkeypatch, language, point):
    wx, app, frame, workbench, preview, worker = native
    from carr_library.ui.word_citations_dialog import create_word_citation_dialog
    frame.ui_language = language
    original_dialog, original_button = wx.Dialog, wx.Button
    created = []
    class TrackingDialog(original_dialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append((self, int(self.GetHandle())))
    class TrackingButton(original_button):
        def SetName(self, value):
            if point == 'name':
                raise RuntimeError('synthetic native name fault')
            return super().SetName(value)
        def SetFocus(self):
            if point == 'focus':
                raise RuntimeError('synthetic native focus fault')
            return super().SetFocus()
    monkeypatch.setattr(wx, 'Dialog', TrackingDialog)
    monkeypatch.setattr(wx, 'Button', TrackingButton)
    try:
        with pytest.raises(RuntimeError, match='synthetic native ' + point + ' fault'):
            create_word_citation_dialog(frame, workbench, preview, executor=worker, guard=lambda: None)
        assert len(created) == 1 and created[0][1]
        assert released(app, created[0][1])
        assert worker.mock_calls == []
        print(json.dumps(dict(language=language, point=point, hwnd_released=True)))
    finally:
        for dialog, hwnd in created:
            if not released(app, hwnd):
                dialog.Destroy()
                app.Yield()


LABELS = {
    'en': ('Word operation', 'Read-only Word inspection and change preview',
           'Read-only managed Word document references', 'Word citation operation status',
           'Inspect already-open Word document'),
    'uk': ('Операція Word', 'Перевірка Word і попередній перегляд змін лише для читання',
           'Керовані бібліографічні посилання документа Word лише для читання',
           'Стан операції цитування Word', 'Перевірити вже відкритий документ Word'),
}
CAPTIONS = {'en': ['Inspect active Word document'],
            'uk': ['Перевірити активний документ Word (N)', 'Перевірити активний документ Word']}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_word_native_providers_reopen_and_close(native, language):
    wx, app, frame, workbench, preview, worker = native
    from carr_library.ui.word_citations_dialog import create_word_citation_dialog
    frame.ui_language = language
    records, errors, focus = [], [], []
    for attempt in range(2):
        dialog = create_word_citation_dialog(frame, workbench, preview, executor=worker, guard=lambda: None)
        hwnd = int(dialog.GetHandle())
        def inspect():
            try:
                assert dialog.IsModal() and dialog.IsShown()
                assert not dialog.apply_button.IsEnabled()
                if attempt == 0:
                    dialog.output.SetValue('Synthetic preview: Тестова книга & source')
                    dialog.references_output.SetValue('[{"title":"Тестова книга"}]')
                    controls = (dialog.action, dialog.output, dialog.references_output,
                                dialog.status, dialog.inspect)
                    roles = ((50003, 46), (50004, 42), (50004, 42), (50004, 42), (50000, 43))
                    targets = []
                    for i, (control, name, role) in enumerate(zip(controls, LABELS[language], roles, strict=True)):
                        assert control.GetName() == name
                        accepted = [name] + (CAPTIONS[language] if i == 4 else [])
                        target = dict(language=language, control=name, hwnd=int(control.GetHandle()),
                            expected_names=accepted, expected_uia_role=role[0],
                            expected_msaa_role=role[1], wx_enabled=bool(control.IsEnabled()))
                        if i in (1, 2, 3):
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
                        first = rows[-1]
                        focus.append('PASS' if first['uia'].get('has_focus') and int(first['msaa'].get('state', 0)) & 4 else 'FAIL')
                    else:
                        focus.append('NOT_RUN: foreground not retained')
                button = dialog.close_button
                button.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId()))
                assert not dialog.alive
                dialog.on_close()
                dialog.on_preview()
                assert dialog.pending is None and dialog.cancelled.is_set()
                assert worker.mock_calls == []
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
            assert released(app, hwnd)
    print(json.dumps(dict(language=language, observations=records, focus=focus, errors=errors,
                          physical_keyboard='NOT_RUN', word='NOT_RUN', nvda='NOT_RUN'), ensure_ascii=True))
    assert not errors, errors
    assert len(records) == 5
    assert 'FAIL' not in focus
