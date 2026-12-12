"""Native marker controls for the existing Studio draft and worker."""
from ..audio.models import Marker, ProductionPlan, SAMPLE_RATES, MAX_CLIP_SECONDS, number
from .studio_dialog_language import dialog_translator, accessible_caption

_UK = {
    'Scene markers': 'Мітки сцен',
    'Name a position relative to an existing scene. Enter seconds to the nearest project sample.\nSave the project to keep the marker.': 'Назвіть позицію в наявній сцені. Введіть секунди з точністю до найближчого відліку проєкту.\nЗбережіть проєкт, щоб залишити мітку.',
    'Marker scene': 'Сцена мітки',
    'Existing scene marker': 'Наявна мітка сцени',
    'Marker name': 'Назва мітки',
    'Position in scene, seconds': 'Позиція в сцені, секунди',
    'Choose the scene and marker position.': 'Виберіть сцену й позицію мітки.',
    'Scene marker editing status': 'Стан редагування мітки сцени',
    'Choose an existing scene.': 'Виберіть наявну сцену.',
    'Choose an existing marker from this scene.': 'Виберіть наявну мітку цієї сцени.',
    'Enter marker seconds for the current project sample rate.': 'Введіть позицію мітки в секундах для поточної частоти дискретизації.',
    'A marker label must fit on one line.': 'Назва мітки має бути в одному рядку.',
    'Enter marker position as a finite number.': 'Введіть позицію мітки як скінченне число.',
    'Marker position must be a finite number between 0 and 31536000.': 'Позиція мітки має бути скінченним числом від 0 до 31536000 секунд.',
    'Marker label must be text of at most 256 characters.': 'Назва мітки має містити від 1 до 256 символів.',
    'Marker label contains a control character.': 'Назва мітки містить керівний символ.',
    '&Add scene marker': 'Додати мітку сцени (&A)',
    '&Save marker settings': 'Зберегти параметри мітки (&S)',
    '&Remove scene marker': 'Видалити мітку сцени (&R)',
    'Close marker editor': 'Закрити редактор міток',
    '{label} — {position:g} seconds': '{label} — {position:g} с',
}


def marker_values(position, label, *, sample_rate):
    """Quantize explicit UI seconds once; saved wire values remain exact."""
    if (type(position) is not str or type(sample_rate) is not int
            or sample_rate not in SAMPLE_RATES):
        raise ValueError('Enter marker seconds for the current project sample rate.')
    try:
        seconds = float(position.strip())
    except (ValueError, OverflowError) as exc:
        raise ValueError('Enter marker position as a finite number.') from exc
    seconds = number(seconds, 0, MAX_CLIP_SECONDS, 'Marker position')
    aligned = round(seconds * sample_rate) / sample_rate
    marker = Marker('form-marker', 'form-scene', aligned, label)
    return {'position': marker.position, 'label': marker.label}


