"""Native Braille table selection, independent UIA/MSAA; no NVDA or file picker claims."""
import ctypes
import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_literature_matrix_providers import observe

EXPECTED = {
    'en': ('Choose a Braille translation table',
           'Choose the table for the language and grade of this text.',
           ('OK', 'Cancel')),
    'uk': ('Виберіть таблицю перетворення шрифту Брайля',
           'Виберіть таблицю відповідно до мови тексту та ступеня скорочення.',
           ('Гаразд (O)', 'Скасувати (C)')),
}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_braille_choice(language, monkeypatch):
    assert sys.platform == 'win32', 'Native Windows required'
    import wx
    from carr_library.reader.braille_export import TABLES
    from carr_library.ui.document_conversion import _BRAILLE_UK
    from carr_library.ui.research_actions import NativeDialogs
    from carr_library.ui.studio_dialog_language import dialog_translator

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic Braille choice')
    frame.ui_language = language
    frame.Show()
    app.Yield()
    tr = dialog_translator(frame, _BRAILLE_UK)
    title, prompt, buttons = EXPECTED[language]
    choices = tuple(tr(label) for _, label in TABLES)
    assert tr('Choose a Braille translation table') == title
    assert tr('Choose the table for the language and grade of this text.') == prompt
    original = wx.SingleChoiceDialog
    records, errors, focus, handles = [], [], [], []
    attempt = 0

    class Probe(original):
        def ShowModal(self):
            handles.append(int(self.GetHandle()))
            def inspect():
                try:
                    lists = [c for c in self.GetChildren() if isinstance(c, wx.ListBox)]
                    assert len(lists) == 1
                    box = lists[0]
                    assert tuple(box.GetStrings()) == choices
                    controls = (box, self.FindWindow(wx.ID_OK), self.FindWindow(wx.ID_CANCEL))
                    assert all(controls)
                    targets = [dict(language=language, control=key, hwnd=int(c.GetHandle()),
                                    expected_name=name, expected_uia_role=roles[0],
                                    expected_msaa_role=roles[1])
                               for c, key, name, roles in zip(
                                   controls, ('table', 'ok', 'cancel'), (prompt, *buttons),
                                   ((50008, 33), (50000, 43), (50000, 43)), strict=True)]
                    if attempt == 0:
                        rows = observe(app, targets, 20)
                        records.extend(rows)
                        for row in rows:
                            for provider in ('uia', 'msaa'):
                                p = row[provider]
                                assert p.get('result') == 'OBSERVED', row
                                assert p.get('name') == row['expected_name'], row
                                assert p.get('role') == row[f'expected_{provider}_role'], row
                        user32 = ctypes.windll.user32
                        user32.GetForegroundWindow.restype = ctypes.c_void_p
                        if int(user32.GetForegroundWindow() or 0) == handles[-1]:
                            focus.append('PASS' if wx.Window.FindFocus() == box else 'FAIL')
                        else:
                            focus.append('NOT_RUN: foreground unavailable')
                        self.SetSelection(2)
                        self.EndModal(wx.ID_OK)
                    else:
                        self.EndModal(wx.ID_CANCEL)
                except BaseException as exc:
                    errors.append(repr(exc))
                    if self.IsModal():
                        self.EndModal(wx.ID_CANCEL)
            wx.CallAfter(inspect)
            watchdog = wx.CallLater(35000, lambda: self.EndModal(wx.ID_CANCEL) if self.IsModal() else None)
            try:
                return super().ShowModal()
            finally:
                watchdog.Stop()

    monkeypatch.setattr(wx, 'SingleChoiceDialog', Probe)
    try:
        results = []
        for attempt in range(2):
            results.append(NativeDialogs().choose(frame, title, prompt, choices))
            app.Yield()
            user32 = ctypes.windll.user32
            user32.IsWindow.argtypes = [ctypes.c_void_p]
            deadline = time.monotonic() + 3
            while user32.IsWindow(handles[-1]) and time.monotonic() < deadline:
                app.Yield()
                time.sleep(.02)
            assert not user32.IsWindow(handles[-1])
        print(json.dumps(dict(language=language, records=records, errors=errors,
                              focus=focus, results=results, physical_keyboard='NOT_RUN',
                              actual_nvda='NOT_RUN', native_file_picker='NOT_RUN'), ensure_ascii=True))
        assert not errors, errors
        assert results == [2, None]
        assert len(records) == 3 and 'FAIL' not in focus
    finally:
        frame.Destroy()
        app.Yield()
