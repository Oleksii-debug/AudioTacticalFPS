"""Native, named controls for typed local audio effects and explicit presets."""
from __future__ import annotations

from contextlib import contextmanager

from ..audio.models import Effect, effect_controls
from .studio_labels import studio_text


@contextmanager
def _owned_effect_dialog(dialog, language):
    """Settle native closure before allowing a reviewed result to escape."""
    def destroy():
        if dialog.Destroy() is False:
            raise RuntimeError(studio_text(language, 'The effect dialog did not confirm closure.'))

    try:
        yield
    except BaseException as primary:
        try:
            destroy()
        except BaseException as cleanup:
            primary.add_note(studio_text(language, 'Effect dialog cleanup also failed: {error}',
                                         error=cleanup))
        raise
    else:
        destroy()


def effect_fields(kind, fields, *, existing=None):
    """Validate native numeric text without changing omitted legacy defaults."""
    definitions = effect_controls().get(kind)
    if definitions is None or type(fields) is not dict or set(fields) != set(definitions):
        raise ValueError('Enter each displayed setting for the chosen effect.')
    if existing is not None and (not isinstance(existing, Effect) or existing.kind != kind):
        raise ValueError('The edited effect kind changed.')
    values = {}
    try:
        for name, raw in fields.items():
            if not isinstance(raw, str):
                raise ValueError('Enter numeric text.')
            values[name] = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError('Every effect setting must be a number in its displayed range.') from exc
    if existing is None:
        parameters = tuple(values.items())
    else:
        previous = dict(existing.parameters)
        ordered = [name for name, _ in existing.parameters]
        ordered.extend(name for name, spec in definitions.items()
                       if name not in previous and values[name] != spec['default'])
        parameters = tuple((name, values[name]) for name in ordered)
    return Effect(kind, parameters, enabled=True if existing is None else existing.enabled)


