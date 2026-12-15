"""Explicit tag/cover review and create-only export on the current media owner."""
from pathlib import Path

from ..audio.capture_types import AudioBudget
from ..audio.media_conversion import MediaConversionService
from ..audio.media_metadata import MetadataChanges, MetadataPlan, MetadataResult, TAG_FIELDS
from ..research.export_file import _filename
from .transcription_dialog import TranscriptionSession, _error_text
from .studio_dialog_language import dialog_translator
from .media_metadata_labels import UK

_COVER_MODES = ('keep', 'replace', 'remove')
_TAG_LABELS = {'title': 'Title', 'artist': 'Artist or narrator', 'album': 'Album or book',
    'album_artist': 'Album artist or author', 'composer': 'Composer', 'genre': 'Genre',
    'date': 'Date', 'track': 'Track number / total', 'disc': 'Disc number / total',
    'comment': 'Comment', 'copyright': 'Copyright notice'}


def choices(fields, selected):
    tags = {name: fields[name].GetValue() for name in TAG_FIELDS if selected[name].GetValue()}
    index = fields['cover_mode'].GetSelection()
    if type(index) is not int or not 0 <= index < len(_COVER_MODES):
        raise ValueError('Choose keep, replace or remove for the cover.')
    mode = _COVER_MODES[index]
    cover = fields['cover'].GetValue().strip() if mode == 'replace' else None
    changes = MetadataChanges(tags, mode, cover)
    source = fields['source'].GetValue().strip()
    parent = fields['parent'].GetValue().strip()
    if not source or not parent:
        raise ValueError('Choose the original audio and an existing export parent folder.')
    name = fields['folder'].GetValue()
    _filename(name)
    try:
        mib = int(fields['work_mib'].GetValue())
        seconds = float(fields['timeout'].GetValue())
    except (TypeError, ValueError):
        raise ValueError('Enter an integer work allowance and a finite timeout.') from None
    budget = AudioBudget(timeout=seconds, max_output_bytes=mib * 1024**2)
    return source, Path(parent) / name, changes, budget


def preview(plan, translate=None):
    if type(plan) is not MetadataPlan:
        raise ValueError('The metadata worker did not return a typed review.')
    before = dict(plan.snapshot.tags)
    cover = (plan.snapshot.cover if plan.changes.cover_mode == 'keep'
             else plan.replacement_cover if plan.changes.cover_mode == 'replace' else None)
    tr = translate or (lambda text, **values: text.format(**values))
    audio = plan.snapshot.audio
    lines = [tr('Original: {path}', path=plan.snapshot.source.path),
        tr('New folder: {path}', path=plan.destination.target),
        tr('Audio: {codec}, {rate} Hz, {channels} channel(s). Encoded audio is copied without re-encoding.',
           codec=audio.codec, rate=audio.sample_rate, channels=audio.channels),
        tr('Cover: {action}', action=tr(plan.changes.cover_mode))]
    lines.append(tr('Cover image: {width} by {height} pixels, {codec}.',
                    width=cover.width, height=cover.height, codec=cover.codec)
                 if cover else tr('No cover in the resulting copy.'))
    lines.append(tr('Tag changes:'))
    for key, value in plan.changes.tags:
        lines.append(tr(_TAG_LABELS[key]) + ': ' + (before.get(key) or tr('(absent)'))
                     + ' → ' + (value or tr('(absent)')))
    if not plan.changes.tags:
        lines.append(tr('No tag changes.'))
    lines += [tr('Measured chapters retained: {count}', count=len(plan.snapshot.chapters)),
              tr('Use only audio and cover art you have permission to export.')]
    return '\n'.join(lines)


