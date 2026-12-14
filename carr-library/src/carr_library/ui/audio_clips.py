"""Accessible clip parameters for the existing Audio Studio worker and draft."""
from dataclasses import asdict

from .clip_labels import clip_translator, accessible_caption, clip_number, clip_error

from ..audio.models import Clip, CLIP_TRACKS, number, MAX_CLIP_SECONDS


FIELDS = (
    ('start', 'Start in chapter, seconds', '0'),
    ('trim_start', 'Start in original audio, seconds', '0'),
    ('duration', 'Selected duration, seconds; blank uses remaining audio', ''),
    ('gain_db', 'Gain, decibels: minus 60 to plus 12', '0'),
    ('pan', 'Stereo balance: minus 1 left, 0 center, plus 1 right', '0'),
    ('fade_in', 'Fade in, seconds', '0'),
    ('fade_out', 'Fade out, seconds', '0'),
)


def clip_values(values, *, track, title, text=None):
    """Pure form boundary shared by native controls and portable regressions."""
    if type(values) is not dict or set(values) != {row[0] for row in FIELDS}:
        raise ValueError('Every clip parameter needs an explicit field.')
    parsed = {}
    for key, label, _ in FIELDS:
        raw = values[key]
        if not isinstance(raw, str):
            raise ValueError('Enter clip parameters as finite numbers.')
        raw = raw.strip()
        parsed[key] = (None if key == 'duration' and not raw else
                       float(raw) if text is None else clip_number(text, raw, label))
    candidate = Clip('preview', 'retained.wav', track=track, title=title, **parsed)
    data = asdict(candidate)
    return {key: value for key, value in data.items() if key not in ('id', 'asset')}


def crossfade_duration(value, *, text=None):
    """Validate the explicit form value; sample alignment is checked on Apply."""
    if not isinstance(value, str):
        raise ValueError('Enter crossfade duration as finite seconds.')
    parsed = float(value.strip()) if text is None else clip_number(text, value.strip(), 'Crossfade duration, seconds')
    return number(parsed, 0.000001, MAX_CLIP_SECONDS, 'Crossfade duration')


def choose_saved_favorite(parent, favorites):
    """Use ordinary keyboard dialogs for selection, full notice and consent."""
    from .research_actions import NativeDialogs
    text, dialogs = clip_translator(parent), NativeDialogs()
    title = text('Saved music and sound effects')
    if not favorites:
        dialogs.show(parent, title, text('No saved favorites. Save a music or sound-effect clip as a favorite, then save its project.'))
        return None
    index = dialogs.choose(parent, title, text('Choose a saved selection from this library.'),
        [text('{name} — {project}', name=row.value['name'], project=row.project_title) for row in favorites])
    if index is None:
        return None
    selected, value = favorites[index], favorites[index].value
    details = '\n\n'.join((value['name'], text('Rights and license notice') + ': ' + value['rights'],
        text('Audio source and credit') + ': ' + value['provenance'],
        'SHA-256: ' + value['sha256'],
        text('Generated recipe') + ':\n' + (value['recipe'] or text('No generated recipe was supplied.')),
        text('These are saved source notices, not a new rights approval. Use the audio only within its permitted terms.')))
    dialogs.show(parent, text('Review saved audio and rights'), details)
    choice = dialogs.choose(parent, title, text('Retain an independent copy in the chosen chapter?'),
                            (text('Use this saved audio'), text('Cancel')))
    return selected if choice == 0 else None


