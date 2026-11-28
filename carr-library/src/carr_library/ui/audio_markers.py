"""Native marker controls for the existing Studio draft and worker."""
from ..audio.models import Marker, ProductionPlan, SAMPLE_RATES, MAX_CLIP_SECONDS, number


def marker_values(position, label, *, sample_rate):
    """Quantize explicit UI seconds once; saved wire values remain exact."""
    if (type(position) is not str or type(sample_rate) is not int
            or sample_rate not in SAMPLE_RATES):
        raise ValueError('Enter marker seconds for the current project sample rate.')
    seconds = number(float(position.strip()), 0, MAX_CLIP_SECONDS, 'Marker position')
    aligned = round(seconds * sample_rate) / sample_rate
    marker = Marker('form-marker', 'form-scene', aligned, label)
    return {'position': marker.position, 'label': marker.label}


def show_marker_editor(parent, plan, *, selected_id=None, current=lambda: None, on_ready=None):
    """Return one explicit metadata request; the Studio owns its publication."""
    if not isinstance(plan, ProductionPlan) or plan.input_kind != 'script':
        raise ValueError('Scene markers require a current structured production plan.')
    current()
    import wx
    dialog = wx.Dialog(parent, title='Scene markers', size=(680, 440),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    request = None
    try:
        dialog.SetName('Scene markers')
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=(
            'Markers name a position relative to an existing scene. They do not add audio or extend a chapter.\n'
            'Entered seconds are rounded to the nearest sample of this project.\n'
            'Each accepted change uses the normal Studio draft history; save the project to retain it.')),
            0, wx.EXPAND | wx.ALL, 8)
        grid = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
        grid.AddGrowableCol(1)

        def field(label, control):
            grid.Add(wx.StaticText(dialog, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            control.SetName(label)
            grid.Add(control, 1, wx.EXPAND)
            return control

        scene = field('Marker scene', wx.Choice(dialog,
            choices=[f'{index}. {item.title}' for index, item in enumerate(plan.scenes, 1)]))
        scene.SetSelection(0)
        marker = field('Existing scene marker', wx.Choice(dialog))
        label = field('Marker name', wx.TextCtrl(dialog, value=''))
        label.SetMaxLength(256)
        position = field('Position in scene, seconds', wx.TextCtrl(dialog, value='0'))
        layout.Add(grid, 1, wx.EXPAND | wx.ALL, 8)
        status = wx.TextCtrl(dialog, value='No audio is changed by a marker edit.',
                            style=wx.TE_READONLY | wx.TE_MULTILINE)
        status.SetName('Scene marker editing status')
        layout.Add(status, 0, wx.EXPAND | wx.ALL, 8)
        visible, buttons = [], {}

        def current_scene():
            index = scene.GetSelection()
            if not 0 <= index < len(plan.scenes):
                raise ValueError('Choose an existing scene.')
            return plan.scenes[index]

        def current_marker():
            index = marker.GetSelection()
            if not 0 <= index < len(visible):
                raise ValueError('Choose an existing marker from this scene.')
            return visible[index]

        def selected(event=None):
            try:
                value = current_marker()
            except ValueError:
                value = None
            label.ChangeValue(value.label if value else '')
            position.ChangeValue(str(value.position) if value else '0')
            for action in ('edit', 'remove'):
                if action in buttons:
                    buttons[action].Enable(value is not None)

        def scene_changed(event=None, *, wanted=None):
            visible[:] = [item for item in plan.markers if item.scene_id == current_scene().id]
            marker.SetItems([f'{item.label} — {item.position:g} seconds' for item in visible])
            marker.SetSelection(next((i for i, item in enumerate(visible) if item.id == wanted), -1))
            selected()

        def accept(action):
            nonlocal request
            try:
                current()
                result = {'action': action}
                if action == 'add':
                    result['scene_id'] = current_scene().id
                else:
                    result['marker_id'] = current_marker().id
                if action in ('add', 'edit'):
                    result.update(marker_values(position.GetValue(), label.GetValue(),
                                                sample_rate=plan.sample_rate))
                else:
                    question = wx.MessageDialog(dialog,
                        'Remove the selected named marker? Its audio and scene will remain unchanged.',
                        'Remove scene marker', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                    try:
                        approved = question.ShowModal() == wx.ID_YES
                    finally:
                        question.Destroy()
                    current()
                    if not approved:
                        return
                current()
                request = result
                dialog.EndModal(wx.ID_OK)
            except (ValueError, TypeError, OverflowError, InterruptedError) as error:
                status.ChangeValue(str(error))
                status.SetFocus()

        row = wx.BoxSizer(wx.HORIZONTAL)
        for action, title in (('add', 'Add scene marker'), ('edit', 'Save marker settings'),
                              ('remove', 'Remove scene marker')):
            button = wx.Button(dialog, label=title)
            button.SetName(title)
            button.Bind(wx.EVT_BUTTON, lambda event, chosen=action: accept(chosen))
            buttons[action] = button
            row.Add(button, 0, wx.ALL, 4)
        close = wx.Button(dialog, wx.ID_CANCEL, 'Close marker editor')
        close.SetName('Close marker editor')
        row.Add(close, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.ALL, 4)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        scene.Bind(wx.EVT_CHOICE, scene_changed)
        marker.Bind(wx.EVT_CHOICE, selected)
        chosen = next((item for item in plan.markers if item.id == selected_id), None)
        if chosen is not None:
            scene.SetSelection(next(i for i, item in enumerate(plan.scenes) if item.id == chosen.scene_id))
        scene_changed(wanted=selected_id)
        scene.SetFocus()
        current()
        if on_ready is not None:
            wx.CallAfter(on_ready, dialog, {'scene': scene, 'marker': marker,
                'label': label, 'position': position}, buttons, status)
        if dialog.ShowModal() != wx.ID_OK:
            return None
        current()
        return request
    finally:
        dialog.Destroy()
