"""Explicit native review of retained audio through the current transcription owner."""
from datetime import datetime, timezone
from pathlib import Path

from ..transcription_service import TranscriptionService
from .. import transcription_remote as remote
from .api_connections import parse_budget
from .transcription_dialog import TranscriptionSession, _error_text


class RemoteTranscriptionDialog:
    def __init__(self, frame, *, parent=None, service=None):
        import wx
        self.wx, self.frame = wx, frame
        self.root = Path(frame.library.root).absolute()
        self.service = service or TranscriptionService(self.root)
        if Path(self.service.library_root).absolute() != self.root:
            raise ValueError('Remote transcription must belong to the selected library.')
        self.current_job = self.definition = self.review = self.summary = None
        self.source, self.profiles, self.rows = '', (), ()
        self.review_details = remote.RETENTION
        self.dialog = wx.Dialog(parent or frame, title='Reviewed remote speech transcription',
            size=(900, 800), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName('Reviewed remote speech transcription workspace')
        self.buttons = {}
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close,
                request_stop=self._request_stop)
            self._bind()
            self.controls()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx, dialog = self.wx, self.dialog
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label='Optional external service. Preparing a job sends nothing. '
                   'Every upload requires a fresh exact review and explicit confirmation.'), 0, wx.ALL, 6)

        def text(label, value='', readonly=False):
            layout.Add(wx.StaticText(dialog, label=label), 0, wx.ALL, 3)
            control = wx.TextCtrl(dialog, value=value, style=wx.TE_READONLY if readonly else 0)
            control.SetName(label.replace('&', ''))
            layout.Add(control, 0, wx.EXPAND | wx.ALL, 3)
            return control

        self.title = text('Job title', 'Remote transcription')
        self.title.SetMaxLength(200)
        self.source_text = text('Explicitly selected recording', readonly=True)
        self.profile_choice = wx.Choice(dialog)
        self.profile_choice.SetName('Saved ElevenLabs transcription profile')
        layout.Add(self.profile_choice, 0, wx.EXPAND | wx.ALL, 3)
        self.language = text('Input language: auto or ISO-639-1/3 code', 'auto')
        self.language.SetMaxLength(4)
        self.estimate = text('Explicit estimated reservation in USD; actual provider charge remains unknown')
        self.estimate.SetMaxLength(20)
        self.jobs_list = wx.ListBox(dialog, size=(-1, 70))
        self.jobs_list.SetName('Saved remote transcription jobs')
        layout.Add(self.jobs_list, 0, wx.EXPAND | wx.ALL, 3)
        self.details = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 170))
        self.details.SetName('Exact audio upload review and retained job details')
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 3)
        self.consent = wx.CheckBox(dialog, label='I approve uploading this exact retained recording to the displayed account.')
        self.consent.SetName('Approve the exact retained audio upload')
        self.consent.SetValue(False)
        layout.Add(self.consent, 0, wx.ALL, 5)
        self.outputs = wx.ListBox(dialog, size=(-1, 65))
        self.outputs.SetName('Verified remote transcription text outputs')
        layout.Add(self.outputs, 0, wx.EXPAND | wx.ALL, 3)
        self.status = wx.TextCtrl(dialog, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 65))
        self.status.SetName('Remote transcription operation status')
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 3)
        buttons = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in (
                ('new', '&New job'), ('source', 'Choose &recording...'), ('refresh', 'Refresh saved &jobs'),
                ('load', 'Loa&d selected job'), ('prepare', '&Prepare retained recording'),
                ('review', 'Review &exact upload'), ('send', '&Send reviewed recording...'),
                ('recover', 'Recover retained resp&onse'), ('verify', '&Verify saved outputs'),
                ('reading', 'Edit reading &copy'), ('stop', 'S&top'), ('close', 'C&lose')):
            button = wx.Button(dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=label)
            button.SetName(label.replace('&', '').replace('...', ''))
            self.buttons[name] = button
            buttons.Add(button, 0, wx.ALL, 3)
        layout.Add(buttons, 0, wx.EXPAND | wx.ALL, 3)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CLOSE)

    def _bind(self):
        handlers = dict(new=self.new, source=self.choose_source, refresh=self.refresh,
            load=self.load, prepare=self.prepare, review=self.review_upload, send=self.send,
            recover=self.recover, verify=self.verify, reading=self.reading,
            stop=lambda event: self.session.stop(), close=self.close)
        for name, handler in handlers.items():
            self.buttons[name].Bind(self.wx.EVT_BUTTON, handler)
        self.jobs_list.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.outputs.Bind(self.wx.EVT_LISTBOX, lambda event: self.controls())
        self.consent.Bind(self.wx.EVT_CHECKBOX, lambda event: self.controls())
        self.estimate.Bind(self.wx.EVT_TEXT, self.invalidate_review)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)
        dialog_id = self.dialog.GetId()
        def destroyed(event):
            if event.GetId() == dialog_id:
                self.session.closed = True
                self.session.cancel.set()
            event.Skip()
        self.dialog.Bind(self.wx.EVT_WINDOW_DESTROY, destroyed)

    def report(self, message):
        if not self.session.closed:
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        editable = idle and self.current_job is None
        for control in (self.title, self.language, self.profile_choice):
            control.Enable(editable)
        self.estimate.Enable(idle)
        self.jobs_list.Enable(idle)
        for name in ('new', 'refresh'):
            self.buttons[name].Enable(idle)
        self.buttons['source'].Enable(editable)
        self.buttons['prepare'].Enable(editable and bool(self.source) and self.profile_choice.GetSelection() >= 0)
        self.buttons['load'].Enable(idle and self.jobs_list.GetSelection() >= 0)
        self.buttons['review'].Enable(idle and self.current_job is not None)
        self.consent.Enable(idle and self.review is not None)
        self.buttons['send'].Enable(idle and self.review is not None and self.consent.GetValue())
        for name in ('recover', 'verify'):
            self.buttons[name].Enable(idle and self.current_job is not None)
        self.buttons['reading'].Enable(idle and self.summary is not None and self.outputs.GetSelection() >= 0)
        self.buttons['stop'].Enable(self.session.busy and not self.session.cancel.is_set())

    def invalidate_review(self, event=None):
        self.review = None
        self.consent.SetValue(False)
        if hasattr(self, 'session'):
            self.controls()

    def new(self, event=None):
        if self.session.busy:
            return
        self.session.guard()
        self.current_job = self.definition = self.summary = None
        self.invalidate_review()
        self.source = ''
        self.source_text.ChangeValue('')
        self.outputs.SetItems([])
        self.details.ChangeValue(remote.RETENTION)
        self.controls()

    def choose_source(self, event=None):
        if self.current_job is not None:
            return
        self.session.guard()
        dialog = self.wx.FileDialog(self.dialog, 'Choose one recording for explicit upload',
            wildcard='Audio and video files|' + ';'.join('*' + suffix for suffix in sorted(remote.SUFFIXES)),
            style=self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST)
        try:
            if dialog.ShowModal() != self.wx.ID_OK:
                return
            selected = dialog.GetPath()
        finally:
            dialog.Destroy()
        self.session.guard()
        self.source = selected
        self.source_text.ChangeValue(selected)
        self.invalidate_review()

    def refresh(self, event=None):
        def arrived(result):
            self.profiles, self.rows = result
            self.profile_choice.SetItems([p.name + ' — ' + p.model for p in self.profiles])
            if self.profiles:
                self.profile_choice.SetSelection(0)
            self.jobs_list.SetItems([row['title'] + ' — ' + row['id'] for row in self.rows])
            if self.rows:
                self.jobs_list.SetSelection(0)
            self.invalidate_review()
            self.report('Profiles and retained jobs loaded without sending audio or retrieving an API key.')
        self.session.submit('Reading saved remote transcription profiles and jobs',
            lambda: (self.service.remote_profiles(), self.service.jobs(remote=True, cancelled=self.session.stopped)),
            arrived, kind='inventory')

    def _selected(self, identity, definition):
        self.session.guard()
        if definition['schema'] != remote.JOB_SCHEMA:
            raise ValueError('Select a prepared remote transcription job.')
        self.current_job, self.definition, self.summary = identity, definition, None
        self.invalidate_review()
        row = definition['inputs'][0]
        self.source_text.ChangeValue(row['path'])
        self.outputs.SetItems([])
        self.review_details = ('Retained recording: ' + row['relative'] + '\nBytes: ' + str(row['bytes'])
            + '\nSHA-256: ' + row['sha256'] + '\nProvider: ' + definition['profile']['name']
            + '\nModel: ' + definition['profile']['model'] + '\nLanguage: '
            + definition['request']['fields'].get('language_code', 'auto')
            + '\nSaved jobs carry no active upload approval.\n\n' + remote.RETENTION)
        self.details.ChangeValue(self.review_details)
        self.controls()

    def load(self, event=None):
        index = self.jobs_list.GetSelection()
        if not 0 <= index < len(self.rows):
            return
        identity = self.rows[index]['id']
        self.session.submit('Reading the selected retained remote job',
            lambda: self.service.definition(identity, verify_inputs=False, cancelled=self.session.stopped),
            lambda value: self._selected(identity, value), kind='review')

    def prepare(self, event=None):
        try:
            self.session.guard()
            index = self.profile_choice.GetSelection()
            if self.current_job is not None or not self.source or not 0 <= index < len(self.profiles):
                raise ValueError('Choose New job, one recording and a connected transcription profile.')
            source, profile = self.source, self.profiles[index]
            language, title = self.language.GetValue().strip(), self.title.GetValue()
            def work():
                identity = self.service.prepare_remote(source, profile, language=language, title=title,
                                                        cancelled=self.session.stopped)
                return identity, self.service.definition(identity, verify_inputs=False, cancelled=self.session.stopped)
            self.session.submit('Retaining the selected recording without sending it', work,
                lambda value: self._selected(*value), kind='prepare')
        except Exception as error:
            self.report(_error_text(error))

    def review_upload(self, event=None):
        try:
            if self.current_job is None:
                raise ValueError('Prepare or select one retained remote job.')
            estimate = parse_budget(self.estimate.GetValue())
            identity = self.current_job
            self.invalidate_review()
            def arrived(review):
                self.session.guard()
                if self.current_job != identity:
                    raise InterruptedError('The selected remote job changed.')
                self.review = review
                self.consent.SetValue(False)
                expiry = datetime.fromtimestamp(review.expires_at, timezone.utc).isoformat()
                self.details.ChangeValue(self.review_details + '\n\nExact request SHA-256: '
                    + review.request_sha256 + '\nReviewed definition SHA-256: ' + review.definition_sha256
                    + '\nEstimated reservation: ' + str(review.estimate_micros / 1000000) + ' USD'
                    + '\nReview expires: ' + expiry + '\nOne call only. No automatic retry or remote fallback.')
                self.controls()
                self.report('Review is ready. Upload consent is unchecked; confirmation defaults to No.')
            self.session.submit('Verifying the exact audio upload review',
                lambda: self.service.review_remote(identity, estimated_micros=estimate, cancelled=self.session.stopped),
                arrived, kind='review')
        except Exception as error:
            self.report(_error_text(error))

    def send(self, event=None):
        try:
            self.session.guard()
            review = self.review
            if review is None or self.consent.GetValue() is not True or self.current_job != review.job_id:
                raise ValueError('Review the exact job and explicitly approve its audio upload first.')
            remote.review_current(review.expires_at)
            dialog = self.wx.MessageDialog(self.dialog,
                self.details.GetValue() + '\n\nSend this exact retained recording now?',
                'Confirm one external audio upload',
                self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_WARNING)
            try:
                result = dialog.ShowModal()
            finally:
                dialog.Destroy()
            self.session.guard()
            if (self.review is not review or self.current_job != review.job_id
                    or self.consent.GetValue() is not True):
                raise InterruptedError('The exact upload review changed during confirmation.')
            if result != self.wx.ID_YES:
                self.consent.SetValue(False)
                self.controls()
                self.report('No recording was sent.')
                return
            remote.review_current(review.expires_at)
            self.invalidate_review()
            self.summary = None
            self.outputs.SetItems([])
            self.session.submit('Sending one explicitly reviewed recording',
                lambda: self.service.run_remote(review.job_id, review, approved=True, cancelled=self.session.stopped),
                self._verified, kind='remote_run', total=1)
        except Exception as error:
            self.report(_error_text(error))

    def _verified(self, summary):
        self.summary = summary
        self.outputs.SetItems([row['path'] + ' — ' + str(row['bytes']) + ' bytes' for row in summary['outputs']])
        if summary['outputs']:
            self.outputs.SetSelection(0)
        self.controls()
        self.report('The retained response, usage record and text files agree. '
                    'Actual provider charge and transcript quality remain unqualified. Reading copies preserve these files.')

    def verify(self, event=None):
        if self.current_job is None:
            return
        identity = self.current_job
        self.session.submit('Verifying retained remote text and receipts',
            lambda: self.service.completed(identity, cancelled=self.session.stopped), self._verified, kind='verify')

    def recover(self, event=None):
        if self.current_job is None:
            return
        identity = self.current_job
        self.session.submit('Recovering text locally from the retained provider response',
            lambda: self.service.recover_remote(identity, cancelled=self.session.stopped), self._verified, kind='recover')

    def reading(self, event=None):
        index = self.outputs.GetSelection()
        if self.current_job is None or self.summary is None or not 0 <= index < len(self.summary['outputs']):
            return
        identity, relative = self.current_job, self.summary['outputs'][index]['path']
        def arrived(project):
            from ..reader.narration import NarrationStore
            from .narration_editor import open_narration_editor
            self.session.guard()
            open_narration_editor(self.dialog, NarrationStore(self.root), project, guard=self.session.guard)
        self.session.submit('Opening a separate remote-transcript reading copy',
            lambda: self.service.reading_copy(identity, relative, cancelled=self.session.stopped), arrived, kind='reading')

    def _request_stop(self):
        if self.session.kind == 'remote_run' and self.current_job is not None:
            self.service.control(self.current_job, 'stop')
        self.controls()

    def close(self, event=None):
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self, *, on_ready=None):
        self.details.ChangeValue(remote.RETENTION)
        self.report('Prepare retains one recording. It never sends data. Review and explicit confirmation are separate.')
        self.wx.CallAfter(self.refresh)
        if on_ready is not None:
            self.wx.CallAfter(on_ready, self)
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_remote_transcription(frame, *, parent=None, service=None, on_ready=None):
    return RemoteTranscriptionDialog(frame, parent=parent, service=service).show(on_ready=on_ready)
