"""Installed Windows audio-effect dialogs with real named wx controls.

Run with the installed application's Python: -I this_file.py --native.
Only synthetic role names and numeric values are used. Signal rendering and
screen-reader speech have their separate acceptance checks.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from threading import Event, Thread
from time import monotonic
import traceback


def drive_chain(wx, show_editor, frame, editor, *, private_root, check, cancel=False):
    """Drive visible controls on separate event turns, including nested dialogs."""
    state = {'active': True, 'dialog': None, 'fields': None, 'buttons': None,
             'status': None, 'phase': 'ready', 'complete': False, 'error': None}
    timers = []
    deadline = monotonic() + 15

    def schedule():
        timers.append(wx.CallLater(25, poll))

    def press(button):
        if not isinstance(button, wx.Button) or not button.IsEnabled():
            raise AssertionError('The effect editor action is not an enabled native button.')
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        if not button.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The effect editor button event was not handled.')

    def choose(control, index, event_type):
        control.SetSelection(index)
        event = wx.CommandEvent(event_type.typeId, control.GetId())
        event.SetEventObject(control)
        if not control.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The effect editor selection event was not handled.')

    def nested():
        return [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.IsModal()
                and window.GetParent() is state['dialog']]

    def dismiss():
        for window in nested():
            window.EndModal(wx.ID_CANCEL)
        dialog = state['dialog']
        if dialog is not None and dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    def poll():
        if not state['active']:
            return
        try:
            if monotonic() >= deadline:
                raise TimeoutError('The native effect-chain sequence exceeded its deadline.')
            dialog, fields, buttons, phase = (
                state['dialog'], state['fields'], state['buttons'], state['phase'])
            if dialog is None or not dialog.IsModal() or not dialog.IsShown():
                schedule()
                return
            if dialog.GetParent() is not frame:
                raise AssertionError('The effect editor belongs to another native parent.')
            if phase == 'ready':
                check('named native chain window', dialog.GetName() == 'Role and master effect chains')
                check('native role and effect-order controls',
                      isinstance(fields['role'], wx.Choice) and isinstance(fields['chain'], wx.ListBox)
                      and fields['role'].GetName() == 'Effect chain target'
                      and fields['chain'].GetName() == 'Effects in processing order')
                check('preset actions are named and require explicit apply',
                      not buttons['apply_preset'].IsEnabled()
                      and fields['preset_name'].GetName() == 'Effect preset name'
                      and fields['preset_preview'].GetName() == 'Loaded effect preset preview')
                choose(fields['role'], 1, wx.EVT_CHOICE)
                fields['role'].SetFocus()
                state['phase'] = 'focus'
            elif phase == 'focus':
                if wx.Window.FindFocus() is not fields['role']:
                    schedule()
                    return
                check('effect role receives actual native keyboard focus', True)
                check('selected Unicode role has two effects', fields['chain'].GetCount() == 2)
                check('first effect cannot move above the chain', not buttons['up'].IsEnabled())
                press(buttons['bypass'])
                check('native bypass retains the selected step', 'bypassed' in fields['chain'].GetString(0))
                press(buttons['down'])
                check('native reorder changes position and retains bypass',
                      fields['chain'].GetString(0).startswith('1. highpass')
                      and 'bypassed' in fields['chain'].GetString(1))
                state['phase'] = 'parameters'
                schedule()  # Must run in the nested modal event loop.
                press(buttons['edit'])
                return
            elif phase == 'parameters':
                children = nested()
                if not children:
                    schedule()
                    return
                if len(children) != 1 or children[0].GetName() != 'Parameters for gain on Ірина':
                    raise AssertionError('A different native parameter dialog opened.')
                child = children[0]
                pending, entries = list(child.GetChildren()), []
                while pending:
                    control = pending.pop()
                    if isinstance(control, wx.TextCtrl):
                        entries.append(control)
                    pending.extend(control.GetChildren())
                    if len(pending) + len(entries) > 128:
                        raise AssertionError('The parameter dialog exceeded its control budget.')
                check('editing shows the previously selected numeric value',
                      len(entries) == 1 and float(entries[0].GetValue()) == -6)
                entries[0].SetValue('-9')
                state['phase'] = 'edited'
                schedule()
                press(child.FindWindowById(wx.ID_OK, parent=child))
                return
            elif phase == 'edited':
                if nested():
                    schedule()
                    return
                check('native edit keeps bypass and changes only numeric settings',
                      'bypassed' in fields['chain'].GetString(1)
                      and 'gain db -9' in fields['chain'].GetString(1))
                state['phase'] = 'kind'
                schedule()
                press(buttons['add'])
                return
            elif phase == 'kind':
                children = nested()
                if not children:
                    schedule()
                    return
                if len(children) != 1 or not isinstance(children[0], wx.SingleChoiceDialog):
                    raise AssertionError('A different native effect-kind dialog opened.')
                child = children[0]
                from carr_library.audio.models import effect_controls
                child.SetSelection(tuple(effect_controls()).index('declick'))
                state['phase'] = 'added'
                schedule()
                press(child.FindWindowById(wx.ID_OK, parent=child))
                return
            elif phase == 'added':
                if nested():
                    schedule()
                    return
                check('native add inserts one selected typed effect', fields['chain'].GetCount() == 3
                      and fields['chain'].GetString(2).startswith('3. declick'))
                press(buttons['remove'])
                check('native removal affects only the selected step', fields['chain'].GetCount() == 2
                      and fields['chain'].GetString(0).startswith('1. highpass'))
                choose(fields['role'], len(editor.roles), wx.EVT_CHOICE)
                check('master has a distinct actual native target',
                      fields['role'].GetStringSelection() == 'Master: entire programme'
                      and fields['chain'].GetCount() == 2)
                check('dry wet control is named and enabled only for master',
                      isinstance(fields['master_mix'], wx.TextCtrl)
                      and fields['master_mix'].GetName() == 'Master dry wet mix from zero to one'
                      and fields['master_mix'].IsEnabled())
                fields['master_mix'].ChangeValue('nan')
                press(buttons['accept'])
                check('invalid master mix keeps the actual modal open',
                      dialog.IsModal() and 'finite' in state['status'].GetValue())
                fields['master_mix'].ChangeValue('0.5')
                press(buttons['bypass'])
                press(buttons['down'])
                check('native master chain has actual bypass and order controls',
                      fields['chain'].GetString(0).startswith('1. limiter')
                      and 'bypassed' in fields['chain'].GetString(1))
                state['phase'] = 'accepted'
                schedule()
                press(buttons['cancel' if cancel else 'accept'])
                return
            elif phase == 'accepted':
                # Returning from ShowModal, rather than a click alone, is the
                # success criterion. This turn is reached only on a refusal.
                raise AssertionError('The native chain confirmation did not close: ' + state['status'].GetValue())
            schedule()
        except BaseException as exc:
            state['error'] = exc
            state['active'] = False
            dismiss()

    def ready(dialog, fields, buttons, status):
        state.update(dialog=dialog, fields=fields, buttons=buttons, status=status)
        schedule()

    try:
        result = show_editor(frame, editor, private_root=private_root, on_ready=ready)
        state['active'] = False
        if state['error'] is not None:
            raise state['error']
        check('native chain confirmation settled', state['phase'] == 'accepted')
        check('native cancel discards pending chain result' if cancel else 'native apply returns a validated script',
              result is None if cancel else isinstance(result, str) and bool(result))
        return result
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()



def drive_extensions(wx, show_editor, frame, editor, *, private_root, check):
    """Exercise the same native typed dialogs; no renderer or engine is started."""
    state = {'active': True, 'dialog': None, 'fields': None, 'buttons': None,
             'phase': 'ready', 'error': None}
    timers = []
    deadline = monotonic() + 15
    def schedule():
        timers.append(wx.CallLater(25, poll))
    def descendants(parent):
        result, pending = [], list(parent.GetChildren())
        while pending:
            control = pending.pop()
            result.append(control)
            if len(result) > 128:
                raise AssertionError('The native extension dialog exceeds its bounded control inventory.')
            pending.extend(control.GetChildren())
        return result
    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)
    def accept(dialog):
        matches = [control for control in descendants(dialog) if isinstance(control, wx.Button)
                   and control.GetId() == wx.ID_OK and wx.GetTopLevelParent(control) is dialog]
        assert len(matches) == 1
        press(matches[0])
    def choose(control, value):
        index = list(control.GetStrings()).index(value)
        control.SetSelection(index)
        event = wx.CommandEvent(wx.EVT_CHOICE.typeId, control.GetId())
        event.SetEventObject(control)
        control.GetEventHandler().ProcessEvent(event)
    def children():
        return [item for item in wx.GetTopLevelWindows() if isinstance(item, wx.Dialog)
                and item.IsModal() and item.GetParent() is state['dialog']]
    def poll():
        if not state['active']:
            return
        try:
            if monotonic() >= deadline:
                raise TimeoutError('The native production extension controls exceeded 15 seconds.')
            dialog, phase = state['dialog'], state['phase']
            if dialog is None or not dialog.IsModal():
                schedule()
                return
            fields, buttons = state['fields'], state['buttons']
            if phase == 'ready':
                check('extension targets retain legacy roles/master before scenes',
                      tuple(fields['role'].GetStrings())[:len(editor.roles) + 1] ==
                      (*('Role: ' + name for name in editor.roles), 'Master: entire programme')
                      and fields['role'].GetCount() == len(editor.roles) + 1 + len(editor.plan.scenes))
                choose(fields['role'], 'Role: Ірина')
                state['phase'] = 'routing'
                schedule()
                press(buttons['routing'])
                return
            elif phase == 'routing':
                nested = children()
                if not nested:
                    schedule()
                    return
                assert len(nested) == 1 and nested[0].GetName() == 'Role routing and stem channels'
                child = nested[0]
                controls = {item.GetName(): item for item in descendants(child)
                            if isinstance(item, (wx.Choice, wx.TextCtrl))}
                check('native routing dialog exposes named route, stem and pan controls',
                      set(controls) == {'Explicit output route', 'Independent stem channels',
                                       'Role pan, -1 to 1; explicit route requires zero'})
                choose(controls['Explicit output route'], 'left')
                choose(controls['Independent stem channels'], '1')
                controls['Role pan, -1 to 1; explicit route requires zero'].ChangeValue('0')
                check('native routing selection keeps explicit left mono centered choice',
                      controls['Explicit output route'].GetStringSelection() == 'left'
                      and controls['Independent stem channels'].GetStringSelection() == '1')
                state['phase'] = 'scene'
                schedule()
                accept(child)
                return
            elif phase == 'scene':
                if children():
                    schedule()
                    return
                check('routing acceptance updates only the selected role',
                      editor.routes['Ірина'] == ('left', 1, 0) and editor.routes['Narrator'] == ('stereo', 2, 0))
                target = 'Scene: ' + editor.plan.scenes[0].title + ' (' + editor.plan.scenes[0].id + ')'
                choose(fields['role'], target)
                check('native scene target exposes independent settings',
                      buttons['scene_music'].IsEnabled() and not buttons['routing'].IsEnabled()
                      and not fields['master_mix'].IsEnabled())
                state['phase'] = 'music'
                schedule()
                press(buttons['scene_music'])
                return
            elif phase == 'music':
                nested = children()
                if not nested:
                    schedule()
                    return
                assert len(nested) == 1 and nested[0].GetName() == 'Scene mix and music directions'
                child = nested[0]
                controls = {item.GetName(): item for item in descendants(child)
                            if isinstance(item, (wx.Choice, wx.TextCtrl))}
                names = {'Scene dry wet mix from zero to one', 'Scene music selection',
                         'Music genre', 'Music instrumentation', 'Music key', 'Music mode', 'Music meter',
                         'Music intensity', 'Music fade in', 'Music fade out',
                         'Music tempo, 30 to 240 beats per minute', 'Music gain, zero to 0.8'}
                check('native music dialog exposes every named typed choice', set(controls) == names)
                check('music directions require explicit activation',
                      controls['Scene music selection'].GetSelection() == 0
                      and not controls['Music genre'].IsEnabled())
                choose(controls['Scene music selection'], 'Use explicit music directions')
                for name, value in (('Music genre', 'classical'), ('Music instrumentation', 'strings'),
                                    ('Music key', 'D'), ('Music mode', 'minor'), ('Music meter', '3/4')):
                    choose(controls[name], value)
                values = {'Scene dry wet mix from zero to one': '.4', 'Music intensity': '.4',
                          'Music fade in': '.02', 'Music fade out': '.03',
                          'Music tempo, 30 to 240 beats per minute': '120', 'Music gain, zero to 0.8': '.1'}
                for name, value in values.items():
                    controls[name].ChangeValue(value)
                check('native selected music directions and transition fields remain exact',
                      all(controls[name].IsEnabled() and controls[name].GetValue() == value
                          for name, value in values.items())
                      and controls['Music meter'].GetStringSelection() == '3/4')
                state['phase'] = 'add'
                schedule()
                accept(child)
                return
            elif phase == 'add':
                if children():
                    schedule()
                    return
                cue = editor.scene_music[editor.plan.scenes[0].id]
                check('native scene music returns its typed bounded direction',
                      cue.direction.key == 'D' and cue.direction.instrumentation == 'strings'
                      and cue.direction.fade_in == .02 and cue.tempo == 120 and cue.gain == .1)
                state['phase'] = 'kind'
                schedule()
                press(buttons['add'])
                return
            elif phase == 'kind':
                nested = children()
                if not nested:
                    schedule()
                    return
                child = nested[0]
                check('scene effect uses existing effect-kind chooser',
                      len(nested) == 1 and isinstance(child, wx.SingleChoiceDialog)
                      and child.GetName() == 'Audio effect type')
                from carr_library.audio.models import effect_controls
                child.SetSelection(tuple(effect_controls()).index('gain'))
                state['phase'] = 'gain'
                schedule()
                accept(child)
                return
            elif phase == 'gain':
                nested = children()
                if not nested or isinstance(nested[0], wx.SingleChoiceDialog):
                    schedule()
                    return
                child = nested[0]
                entries = [item for item in descendants(child) if isinstance(item, wx.TextCtrl)]
                check('scene effect numeric controls carry existing bounds',
                      len(nested) == 1 and len(entries) == 1 and entries[0].IsEditable()
                      and 'gain db' in entries[0].GetName() and 'dB' in entries[0].GetName())
                entries[0].ChangeValue('-3')
                state['phase'] = 'apply'
                schedule()
                accept(child)
                return
            elif phase == 'apply':
                if children():
                    schedule()
                    return
                state['phase'] = 'finished'
                schedule()
                press(buttons['accept'])
                return
            else:
                raise AssertionError('The native extension Apply did not settle.')
            schedule()
        except BaseException as error:
            state['error'], state['active'] = error, False
            for item in children():
                item.EndModal(wx.ID_CANCEL)
            if state['dialog'] is not None and state['dialog'].IsModal():
                state['dialog'].EndModal(wx.ID_CANCEL)
    def ready(dialog, fields, buttons, status):
        state.update(dialog=dialog, fields=fields, buttons=buttons)
        schedule()
    try:
        result = show_editor(frame, editor, private_root=private_root, on_ready=ready)
        state['active'] = False
        if state['error'] is not None:
            raise state['error']
        from carr_library.audio.production import parse_script
        parsed = parse_script(result)
        check('native extension Apply returns version four without implicit master processing',
              state['phase'] == 'finished' and parsed.schema_version == 4 and not parsed.master_enabled)
        selected = next(role for role in parsed.roles if role.name == 'Ірина')
        check('native selected routing and scene effects persist in returned plan',
              selected.route == 'left' and selected.stem_channels == 1 and selected.pan == 0
              and parsed.scenes[0].mix == .4 and parsed.scenes[0].effects[0].kind == 'gain'
              and parsed.scenes[0].music.direction.meter == '3/4')
        check('native edits preserve every source event and the other scene',
              [scene.events for scene in parsed.scenes] == [scene.events for scene in editor.plan.scenes]
              and parsed.scenes[1] == editor.plan.scenes[1] and editor.original_script.endswith('Narrator: Other source.'))
        return result
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()


def drive_extension_destruction(wx, audio_effects, frame, check, *, private_root):
    """Destroy actual nested children/parents through the current editor buttons."""
    from carr_library.audio.effect_editing import RoleEffectEditor

    def visit(kind, target):
        source = 'Narrator: Exact lifecycle source.'
        editor = RoleEffectEditor(source)
        owners, captured, destroyed, failures, timers = [], [], [], [], []
        active = [True]
        deadline = monotonic() + 15
        loop = wx.GUIEventLoop()

        def phase(name):
            print('DIAG: effect-dialog', kind, target, name, flush=True)

        phase('visit-start')

        def press(button):
            assert isinstance(button, wx.Button) and button.IsEnabled()
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            assert button.GetEventHandler().ProcessEvent(event)

        def close_modal():
            if not active[0]:
                return
            try:
                owner, owner_id = owners[0]
                title = ('Role routing and stem channels' if kind == 'routing'
                         else 'Scene mix and music directions')
                dialogs = [window for window in wx.GetTopLevelWindows()
                    if isinstance(window, wx.Dialog) and window.GetParent() is owner
                    and window.GetTitle() == title and window.IsModal()]
                if len(dialogs) != 1:
                    raise AssertionError('The exact new extension modal is not uniquely owned.')
                child = dialogs[0]
                identity = child.GetId()
                captured.append((child, identity))
                phase('child-captured')
                def on_destroy(event):
                    if event.GetId() == identity:
                        destroyed.append(identity)
                        phase('child-destroyed')
                    event.Skip()
                child.Bind(wx.EVT_WINDOW_DESTROY, on_destroy)
                phase('destroy-request')
                (child if target == 'child' else owner).Destroy()
                phase('destroy-return')
            except BaseException:
                failures.append(traceback.format_exc())
                if owners:
                    owner, owner_id = owners[0]
                    for window in wx.GetTopLevelWindows():
                        if (isinstance(window, wx.Dialog) and window.IsModal()
                                and (window is owner or window.GetParent() is owner)):
                            window.EndModal(wx.ID_CANCEL)

        def ready(owner, fields, buttons, status):
            if not active[0]:
                return
            try:
                identity = owner.GetId()
                owners.append((owner, identity))
                if kind == 'music':
                    fields['role'].SetSelection(editor.targets.index(('scene', editor.plan.scenes[0].id)))
                    event = wx.CommandEvent(wx.EVT_CHOICE.typeId, fields['role'].GetId())
                    event.SetEventObject(fields['role'])
                    assert fields['role'].GetEventHandler().ProcessEvent(event)
                wx.CallAfter(close_modal)
                press(buttons['routing' if kind == 'routing' else 'scene_music'])
                if audio_effects._native_window_current(owner, identity) and owner.IsModal():
                    owner.EndModal(wx.ID_CANCEL)
            except BaseException:
                failures.append(traceback.format_exc())
                if owners:
                    owner, identity = owners[0]
                    if audio_effects._native_window_current(owner, identity) and owner.IsModal():
                        owner.EndModal(wx.ID_CANCEL)

        def unwind_owned_modals():
            for window, identity in (*captured, *owners):
                if audio_effects._native_window_current(window, identity) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)

        def poll_destroy():
            if not active[0]:
                return
            if destroyed or failures:
                if failures:
                    unwind_owned_modals()
                if loop.IsRunning():
                    loop.Exit()
            elif monotonic() >= deadline:
                failures.append('Native extension destruction did not complete within 15 seconds.')
                unwind_owned_modals()
                if loop.IsRunning():
                    loop.Exit()
            else:
                # Existing task-view acceptance uses the same real idle pass
                # to acknowledge pending top-level native deletion.
                loop.ProcessIdle()
                timers.append(wx.CallLater(10, poll_destroy))

        # The child ShowModal is nested inside the real editor. Keep the same
        # idle/deadline chain active while either modal is still waiting.
        timers.append(wx.CallLater(1, poll_destroy))
        try:
            result = audio_effects.show_effect_editor(
                frame, editor, private_root=private_root, on_ready=ready)
            phase('outer-modal-returned')
            if not destroyed and not failures:
                loop.Run()
            if failures:
                raise AssertionError(failures[0])
            check('native ' + kind + ' ' + target + ' Destroy revokes accepted values',
                  result is None and editor.script() == source and len(owners) == 1
                  and len(captured) == 1 and destroyed == [captured[0][1]])
        finally:
            active[0] = False
            for timer in timers:
                timer.Stop()
            for window, identity in (*captured, *owners):
                if audio_effects._native_window_current(window, identity):
                    window.Destroy()

    for kind in ('routing', 'music'):
        for target in ('child', 'parent'):
            visit(kind, target)


def run_native():
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from carr_library.audio import models
    from carr_library.ui import audio_effects
    from carr_library.audio.effect_editing import RoleEffectEditor, load_preset, save_preset
    from carr_library.audio.production import parse_script
    from carr_library.reader.narration_text import NarrationDraft
    from carr_library.research.export_file import capture_export_destination
    from tempfile import TemporaryDirectory

    checks, errors = [], []

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    gui = ProbeApp(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    check('actual Windows wx controls', wx.Platform == '__WXMSW__')
    check('effect implementation loaded from installed package', all(
        'site-packages' in [part.casefold() for part in Path(module.__file__).parts]
        for module in (audio_effects, models)))
    frame = wx.Frame(None, title='Synthetic local audio-effect controls')
    gui.SetTopWindow(frame)
    frame.Show()
    roles = ('Narrator', 'Ірина')
    kind = 'compressor'
    values = dict(threshold_db=-24, ratio=2.5, attack_ms=15,
                  release_ms=180, knee=3, makeup_db=2, mix=.75)
    definitions = models.effect_controls()

    def owned_modals():
        return [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.IsModal()
                and window.GetParent() is frame]

    def descendants(window):
        pending, result = list(window.GetChildren()), []
        while pending:
            child = pending.pop()
            result.append(child)
            if len(result) > 128:
                raise AssertionError('The effect dialog has an unexpected control inventory.')
            pending.extend(child.GetChildren())
        return result

    def press(dialog, identifier):
        button = dialog.FindWindow(identifier)
        check('actual enabled native dialog button',
              isinstance(button, wx.Button) and button.IsEnabled())
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        check('native dialog button dispatch', button.GetEventHandler().ProcessEvent(event))

    def selected_choice(dialog, expected):
        # wx.SingleChoiceDialog caches its public string result on acceptance.
        # Inspect the real list while modal; verify the returned role after OK.
        lists = [control for control in descendants(dialog) if isinstance(control, wx.ListBox)]
        check('one native choice list retains its exact Unicode inventory',
              len(lists) == 1 and tuple(lists[0].GetStrings()) == tuple(expected))
        return lists[0].GetStringSelection()

    def drive(*, cancel_at=None, invalid_number=False):
        state = dict(active=True, phase=0, complete=False)
        timer = [None]
        deadline = monotonic() + 12
        phases = ('role', 'effect', 'parameters')

        def schedule():
            timer[0] = wx.CallLater(25, poll)

        def poll():
            if not state['active']:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('The native effect dialog did not complete in time.')
                dialogs = owned_modals()
                if not dialogs:
                    schedule()
                    return
                check('one modal belongs to the synthetic parent', len(dialogs) == 1)
                dialog, phase = dialogs[0], phases[state['phase']]
                if phase == 'role':
                    check('named role selector', isinstance(dialog, wx.SingleChoiceDialog)
                          and dialog.GetName() == 'Role for the new audio effect')
                    dialog.SetSelection(1)
                    check('Unicode role selection is retained', selected_choice(dialog, roles) == roles[1])
                elif phase == 'effect':
                    check('named effect selector', isinstance(dialog, wx.SingleChoiceDialog)
                          and dialog.GetName() == 'Audio effect type')
                    dialog.SetSelection(tuple(definitions).index(kind))
                    check('selected typed effect kind', selected_choice(dialog, tuple(definitions)) == kind)
                else:
                    check('named parameter dialog', dialog.GetName() == f'Parameters for {kind} on {roles[1]}')
                    fields = [control for control in descendants(dialog) if isinstance(control, wx.TextCtrl)]
                    expected = {
                        f'{name.replace("_", " ")} ({spec["unit"]}; {spec["minimum"]} to {spec["maximum"]})': name
                        for name, spec in definitions[kind].items()}
                    if kind == 'graphic_equalizer':
                        expected = {
                            f'{spec["label"]} ({spec["unit"]}; {spec["minimum"]} to {spec["maximum"]})': name
                            for name, spec in definitions[kind].items()}
                    check('every numeric control has its name, unit and bounds',
                          len(fields) == len(expected) and {field.GetName() for field in fields} == set(expected))
                    for field in fields:
                        name = expected[field.GetName()]
                        check('numeric control is editable', field.IsEnabled() and field.IsEditable())
                        field.SetValue('not a number' if invalid_number and name == 'threshold_db'
                                       else str(values[name]))
                if phase == cancel_at:
                    state['complete'] = True
                    press(dialog, wx.ID_CANCEL)
                    return
                state['phase'] += 1
                if state['phase'] < len(phases):
                    schedule()
                else:
                    state['complete'] = True
                press(dialog, wx.ID_OK)
            except Exception:
                errors.append(traceback.format_exc())
                state['active'] = False
                for dialog in owned_modals():
                    dialog.EndModal(wx.ID_CANCEL)

        schedule()
        try:
            try:
                result = audio_effects.choose_role_effect(frame, roles)
            except ValueError:
                if not invalid_number:
                    raise
                result = 'invalid-number-rejected'
            if errors:
                raise AssertionError(errors[-1][-2000:])
            check('native modal sequence completed', state['complete'])
            check('no effect modal remains after return', not owned_modals())
            return result
        finally:
            state['active'] = False
            if timer[0] is not None:
                timer[0].Stop()

    try:
        result = drive()
        check('confirmed dialog returns the selected role and typed Effect',
              isinstance(result, tuple) and len(result) == 2 and result[0] == roles[1]
              and type(result[1]) is models.Effect and result[1].kind == kind
              and result[1].enabled is True)
        check('typed parameters match the actual edited controls', dict(result[1].parameters) == values)
        for phase in ('role', 'effect', 'parameters'):
            check('Cancel returns no effect from ' + phase, drive(cancel_at=phase) is None)
        check('invalid numeric entry is rejected after native confirmation',
              drive(invalid_number=True) == 'invalid-number-rejected')
        source = ('[master mix=1]\r\n[master-effect gain gain_db=-6]\r\n'
                  '[master-effect limiter ceiling_db=-3]\r\n'
                  '[role Ірина]\r\n[effect Ірина gain gain_db=-6]\r\n'
                  '[effect Ірина highpass frequency=80]\r\nІрина: Точні слова.')
        with TemporaryDirectory(prefix='carr-native-effect-chain-') as folder:
            private = Path(folder) / 'library'
            private.mkdir()
            for cancel in (False, True):
                draft = NarrationDraft(source, source_id='synthetic-native-effects')
                editor = RoleEffectEditor(draft.text)
                result = drive_chain(wx, audio_effects.show_effect_editor, frame, editor,
                                     private_root=private, check=check, cancel=cancel)
                if result is not None:
                    draft.edit_text(result, reason='Native effect-chain acceptance')
                    plan = parse_script(result)
                    selected = next(role for role in plan.roles if role.name == 'Ірина')
                    check('accepted typed chain keeps order, settings and bypass',
                          selected.effects == (models.Effect('highpass', (('frequency', 80.0),)),
                              models.Effect('gain', (('gain_db', -9.0),), enabled=False)))
                    check('unselected native role remains unchanged', plan.roles[0].effects == ())
                    check('native master apply retains typed mix, order and bypass',
                          plan.schema_version == 3 and plan.master_mix == .5
                          and plan.master_effects == (models.Effect('limiter', (('ceiling_db', -3.0),)),
                              models.Effect('gain', (('gain_db', -6.0),), enabled=False)))
                    check('native chain retains exact spoken source',
                          plan.scenes == parse_script(source).scenes and draft.source_text == source)
                    path = Path(folder) / 'synthetic-preset.json'
                    preset = editor.preset('Ірина', 'Синтетичний голос')
                    approval = capture_export_destination(path, private_root=private)
                    save_preset(path, preset, private_root=private, approval=approval)
                    check('actual bounded preset file roundtrip preserves typed chain', load_preset(path) == preset)
                else:
                    check('native cancel leaves the source draft without edits', draft.text == source and not draft.edits)
        kind = 'graphic_equalizer'
        values = {name: (-3 if name == 'band_1000_db' else 0)
                  for name in definitions[kind]}
        graphic = drive()
        check('native ten-band EQ confirms all bounded numeric gains',
              graphic[0] == roles[1] and graphic[1].kind == kind
              and len(graphic[1].parameters) == 10 and dict(graphic[1].parameters) == values)
        check('graphic band labels retain decimal centre and frequency units',
              definitions[kind]['band_31_5_db']['label'] == '31.5 Hz band gain'
              and definitions[kind]['band_16000_db']['label'] == '16000 Hz band gain')
        with TemporaryDirectory(prefix='carr-native-directions-') as folder:
            private = Path(folder) / 'library'
            private.mkdir()
            extension = RoleEffectEditor('[role Ірина voice=fixture:local]\n# First\nІрина: Exact source.\n# Next\nNarrator: Other source.')
            drive_extensions(wx, audio_effects.show_effect_editor, frame, extension,
                             private_root=private, check=check)
            drive_extension_destruction(wx, audio_effects, frame, check, private_root=private)
        check('no native callback failed', not errors)
        print(json.dumps(dict(status='PASS', checks=len(checks), wx=wx.version(),
                              native_controls='PASS', typed_parameters='PASS', cancellation='PASS',
                              role_chain='PASS', master_chain='PASS', master_mix='PASS',
                              preset_file_roundtrip='PASS', preset_native_picker='NOT_RUN',
                              nvda='NOT_RUN', signal_rendering='NOT_RUN'), sort_keys=True), flush=True)
    finally:
        for dialog in owned_modals():
            dialog.EndModal(wx.ID_CANCEL)
        frame.Destroy()
        gui.Yield()
    return 0


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    args = parser.parse_args()
    if not args.native or os.name != 'nt':
        print(json.dumps(dict(status='NOT_RUN', reason='An explicit native Windows run is required.',
                              nvda='NOT_RUN')), flush=True)
        return 77
    finished = Event()

    def watchdog():
        if not finished.wait(60):
            print(json.dumps(dict(status='FAIL', reason='The native effects probe exceeded 60 seconds.',
                                  nvda='NOT_RUN')), flush=True)
            try:
                import faulthandler
                faulthandler.dump_traceback(all_threads=True)
            except BaseException:
                pass
            os._exit(1)  # Standalone synthetic probe only.

    Thread(target=watchdog, name='native-effects-watchdog', daemon=True).start()
    try:
        return run_native()
    except BaseException as error:
        print(json.dumps(dict(status='FAIL', error=type(error).__name__ + ': ' + str(error)[:600],
                              nvda='NOT_RUN')), flush=True)
        return 1
    finally:
        finished.set()


if __name__ == '__main__':
    raise SystemExit(main())
