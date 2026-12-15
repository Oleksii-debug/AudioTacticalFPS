"""Native reference-profile lifecycle using the existing desktop job owner."""
from pathlib import Path

from ..audio.cleanup import pending_cleanup
from ..audio.jobs import file_identity, regular_file
from ..audio.player import WavePlayer
from ..audio.voice_profiles import VoiceProfileStore, ENGINE_ID, ManagedVoiceEngine
from ..audio.voice_profile_exchange import export_profile, import_profile
from ..runtime_settings import configured_voice_registry
from .operation_progress import operation_progress_for
from .transcription_dialog import TranscriptionSession, _error_text
from .studio_dialog_language import accessible_caption
from .voice_profile_labels import voice_translator, voice_status, reference_description


class VoiceProfilesDialog:
    def __init__(self, frame, *, parent=None, store=None):
        import wx
        self.wx, self.frame = wx, frame
        self._translate = voice_translator(frame)
        self.store = store or VoiceProfileStore(frame.library.root)
        self.rows, self.voices, self.registry = (), (), None
        self.revision, self.review, self._preview_epoch = 0, None, 0
        self._alive, self._cleanup_owner, self._content = True, None, None
        self.dialog = wx.Dialog(parent or frame, title=self._text('Managed voice references'), size=(900, 800),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName(self._text('Managed voice references'))
        self._dialog_id = self.dialog.GetId()
        self.player = WavePlayer()
        self.progress = operation_progress_for(frame)
        self._unregister = (self.progress.register_player(self.player)
                            if self.progress is not None else lambda: None)
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            self._bind()
            self.refresh()
        except BaseException:
            self._retain_player()
            self._alive = False
            self.dialog.Destroy()
            raise

    def _text(self, message, **values):
        translate = getattr(self, '_translate', None)
        if translate is None:
            translate = voice_translator(getattr(self, 'frame', None))
        return translate(message, **values)

    def _build(self):
        wx = self.wx
        body = wx.ScrolledWindow(self.dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        body.SetScrollRate(0, 12)
        layout = wx.BoxSizer(wx.VERTICAL)
        introduction = wx.StaticText(body, label=self._text(
            'Prepare a consented local reference, review its audio, then save a named version. '
            'Bind a reviewed already-installed voice for Studio assignment and audition. '
            'To create a new cloned voice from a recording, use KX-47 voice profiles in Audio Studio.'))
        introduction.Wrap(820)
        layout.Add(introduction, 0, wx.EXPAND | wx.ALL, 8)
        self.fields = {}

        def field(key, caption, constructor, **options):
            caption = self._text(caption)
            if 'label' in options:
                options['label'] = self._text(options['label'])
            if 'choices' in options:
                options['choices'] = [self._text(value) for value in options['choices']]
            layout.Add(wx.StaticText(body, label=caption), 0, wx.TOP | wx.LEFT, 6)
            control = constructor(body, **options)
            control.SetName(accessible_caption(options.get('label', caption)))
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 4)
            self.fields[key] = control
            return control

        self.list = field('profiles', 'Saved profile, version and state', wx.ListBox, style=wx.LB_SINGLE, size=(-1, 100))
        field('name', 'Pro&file name', wx.TextCtrl)
        field('speaker', 'Spea&ker label', wx.TextCtrl)
        field('languages', 'Reference lan&guages, separated by commas', wx.TextCtrl, value='uk')
        authority = field('authority', 'Speaker &authority', wx.Choice,
                          choices=['I am the speaker', 'I have the speaker’s explicit permission'])
        authority.SetSelection(0)
        field('statement', 'Source rights and permission statemen&t', wx.TextCtrl, style=wx.TE_MULTILINE, size=(-1, 60))
        field('local', 'Speaker consent', wx.CheckBox, label='I confirm permission for local voice use')
        field('export_permission', 'Protected export permission', wx.CheckBox,
              label='The permission also allows this reference to be exported in an encrypted package')
        field('listened', 'Reference listening review', wx.CheckBox,
              label='I listened to this exact reference and accept its content and recording quality')
        field('warnings', 'Measured audio warnings', wx.CheckBox,
              label='I explicitly accept the listed short, quiet, clipped or stereo reference warnings')
        self.voice_choice = field('voices', 'Currently installed &voice', wx.Choice, choices=[])
        field('output_languages', 'Output language codes, comma-separated. Leave blank to use the reference languages.',
              wx.TextCtrl)
        field('languages_listened', 'Installed voice language review', wx.CheckBox,
              label='I listened to the selected installed voice in every selected output language')
        field('password', 'Protected import or export &passphrase', wx.TextCtrl, style=wx.TE_PASSWORD)
        self.fields['password'].SetMaxLength(1024)
        self.details = field('details', 'Reference identity, measured quality and provenance', wx.TextCtrl,
                             style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 110))
        self.status = field('status', 'Voice profile operation status', wx.TextCtrl,
                            style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 75))
        for key in ('name', 'speaker'):
            self.fields[key].SetMaxLength(128)
        self.fields['statement'].SetMaxLength(2000)
        self.fields['languages'].SetMaxLength(2048)
        self.fields['output_languages'].SetMaxLength(65536)
        self.buttons = {}
        for actions in (
            (('new', '&New reference'), ('choose', 'Import PCM &WAV...'), ('record', '&Record or select capture...'),
             ('preview', '&Listen to reference'), ('stop_preview', 'Stop pla&yback')),
            (('save', '&Save new profile'), ('version', 'Save new versi&on'), ('voices', 'Refresh installed voices'),
             ('bind', '&Bind reviewed installed voice')),
            (('export', 'Protected &export...'), ('import', 'Protected &import...'),
             ('revoke', 'Revoke voice use'), ('delete', 'Delete owned reference copies')),
            (('refresh', 'Refresh profiles'), ('cancel', 'Stop operation'), ('close', '&Close')),
        ):
            row = wx.WrapSizer(wx.HORIZONTAL)
            for key, label in actions:
                label = self._text(label)
                button = wx.Button(body, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=label)
                button.SetName(accessible_caption(label).replace('...', ''))
                self.buttons[key] = button
                row.Add(button, 0, wx.ALL, 3)
            layout.Add(row, 0, wx.EXPAND | wx.ALL, 3)
        body.SetSizer(layout)
        body.FitInside()
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(body, 1, wx.EXPAND)
        self.dialog.SetSizer(outer)
        self.dialog.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        handlers = dict(new=self.new_reference, choose=self.choose, record=self.record,
            preview=self.preview, stop_preview=self.stop_preview_clicked, save=self.save_new,
            version=self.save_version, voices=self.refresh_voices, bind=self.bind_voice,
            export=self.export, revoke=self.revoke,
            delete=self.delete, refresh=self.refresh, cancel=lambda event: self.session.stop(), close=self.close)
        handlers['import'] = self.import_protected
        for key, handler in handlers.items():
            self.buttons[key].Bind(self.wx.EVT_BUTTON, handler)
        self.list.Bind(self.wx.EVT_LISTBOX, self.selected)
        self.voice_choice.Bind(self.wx.EVT_CHOICE, self.voice_changed)
        self.fields['output_languages'].Bind(self.wx.EVT_TEXT, self.voice_changed)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)
        self.dialog.Bind(self.wx.EVT_WINDOW_DESTROY, self.destroyed)

    def current(self):
        return self._alive and self.session.current()

    def _idle(self):
        return (not self.session.busy and not self.session.close_requested
                and self.current() and not getattr(self, '_projecting', False))

    def report(self, message):
        if self._alive and not self.session.closed:
            self.status.ChangeValue(voice_status(self._text, message))
            self.status.SetInsertionPoint(0)

    def _selected(self):
        index = self.list.GetSelection()
        if not 0 <= index < len(self.rows):
            raise ValueError('Choose a saved managed voice profile.')
        return self.rows[index]

    def _review_matches(self, profile):
        if self.review is None or profile['state'] != 'prepared' or not profile['versions']:
            return False
        row = profile['versions'][-1]
        return (self.review.sha256 == row['reference']['sha256']
                and self.review.size_bytes == row['reference']['size_bytes']
                and self.review.audio == row['audio'])

    def controls(self):
        if not self._alive or self.session.closed:
            return
        idle = self._idle()
        selected = 0 <= self.list.GetSelection() < len(self.rows)
        prepared = selected and self.rows[self.list.GetSelection()]['state'] == 'prepared'
        for key, control in self.fields.items():
            control.Enable(idle or key in ('details', 'status'))
        for key, button in self.buttons.items():
            # A profile worker must not hide the stop action for an earlier
            # playback or a preview waiting for its reference verification.
            button.Enable(idle if key not in ('cancel', 'close', 'stop_preview') else
                          (self.session.busy if key == 'cancel' else True))
        self.buttons['save'].Enable(idle and self.review is not None)
        self.buttons['version'].Enable(idle and prepared and self.review is not None)
        self.buttons['preview'].Enable(idle and self.review is not None)
        self.buttons['bind'].Enable(idle and prepared and self.registry is not None
                                   and self._review_matches(self.rows[self.list.GetSelection()])
                                   and 0 <= self.voice_choice.GetSelection() < len(self.voices))
        self.buttons['revoke'].Enable(idle and prepared)
        self.buttons['export'].Enable(idle and prepared)
        self.buttons['delete'].Enable(idle and selected)

    def refresh(self, event=None, *, message=None):
        if not self._idle():
            return
        def completed(snapshot):
            self.revision, self.rows, self.review = snapshot.revision, snapshot.profiles, None
            self.list.SetItems([
                (row['versions'][-1]['name'] if row['versions'] else self._text('Deleted profile {identity}', identity=row['id'][:8]))
                + ' — v' + str(row['last_version']) + ' — ' + self._text(row['state']) for row in self.rows])
            self._clear_reviews()
            self.controls()
            self.report(message or self._text(
                '{count} profiles. Restored or imported references require a fresh local binding.', count=len(self.rows)))
        self.session.submit(self._text('Reading managed voice profiles'), self.store.snapshot, completed, kind='review')

    def _clear_reviews(self):
        for name in ('local', 'listened', 'warnings', 'languages_listened'):
            self.fields[name].SetValue(False)
        self.fields['output_languages'].ChangeValue('')

    def new_reference(self, event=None):
        if not self._idle():
            return
        try:
            self.stop_preview()
        except Exception as exc:
            self.report(_error_text(exc))
            return
        self.list.SetSelection(-1)
        self.review = None
        for key in ('name', 'speaker', 'statement'):
            self.fields[key].ChangeValue('')
        self.fields['languages'].ChangeValue('uk')
        self.fields['export_permission'].SetValue(False)
        self._clear_reviews()
        self.details.ChangeValue(self._text('Choose or record a local PCM16 WAV reference.'))
        self.controls()

    def _reviewed(self, review):
        if not self._idle():
            return
        self.review = None
        self._projecting = True
        try:
            selection, rows, revision = self.list.GetSelection(), self.rows, self.revision
            self.controls()
            self._clear_reviews()
            self.details.ChangeValue(reference_description(self._text, review))
            if (self.current() and not self.session.busy and not self.session.close_requested and self.rows is rows
                    and self.revision == revision and self.list.GetSelection() == selection):
                self.review = review
        finally:
            self._projecting = False
            self.controls()
        if self.review is review:
            self.report('Reference bytes measured. Listen and complete the explicit consent and quality review.')

    def choose(self, event=None):
        if not self._idle():
            return
        picker = self.wx.FileDialog(self.dialog, self._text('Choose a PCM16 WAV reference'),
            wildcard=self._text('PCM WAV (*.wav)|*.wav'), style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() == self.wx.ID_OK and self._idle():
                path = picker.GetPath()
                self.stop_preview()
                self.review = None
                self.session.submit(self._text('Measuring selected reference PCM'),
                    lambda: self.store.inspect_reference(path, cancelled=self.session.stopped),
                    self._reviewed, kind='review')
        except Exception as exc:
            self.report(_error_text(exc))
        finally:
            picker.Destroy()

    def record(self, event=None):
        if not self._idle():
            return
        from .recording_dialog import show_recording
        try:
            self.stop_preview()
            def selected(value):
                if not self._idle():
                    return
                identity = value['id']
                self.session.submit(self._text('Checking the saved recording receipt'),
                    lambda: self.store.inspect_recording(identity, cancelled=self.session.stopped),
                    self._reviewed, kind='review')
            show_recording(self.frame, on_selected=selected)
        except Exception as exc:
            self.report(_error_text(exc))

    def selected(self, event=None):
        if not self._idle():
            return
        try:
            self.stop_preview()
            profile = self._selected()
            self.review = None
            self._clear_reviews()
            if profile['state'] == 'deleted':
                self.details.ChangeValue(self._text('Deleted identity; pending owned-copy cleanup: {count}',
                                                    count=len(profile['pending_delete'])))
                self.controls()
                return
            row = profile['versions'][-1]
            for key in ('name', 'speaker'):
                self.fields[key].ChangeValue(row[key])
            self.fields['languages'].ChangeValue(', '.join(row['languages']))
            self.fields['statement'].ChangeValue(row['consent']['statement'])
            self.fields['authority'].SetSelection(0 if row['consent']['authority'] == 'self' else 1)
            self.fields['export_permission'].SetValue(row['consent']['protected_export'])
            self.session.submit(self._text('Verifying saved reference bytes'),
                lambda: self.store.reference(profile['id'], cancelled=self.session.stopped),
                self._reviewed, kind='review')
        except Exception as exc:
            self.report(_error_text(exc))

    def _save(self, profile_id=None):
        if not self._idle() or self.review is None:
            return
        try:
            authority = self.fields['authority'].GetSelection()
            if authority not in (0, 1):
                raise ValueError('Choose the explicit speaker authority.')
            settings = dict(name=self.fields['name'].GetValue(), speaker=self.fields['speaker'].GetValue(),
                languages=[part.strip() for part in self.fields['languages'].GetValue().split(',')],
                consent=dict(authority=('self', 'authorized')[authority],
                    statement=self.fields['statement'].GetValue(),
                    local_synthesis=self.fields['local'].GetValue(),
                    protected_export=self.fields['export_permission'].GetValue()),
                listened=self.fields['listened'].GetValue(), accept_warnings=self.fields['warnings'].GetValue(),
                expected_revision=self.revision, profile_id=profile_id)
            review = self.review
            self.stop_preview()
            self.session.submit(self._text('Saving immutable voice reference version'),
                lambda: self.store.prepare(review, cancelled=self.session.stopped, **settings),
                lambda value: self._saved(value, 'Reference profile saved.'), kind='save')
        except Exception as exc:
            self.report(_error_text(exc))

    def save_new(self, event=None):
        self._save()

    def save_version(self, event=None):
        try:
            self._save(self._selected()['id'])
        except Exception as exc:
            self.report(_error_text(exc))

    def _saved(self, value, message):
        self.revision = value['revision']
        self.refresh(message=self._text(message) + self._text(' New engine-voice generation remains not configured.'))

    def refresh_voices(self, event=None):
        if not self._idle():
            return
        root = self.store.library_root
        def operation():
            registry = configured_voice_registry(root)
            managed = registry.engines.get(ENGINE_ID)
            if isinstance(managed, ManagedVoiceEngine):
                registry = managed.registry  # Borrow the same admitted base; no recursive alias discovery.
            rows = tuple(row for row in registry.voices(refresh=True, cancelled=self.session.stopped)
                         if row.available and row.engine != ENGINE_ID)
            return registry, rows
        def completed(value):
            self.registry, self.voices = value
            self.voice_choice.SetItems([row.name + ' — ' + ', '.join(row.languages) for row in self.voices])
            self.fields['languages_listened'].SetValue(False)
            self.controls()
            self.report('Installed voices loaded. Review the selected voice in each output language before binding.')
        self.session.submit(self._text('Reading current installed voices'), operation, completed, kind='review')

    def voice_changed(self, event=None):
        if self._idle():
            self.fields['languages_listened'].SetValue(False)
            self.controls()

    def bind_voice(self, event=None):
        if not self._idle():
            return
        try:
            profile = self._selected()
            if not self._review_matches(profile):
                raise ValueError('Select and review the exact saved voice reference before binding.')
            index = self.voice_choice.GetSelection()
            if self.registry is None or not 0 <= index < len(self.voices):
                raise ValueError('Choose a currently installed voice.')
            registry, voice_id, revision = self.registry, self.voices[index].id, self.revision
            consent = self.fields['local'].GetValue()
            reviewed = self.fields['listened'].GetValue()
            output = self.fields['output_languages'].GetValue().strip()
            targets = [part.strip() for part in output.split(',')] if output else None
            languages = ((targets or profile['versions'][-1]['languages'])
                         if self.fields['languages_listened'].GetValue() else [])
            self.stop_preview()
            self.session.submit(self._text('Binding the reviewed installed voice'),
                lambda: self.store.bind(profile['id'], registry, voice_id, expected_revision=revision,
                    consent_confirmed=consent, reference_reviewed=reviewed,
                    listened_languages=languages, output_languages=targets, cancelled=self.session.stopped),
                lambda value: self._saved(value, 'Installed voice bound. Reload Studio voices to assign or audition it.'),
                kind='configure')
        except Exception as exc:
            self.report(_error_text(exc))

    def _confirm(self, text, title):
        question = self.wx.MessageDialog(self.dialog, self._text(text), self._text(title),
            self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_WARNING)
        try:
            return question.ShowModal() == self.wx.ID_YES and self._idle()
        finally:
            question.Destroy()

    def revoke(self, event=None):
        if not self._idle():
            return
        try:
            profile, revision = self._selected(), self.revision
            if not self._confirm('Revoke this managed profile for future voice use?', 'Revoke managed voice'):
                return
            self.stop_preview()
            self.session.submit(self._text('Saving voice-use revocation'),
                lambda: self.store.revoke(profile['id'], expected_revision=revision,
                    reason='Speaker permission withdrawn through the local profile manager.',
                    cancelled=self.session.stopped),
                lambda value: self._saved(value, 'Voice use revoked. Original recordings and prior renders are retained.'),
                kind='configure')
        except Exception as exc:
            self.report(_error_text(exc))

    def delete(self, event=None):
        if not self._idle():
            return
        try:
            profile, revision = self._selected(), self.revision
            if not self._confirm('Delete this profile’s owned reference copies? '
                                 'User originals and completed renders are retained.', 'Delete managed references'):
                return
            self.stop_preview()
            def completed(value):
                self.revision = value['revision']
                self.refresh(message=self._text('Profile deleted. Pending owned-copy cleanup: {count}.', count=value['pending_files']))
            self.session.submit(self._text('Revoking and deleting owned reference copies'),
                lambda: self.store.delete(profile['id'], expected_revision=revision,
                                          cancelled=self.session.stopped), completed, kind='configure')
        except Exception as exc:
            self.report(_error_text(exc))

    def export(self, event=None):
        if not self._idle():
            return
        try:
            profile, revision = self._selected(), self.revision
            if not self._confirm('Export the current consented reference and its passive provenance '
                                 'in an encrypted package?', 'Protected reference export'):
                return
            picker = self.wx.FileDialog(self.dialog, self._text('Choose a new protected profile file'),
                wildcard=self._text('Protected voice reference (*.carrvoice)|*.carrvoice'), style=self.wx.FD_SAVE)
            try:
                if picker.ShowModal() != self.wx.ID_OK or not self._idle():
                    return
                destination = picker.GetPath()
            finally:
                picker.Destroy()
            password = self.fields['password'].GetValue()
            self.fields['password'].ChangeValue('')
            self.session.submit(self._text('Encrypting the selected reference profile'),
                lambda: export_profile(self.store, profile['id'], destination, password,
                    expected_revision=revision, confirm_export=True, cancelled=self.session.stopped),
                lambda value: self.report(self._text('Protected reference exported: {path}', path=value['path'])
                    + (self._text('. Private staging cleanup needs attention.') if value['cleanup_warning'] else '.')),
                kind='export')
        except Exception as exc:
            self.report(_error_text(exc))

    def import_protected(self, event=None):
        if not self._idle():
            return
        picker = self.wx.FileDialog(self.dialog, self._text('Choose a protected reference profile'),
            wildcard=self._text('Protected voice reference (*.carrvoice)|*.carrvoice'),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() != self.wx.ID_OK or not self._idle():
                return
            source, revision = picker.GetPath(), self.revision
            password = self.fields['password'].GetValue()
            self.fields['password'].ChangeValue('')
            self.session.submit(self._text('Authenticating and importing passive reference bytes'),
                lambda: import_profile(self.store, source, password, expected_revision=revision,
                                       cancelled=self.session.stopped),
                lambda value: self._saved(value, 'Reference imported. Review consent and bind locally before use.'),
                kind='import')
        except Exception as exc:
            self.report(_error_text(exc))
        finally:
            picker.Destroy()

    def preview(self, event=None):
        if not self._idle() or self.review is None:
            return
        if self.progress is None or self.progress.closed:
            self.report('Reference playback needs the active desktop audio progress host.')
            return
        try:
            self.stop_preview()
        except Exception as exc:
            self.report(_error_text(exc))
            return
        review, generation = self.review, self._preview_epoch
        def completed(value):
            def start():
                if file_identity(regular_file(value.path)) != value.identity:
                    raise ValueError('The reference changed before playback.')
                self.player.play(value.path)
            self._content = self.progress.media_action(start,
                alive=lambda: self.current() and generation == self._preview_epoch,
                failed=lambda exc: self.report(_error_text(exc)))
        self.session.submit(self._text('Rechecking reference bytes before playback'),
            lambda: self.store._fresh(review, self.session.stopped), completed, kind='review')

    def stop_preview_clicked(self, event=None):
        try:
            self.stop_preview()
        except Exception as exc:
            self.report(_error_text(exc))

    def stop_preview(self, event=None):
        self._preview_epoch += 1
        if self._content is not None:
            self._content.close()
            self._content = None
        self.player.stop()

    def _retain_player(self):
        if self._cleanup_owner is None:
            def complete():
                self.wx.CallAfter(self._player_quiet)
            self._cleanup_owner = pending_cleanup(self.player.close,
                message='Reference playback retains its existing native cleanup owner.',
                callbacks=(complete,)).cleanup_owner
        return self._cleanup_owner

    def _finish_close(self):
        if self._content is not None:
            self._content.close()
            self._content = None
        self._preview_epoch += 1
        if self._alive:
            self.status.ChangeValue(self._text('Closing after reference playback stops.'))
        self._retain_player()

    def _player_quiet(self):
        self._unregister()
        self._unregister = lambda: None
        self._end_close()

    def _end_close(self):
        if self._alive and self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def close(self, event=None):
        if not self._alive:
            return
        self.session.request_close()
        if event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def destroyed(self, event):
        if event.GetId() == self._dialog_id:
            self._alive = False
            self.session.closed = True
            self.session.cancel.set()
            if self._content is not None:
                self._content.close()
                self._content = None
            self._retain_player()
        event.Skip()

    def show(self):
        try:
            return self.dialog.ShowModal()
        finally:
            self._alive = False
            self.session.closed = True
            self.session.cancel.set()
            if self._content is not None:
                self._content.close()
                self._content = None
            self._retain_player()
            self.dialog.Destroy()


def show_voice_profiles(frame, *, parent=None):
    return VoiceProfilesDialog(frame, parent=parent).show()
