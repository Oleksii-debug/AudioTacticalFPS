"""Native explicit audio review for the existing provider task owner."""
from pathlib import Path
import re

from ..provider_speech import TranscriptionService
from ..providers import ProviderError
from .api_connections import parse_budget


def show_remote_transcription(frame, controller, profile):
    import wx

    if (getattr(frame, '_closing', False) or getattr(frame, 'working', False)
            or getattr(frame, 'library', None) is None):
        return
    library = frame.library
    if Path(library.root) != controller.root or profile.capabilities != ('stt',):
        return
    token = object()
    frame._remote_transcription_token = token
    owner_id = frame.GetId()
    state = {'alive': True, 'finished': False}

    def current():
        return (state['alive'] and not state['finished']
                and not getattr(frame, '_closing', False)
                and getattr(frame, '_remote_transcription_token', None) is token
                and getattr(frame, 'library', None) is library
                and Path(library.root) == controller.root)

    def guard():
        if not current():
            raise InterruptedError('The transcription owner changed; review the task again.')

    def owner_destroyed(event):
        if event.GetId() == owner_id:
            state['alive'] = False
            # Match the existing host's close flag without touching native
            # controls. Its queued run_job delivery must also remain inert.
            frame._closing = True
            frame.cancel_event.set()
        event.Skip()

    frame.Bind(wx.EVT_WINDOW_DESTROY, owner_destroyed)

    def finish():
        if state['finished']:
            return
        state['finished'] = True
        if state['alive']:
            frame.Unbind(wx.EVT_WINDOW_DESTROY, handler=owner_destroyed)
        if getattr(frame, '_remote_transcription_token', None) is token:
            frame._remote_transcription_token = None

    class Dialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title='Review remote speech transcription', size=(780, 510))
            self.alive, self.result = True, None
            self.native_id = self.GetId()
            self.Bind(wx.EVT_WINDOW_DESTROY, self.destroyed)
            self.Bind(wx.EVT_CLOSE, self.close)
            layout = wx.BoxSizer(wx.VERTICAL)
            layout.Add(wx.StaticText(self, label=(
                f'{profile.name} — {profile.model}\n'
                'One explicit PCM16 WAV file, 100 ms minimum and 32 MiB maximum. '
                'Review its exact hash before any paid request.')), 0, wx.ALL, 8)
            self.source = wx.TextCtrl(self, style=wx.TE_READONLY)
            self.source.SetName('Selected PCM WAV file')
            self.output = wx.TextCtrl(self, style=wx.TE_READONLY)
            self.output.SetName('New transcript JSON output')
            for label, field, action in (
                    ('Audio file', self.source, self.choose_source),
                    ('Transcript JSON', self.output, self.choose_output)):
                layout.Add(wx.StaticText(self, label=label), 0, wx.LEFT | wx.TOP, 8)
                row = wx.BoxSizer(wx.HORIZONTAL)
                row.Add(field, 1, wx.EXPAND | wx.RIGHT, 8)
                button = wx.Button(self, label='Choose ' + label.lower())
                button.SetName('Choose ' + label.lower())
                button.Bind(wx.EVT_BUTTON, action)
                row.Add(button, 0)
                layout.Add(row, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label='Language code: auto, or two/three lowercase letters'), 0, wx.LEFT, 8)
            self.language = wx.TextCtrl(self, value='auto')
            self.language.SetName('Requested transcription language code')
            layout.Add(self.language, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label='Your reviewed maximum estimate in USD'), 0, wx.LEFT, 8)
            self.estimate = wx.TextCtrl(self)
            self.estimate.SetName('Approved transcription estimate in USD')
            layout.Add(self.estimate, 0, wx.EXPAND | wx.ALL, 8)
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName('Remote transcription review status')
            self.status.SetValue('No request has been sent. The provider may retain audio and transcripts according to its terms.')
            layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 8)
            row = wx.BoxSizer(wx.HORIZONTAL)
            review = wx.Button(self, label='&Review selected audio')
            review.SetName('Review selected audio')
            review.Bind(wx.EVT_BUTTON, self.review)
            row.Add(review, 0, wx.ALL, 4)
            cancel = wx.Button(self, wx.ID_CANCEL, label='&Cancel')
            cancel.SetName('Cancel remote transcription review')
            cancel.Bind(wx.EVT_BUTTON, self.close)
            row.Add(cancel, 0, wx.ALL, 4)
            layout.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, 4)
            self.SetSizer(layout)

        def live(self):
            return self.alive and current()

        def destroyed(self, event):
            if event.GetId() == self.native_id:
                self.alive = False
            event.Skip()

        def close(self, event=None):
            if self.alive:
                self.EndModal(wx.ID_CANCEL)

        def pick(self, *, output):
            if not self.live():
                return None
            picker = wx.FileDialog(self,
                'Choose a new transcript JSON file' if output else 'Choose the exact PCM WAV to transcribe',
                defaultFile='transcript.json' if output else '',
                wildcard='JSON files (*.json)|*.json' if output else 'WAV files (*.wav)|*.wav',
                style=wx.FD_SAVE if output else wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            picker_id, alive = picker.GetId(), [True]
            def destroyed(event):
                if event.GetId() == picker_id:
                    alive[0] = False
                event.Skip()
            picker.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
            try:
                accepted = picker.ShowModal() == wx.ID_OK
                if not accepted or not alive[0] or not self.live():
                    return None
                return picker.GetPath()
            finally:
                if alive[0]:
                    picker.Destroy()

        def choose_source(self, event=None):
            path = self.pick(output=False)
            if path is not None and self.live():
                self.source.SetValue(path)

        def choose_output(self, event=None):
            path = self.pick(output=True)
            if path is not None and self.live():
                self.output.SetValue(path)

        def review(self, event=None):
            if not self.live():
                return
            try:
                source, output = self.source.GetValue(), self.output.GetValue()
                language = self.language.GetValue().strip()
                if not source or not output:
                    raise ValueError('Choose the audio file and a new transcript JSON filename.')
                if language != 'auto' and not re.fullmatch(r'[a-z]{2,3}', language):
                    raise ValueError('Use auto or a two/three-letter lowercase language code.')
                estimate = parse_budget(self.estimate.GetValue())
                self.result = (Path(source), Path(output), language, estimate)
                self.EndModal(wx.ID_OK)
            except Exception as exc:
                if self.live():
                    self.status.SetValue(str(exc))
                    self.status.SetFocus()

    dialog = None
    try:
        dialog = Dialog()
        accepted = dialog.ShowModal() == wx.ID_OK
        selection = dialog.result if accepted and dialog.alive and current() else None
    except Exception:
        finish()
        raise
    finally:
        if dialog is not None and dialog.alive:
            dialog.Destroy()
    if selection is None:
        finish()
        return
    source, output, language, estimate = selection
    service = [None]

    def prepare():
        guard()
        service[0] = TranscriptionService(controller)
        return service[0].inspect(profile, source, language=language,
                                  cancelled=frame.cancel_event.is_set, guard=guard)

    def failed(error):
        # The existing host owns failure presentation and worker settlement.
        finish()

    def complete(result):
        try:
            if current():
                frame.report(f'Transcript JSON saved: {result["output"]}. '
                    'Review the text and estimated word times against the source; '
                    'recorded cost is your estimate, not a provider invoice.')
        finally:
            finish()

    def reviewed(preview):
        if not current() or frame.cancel_event.is_set():
            finish()
            return
        notice = (
            f'Provider: {profile.name}\nEndpoint: {profile.endpoint}\nModel: {profile.model}\n'
            f'Audio file: {preview.path}\nExact bytes: {preview.source_bytes}\n'
            f'SHA-256: {preview.source_sha256}\n'
            f'PCM: {preview.sample_rate} Hz, {preview.channels} channel(s), '
            f'{preview.frames} frames, {preview.seconds:.6f} seconds\n'
            f'Language requested: {preview.language}\n'
            f'Approved estimate: USD {estimate / 1000000:.6f}\nOutput: {output}\n\n'
            'Send this exact audio file once? The provider may retain audio and transcripts. '
            'Word times and detected language require review. No automatic retry, fallback, '
            'webhook, microphone recording, or additional paid format is enabled.')
        decision = wx.MessageBox(notice, 'Approve exact audio and estimated cost',
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, frame)
        if decision != wx.YES or not current() or frame.cancel_event.is_set():
            finish()
            return
        frame.run_job('Transcribing approved audio', lambda: service[0].run(
            profile, preview, output, approved=True, estimate_micros=estimate,
            cancelled=frame.cancel_event.is_set, guard=guard), done=complete, failed=failed,
            settled=lambda delivered: finish() if not delivered else None)

    try:
        frame.run_job('Reviewing selected transcription audio', prepare, done=reviewed, failed=failed,
                      settled=lambda delivered: finish() if not delivered else None)
    except BaseException:
        finish()
        raise
