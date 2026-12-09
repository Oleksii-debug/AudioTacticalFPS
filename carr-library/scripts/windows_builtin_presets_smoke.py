"""Source-only native Windows probe for explicit built-in preset selection.

Uses real wx controls and synthetic role names. No audio devices or NVDA are
used; no application installation is required.
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic


def run(language='en'):
    import wx
    from carr_library.audio.builtin_effect_presets import builtin_effect_presets
    from carr_library.audio.effect_editing import RoleEffectEditor
    from carr_library.audio.production import parse_script
    from carr_library.ui.audio_effects import show_effect_editor
    from carr_library.ui.studio_labels import studio_text

    def tr(message, **values):
        return studio_text(language, message, **values)

    checks = []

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

    gui = wx.App(False)
    frame = wx.Frame(None, title='Synthetic preset probe')
    frame.Show()
    source = ('[role Ірина]\n[role Alice]\n[effect Ірина gain gain_db=-6]\n'
              '[effect Alice gain gain_db=-3]\nІрина: Точний текст.\nAlice: Same words.')
    presets = builtin_effect_presets()

    def drive(private, index, cancel_outer):
        editor = RoleEffectEditor(source)
        state = dict(phase='ready', active=True, error=None, dialog=None)
        timers = []
        deadline = monotonic() + 10

        def schedule():
            timers.append(wx.CallLater(20, poll))

        def children():
            return [w for w in wx.GetTopLevelWindows()
                    if isinstance(w, wx.Dialog) and w.IsModal()
                    and w.GetParent() is state['dialog']]

        def poll():
            if not state['active']:
                return
            try:
                if monotonic() > deadline:
                    raise TimeoutError('Native preset event sequence did not settle.')
                dialog = state['dialog']
                if not dialog or not dialog.IsModal():
                    schedule()
                    return
                fields, buttons = state['fields'], state['buttons']
                phase = state['phase']
                if phase == 'ready':
                    check('built-in preview control named and explicit',
                          buttons['builtin_preset'].GetName() == buttons['builtin_preset'].GetLabel()
                          and not buttons['apply_preset'].IsEnabled())
                    check('localized native target and preset controls',
                          dialog.GetName() == tr('Role and master effect chains')
                          and fields['role'].GetName() == tr('Effect chain target')
                          and fields['role'].GetString(editor.roles.index('Ірина')) == tr('Role: {name}', name='Ірина')
                          and fields['role'].GetString(len(editor.roles)) == tr('Master: entire programme')
                          and fields['master_mix'].GetName() == tr('Master dry wet mix from zero to one')
                          and fields['chain'].GetName() == tr('Effects in processing order')
                          and fields['preset_name'].GetName() == tr('Effect preset name')
                          and fields['preset_preview'].GetName() == tr('Loaded effect preset preview')
                          and state['status'].GetName() == tr('Effect editing status')
                          and buttons['accept'].GetLabel() == tr('Apply chain changes')
                          and buttons['cancel'].GetLabel() == tr('Cancel chain changes'))
                    fields['role'].SetSelection(editor.roles.index('Ірина'))
                    event = wx.CommandEvent(wx.EVT_CHOICE.typeId, fields['role'].GetId())
                    event.SetEventObject(fields['role'])
                    assert fields['role'].GetEventHandler().ProcessEvent(event)
                    state['phase'] = 'picker'
                    schedule()
                    press(buttons['builtin_preset'])
                    return
                if phase in ('picker', 'cancel_picker'):
                    modals = children()
                    if not modals:
                        schedule()
                        return
                    assert len(modals) == 1 and isinstance(modals[0], wx.SingleChoiceDialog)
                    picker = modals[0]
                    check('native preset picker has accessible name',
                          picker.GetName() == tr('Built-in voice presets'))
                    picker.SetSelection(index)
                    state['phase'] = 'preview' if phase == 'picker' else 'preserved'
                    schedule()
                    press(picker.FindWindowById(
                        wx.ID_OK if phase == 'picker' else wx.ID_CANCEL, parent=picker))
                    return
                if children():
                    schedule()
                    return
                if phase == 'preview':
                    check('selected preset is previewed, not applied',
                          fields['preset_name'].GetValue() == presets[index].name
                          and presets[index].name in fields['preset_preview'].GetValue()
                          and buttons['apply_preset'].IsEnabled()
                          and editor.script() == source)
                    state['preview'] = fields['preset_preview'].GetValue()
                    state['phase'] = 'cancel_picker'
                    schedule()
                    press(buttons['builtin_preset'])
                    return
                if phase == 'preserved':
                    check('cancelled second picker preserves admitted preview',
                          fields['preset_preview'].GetValue() == state['preview']
                          and buttons['apply_preset'].IsEnabled()
                          and editor.script() == source)
                    press(buttons['apply_preset'])
                    check('explicit apply replaces only the selected pending chain',
                          editor.effects('Ірина') == presets[index].effects
                          and editor.effects('Alice') == editor.plan.roles[editor.roles.index('Alice')].effects
                          and fields['chain'].GetCount() == len(presets[index].effects))
                    state['phase'] = 'settled'
                    schedule()
                    press(buttons['cancel' if cancel_outer else 'accept'])
                    return
                raise AssertionError('Outer modal did not settle: ' + state['status'].GetValue())
            except BaseException as exc:
                state['error'] = exc
                state['active'] = False
                for picker in children():
                    picker.EndModal(wx.ID_CANCEL)
                if state['dialog'] and state['dialog'].IsModal():
                    state['dialog'].EndModal(wx.ID_CANCEL)

        def ready(dialog, fields, buttons, status):
            state.update(dialog=dialog, fields=fields, buttons=buttons, status=status)
            schedule()

        try:
            result = show_effect_editor(frame, editor, private_root=private, on_ready=ready, language=language)
            if state['error']:
                raise state['error']
            check('outer modal returned after explicit confirmation', state['phase'] == 'settled')
            if cancel_outer:
                check('outer cancel returns no draft edit', result is None)
            else:
                plan = parse_script(result)
                before = parse_script(source)
                check('accepted script preserves dialogue and unselected role',
                      plan.scenes == before.scenes
                      and next(r for r in plan.roles if r.name == 'Ірина').effects == presets[index].effects
                      and next(r for r in plan.roles if r.name == 'Alice') ==
                          next(r for r in before.roles if r.name == 'Alice'))
        finally:
            state['active'] = False
            for timer in timers:
                timer.Stop()

    try:
        with TemporaryDirectory(prefix='res04-builtins-') as folder:
            for index in range(len(presets)):
                drive(Path(folder), index, False)
            drive(Path(folder), 0, True)
        print(json.dumps(dict(status='PASS', checks=len(checks), wx=wx.version(),
                              native_controls='PASS', language=language, nvda='NOT_RUN',
                              physical_devices='NOT_RUN'), sort_keys=True))
    finally:
        frame.Destroy()
        gui.Yield()
    return 0


if __name__ == '__main__':
    if os.name != 'nt':
        print('NOT_RUN: native Windows source probe')
        raise SystemExit(77)
    finished = Event()

    def watchdog():
        if not finished.wait(60):
            print('FAIL: native preset probe timed out', flush=True)
            os._exit(1)

    Thread(target=watchdog, daemon=True).start()
    try:
        raise SystemExit(run(os.environ.get('RES13_UI_LOCALE', 'en')))
    finally:
        finished.set()
