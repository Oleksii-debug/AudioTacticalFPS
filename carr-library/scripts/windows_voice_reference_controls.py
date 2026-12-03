"""Inspect native names, mnemonics and review gates without loading voice weights."""

import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace


def mnemonics(window, wx):
    keys = {}
    pending = list(window.GetChildren())
    while pending:
        item = pending.pop()
        if isinstance(item, wx.TopLevelWindow):
            continue
        pending.extend(item.GetChildren())
        if not isinstance(item, (wx.Button, wx.CheckBox, wx.StaticText)):
            continue
        caption = item.GetLabel()
        match = re.search(r'(?<!&)&([A-Za-z])', caption)
        if match:
            key = match.group(1).lower()
            assert key not in keys, (keys.get(key), caption)
            keys[key] = caption
    return keys


def main():
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Windows wx controls are required.'}))
        return 77

    import wx

    from carr_library.ui.engine_settings import EngineSettingsDialog
    from carr_library.ui.voice_profiles import VoiceProfilesDialog

    app = wx.App(False)
    with TemporaryDirectory(prefix='resonance-voice-controls-') as temporary:
        frame = wx.Frame(None, title='Resonance voice reference controls acceptance')
        frame.library = SimpleNamespace(root=Path(temporary))
        frame.cancel_event = Event()

        def run_job(title, perform, *, done, failed, **progress):
            done(perform())
            return True

        frame.run_job = run_job
        settings = references = None
        try:
            settings = EngineSettingsDialog(frame)
            references = VoiceProfilesDialog(frame, parent=settings.dialog)
            assert references.dialog.GetParent() is settings.dialog
            assert references.dialog.GetName() == 'Managed voice references'
            assert settings.buttons['references'].GetName() == 'Managed voice references'
            assert references.status.GetName() == 'Voice profile operation status'
            assert references.status.GetValue().startswith('0 profiles.')
            assert references.fields['password'].GetWindowStyleFlag() & wx.TE_PASSWORD
            assert all(control.GetName() for control in references.fields.values())
            assert not references.buttons['bind'].IsEnabled()
            assert not references.buttons['save'].IsEnabled()
            assert not references.buttons['export'].IsEnabled()
            print(json.dumps({'status': 'PASS', 'wx': wx.version(),
                              'settings_mnemonics': mnemonics(settings.dialog, wx),
                              'references_mnemonics': mnemonics(references.dialog, wx),
                              'fields': [control.GetName() for control in references.fields.values()],
                              'manual_nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN'}), flush=True)
        finally:
            if references is not None:
                references.dialog.Destroy()
            if settings is not None:
                settings.dialog.Destroy()
            frame.Destroy()
            app.ProcessPendingEvents()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
