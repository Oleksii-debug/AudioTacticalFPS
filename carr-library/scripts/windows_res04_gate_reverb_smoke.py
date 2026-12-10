"""Native source qualification of the original V3-05 gate and reverb controls.

Programmatic wx events, not physical keys, NVDA, listening, or device proof.
"""
import importlib.metadata
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread


def run(language):
    import wx
    import carr_library
    from carr_library.audio.effect_editing import RoleEffectEditor
    from carr_library.audio.models import effect_controls
    from carr_library.audio.production import parse_script
    from carr_library.reader.narration_text import NarrationDraft
    from carr_library.ui.audio_effects import show_effect_editor
    from carr_library.ui.studio_labels import studio_text

    root = Path(__file__).resolve().parents[1]
    assert Path(carr_library.__file__).resolve().is_relative_to(root / 'src')
    assert not list(importlib.metadata.distributions(name='universal-research-library'))
    app = wx.App(False)
    frame = wx.Frame(None, title='RES04 native gate and reverb')
    frame.Show()
    checks, errors = [], []

    def tr(message, **values):
        return studio_text(language, message, **values)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def dispatch(control, event_type):
        event = wx.CommandEvent(event_type.typeId, control.GetId())
        event.SetEventObject(control)
        assert control.GetEventHandler().ProcessEvent(event)

    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        dispatch(button, wx.EVT_BUTTON)

    def guarded(function):
        def invoke(*args):
            try:
                function(*args)
            except BaseException as exc:
                errors.append(exc)
                for window in reversed(wx.GetTopLevelWindows()):
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
        return invoke

    def raise_errors():
        if errors:
            raise errors[0]

    fields_to_labels = {'hold_ms': 'Gate hold', 'pre_delay_ms': 'Reverb pre-delay',
                        'damping': 'Reverb damping'}

    def nested_edit(dialog, button, kind, role, values, expected, *, cancel=False):
        @guarded
        def edit_child():
            children = [w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                        and w.IsModal() and w.GetParent() is dialog]
            assert len(children) == 1
            child = children[0]
            check(kind + ' localized modal name',
                  child.GetName() == tr('Parameters for {kind} on {role}', kind=kind, role=role))
            named = {w.GetName(): w for w in child.GetChildren() if isinstance(w, wx.TextCtrl)}
            definitions = effect_controls()[kind]
            check(kind + ' complete native numeric inventory', len(named) == len(definitions))
            for key, old in expected.items():
                spec = definitions[key]
                label = tr('{name} ({unit}; {minimum} to {maximum})',
                           name=tr(fields_to_labels[key]), unit=spec['unit'],
                           minimum=spec['minimum'], maximum=spec['maximum'])
                control = named[label]
                check(kind + ' named numeric ' + key, control.IsEnabled() and float(control.GetValue()) == old)
                if key in values:
                    control.ChangeValue(str(values[key]))
            press(child.FindWindowById(wx.ID_CANCEL if cancel else wx.ID_OK, parent=child))

        wx.CallAfter(edit_child)
        press(button)
        raise_errors()

    source = ('[role Narrator]\r\n[role Alice]\r\n'
              '[effect Narrator gate]\r\n[effect Narrator reverb]\r\n'
              '[effect Alice gain gain_db=-2]\r\n'
              'Narrator: Точний текст.\r\nAlice: Same exact words.\r\n')
    editor = RoleEffectEditor(source)

    @guarded
    def outer(dialog, fields, buttons, status):
        fields['role'].SetSelection(editor.targets.index('Narrator'))
        dispatch(fields['role'], wx.EVT_CHOICE)
        check('native role and effect inventory', fields['chain'].GetCount() == 2)
        original = editor.effects('Narrator')
        fields['chain'].SetSelection(0)
        dispatch(fields['chain'], wx.EVT_LISTBOX)
        nested_edit(dialog, buttons['edit'], 'gate', 'Narrator', {'hold_ms': 2001}, {'hold_ms': 0})
        check('invalid hold cannot change pending script', editor.script() == source and bool(status.GetValue()))
        nested_edit(dialog, buttons['edit'], 'gate', 'Narrator', {'hold_ms': 125}, {'hold_ms': 0}, cancel=True)
        check('native child cancel preserves legacy omission', editor.effects('Narrator') == original)
        nested_edit(dialog, buttons['edit'], 'gate', 'Narrator', {'hold_ms': 125}, {'hold_ms': 0})
        check('explicit hold edit keeps gate type and parameter', dict(editor.effects('Narrator')[0].parameters) == {'hold_ms': 125})
        press(buttons['bypass'])
        check('native bypass retains saved hold', not editor.effects('Narrator')[0].enabled
              and dict(editor.effects('Narrator')[0].parameters)['hold_ms'] == 125)
        fields['chain'].SetSelection(1)
        dispatch(fields['chain'], wx.EVT_LISTBOX)
        nested_edit(dialog, buttons['edit'], 'reverb', 'Narrator',
                    {'pre_delay_ms': 35, 'damping': .7}, {'pre_delay_ms': 0, 'damping': 0})
        check('native reverb settings are retained',
              dict(editor.effects('Narrator')[1].parameters) == {'pre_delay_ms': 35, 'damping': .7})
        press(buttons['accept'])

    try:
        with TemporaryDirectory(prefix='res04-gate-reverb-') as folder:
            result = show_effect_editor(frame, editor, private_root=Path(folder),
                                        language=language, on_ready=outer)
            raise_errors()
            check('native apply returns a modified draft', isinstance(result, str) and result != source)
            check('native apply preserves dialogue and unrelated role',
                  parse_script(result).scenes == parse_script(source).scenes
                  and RoleEffectEditor(result).effects('Alice') == RoleEffectEditor(source).effects('Alice'))
            draft = NarrationDraft(source, source_id='synthetic-res04-native-effects')
            check('apply records one reversible draft edit', draft.edit_text(result, reason='Native effect-chain edit'))
            restored = NarrationDraft.from_dict(draft.to_dict())
            check('roundtrip preserves original and edited source', restored.text == result and restored.source_text == source)
            check('undo restores the exact original', restored.undo() and restored.text == source)
            check('redo restores the exact edited draft', restored.redo() and restored.text == result)
            reopened = RoleEffectEditor(restored.text)

            @guarded
            def reopen(dialog, fields, buttons, status):
                fields['role'].SetSelection(reopened.targets.index('Narrator'))
                dispatch(fields['role'], wx.EVT_CHOICE)
                check('reopened native chain retains bypass and both effects',
                      fields['chain'].GetCount() == 2 and not reopened.effects('Narrator')[0].enabled)
                fields['chain'].SetSelection(0)
                dispatch(fields['chain'], wx.EVT_LISTBOX)
                nested_edit(dialog, buttons['edit'], 'gate', 'Narrator', {}, {'hold_ms': 125}, cancel=True)
                press(buttons['remove'])
                check('native remove leaves reverb in order', [e.kind for e in reopened.effects('Narrator')] == ['reverb'])
                nested_edit(dialog, buttons['edit'], 'reverb', 'Narrator', {},
                            {'pre_delay_ms': 35, 'damping': .7}, cancel=True)
                press(buttons['cancel'])

            rejected = show_effect_editor(frame, reopened, private_root=Path(folder),
                                          language=language, on_ready=reopen)
            raise_errors()
            check('outer cancel rejects removal and leaves saved draft exact',
                  rejected is None and restored.text == result and len(RoleEffectEditor(restored.text).effects('Narrator')) == 2)
        print(json.dumps({'status': 'PASS', 'language': language, 'checks': checks,
                          'wx': wx.version(), 'programmatic_wx_events': 'PASS',
                          'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN',
                          'physical_devices': 'NOT_RUN', 'listening': 'NOT_RUN',
                          'application_installation': 'NOT_RUN'}, ensure_ascii=False), flush=True)
    finally:
        frame.Destroy()
        app.Yield()


if __name__ == '__main__':
    if os.name != 'nt':
        raise SystemExit('FAIL: Windows native runner required')
    finished = Event()

    def watchdog():
        if not finished.wait(90):
            print('FAIL: native modal route timed out', flush=True)
            os._exit(1)

    Thread(target=watchdog, daemon=True).start()
    try:
        run(os.environ['RES13_UI_LOCALE'])
    finally:
        finished.set()