def edit_effect_parameters(parent, role, effect, *, new=False, language='en', current=lambda: True):
    import wx

    if not current():
        return None
    definitions = effect_controls()[effect.kind]
    if not definitions:
        return effect
    dialog = wx.Dialog(parent, title=f'{effect.kind} — {role}',
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(studio_text(language, 'Parameters for {kind} on {role}', kind=effect.kind, role=role))
    layout = wx.BoxSizer(wx.VERTICAL)
    description = ('Enter the numeric settings below. Preview the plan before rendering.' if new else
                   'Edit the numeric settings. Unchanged omitted settings keep their original defaults.')
    layout.Add(wx.StaticText(dialog, label=studio_text(language, description)), 0, wx.ALL, 10)
    grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=12)
    grid.AddGrowableCol(1)
    previous, entries = dict(effect.parameters), {}
    for name, definition in definitions.items():
        unit = definition['unit']
        minimum, maximum = definition['minimum'], definition['maximum']
        field_name = {'pre_delay_ms': 'Reverb pre-delay', 'damping': 'Reverb damping',
                      'hold_ms': 'Gate hold'}.get(name, name.replace('_', ' '))
        label = studio_text(language, '{name} ({unit}; {minimum} to {maximum})',
                            name=studio_text(language, field_name), unit=unit,
                            minimum=minimum, maximum=maximum)
        grid.Add(wx.StaticText(dialog, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
        control = wx.TextCtrl(dialog, value=str(previous.get(name, definition['default'])))
        control.SetName(label)
        entries[name] = control
        grid.Add(control, 1, wx.EXPAND)
    layout.Add(grid, 1, wx.EXPAND | wx.ALL, 10)
    layout.Add(dialog.CreateSeparatedButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 10)
    dialog.SetSizerAndFit(layout)
    dialog.SetMinSize(dialog.GetSize())
    dialog.SetEscapeId(wx.ID_CANCEL)
    next(iter(entries.values())).SetFocus()
    with _owned_effect_dialog(dialog, language):
        if dialog.ShowModal() != wx.ID_OK or not current():
            return None
        fields = {}
        for name, control in entries.items():
            fields[name] = control.GetValue()
            if not current():
                return None
        candidate = effect_fields(effect.kind, fields, existing=None if new else effect)
    return candidate if current() else None


def choose_role_effect(parent, roles, *, language='en', current=lambda: True):
    import wx

    if not current():
        return None
    names = tuple(roles)
    if not names:
        raise ValueError('The current production plan has no roles.')
    role = names[0]
    if len(names) > 1:
        selected = wx.SingleChoiceDialog(parent, studio_text(language, 'Choose the role to process.'),
                                         studio_text(language, 'Audio effect role'), list(names))
        selected.SetName(studio_text(language, 'Role for the new audio effect'))
        with _owned_effect_dialog(selected, language):
            if selected.ShowModal() != wx.ID_OK or not current():
                return None
            role = selected.GetStringSelection()
        if not current():
            return None
    controls = effect_controls()
    choice = wx.SingleChoiceDialog(parent, studio_text(language, 'Choose an effect. Original audio is kept.'),
                                    studio_text(language, 'Add audio effect'), list(controls))
    choice.SetName(studio_text(language, 'Audio effect type'))
    with _owned_effect_dialog(choice, language):
        if choice.ShowModal() != wx.ID_OK or not current():
            return None
        kind = choice.GetStringSelection()
    if not current():
        return None
    effect = edit_effect_parameters(parent, role, Effect(kind), new=True, language=language,
                                    current=current)
    return None if effect is None or not current() else (role, effect)


def effect_summary(effect, language='en'):
    parameters = ', '.join(f'{name.replace("_", " ")} {value:g}' for name, value in effect.parameters)
    return (effect.kind + studio_text(language, ' — enabled' if effect.enabled else ' — bypassed')
            + (': ' + parameters if parameters else studio_text(language, ': original defaults')))


def graphic_equalizer_fields(fields, *, bypass=False, existing=None, name='Graphic equalizer'):
    """Parse the named numeric fields without reinterpreting a custom preset."""
    from ..audio.effect_editing import EffectPreset
    from ..audio.graphic_equalizer import (
        GRAPHIC_EQ_FREQUENCIES, graphic_equalizer_preset, graphic_equalizer_settings,
    )

    if (type(fields) is not tuple or len(fields) != len(GRAPHIC_EQ_FREQUENCIES)
            or any(not isinstance(value, str) for value in fields)):
        raise ValueError('Enter numeric text for every graphic equalizer band.')
    if existing is not None and not isinstance(existing, EffectPreset):
        raise ValueError('Choose a validated effect preset.')
    try:
        gains = tuple(float(value) for value in fields)
    except ValueError as exc:
        raise ValueError('Every equalizer gain must be a number from -12 to 12 dB.') from exc
    settings = None if existing is None else graphic_equalizer_settings(existing.effects)
    recognized = settings is not None
    candidate = graphic_equalizer_preset(gains, bypass=bypass,
                                        name=existing.name if recognized else name)
    return (existing if recognized and (settings == (gains, bypass)
                                       or candidate.effects == existing.effects) else candidate)


def _gain_text(gain):
    # Keep integer fields concise, but round-trip every finite fractional gain.
    # General format's default six significant digits changes saved presets.
    return str(int(gain)) if gain == int(gain) else repr(gain)


def edit_graphic_equalizer(parent, *, existing=None, language='en', on_ready=None):
    """Configure an inert preset; only the outer explicit Apply changes a chain."""
    import wx
    from ..audio.effect_editing import EffectPreset
    from ..audio.graphic_equalizer import (
        GRAPHIC_EQ_FREQUENCIES, GRAPHIC_EQ_MIN_GAIN, GRAPHIC_EQ_MAX_GAIN, GRAPHIC_EQ_STEP,
        graphic_equalizer_settings,
    )

    def tr(message, **values):
        return studio_text(language, message, **values)

    if existing is not None and not isinstance(existing, EffectPreset):
        raise ValueError('Choose a validated effect preset.')
    settings = None if existing is None else graphic_equalizer_settings(existing.effects)
    gains, bypassed = settings if settings is not None else ((0,) * len(GRAPHIC_EQ_FREQUENCIES), False)
    accepted = None
    settling = False
    dialog = wx.Dialog(parent, title=tr('Graphic equalizer preset'),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(tr('Graphic equalizer preset'))
    layout = wx.BoxSizer(wx.VERTICAL)
    description = wx.StaticText(dialog, label=tr(
        'Ten fixed frequency bands. Up and Down adjust the focused gain by 0.5 dB. Zero gain bypasses that band.\n'
        'Preview keeps the current chain. Apply loaded preset replaces only the selected pending chain.\n'
        'An enabled band needs input audio above twice its frequency; unsupported input rates are refused.\n'
        'Positive gains can increase loudness. Start at zero and preview at a comfortable volume.'))
    description.Wrap(720)
    layout.Add(description, 0, wx.ALL | wx.EXPAND, 10)
    grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=12)
    grid.AddGrowableCol(1)
    entries = []
    for frequency, gain in zip(GRAPHIC_EQ_FREQUENCIES, gains):
        label = tr('{frequency} Hz gain ({minimum} to {maximum} dB; step {step})',
                   frequency=f'{frequency:g}', minimum=GRAPHIC_EQ_MIN_GAIN,
                   maximum=GRAPHIC_EQ_MAX_GAIN, step=GRAPHIC_EQ_STEP)
        grid.Add(wx.StaticText(dialog, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
        control = wx.TextCtrl(dialog, value=_gain_text(gain))
        control.SetName(label)
        entries.append(control)
        grid.Add(control, 1, wx.EXPAND)
    layout.Add(grid, 1, wx.EXPAND | wx.ALL, 10)
    bypass = wx.CheckBox(dialog, label=tr('Bypass all bands and retain their gains'))
    bypass.SetName(tr('Bypass all bands and retain their gains'))
    bypass.SetValue(bypassed)
    layout.Add(bypass, 0, wx.ALL, 10)
    status = wx.TextCtrl(dialog, value=tr('Review the gains, then preview this preset.'),
                         style=wx.TE_READONLY)
    status.SetName(tr('Graphic equalizer status'))
    layout.Add(status, 0, wx.EXPAND | wx.ALL, 10)

    def adjust(event, control):
        nonlocal settling
        if settling or not dialog.IsModal():
            return
        settling = True
        try:
            key = event.GetKeyCode()
            modifiers = event.GetModifiers()
            if not dialog.IsModal():
                return
            if modifiers or key not in (wx.WXK_UP, wx.WXK_DOWN):
                event.Skip()
                return
            from ..audio.models import number
            value = control.GetValue()
            if not dialog.IsModal():
                return
            gain = number(float(value), GRAPHIC_EQ_MIN_GAIN,
                          GRAPHIC_EQ_MAX_GAIN, 'Graphic equalizer gain')
            gain = min(GRAPHIC_EQ_MAX_GAIN, max(GRAPHIC_EQ_MIN_GAIN,
                       gain + (GRAPHIC_EQ_STEP if key == wx.WXK_UP else -GRAPHIC_EQ_STEP)))
            control.ChangeValue(_gain_text(gain))
            if dialog.IsModal():
                status.ChangeValue(tr('Gain is now {gain} dB.', gain=_gain_text(gain)))
        except (ValueError, TypeError):
            if dialog.IsModal():
                status.ChangeValue(tr('Every equalizer gain must be a number from -12 to 12 dB.'))
                if dialog.IsModal():
                    status.SetFocus()
        finally:
            settling = False

    for control in entries:
        control.Bind(wx.EVT_KEY_DOWN, lambda event, field=control: adjust(event, field))

    def reset(event):
        nonlocal settling
        if settling or not dialog.IsModal():
            return
        # Native setters can dispatch nested Preview or Cancel. Do not review
        # partially reset gains, or address controls in a dismissed dialog.
        settling = True
        try:
            for control in entries:
                control.ChangeValue('0')
                if not dialog.IsModal():
                    return
            bypass.SetValue(False)
            if not dialog.IsModal():
                return
            status.ChangeValue(tr('All bands are at zero and bypassed.'))
            if dialog.IsModal():
                entries[0].SetFocus()
        finally:
            settling = False

    def accept(event):
        nonlocal accepted, settling
        if settling or not dialog.IsModal():
            return
        settling = True
        try:
            # Native field access may dispatch a nested event. A dismissed
            # dialog cannot authorize a preview, and a nested Preview/Reset
            # or gain step must not change this one reviewed snapshot.
            fields = []
            for control in entries:
                fields.append(control.GetValue())
                if not dialog.IsModal():
                    return
            bypassed = bypass.GetValue()
            if not dialog.IsModal():
                return
            candidate = graphic_equalizer_fields(tuple(fields), bypass=bypassed,
                existing=existing, name=tr('Graphic equalizer'))
            if not dialog.IsModal():
                return
            dialog.EndModal(wx.ID_OK)
            accepted = candidate
        except (ValueError, TypeError) as exc:
            if dialog.IsModal():
                status.ChangeValue(tr(str(exc)))
                if dialog.IsModal():
                    status.SetFocus()
        finally:
            settling = False

    row, buttons = wx.BoxSizer(wx.HORIZONTAL), {}
    for key, identifier, label, handler in (
            ('reset', wx.ID_ANY, 'Reset all bands to zero', reset),
            ('preview', wx.ID_OK, 'Preview equalizer preset', accept),
            ('cancel', wx.ID_CANCEL, 'Cancel', None)):
        button = wx.Button(dialog, identifier, tr(label))
        button.SetName(tr(label))
        if handler is not None:
            button.Bind(wx.EVT_BUTTON, handler)
        buttons[key] = button
        row.Add(button, 0, wx.ALL, 5)
    layout.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 5)
    dialog.SetSizerAndFit(layout)
    dialog.SetMinSize(dialog.GetSize())
    dialog.SetEscapeId(wx.ID_CANCEL)
    entries[0].SetFocus()
    with _owned_effect_dialog(dialog, language):
        try:
            if on_ready is not None:
                wx.CallAfter(on_ready, dialog, tuple(entries), bypass, buttons, status)
            return accepted if dialog.ShowModal() == wx.ID_OK else None
        finally:
            settling = True


def show_effect_editor(parent, editor, *, private_root, protect_destination=lambda path: None,
                       on_ready=None, language='en'):
    """Keep pending chain edits isolated until the native Apply button is used."""
    import wx
    from pathlib import Path
    from ..audio.effect_editing import RoleEffectEditor, load_preset, save_preset
    from ..audio.builtin_effect_presets import builtin_effect_presets
    from ..audio.graphic_equalizer import graphic_equalizer_settings
    from .export_destination import approve_export_destination

    def tr(message, **values):
        return studio_text(language, message, **values)

    if not isinstance(editor, RoleEffectEditor):
        raise TypeError('Open an effect editor for the current production script.')
    dialog = wx.Dialog(parent, title=tr('Role and master effect chains'), size=(900, 780),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(tr('Role and master effect chains'))
    accepted, loaded = None, None
    settling = False

    def run_action(action, *args):
        nonlocal settling
        if settling or not dialog.IsModal():
            return
        # A child modal, a native getter or a control update can dispatch a
        # queued command. A pending action owns the draft until it settles.
        settling = True
        try:
            return action(*args)
        finally:
            settling = False
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=tr(
        'Effects run from top to bottom. Bypass retains a step and its settings.\n'
        'Apply chain changes updates the reading draft; Cancel keeps its current script.\n'
        'Saving a preset writes a separate file immediately. Original text and audio stay unchanged.')),
        0, wx.EXPAND | wx.ALL, 8)
    layout.Add(wx.StaticText(dialog, label=tr('Effect chain target')), 0, wx.LEFT | wx.TOP, 8)
    role_choice = wx.Choice(dialog, choices=[tr('Role: {name}', name=name) for name in editor.roles]
                            + [tr('Master: entire programme')])
    role_choice.SetName(tr('Effect chain target'))
    role_choice.SetSelection(0)
    layout.Add(role_choice, 0, wx.EXPAND | wx.ALL, 8)
    layout.Add(wx.StaticText(dialog, label=tr(
        'Master dry/wet: 0 keeps dry audio; 1 uses the complete chain. Linear blend, no automatic gain normalization.\n'
        'Tempo and pitch are role-only. Master chapters keep exact frame boundaries; stems remain pre-master.')),
        0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
    layout.Add(wx.StaticText(dialog, label=tr('Master dry wet mix from zero to one')), 0, wx.LEFT | wx.TOP, 8)
    mix = wx.TextCtrl(dialog, value=str(editor.master_mix))
    mix.SetName(tr('Master dry wet mix from zero to one'))
    layout.Add(mix, 0, wx.EXPAND | wx.ALL, 8)
    layout.Add(wx.StaticText(dialog, label=tr('Effects in processing order')), 0, wx.LEFT | wx.TOP, 8)
    chain = wx.ListBox(dialog, style=wx.LB_SINGLE | wx.LB_HSCROLL, size=(-1, 160))
    chain.SetName(tr('Effects in processing order'))
    layout.Add(chain, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
    buttons = {}

    def current_role():
        index = role_choice.GetSelection()
        if not 0 <= index < len(editor.targets):
            raise ValueError(tr('Choose a role or the master.'))
        return editor.targets[index]

    def target_name(role):
        return tr('Master: entire programme') if role is None else role

    def current_index():
        index = chain.GetSelection()
        if not 0 <= index < len(editor.effects(current_role())):
            raise ValueError(tr('Choose an effect in the current role chain.'))
        return index

    def selected(event=None):
        effects, index = editor.effects(current_role()), chain.GetSelection()
        valid = 0 <= index < len(effects)
        for name in ('edit', 'bypass', 'remove'):
            if name in buttons:
                buttons[name].Enable(valid)
        if 'up' in buttons:
            buttons['up'].Enable(valid and index > 0)
            buttons['down'].Enable(valid and index + 1 < len(effects))
            buttons['add'].Enable(len(effects) < 16)
            label = tr('Bypass effect' if valid and effects[index].enabled else 'Enable effect')
            buttons['bypass'].SetLabel(label)
            buttons['bypass'].SetName(label)

    def refresh(index=0):
        effects = editor.effects(current_role())
        mix.Enable(current_role() is None)
        chain.SetItems([f'{number}. {effect_summary(effect, language)}' for number, effect in enumerate(effects, 1)])
        chain.SetSelection(min(index, len(effects) - 1) if effects else wx.NOT_FOUND)
        selected()

    def report(message):
        status.ChangeValue(tr(str(message)))
        status.SetFocus()

    def change(action):
        try:
            role = current_role()
            index = chain.GetSelection()
            if action == 'add':
                result = choose_role_effect(dialog, (target_name(role),), language=language,
                                            current=dialog.IsModal)
                if result is None or not dialog.IsModal():
                    return
                editor.add(role, result[1])
                index = len(editor.effects(role)) - 1
            elif action == 'edit':
                index = current_index()
                result = edit_effect_parameters(dialog, target_name(role), editor.effects(role)[index],
                                                language=language, current=dialog.IsModal)
                if result is None or not dialog.IsModal():
                    return
                editor.edit(role, index, result)
            elif action in ('up', 'down'):
                index = current_index()
                target = index + (-1 if action == 'up' else 1)
                editor.move(role, index, target)
                index = target
            elif action == 'bypass':
                index = current_index()
                editor.bypass(role, index)
            elif action == 'remove':
                index = current_index()
                editor.remove(role, index)
            refresh(max(0, index))
            report(tr('Pending chain updated. Choose Apply chain changes to keep it in the draft.'))
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            report(exc)

    row = wx.BoxSizer(wx.HORIZONTAL)
    for action, label in (('add', 'Add effect'), ('edit', 'Edit settings'), ('up', 'Move up'),
                          ('down', 'Move down'), ('bypass', 'Bypass effect'), ('remove', 'Remove effect')):
        label = tr(label)
        button = wx.Button(dialog, label=label)
        button.SetName(label)
        button.Bind(wx.EVT_BUTTON, lambda event, choice=action: run_action(change, choice))
        buttons[action] = button
        row.Add(button, 0, wx.ALL, 4)
    layout.Add(row, 0, wx.EXPAND | wx.LEFT, 4)
    layout.Add(wx.StaticText(dialog, label=tr('Effect preset name')), 0, wx.LEFT | wx.TOP, 8)
    preset_name = wx.TextCtrl(dialog, value='')
    preset_name.SetName(tr('Effect preset name'))
    layout.Add(preset_name, 0, wx.EXPAND | wx.ALL, 8)
    layout.Add(wx.StaticText(dialog, label=tr('Loaded effect preset preview')), 0, wx.LEFT | wx.TOP, 8)
    preview = wx.TextCtrl(dialog, value=tr('No preset loaded.'), style=wx.TE_READONLY | wx.TE_MULTILINE,
                          size=(-1, 85))
    preview.SetName(tr('Loaded effect preset preview'))
    layout.Add(preview, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

    def preview_preset(candidate):
        nonlocal loaded
        # Do not keep a stale apply target if a selected replacement is invalid.
        loaded = None
        buttons['apply_preset'].Enable(False)
        preview.ChangeValue(tr('No preset loaded.'))
        preset_name.ChangeValue(candidate.name)
        preview.ChangeValue(candidate.name + '\n' + (
            '\n'.join(f'{index}. {effect_summary(effect, language)}' for index, effect in enumerate(candidate.effects, 1))
            or tr('Empty chain: applying it removes every effect from the selected target.')))
        loaded = candidate
        buttons['apply_preset'].Enable(True)
        report(tr('Preset checked. Review its steps, choose a role or master, then Apply loaded preset. Master restrictions apply.'))

    def preset_action(action):
        nonlocal loaded
        try:
            role = current_role()
            if action == 'apply_preset':
                if loaded is None:
                    raise ValueError(tr('Load and check a preset before applying it.'))
                editor.apply_preset(role, loaded)
                refresh()
                report(tr('Preset "{name}" replaces the pending chain for {target}. Apply changes to keep it.', name=loaded.name, target=target_name(role)))
                return
            if action == 'builtin_preset':
                candidates = builtin_effect_presets()
                picker = wx.SingleChoiceDialog(
                    dialog, tr('Choose a voice preset to preview'),
                    tr('Built-in voice presets'),
                    [candidate.name for candidate in candidates])
                picker.SetName(tr('Built-in voice presets'))
                with _owned_effect_dialog(picker, language):
                    if picker.ShowModal() != wx.ID_OK or not dialog.IsModal():
                        return
                    index = picker.GetSelection()
                    if not 0 <= index < len(candidates):
                        raise ValueError(tr('Choose a built-in voice preset.'))
                if dialog.IsModal():
                    preview_preset(candidates[index])
                return
            if action == 'graphic_preset':
                initial = (loaded if loaded is not None
                           and graphic_equalizer_settings(loaded.effects) is not None
                           else editor.preset(role, tr('Graphic equalizer')))
                candidate = edit_graphic_equalizer(dialog, existing=initial, language=language)
                if candidate is not None:
                    preview_preset(candidate)
                return
            if not dialog.IsModal():
                return
            preset = editor.preset(role, preset_name.GetValue()) if action == 'save_preset' else None
            if not dialog.IsModal():
                return
            picker = wx.FileDialog(dialog,
                tr('Save a reusable effect preset' if preset else 'Load an effect preset'),
                wildcard=tr('Effect presets (*.json)|*.json'),
                style=wx.FD_SAVE if preset else wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            with _owned_effect_dialog(picker, language):
                if picker.ShowModal() != wx.ID_OK or not dialog.IsModal():
                    return
                path = Path(picker.GetPath())
            # The selected path is not a settled action until native cleanup
            # succeeds and the parent still owns the draft.
            if not dialog.IsModal():
                return
            if preset is not None:
                protect_destination(path)
                if not dialog.IsModal():
                    return
                approval = approve_export_destination(dialog, path, private_root=private_root)
                if approval is None or not dialog.IsModal():
                    return
                def publication_cancelled():
                    # Confirming a filename is not authority to write a preset
                    # from a retired Studio review. Revalidate at the existing
                    # export checkpoints, including immediately before publication.
                    if not dialog.IsModal():
                        return True
                    protect_destination(path)
                    return not dialog.IsModal()

                save_preset(path, preset, private_root=private_root, approval=approval,
                            cancelled=publication_cancelled)
                if dialog.IsModal():
                    report(tr('Preset "{name}" saved separately. The project draft is not yet changed.', name=preset.name))
            else:
                # Reuse the replacement-admission rule from #391: cancellation of
                # the picker preserves the preview, but a failed selected load does not.
                loaded = None
                buttons['apply_preset'].Enable(False)
                if not dialog.IsModal():
                    return
                preview.ChangeValue(tr('No preset loaded.'))
                if not dialog.IsModal():
                    return
                candidate = load_preset(path)
                if dialog.IsModal():
                    preview_preset(candidate)
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            if dialog.IsModal():
                report(exc)

    row = wx.BoxSizer(wx.HORIZONTAL)
    for action, label in (('load_preset', 'Load preset...'), ('apply_preset', 'Apply loaded preset'),
                          ('save_preset', 'Save named preset...')):
        label = tr(label)
        button = wx.Button(dialog, label=label)
        button.SetName(label)
        button.Bind(wx.EVT_BUTTON, lambda event, choice=action: run_action(preset_action, choice))
        buttons[action] = button
        row.Add(button, 0, wx.ALL, 4)
    buttons['apply_preset'].Enable(False)
    layout.Add(row, 0, wx.EXPAND | wx.LEFT, 4)
    row = wx.BoxSizer(wx.HORIZONTAL)
    for action, label in (('builtin_preset', 'Preview built-in preset...'),
                          ('graphic_preset', 'Configure graphic equalizer...')):
        button = wx.Button(dialog, label=tr(label))
        button.SetName(tr(label))
        button.Bind(wx.EVT_BUTTON, lambda event, choice=action: run_action(preset_action, choice))
        buttons[action] = button
        row.Add(button, 1, wx.ALL, 4)
    layout.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)
    status_label = wx.StaticText(dialog, label=tr('Effect editing status'))
    status = wx.TextCtrl(dialog, value=tr('Choose a role or master and an effect to edit.'),
                        style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 65))
    status.SetName(tr('Effect editing status'))
    layout.Add(status_label, 0, wx.LEFT | wx.TOP, 8)
    layout.Add(status, 0, wx.EXPAND | wx.ALL, 8)

    def apply(event):
        nonlocal accepted
        try:
            value = mix.GetValue()
            if not dialog.IsModal():
                return
            editor.set_master_mix(float(value))
            candidate = editor.script()
            if not dialog.IsModal():
                return
            dialog.EndModal(wx.ID_OK)
            accepted = candidate
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            if dialog.IsModal():
                report(exc)

    row = wx.BoxSizer(wx.HORIZONTAL)
    for identifier, key, label in ((wx.ID_OK, 'accept', 'Apply chain changes'),
                                    (wx.ID_CANCEL, 'cancel', 'Cancel chain changes')):
        label = tr(label)
        button = wx.Button(dialog, identifier, label)
        button.SetName(label)
        if identifier == wx.ID_OK:
            button.Bind(wx.EVT_BUTTON, lambda event: run_action(apply, event))
        buttons[key] = button
        row.Add(button, 0, wx.ALL, 4)
    layout.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
    dialog.SetSizer(layout)
    dialog.SetMinSize((750, 720))
    dialog.SetEscapeId(wx.ID_CANCEL)
    role_choice.Bind(wx.EVT_CHOICE, lambda event: run_action(refresh))
    chain.Bind(wx.EVT_LISTBOX, lambda event: run_action(selected, event))
    refresh()
    role_choice.SetFocus()
    with _owned_effect_dialog(dialog, language):
        try:
            if on_ready is not None:
                wx.CallAfter(on_ready, dialog, {'role': role_choice, 'chain': chain,
                    'master_mix': mix, 'preset_name': preset_name, 'preset_preview': preview}, buttons, status)
            return accepted if dialog.ShowModal() == wx.ID_OK else None
        finally:
            settling = True


def effect_reference(language='en'):
    lines = ['Local effect controls', '',
             'Use Structured production script and Role and master effect chains.',
             'Edit, move, bypass or remove steps, then Apply chain changes.',
             'Each role and the master has at most 16 effects; they run in the displayed order.',
             'Preview a built-in voice preset or load a named JSON preset; review it before applying it to one selected target.',
             'Configure graphic equalizer previews ten fixed bands with numeric gains, Up/Down adjustment, reset and bypass. Apply loaded preset replaces only the selected pending chain.',
             'Graphic equalizer bands with zero gain are bypassed. Each enabled frequency must be below half the actual input audio rate.',
             'Save named preset writes a separate reusable file after destination approval.',
             'Preset files contain only a name and typed numeric effects, never voices or executable paths.',
             'Gate hold keeps the linked detector open after its last threshold crossing; release follows the selected interval. Zero uses the original gate.',
             'Reverb uses four reflections. Pre-delay shifts only reflections; damping reduces their high frequencies. Zero keeps the original response. Pitch and tempo are separate controls.',
             'Master dry/wet uses a linear blend from 0 (dry) to 1 (fully processed), with no automatic gain normalization.',
             'The master uses a 0.95 safety ceiling. Tempo and pitch remain role-only before timing is measured.',
             'Master chapter files are exact frame slices of the processed programme; stems are pre-master.',
             'No effect downloads a model or changes the original source.', '']
    lines = [studio_text(language, line) for line in lines]
    for kind, parameters in effect_controls().items():
        lines.append(kind)
        if not parameters:
            lines.append(studio_text(language, '  Uses the bounded FFmpeg default settings.'))
        for name, spec in parameters.items():
            lines.append(studio_text(language, '  {name}: default {default}; {minimum} to {maximum} {unit}',
                                     name=name, default=spec['default'], minimum=spec['minimum'],
                                     maximum=spec['maximum'], unit=spec['unit']))
        lines.append('')
    return '\n'.join(lines)