def show_clip_editor(parent, plan, *, selected_id=None, clipboard_available=False,
                     local_favorites=(), on_ready=None):
    """Return one explicit request; the Studio owns I/O, cancellation and save."""
    import wx
    text = clip_translator(parent)
    dialog = wx.Dialog(parent, title=text('Chapter audio clips'), size=(900, 800),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    request = None
    settled = False
    accepting = False

    def live_modal():
        return not settled and dialog.IsModal() and dialog.IsShown()

    try:
        dialog.SetName(text('Chapter audio clips'))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=text(
            'Clips keep an independent PCM WAV/RF64 copy. Their start does not move spoken lines.\n'
            'Music and ambience duck under speech, microphone and sound-effects tracks.\n'
            'Save settings before Preview. Copy and Cut keep the original audio; Paste uses this project session.\n'
            'Split uses a sample boundary outside fades. Join combines adjacent selections of the same source.\n'
            'Crossfade overlaps two adjacent clips with paired fades and retains the original chapter extent.\n'
            'Consolidate bakes adjacent clips of one track into new PCM; original audio and controls remain saved.')),
            0, wx.EXPAND | wx.ALL, 8)
        body = wx.ScrolledWindow(dialog, style=wx.VSCROLL)
        body.SetScrollRate(0, 16)
        grid = wx.FlexGridSizer(cols=2, hgap=8, vgap=5)
        grid.AddGrowableCol(1)

        def field(label, create_control):
            label = text(label)
            grid.Add(wx.StaticText(body, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            control = create_control()
            control.SetName(label)
            grid.Add(control, 1, wx.EXPAND)
            return control

        scene_choice = field('Chapter', lambda: wx.Choice(body, choices=[s.title for s in plan.scenes]))
        scene_choice.SetSelection(0)
        clip_choice = field('Clip', lambda: wx.Choice(body))
        title = field('Clip name', lambda: wx.TextCtrl(body, value=''))
        controls = {key: field(label, lambda: wx.TextCtrl(body, value=default)) for key, label, default in FIELDS}
        track = field('Track role', lambda: wx.Choice(body, choices=[text(role) for role in CLIP_TRACKS]))
        track.SetSelection(0)
        destination = field('Move to chapter', lambda: wx.Choice(body, choices=[s.title for s in plan.scenes]))
        destination.SetSelection(0)
        minimum = field('Minimum chapter duration, seconds', lambda: wx.TextCtrl(body, value='1'))
        split_at = field('Split position from clip start, seconds', lambda: wx.TextCtrl(body, value='0.5'))
        join_choice = field('Adjacent clip to join, consolidate or crossfade', lambda: wx.Choice(body))
        crossfade_seconds = field('Crossfade duration, seconds', lambda: wx.TextCtrl(body, value='0.25'))
        body.SetSizer(grid)
        body.FitInside()
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(dialog, label=text('Clip editing status')), 0, wx.LEFT | wx.RIGHT, 8)
        status = wx.TextCtrl(dialog, value=text('No audio starts until Preview is chosen.'),
                            style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 65))
        status.SetName(text('Clip editing status'))
        layout.Add(status, 0, wx.EXPAND | wx.ALL, 8)
        buttons = {}
        displayed_scene = None

        def current_scene():
            index = scene_choice.GetSelection()
            if not 0 <= index < len(plan.scenes):
                raise ValueError('Choose a chapter.')
            return plan.scenes[index]

        def current_clip():
            scene = current_scene()
            index = clip_choice.GetSelection()
            if not 0 <= index < len(scene.clips):
                raise ValueError('Choose an existing clip.')
            return scene.clips[index]

        def selected(event=None):
            if settled or (event is not None and not live_modal()):
                return
            try:
                clip = current_clip()
            except ValueError:
                clip = None
            for key, _, default in FIELDS:
                value = getattr(clip, key) if clip is not None else default
                controls[key].ChangeValue('' if value is None else str(value))
            title.ChangeValue(clip.title if clip is not None else '')
            track.SetSelection(CLIP_TRACKS.index(clip.track) if clip is not None else 0)
            for key in ('edit', 'remove', 'move', 'preview', 'copy', 'cut', 'split', 'join', 'consolidate', 'crossfade'):
                if key in buttons:
                    buttons[key].Enable(clip is not None)
            if 'paste' in buttons:
                buttons['paste'].Enable(bool(clipboard_available))
            if 'favorite' in buttons:
                buttons['favorite'].Enable(clip is not None and clip.track in ('music', 'sfx', 'ambience'))
            if 'remove_favorite' in buttons:
                buttons['remove_favorite'].Enable(bool(local_favorites))

        def scene_changed(event=None, *, wanted=None):
            nonlocal displayed_scene
            if settled or (event is not None and not live_modal()):
                return
            scene = current_scene()
            if event is not None and scene.id == displayed_scene:
                return
            displayed_scene = scene.id
            clip_choice.SetItems([text('{title} — {track}, start {seconds:g}s', title=c.title or c.asset,
                                       track=text(c.track), seconds=c.start) for c in scene.clips])
            choice = next((i for i, c in enumerate(scene.clips) if c.id == wanted), -1)
            clip_choice.SetSelection(choice)
            join_choice.SetItems([text('{title} — {seconds:g}s', title=c.title or c.asset, seconds=c.start) for c in scene.clips])
            join_choice.SetSelection(-1)
            minimum.ChangeValue(str(scene.minimum_duration or 1))
            selected()

        def accept(action):
            nonlocal request, settled, accepting
            if accepting or not live_modal():
                return
            accepting = True
            try:
                scene = current_scene()
                # A queued choice event must not reinterpret a visible clip
                # index as a clip in another chapter. Refresh and require retry.
                if scene.id != displayed_scene:
                    scene_changed()
                    raise ValueError('The selected chapter changed. Review its clips and try again.')
                result = {'action': action, 'scene_id': scene.id}
                if action in ('edit', 'remove', 'move', 'preview', 'copy', 'cut', 'split', 'join', 'consolidate', 'crossfade', 'favorite'):
                    result['clip_id'] = current_clip().id
                if action in ('add', 'edit'):
                    index = track.GetSelection()
                    if not 0 <= index < len(CLIP_TRACKS):
                        raise ValueError('Choose a track role.')
                    result['values'] = clip_values({key: item.GetValue() for key, item in controls.items()},
                                                  track=CLIP_TRACKS[index], title=title.GetValue(), text=text)
                if action == 'add':
                    picker = wx.FileDialog(dialog, text('Retain a local PCM WAV or RF64 clip'),
                        wildcard=text('PCM audio (*.wav;*.rf64)|*.wav;*.rf64|All files (*.*)|*.*'),
                        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                    try:
                        if picker.ShowModal() != wx.ID_OK or not live_modal():
                            return
                        result['source'] = picker.GetPath()
                    finally:
                        picker.Destroy()
                elif action == 'favorite':
                    from .research_actions import NativeDialogs
                    values = NativeDialogs().fields(dialog, text('Save audio favorite'), (
                        ('name', text('Favorite name'), current_clip().title or current_clip().asset, False),
                        ('rights', text('Rights and license notice'), '', False),
                        ('provenance', text('Audio source and credit'), '', False),
                        ('recipe_path', text('Generated recipe JSON path; optional'), '', False)),
                        explanation=text('Save the current retained audio and its controls. Enter its permitted use and source; no audio is generated or uploaded.'))
                    if values is None or not live_modal():
                        return
                    result['fields'] = values
                elif action == 'remove_favorite':
                    from .research_actions import NativeDialogs
                    if not local_favorites:
                        raise ValueError('Choose a favorite saved in this project.')
                    index = NativeDialogs().choose(dialog, text('Remove saved favorite'),
                        text('Remove only the favorite metadata. The retained audio and chapter clips remain unchanged.'),
                        [value['name'] for value in local_favorites])
                    if index is None or not live_modal():
                        return
                    result['favorite_id'] = local_favorites[index]['id']
                elif action == 'browse_favorites':
                    result['position'] = number(clip_number(text, controls['start'].GetValue(), FIELDS[0][1]), 0,
                                                MAX_CLIP_SECONDS, 'Pasted clip start')
                elif action == 'paste':
                    if not clipboard_available:
                        raise ValueError('Copy or cut a retained clip in this project session first.')
                    result['position'] = number(clip_number(text, controls['start'].GetValue(), FIELDS[0][1]), 0,
                                                MAX_CLIP_SECONDS, 'Pasted clip start')
                elif action == 'split':
                    result['split_at'] = number(clip_number(text, split_at.GetValue(), 'Split position from clip start, seconds'), 0.000001,
                                                MAX_CLIP_SECONDS, 'Split position')
                elif action in ('join', 'consolidate', 'crossfade'):
                    index = join_choice.GetSelection()
                    if not 0 <= index < len(scene.clips) or scene.clips[index].id == result['clip_id']:
                        raise ValueError('Choose another adjacent clip in this chapter.')
                    result['other_id'] = scene.clips[index].id
                    if action == 'crossfade':
                        result['crossfade_seconds'] = crossfade_duration(crossfade_seconds.GetValue(), text=text)
                elif action == 'duration':
                    result['minimum_duration'] = number(clip_number(text, minimum.GetValue(), 'Minimum chapter duration, seconds'), .000001,
                                                       MAX_CLIP_SECONDS, 'Chapter minimum duration')
                elif action == 'move':
                    index = destination.GetSelection()
                    if not 0 <= index < len(plan.scenes) or plan.scenes[index].id == scene.id:
                        raise ValueError('Choose another destination chapter.')
                    result['scene_id'] = plan.scenes[index].id
                if not live_modal():
                    return
                settled = True
                request = result
                dialog.EndModal(wx.ID_OK)
            except (ValueError, TypeError, OverflowError) as exc:
                if live_modal():
                    status.ChangeValue(clip_error(text, exc))
                    status.SetFocus()
            finally:
                accepting = False

        for specs in (
            (('add', '&Add local audio'), ('edit', '&Save clip settings'), ('remove', '&Remove clip')),
            (('move', '&Move to chapter'), ('duration', 'Set chapter &duration'), ('preview', '&Preview saved clip')),
            (('copy', '&Copy clip'), ('cut', 'Cu&t clip'), ('paste', 'Paste c&lip at start')),
            (('split', 'Spl&it clip'), ('join', '&Join adjacent clips'),
             ('consolidate', 'Consolidate into &new audio'), ('crossfade', 'Cross&fade adjacent clips')),
            (('favorite', 'Save as fa&vorite'), ('browse_favorites', 'Use saved a&udio'),
             ('remove_favorite', 'Remove favorit&e'))):
            row = wx.BoxSizer(wx.HORIZONTAL)
            for action, label in specs:
                caption = text(label)
                button = wx.Button(dialog, label=caption)
                button.SetName(accessible_caption(caption))
                button.Bind(wx.EVT_BUTTON, lambda event, choice=action: accept(choice))
                buttons[action] = button
                row.Add(button, 0, wx.ALL, 4)
            layout.Add(row, 0, wx.EXPAND | wx.LEFT, 4)
        close = wx.Button(dialog, wx.ID_CANCEL, text('Close clip editor'))
        close.SetName(text('Close clip editor'))
        layout.Add(close, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        scene_choice.Bind(wx.EVT_CHOICE, scene_changed)
        clip_choice.Bind(wx.EVT_CHOICE, selected)
        if selected_id:
            for index, scene in enumerate(plan.scenes):
                if any(clip.id == selected_id for clip in scene.clips):
                    scene_choice.SetSelection(index)
                    break
        scene_changed(wanted=selected_id)
        scene_choice.SetFocus()
        if on_ready is not None:
            def notify_ready():
                if live_modal():
                    on_ready(dialog, {'scene': scene_choice, 'clip': clip_choice, 'title': title,
                        'track': track, 'destination': destination, 'minimum': minimum,
                        'split_at': split_at, 'join': join_choice,
                        'crossfade_seconds': crossfade_seconds, **controls}, buttons, status)
            wx.CallAfter(notify_ready)
        return request if dialog.ShowModal() == wx.ID_OK else None
    finally:
        settled = True
        dialog.Destroy()
