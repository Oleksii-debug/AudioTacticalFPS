"""Keyboard-accessible inspection, result export and no-charge reconciliation."""
import json
from pathlib import Path

from ..provider_history import ProviderHistory
from ..provider_jobs import publish_artifact
from .provider_job_labels import UK, MODE_LABELS, STATE_LABELS
from .studio_dialog_language import accessible_caption, dialog_translator


def usd(micros):
    return f'{micros // 1_000_000}.{micros % 1_000_000:06d}'


def history_details(row, t):
    c, receipt = row['context'], row['receipt']
    p = c['profile']
    result = t('Account: {name}\nProvider: {provider}\nModel: {model}\nEndpoint: {endpoint}\nTask: {capability}\n'
        'Mode: {mode}\nState: {state}\nApproved estimate: {currency} {estimate}\nActual billed cost: unknown\n'
        'Reported usage: {usage}\nRequested output: {output}', name=p['name'], provider=p['provider'],
        model=p['model'], endpoint=p['endpoint'], capability=c['request']['capability'],
        mode=t(MODE_LABELS[c['approval']['mode']]), state=t(STATE_LABELS[row['state']]),
        currency=c['approval']['currency'], estimate=usd(c['estimate_micros']), output=c['output'],
        usage=json.dumps(receipt['reported_usage'], ensure_ascii=False) if receipt and receipt['reported_usage'] else t('unknown'))
    result += '\n' + t('Input and speaker permission: explicitly confirmed.' if c['request']['rights_confirmed'] is True
                        else 'No separate input-rights confirmation is recorded for this task.')
    result += '\n' + t('Output licence: unverified. Provider terms and any additional rights still apply.')
    if not row['original_ledger']:
        result += '\n' + t('Historical copy: saved results are available; spending and reconciliation permissions are inactive.')
    if receipt is not None:
        result += '\n' + t('Verified retained result: {size} bytes\nResponse SHA-256: {raw}\nResult SHA-256: {artifact}',
            size=receipt['artifact_size'], raw=receipt['raw_sha256'], artifact=receipt['artifact_sha256'])
    return result + '\n' + t('Operation reference: {operation}', operation=c['operation'])


def show_provider_history(frame):
    import wx
    t = dialog_translator(frame, UK)
    library = frame.library
    history = ProviderHistory(library.root)

    class Dialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=t('Provider history and costs'), size=(850, 680))
            self.SetName(t('Provider history and costs'))
            self.rows = []
            layout = wx.BoxSizer(wx.VERTICAL)
            layout.Add(wx.StaticText(self, label=t('Saved provider operations')), 0, wx.ALL, 8)
            self.operations = wx.ListBox(self)
            self.operations.SetName(t('Saved provider operations'))
            self.operations.Bind(wx.EVT_LISTBOX, self.describe)
            layout.Add(self.operations, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self, label=t('Operation details')), 0, wx.LEFT, 8)
            self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.details.SetName(t('Operation details'))
            layout.Add(self.details, 2, wx.EXPAND | wx.ALL, 8)
            buttons = wx.WrapSizer(wx.HORIZONTAL)
            for label, action, attribute in [('&Refresh', self.refresh, None),
                    ('&Export retained result', self.export, 'export_button'),
                    ('Confirm &no charge', self.reconcile, 'reconcile_button')]:
                button = wx.Button(self, label=t(label))
                button.SetName(accessible_caption(t(label)))
                button.Bind(wx.EVT_BUTTON, action)
                buttons.Add(button, 0, wx.ALL, 4)
                if attribute:
                    setattr(self, attribute, button)
            layout.Add(buttons, 0, wx.EXPAND)
            close = wx.Button(self, wx.ID_CLOSE, t('Cl&ose'))
            close.SetName(accessible_caption(t('Cl&ose')))
            close.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CLOSE))
            layout.Add(close, 0, wx.ALL, 8)
            self.SetEscapeId(wx.ID_CLOSE)
            self.SetSizer(layout)
            self.refresh()

        def current(self):
            if (frame.library is not library or getattr(frame, '_closing', False)
                    or Path(frame.library.root).absolute() != history.root):
                raise ValueError(t('The selected library changed. Reopen this dialog.'))

        def selected(self):
            self.current()
            index = self.operations.GetSelection()
            if not 0 <= index < len(self.rows):
                raise ValueError(t('Choose an operation from the history.'))
            return self.rows[index]

        def error(self, exc):
            self.details.SetValue(t(str(exc)))
            self.details.SetFocus()

        def refresh(self, event=None):
            try:
                self.current()
                self.rows = list(reversed(history.records()))
                self.operations.SetItems([t('{created}: {name}; {capability}; {state}',
                    created=r['context']['created'], name=r['context']['profile']['name'],
                    capability=r['context']['request']['capability'], state=t(STATE_LABELS[r['state']])) for r in self.rows])
                if self.rows:
                    self.operations.SetSelection(0)
                self.describe()
            except Exception as exc:
                self.error(exc)

        def describe(self, event=None):
            if not self.rows:
                self.details.ChangeValue(t('No provider operations have been recorded.'))
                self.export_button.Enable(False)
                self.reconcile_button.Enable(False)
                return
            try:
                row = self.selected()
                self.details.ChangeValue(history_details(row, t))
                self.export_button.Enable(row['receipt'] is not None)
                self.reconcile_button.Enable(row['can_reconcile'])
            except Exception as exc:
                self.error(exc)

        def export(self, event):
            try:
                row = self.selected()
                data = history.artifact(row['context']['operation'])
                capability = row['context']['request']['capability']
                suffix = '.json' if capability in ('transcription', 'voice_cloning') else (
                    '.mp3' if capability in ('tts', 'music', 'sound_effects') else '.txt')
                chooser = wx.FileDialog(self, t('Choose a new result file'), defaultFile='result' + suffix, style=wx.FD_SAVE)
                try:
                    if chooser.ShowModal() != wx.ID_OK:
                        return
                    output = chooser.GetPath()
                finally:
                    chooser.Destroy()
                self.current()
                saved = publish_artifact(history.root, output, data)
                self.details.SetValue(t('Retained result exported: {output}', output=saved))
                self.details.SetFocus()
            except Exception as exc:
                self.error(exc)

        def reconcile(self, event):
            try:
                row = self.selected()
                if not row['can_reconcile']:
                    return
                message = t('I checked this exact operation in the provider account and confirmed that no charge was made.\n\n'
                    '{details}\n\nRecord this confirmation? This will not resend the request or invent a missing result.',
                    details=history_details(row, t))
                if wx.MessageBox(message, t('Confirm no charge'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                self.current()
                history.reconcile_no_charge(row['context']['operation'], confirmed=True,
                    expected_context_sha256=row['context_sha256'])
                self.refresh()
                self.details.SetValue(t('No charge confirmed. The operation remains in history; no request was sent.'))
                self.details.SetFocus()
            except Exception as exc:
                self.error(exc)

    dialog = Dialog()
    try:
        dialog.ShowModal()
    finally:
        dialog.Destroy()