class MediaMetadataDialog:
    """One modal observer; work remains on Desktop.run_job and its media service."""
    def _t(self, message, **values):
        return dialog_translator(self.frame, UK)(message, **values)

    def __init__(self, frame, *, service=None):
        import wx
        self.wx, self.frame = wx, frame
        self.root = Path(frame.library.root).absolute()
        self.service = service or MediaConversionService(self.root)
        if Path(self.service.library_root).absolute() != self.root:
            raise ValueError('Metadata review must use the selected library.')
        self.plan = self.reviewed = self.result = None
        self._action = None
        self.fields, self.selected, self.buttons = {}, {}, {}
        self._withdrawn = self._destroy_requested = False
        self._native_alive = True
        owner = self
        class OwnedDialog(wx.Dialog):
            def Destroy(peer):
                if owner._destroy_requested or not owner._native_alive:
                    return False
                owner._destroy_requested = True
                owner._withdraw()
                return super().Destroy()
        self.dialog = OwnedDialog(frame, title=self._t('Review audio metadata and cover'),
            size=(1000, 900), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self._t('Audio metadata review workspace'))
        self._native_id = self.dialog.GetId()
        self.dialog.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx = self.wx
        layout = wx.BoxSizer(wx.VERTICAL)
        from wx.lib.scrolledpanel import ScrolledPanel
        body = ScrolledPanel(self.dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        body.SetName(self._t('Audio metadata scrollable fields'))
        body.SetScrollRate(0, 12)
        self.body = body
        content = wx.BoxSizer(wx.VERTICAL)
        message = wx.StaticText(body, label=self._t('Original audio stays unchanged. MP3, FLAC and M4A/M4B only. '
            'Choose only the fields you intend to change; a selected blank field removes that tag. '
            'Export creates a new folder containing the audio and its verification receipt.'))
        message.Wrap(850)
        content.Add(message, 0, wx.EXPAND | wx.ALL, 6)
        def field(name, label, value=''):
            label = self._t(label)
            content.Add(wx.StaticText(body, label=label), 0, wx.LEFT | wx.TOP, 6)
            control = wx.TextCtrl(body, value=value,
                style=wx.TE_MULTILINE if name == 'comment' else 0)
            control.SetName(label)
            control.SetMinSize((1, 48 if name == 'comment' else -1))
            content.Add(control, 0, wx.EXPAND | wx.ALL, 6)
            self.fields[name] = control
            return control
        def button(name, label, action):
            label = self._t(label)
            control = wx.Button(body, label=label)
            control.SetName(label)
            control.Bind(wx.EVT_BUTTON, action)
            self.buttons[name] = control
            content.Add(control, 0, wx.ALL, 6)
        field('source', 'Original audio file')
        button('source', 'Choose original audio...', lambda event: self.choose('source'))
        field('parent', 'Existing export parent folder')
        button('parent', 'Choose export parent...', lambda event: self.choose('parent'))
        field('folder', 'New export folder name', self._t('Reviewed audio'))
        for name in TAG_FIELDS:
            caption = self._t('Change {field}', field=self._t(_TAG_LABELS[name]))
            selected = wx.CheckBox(body, label=caption)
            selected.SetName(caption)
            selected.SetValue(False)
            self.selected[name] = selected
            content.Add(selected, 0, wx.LEFT | wx.TOP, 6)
            field(name, self._t('Metadata {field}', field=self._t(_TAG_LABELS[name])))
        content.Add(wx.StaticText(body, label=self._t('Cover action')), 0, wx.LEFT | wx.TOP, 6)
        mode = wx.Choice(body, choices=[self._t(value) for value in (
            'Keep the original cover', 'Replace with one local PNG or JPEG', 'Remove the original cover')])
        mode.SetName(self._t('Metadata cover action'))
        mode.SetSelection(0)
        content.Add(mode, 0, wx.EXPAND | wx.ALL, 6)
        self.fields['cover_mode'] = mode
        field('cover', 'Replacement cover file')
        button('cover', 'Choose replacement cover...', lambda event: self.choose('cover'))
        field('work_mib', 'Metadata work allowance, MiB', '256')
        field('timeout', 'Metadata timeout, seconds', '300')
        body.SetSizer(content)
        body.SetupScrolling(scroll_x=False, scrollIntoView=True)
        layout.Add(body, 1, wx.EXPAND | wx.ALL, 4)
        self.review_text = wx.TextCtrl(self.dialog, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.review_text.SetName(self._t('Read-only metadata review and export receipt'))
        self.review_text.SetMinSize((1, 150))
        layout.Add(self.review_text, 0, wx.EXPAND | wx.ALL, 6)
        self.ack = wx.CheckBox(self.dialog,
            label=self._t('I reviewed these changes and have permission to export this audio and cover.'))
        self.ack.SetName(self._t('Metadata changes reviewed'))
        self.ack.SetValue(False)
        layout.Add(self.ack, 0, wx.ALL, 6)
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label, action in (
                ('review', 'Review metadata and cover', self.review),
                ('export', 'Export reviewed metadata', self.export),
                ('cancel', 'Cancel current metadata work', self.cancel),
                ('close', 'Close metadata', self.close)):
            control = wx.Button(self.dialog, label=self._t(label))
            control.SetName(self._t(label))
            control.Bind(wx.EVT_BUTTON, action)
            self.buttons[name] = control
            row.Add(control, 0, wx.ALL, 4)
        layout.Add(row, 0, wx.EXPAND)
        self.status = wx.TextCtrl(self.dialog, style=wx.TE_READONLY)
        self.status.SetName(self._t('Metadata status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 6)
        self.dialog.SetSizer(layout)

    def _bind(self):
        wx = self.wx
        for name, control in self.fields.items():
            control.Bind(wx.EVT_CHOICE if name == 'cover_mode' else wx.EVT_TEXT, self.edited)
        for control in self.selected.values():
            control.Bind(wx.EVT_CHECKBOX, self.edited)
        self.ack.Bind(wx.EVT_CHECKBOX, lambda event: self.controls())
        self.dialog.Bind(wx.EVT_CLOSE, self.close)

    def _alive(self):
        return (self._native_alive and not self._withdrawn
                and hasattr(self, 'session') and self.session.current())

    def _withdraw(self):
        self._withdrawn = True
        self._action = None
        if hasattr(self, 'session'):
            self.session.closed = True
            self.session.cancel.set()

    def _destroyed(self, event):
        if event.GetId() == self._native_id:
            self._native_alive = False
            self._withdraw()
        event.Skip()

    def report(self, message):
        if self._alive():
            if self.session.operation_finished and not self.session.busy:
                self._action = None
            self.status.ChangeValue(self._t(str(message)))

    def controls(self):
        if not self._alive():
            return
        idle = not self.session.busy and not getattr(self.frame, 'working', False)
        for name, control in self.fields.items():
            control.Enable(idle and (name not in TAG_FIELDS or self.selected[name].GetValue()))
        for control in self.selected.values():
            control.Enable(idle)
        replacement = self.fields['cover_mode'].GetSelection() == 1
        self.fields['cover'].Enable(idle and replacement)
        for name in ('source', 'parent'):
            self.buttons[name].Enable(idle)
        self.buttons['cover'].Enable(idle and replacement)
        self.buttons['review'].Enable(idle)
        self.ack.Enable(idle and self.plan is not None)
        self.buttons['export'].Enable(idle and self.plan is not None and self.ack.GetValue())
        self.buttons['cancel'].Enable(self.session.busy and not self.session.cancel.is_set())
        self.buttons['close'].Enable(not self.session.close_requested)

    def edited(self, event=None):
        if not self._alive():
            return
        self.plan = self.reviewed = None
        self.ack.SetValue(False)
        self.review_text.ChangeValue('')
        self.controls()
        if event is not None:
            event.Skip()

    def choose(self, kind):
        if (not self._alive() or self.session.busy or getattr(self.frame, 'working', False)
                or getattr(self, '_picker_active', False)):
            return
        session, generation = self.session, self.session.generation
        field = self.fields[kind]
        before = field.GetValue()
        def current():
            return (self._alive() and self.session is session and session.generation == generation
                    and not session.busy and not getattr(self.frame, 'working', False)
                    and self.fields.get(kind) is field and field.GetValue() == before)
        self._picker_active = True
        try:
            wx = self.wx
            if kind == 'parent':
                peer = wx.DirDialog(self.dialog, self._t('Choose an existing export parent folder'),
                    style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
            else:
                wildcard = ('MP3, FLAC, M4A or M4B|*.mp3;*.flac;*.m4a;*.m4b'
                            if kind == 'source' else 'PNG or JPEG|*.png;*.jpg;*.jpeg')
                peer = wx.FileDialog(self.dialog, self._t('Choose original audio' if kind == 'source'
                    else 'Choose replacement cover'), wildcard=wildcard,
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            alive = [True]
            def destroy():
                if alive[0] and peer.Destroy() is False:
                    raise RuntimeError(self._t('The metadata file picker did not confirm closure.'))
            try:
                native_id = peer.GetId()
                def destroyed(event):
                    if event.GetId() == native_id:
                        alive[0] = False
                    event.Skip()
                peer.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
                selected = None
                if peer.ShowModal() == wx.ID_OK and alive[0] and current():
                    path = peer.GetPath()
                    if alive[0] and current():
                        selected = path
            except BaseException as error:
                try:
                    destroy()
                except BaseException as cleanup:
                    error.add_note(self._t('Metadata file picker cleanup also failed: {error}', error=cleanup))
                raise
            else:
                destroy()
            if selected is not None and current():
                field.SetValue(selected)
                self.edited()
        except Exception as error:
            self.report(_error_text(error, self._t))
        finally:
            self._picker_active = False

    def _submit(self, title, operation, complete, kind):
        token = object()
        self._action = token
        def once(value):
            if self._action is not token or not self._alive():
                return
            self._action = None
            if kind == 'review' and self.session.cancel.is_set():
                self.report('Review cancelled; no export was authorized.')
                return
            complete(value)
        try:
            started = self.session.submit(title, operation, once, kind=kind, total=1)
            if not started and self._action is token:
                self._action = None
            return started
        except BaseException:
            # Only this session's private cancellation is changed. The Desktop
            # retains any accepted real future and process family until settled.
            self._action = None
            self.session.cancel.set()
            self.session.close_requested = True
            if not getattr(self.frame, 'working', False):
                self.session.busy = False
                self.session._close()
            raise

    def review(self, event=None):
        try:
            self.session.guard()
            captured = choices(self.fields, self.selected)
            source, destination, changes, budget = captured
            self.plan = self.reviewed = None
            self.ack.SetValue(False)
            self.review_text.ChangeValue('')
            def complete(value):
                if choices(self.fields, self.selected) != captured:
                    self.report('Inputs changed while the worker was reviewing them. Review again.')
                    return
                self.plan, self.reviewed = value, captured
                self.review_text.ChangeValue(preview(value, self._t))
                self.report('Review complete. Read the changes, acknowledge them, then choose Export.')
                self.controls()
            self._submit(self._t('Reviewing local audio metadata and cover'),
                lambda: self.service.review_metadata(source, destination, changes,
                    budget=budget, cancelled=self.session.stopped), complete, 'review')
        except Exception as error:
            self.report(_error_text(error, self._t))

    def export(self, event=None):
        try:
            self.session.guard()
            if (self.plan is None or not self.ack.GetValue()
                    or choices(self.fields, self.selected) != self.reviewed):
                raise ValueError('Review and acknowledge these exact metadata choices before exporting.')
            selected = self.plan
            def complete(value):
                if type(value) is not MetadataResult:
                    raise ValueError('The metadata worker returned an untyped completion.')
                self.result = value
                self.plan = self.reviewed = None
                self.ack.SetValue(False)
                self.review_text.ChangeValue('\n'.join((
                    self._t('Exported audio: {path}', path=value.output),
                    self._t('Verification report: {path}', path=value.receipt_path),
                    self._t('Original audio and cover are unchanged.'))))
                self.report(self._t('Verified audio and receipt saved in {folder}.', folder=value.output.parent)
                            + (' ' + value.warning if value.warning else ''))
                self.controls()
            self._submit(self._t('Exporting the reviewed audio metadata and cover'),
                lambda: self.service.publish_metadata(selected, cancelled=self.session.stopped),
                complete, 'export')
        except Exception as error:
            self.report(_error_text(error, self._t))

    def cancel(self, event=None):
        self.session.stop()
        self.controls()

    def close(self, event=None):
        closed = self.session.request_close()
        if (not closed and event is not None
                and callable(getattr(event, 'CanVeto', None)) and event.CanVeto()):
            event.Veto()

    def _finish_close(self):
        if self._native_alive and not self._destroy_requested and self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self, *, on_ready=None):
        self.report('Choose an original and new export folder, then review explicit tag and cover changes.')
        if on_ready is not None:
            self.wx.CallAfter(on_ready, self)
        try:
            return self.dialog.ShowModal()
        finally:
            self._withdraw()
            if self._native_alive and not self._destroy_requested:
                self.dialog.Destroy()


def show_media_metadata(frame, *, service=None, on_ready=None):
    return MediaMetadataDialog(frame, service=service).show(on_ready=on_ready)


class MetadataActions:
    def __init__(self, frame):
        self.frame = frame

    def open(self, event=None):
        try:
            return show_media_metadata(self.frame)
        except Exception as error:
            tr = dialog_translator(self.frame, UK)
            self.frame.report(tr('Metadata review could not open: {details}',
                                 details=tr(_error_text(error, tr))))


def install_media_metadata_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'media_metadata_actions', None)
    if existing is not None:
        return existing
    count = frame.menu_bar.GetMenuCount()
    if type(count) is not int or not 1 <= count <= 64:
        raise ValueError('Install one finite shared Tools menu before metadata review.')
    menus = [frame.menu_bar.GetMenu(index) for index in range(count)
             if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools']
    if len(menus) != 1:
        raise ValueError('Install one unique shared Tools menu before metadata review.')
    actions = MetadataActions(frame)
    item = menus[0].Append(wx.ID_ANY, 'Review audio metadata and cover...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('conversion.metadata', 'Review audio metadata and cover', 'main'), item)
    frame.media_metadata_actions = actions
    return actions
