"""Inspect native names and busy controls without loading voice weights.

Native wx flags and a dispatched button event are measured here. Physical
keyboard, NVDA and audible playback remain separate acceptance scopes.
"""

import argparse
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'language': args.language,
                          'reason': 'Windows wx controls are required.'}))
        return 77

    import wx

    from carr_library.ui.engine_settings import EngineSettingsDialog
    from carr_library.ui.voice_profiles import VoiceProfilesDialog

    app = wx.App(False)
    with TemporaryDirectory(prefix='resonance-voice-controls-') as temporary:
        frame = wx.Frame(None, title='Resonance voice reference controls acceptance')
        frame.library = SimpleNamespace(root=Path(temporary))
        frame.cancel_event = Event()
        frame.ui_language = args.language
        frame.working = False

        def run_job(title, perform, *, done, failed, **progress):
            done(perform())
            return True

        frame.run_job = run_job
        settings = references = None
        try:
            settings = EngineSettingsDialog(frame)
            references = VoiceProfilesDialog(frame, parent=settings.dialog)
            expected_name = ('Керовані голосові референси' if args.language == 'uk'
                             else 'Managed voice references')
            expected_status = ('Стан операції голосового профілю' if args.language == 'uk'
                               else 'Voice profile operation status')
            expected_prefix = 'Кількість профілів: 0.' if args.language == 'uk' else '0 profiles.'
            assert references.dialog.GetParent() is settings.dialog
            assert references.dialog.GetName() == expected_name
            assert settings.buttons['references'].GetName() == expected_name
            assert references.status.GetName() == expected_status
            assert references.status.GetValue().startswith(expected_prefix)
            assert references.fields['password'].GetWindowStyleFlag() & wx.TE_PASSWORD
            assert all(control.GetName() for control in references.fields.values())
            assert not references.buttons['bind'].IsEnabled()
            assert not references.buttons['save'].IsEnabled()
            assert not references.buttons['export'].IsEnabled()

            # Hold the ordinary read-only refresh at the existing frame-job
            # boundary so the native controls can be inspected while busy.
            pending = []
            def hold_job(title, perform, *, done, failed, **progress):
                frame.working = True
                pending.append((perform, done, failed))
                return True
            frame.run_job = hold_job
            references.refresh()
            assert references.session.busy and len(pending) == 1
            readable = {
                key: (references.fields[key].IsEnabled()
                      and bool(references.fields[key].GetWindowStyleFlag() & wx.TE_READONLY))
                for key in ('details', 'status')}
            locked = {key: not control.IsEnabled() for key, control in references.fields.items()
                      if key not in ('details', 'status')}
            assert all(readable.values()) and all(locked.values())
            stop = references.buttons['stop_preview']
            assert stop.IsEnabled() and references.buttons['cancel'].IsEnabled()
            assert references.buttons['close'].IsEnabled()
            before_status = references.status.GetValue()
            generation, preview_epoch = references.session.generation, references._preview_epoch
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, stop.GetId())
            event.SetEventObject(stop)
            handled = stop.GetEventHandler().ProcessEvent(event)
            assert handled and references._preview_epoch == preview_epoch + 1
            assert references.session.busy and references.session.generation == generation
            assert not references.session.cancel.is_set() and len(pending) == 1
            assert references.status.GetValue() == before_status
            perform, done, failed = pending.pop()
            try:
                result = perform()
            except Exception as exc:
                frame.working = False
                failed(exc)
                raise
            frame.working = False
            done(result)
            app.ProcessPendingEvents()
            assert not references.session.busy
            assert references.status.GetValue().startswith(expected_prefix)
            assert references.status.IsEnabled() and references.details.IsEnabled()

            print(json.dumps({'status': 'PASS', 'language': args.language, 'wx': wx.version(),
                              'settings_mnemonics': mnemonics(settings.dialog, wx),
                              'references_mnemonics': mnemonics(references.dialog, wx),
                              'fields': [control.GetName() for control in references.fields.values()],
                              'busy_readonly_controls': readable,
                              'busy_mutable_controls_locked': locked,
                              'native_stop_event_handled': bool(handled),
                              'profile_operation_completed_after_stop': not references.session.busy,
                              'audible_playback': 'NOT_RUN',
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
