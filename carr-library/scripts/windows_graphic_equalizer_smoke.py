"""Actual wx numeric controls and explicit preset admission from source.

Synthetic scripts and programmatic wx events are used. This does not claim a
physical keypress, microphone, output device, listening session or NVDA result.
"""
import importlib.metadata
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread


def run(language='en'):
    import wx
    import carr_library
    from carr_library.audio.effect_editing import EffectPreset, RoleEffectEditor
    from carr_library.audio.graphic_equalizer import GRAPHIC_EQ_FREQUENCIES, graphic_equalizer_settings
    from carr_library.audio.models import Effect
    from carr_library.audio.production import parse_script
    from carr_library.ui.audio_effects import edit_graphic_equalizer, show_effect_editor
    from carr_library.ui.studio_labels import studio_text

    root = Path(__file__).resolve().parents[1]
    assert Path(carr_library.__file__).resolve().is_relative_to(root / 'src')
    assert not list(importlib.metadata.distributions(name='universal-research-library'))
    checks, errors = [], []

    def tr(message, **values):
        return studio_text(language, message, **values)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def guarded(function):
        def action(*args):
            try:
                function(*args)
            except BaseException as exc:
                errors.append(exc)
                # Settle the innermost child before its outer owner.
                dialogs = [window for window in wx.GetTopLevelWindows()
                           if isinstance(window, wx.Dialog) and window.IsModal()]
                for dialog in reversed(dialogs):
                    dialog.EndModal(wx.ID_CANCEL)
        return action

    def raise_errors():
        if errors:
            raise errors[0]

    app = wx.App(False)
    frame = wx.Frame(None, title='Graphic equalizer source control probe')
    frame.Show()
    custom = EffectPreset('Legacy custom', (Effect('equalizer', (('gain_db', -2),)),))
    before = custom.to_text()

    @guarded
    def numeric(dialog, entries, bypass, buttons, status):
        check('ten native text controls have frequency range and step names',
              len(entries) == 10 and all(isinstance(entry, wx.TextCtrl) and entry.GetName() == tr(
                  '{frequency} Hz gain ({minimum} to {maximum} dB; step {step})',
                  frequency=f'{frequency:g}', minimum=-12, maximum=12, step=.5)
                  for frequency, entry in zip(GRAPHIC_EQ_FREQUENCIES, entries)))
        check('custom legacy preset opens a neutral candidate without modification',
              all(entry.GetValue() == '0' for entry in entries) and custom.to_text() == before)
        check('localized native status bypass reset and preview names',
              dialog.GetName() == tr('Graphic equalizer preset')
              and status.GetName() == tr('Graphic equalizer status')
              and bypass.GetName() == tr('Bypass all bands and retain their gains')
              and all(button.GetName() == button.GetLabel() for button in buttons.values()))
        entries[5].ChangeValue('nan')
        press(buttons['preview'])
        check('invalid numeric gain retains the live modal', dialog.IsModal()
              and entries[5].GetValue() == 'nan' and bool(status.GetValue()))
        press(buttons['reset'])
        check('native reset makes every band neutral',
              all(entry.GetValue() == '0' for entry in entries) and not bypass.GetValue())
        for keycode, expected in ((wx.WXK_UP, '0.5'), (wx.WXK_DOWN, '0')):
            event = wx.KeyEvent(wx.EVT_KEY_DOWN.typeId)
            event.SetKeyCode(keycode)
            event.SetEventObject(entries[5])
            assert entries[5].GetEventHandler().ProcessEvent(event)
            check('programmatic native arrow changes the focused numeric gain',
                  entries[5].GetValue() == expected)
        entries[5].ChangeValue('3')
        entries[0].ChangeValue('-3')
        bypass.SetValue(True)
        press(buttons['preview'])

    try:
        preset = edit_graphic_equalizer(frame, existing=custom, language=language, on_ready=numeric)
        raise_errors()
        check('native preview returns typed bypassed gains and leaves custom record intact',
              graphic_equalizer_settings(preset.effects) == ((-3, 0, 0, 0, 0, 3, 0, 0, 0, 0), True)
              and custom.to_text() == before)

        @guarded
        def reopen(dialog, entries, bypass, buttons, status):
            check('reopening retains the ten gains and bypass',
                  entries[0].GetValue() == '-3' and entries[5].GetValue() == '3' and bypass.GetValue())
            press(buttons['cancel'])

        check('native cancel returns no preset edit', edit_graphic_equalizer(
            frame, existing=preset, language=language, on_ready=reopen) is None)
        raise_errors()

        source = '[effect Narrator gain gain_db=-2]\n[role Alice]\nNarrator: Точні слова.\nAlice: Same words.'
        for cancel_outer in (False, True):
            editor = RoleEffectEditor(source)

            @guarded
            def outer(dialog, fields, buttons, status):
                @guarded
                def nested():
                    children = [window for window in wx.GetTopLevelWindows()
                                if isinstance(window, wx.Dialog) and window.IsModal()
                                and window.GetParent() is dialog]
                    assert len(children) == 1
                    child = children[0]
                    assert child.GetName() == tr('Graphic equalizer preset')
                    named = {control.GetName(): control for control in child.GetChildren()}
                    gain = named[tr('{frequency} Hz gain ({minimum} to {maximum} dB; step {step})',
                                    frequency='1000', minimum=-12, maximum=12, step=.5)]
                    gain.ChangeValue('-6')
                    press(child.FindWindowById(wx.ID_OK, parent=child))

                wx.CallAfter(nested)
                press(buttons['graphic_preset'])
                raise_errors()
                check('outer graphic preview leaves the existing chain intact',
                      editor.script() == source and buttons['apply_preset'].IsEnabled())
                press(buttons['apply_preset'])
                check('explicit loaded-preset action changes one pending chain',
                      graphic_equalizer_settings(editor.effects('Narrator')) ==
                          ((0, 0, 0, 0, 0, -6, 0, 0, 0, 0), False)
                      and editor.effects('Alice') == () and editor.effects(None) == ())
                press(buttons['cancel' if cancel_outer else 'accept'])

            with TemporaryDirectory(prefix='res04-graphic-equalizer-') as folder:
                result = show_effect_editor(frame, editor, private_root=Path(folder),
                                            language=language, on_ready=outer)
            raise_errors()
            if cancel_outer:
                check('outer cancel returns no draft change', result is None)
            else:
                check('accepted chain preserves exact scene and role source',
                      parse_script(result).scenes == parse_script(source).scenes
                      and editor.original_script == source)
        print(json.dumps({'status': 'PASS', 'checks': len(checks), 'language': language,
                          'wx': wx.version(), 'native_numeric_controls': 'PASS',
                          'programmatic_key_events': 'PASS', 'physical_keyboard': 'NOT_RUN',
                          'nvda': 'NOT_RUN', 'physical_devices': 'NOT_RUN',
                          'application_installation': 'NOT_RUN'}, sort_keys=True))
    finally:
        frame.Destroy()
        app.Yield()
    return 0


if __name__ == '__main__':
    if os.name != 'nt':
        print('NOT_RUN: native Windows source control probe')
        raise SystemExit(77)
    finished = Event()

    def watchdog():
        if not finished.wait(45):
            print('FAIL: native graphic equalizer control probe timed out', flush=True)
            os._exit(1)

    Thread(target=watchdog, daemon=True).start()
    try:
        raise SystemExit(run(os.environ.get('RES13_UI_LOCALE', 'en')))
    finally:
        finished.set()