def show_marker_editor(parent, plan, *, selected_id=None, current=lambda: None, on_ready=None):
    """Return one explicit metadata request; the Studio owns its publication."""
    if not isinstance(plan, ProductionPlan) or plan.input_kind != 'script':
        raise ValueError('Scene markers require a current structured production plan.')
    current()
    import wx
    tr = dialog_translator(parent, _UK)
    dialog = wx.Dialog(parent, title=tr('Scene markers'), size=(680, 440),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    request = None
    settled = False

    def live_modal():
        # MSW may still report IsModal after EndModal hides the window.
        return not settled and dialog.IsModal() and dialog.IsShown()

    try:
        dialog.SetName(tr('Scene markers'))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=tr('Name a position relative to an existing scene. Enter seconds to the nearest project sample.\n'
            'Save the project to keep the marker.')),
            0, wx.EXPAND | wx.ALL, 8)
        grid = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
        grid.AddGrowableCol(1)

        def field(label, create_control):
            label = tr(label)
            grid.Add(wx.StaticText(dialog, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            control = create_control()
            control.SetName(label)
            grid.Add(control, 1, wx.EXPAND)
            return control

        scene = field('Marker scene', lambda: wx.Choice(dialog,
            choices=[f'{index}. {item.title}' for index, item in enumerate(plan.scenes, 1)]))
        scene.SetSelection(0)
        marker = field('Existing scene marker', lambda: wx.Choice(dialog))
        label = field('Marker name', lambda: wx.TextCtrl(dialog, value=''))
        label.SetMaxLength(256)
        position = field('Position in scene, seconds', lambda: wx.TextCtrl(dialog, value='0'))
        layout.Add(grid, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(dialog, label=tr('Scene marker editing status')), 0, wx.ALL, 4)
        status = wx.TextCtrl(dialog, value=tr('Choose the scene and marker position.'),
                            style=wx.TE_READONLY | wx.TE_MULTILINE)
        status.SetName(tr('Scene marker editing status'))
        layout.Add(status, 0, wx.EXPAND | wx.ALL, 8)
        visible, buttons = [], {}
        displayed_scene = None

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
            if settled or (event is not None and not live_modal()):
                return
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
            nonlocal displayed_scene
            if settled or (event is not None and not live_modal()):
                return
            scene_id = current_scene().id
            if event is not None and scene_id == displayed_scene:
                return
            displayed_scene = scene_id
            visible[:] = [item for item in plan.markers if item.scene_id == scene_id]
            marker.SetItems([tr('{label} — {position:g} seconds', label=item.label, position=item.position) for item in visible])
            marker.SetSelection(next((i for i, item in enumerate(visible) if item.id == wanted), -1))
            selected()

        def accept(action):
            nonlocal request, settled
            if not live_modal():
                return
            try:
                current()
                if not live_modal():
                    return
                result = {'action': action}
                if action == 'add':
                    result['scene_id'] = current_scene().id
                else:
                    result['marker_id'] = current_marker().id
                if action in ('add', 'edit'):
                    result.update(marker_values(position.GetValue(), label.GetValue(),
                                                sample_rate=plan.sample_rate))
                current()
                if not live_modal():
                    return
                settled = True
                request = result
                dialog.EndModal(wx.ID_OK)
            except (ValueError, TypeError, OverflowError, InterruptedError) as error:
                if not live_modal():
                    return
                status.ChangeValue(tr(str(error)))
                status.SetFocus()

        row = wx.BoxSizer(wx.HORIZONTAL)
        for action, title in (('add', '&Add scene marker'), ('edit', '&Save marker settings'),
                              ('remove', '&Remove scene marker')):
            title = tr(title)
            button = wx.Button(dialog, label=title)
            button.SetName(accessible_caption(title))
            button.Bind(wx.EVT_BUTTON, lambda event, chosen=action: accept(chosen))
            buttons[action] = button
            row.Add(button, 0, wx.ALL, 4)
        close = wx.Button(dialog, wx.ID_CANCEL, tr('Close marker editor'))
        close.SetName(tr('Close marker editor'))
        row.Add(close, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.ALL, 4)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        scene.Bind(wx.EVT_CHOICE, scene_changed)
        marker.Bind(wx.EVT_CHOICE, selected)
        chosen = next((item for item in plan.markers if item.id == selected_id), None)
        first_scene = (next(i for i, item in enumerate(plan.scenes) if item.id == chosen.scene_id)
                       if chosen is not None else 0)

        def select_initial(event):
            if not settled and event.IsShown() and dialog.IsShown():
                dialog.Unbind(wx.EVT_SHOW, handler=select_initial)
                scene.SetSelection(first_scene)
                scene_changed(wanted=selected_id)
            event.Skip()

        dialog.Bind(wx.EVT_SHOW, select_initial)
        scene.SetFocus()
        current()
        if on_ready is not None:
            def notify_ready():
                if live_modal():
                    on_ready(dialog, {'scene': scene, 'marker': marker,
                        'label': label, 'position': position}, buttons, status)
            wx.CallAfter(notify_ready)
        if dialog.ShowModal() != wx.ID_OK:
            return None
        current()
        return request
    finally:
        settled = True
        dialog.Destroy()
