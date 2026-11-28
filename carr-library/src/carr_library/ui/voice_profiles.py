"""Native voice-reference and prepared-package management with supervised workers."""
from datetime import datetime, timezone
from pathlib import Path

from ..audio.voice_references import VoiceReferenceService, validate_consent
from ..audio.voice_package_maintenance import VoicePackageService
from ..audio.voice_operation import CommittedVoiceOutcome, committed_voice_result, settled_voice_call
from ..runtime_settings import EngineProfileStore
from .transcription_v43_dialog import TranscriptionSession, _error_text


_AUTHORITIES = ('self', 'authorized-representative')
_PACKAGE_KEYS = ('engine', 'id', 'version', 'manifest_sha256')


def reference_description(value):
    lines = [value['name'], 'State: ' + value['status'],
             'Reference ID: ' + value['id'],
             'Reviewed document SHA-256: ' + value['document_sha256'],
             'Runtime admission: ' + value.get('runtime_admission', 'NOT_CHECKED')]
    audio = value.get('audio') or {}
    if audio:
        lines.extend(['PCM SHA-256: ' + audio['sha256'],
            'Duration: {:.3f} seconds; {} Hz; {} channels.'.format(
                audio['duration_seconds'], audio['sample_rate'], audio['channels'])])
    inspection = value.get('inspection')
    if inspection:
        peak, silence = inspection['peak'], inspection['silence']
        lines.append('Measured peak: {}; clipping threshold reached: {}.'.format(
            peak['peak'], 'yes' if peak['clipped'] else 'no'))
        lines.append('Qualifying silence intervals: {}; retained intervals: {}.'.format(
            silence['interval_count'], silence['retained_interval_count']))
        lines.extend(str(item) for item in inspection['warnings'])
    consent = value.get('consent')
    if consent:
        lines.extend(['Speaker: ' + consent['speaker'],
            'Authority asserted by user: ' + consent['authority'],
            'Allowed uses: ' + ', '.join(consent['uses']),
            'Issued UTC: ' + consent['issued_utc'],
            'Expires UTC: ' + (consent['expires_utc'] or 'No expiry explicitly selected'),
            'User rights statement: ' + consent['rights_basis']])
    binding = value.get('package_binding')
    if binding:
        package = binding.get('package', binding)
        if all(key in package for key in _PACKAGE_KEYS):
            lines.append('Bound prepared package: ' + package['engine'] + ' / ' +
                         package['id'] + ' / ' + package['version'])
    lines.append('These are reference measurements and a recorded user assertion. '
                 'Speaker identity, rights and cloning quality are not independently verified.')
    return '\n'.join(lines)


def package_description(value):
    package = value['package']
    lines = [str(value.get('name') or package['id']),
             'Engine: ' + package['engine'], 'Package ID: ' + package['id'],
             'Version: ' + package['version'],
             'Package manifest SHA-256: ' + package['manifest_sha256']]
    for key in ('languages', 'styles'):
        if value.get(key):
            lines.append(key.capitalize() + ': ' + ', '.join(map(str, value[key])))
    if 'protected' in value:
        lines.append('Transfer: ' + ('protected' if value['protected'] else 'plain package'))
    if value.get('source_sha256'):
        lines.append('Source SHA-256: ' + value['source_sha256'])
    if value.get('state'):
        lines.append('Owner state: ' + str(value['state']))
    lines.append('This operation uses already prepared assets. It does not generate a clone '
                 'from the reference recording.')
    return '\n'.join(lines)


class VoiceProfilesDialog:
    def __init__(self, frame, *, references=None, packages=None, profiles=None, parent=None):
        import wx
        self.wx, self.frame = wx, frame
        self.references = references or VoiceReferenceService(frame.library.root)
        self.packages = packages or VoicePackageService(frame.library.root)
        self.profile_store = profiles or EngineProfileStore(frame.library.root)
        self.rows, self.profiles, self.installed = (), (), ()
        self.source = self.inspected = self.runtime_review = None
        self.dialog = wx.Dialog(parent or frame, title='Voice references and prepared profiles',
                                size=(960, 850), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName('Voice consent, reference recordings and prepared package versions')
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=self.controls,
                report=self.report, close=self._finish_close)
            self._bind()
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _text(self, parent, layout, label, name, *, multiline=False, maximum=None):
        wx = self.wx
        layout.Add(wx.StaticText(parent, label=label), 0, wx.ALL, 4)
        control = wx.TextCtrl(parent, style=wx.TE_MULTILINE if multiline else 0,
                              size=(-1, 65) if multiline else (-1, -1))
        control.SetName(name)
        if maximum is not None:
            control.SetMaxLength(maximum)
        layout.Add(control, 0, wx.EXPAND | wx.ALL, 4)
        return control

    def _buttons(self, parent, layout, specifications):
        row = self.wx.WrapSizer(self.wx.HORIZONTAL)
        for key, label in specifications:
            button = self.wx.Button(parent, id=self.wx.ID_CLOSE if key == 'close' else self.wx.ID_ANY,
                                    label=label)
            button.SetName(label.replace('&', '').replace('...', ''))
            self.buttons[key] = button
            row.Add(button, 0, self.wx.ALL, 3)
        layout.Add(row, 0, self.wx.EXPAND | self.wx.ALL, 3)

    def _build(self):
        wx, window = self.wx, self.dialog
        self.buttons = {}
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(window, label=
            'Prepare a verified reference with an explicit consent record, then manage an already '
            'prepared local voice package. Raw recording to Holos profile preparation needs its '
            'separately admitted preparation runtime.'), 0, wx.EXPAND | wx.ALL, 8)
        self.notebook = wx.Notebook(window)
        reference_page = wx.ScrolledWindow(self.notebook, style=wx.VSCROLL)
        reference_page.SetScrollRate(0, 12)
        reference_layout = wx.BoxSizer(wx.VERTICAL)
        self.reference_list = wx.ListBox(reference_page, style=wx.LB_SINGLE, size=(-1, 110))
        self.reference_list.SetName('Saved voice references and consent state')
        reference_layout.Add(self.reference_list, 0, wx.EXPAND | wx.ALL, 4)
        self._buttons(reference_page, reference_layout, (
            ('refresh', 'Re&fresh references'), ('import', 'Choose &WAV...'),
            ('record', '&Record or choose microphone recording...')))
        self.source_label = wx.StaticText(reference_page, label='Choose an input before preparing a new reference.')
        self.source_label.SetName('Selected source for a new voice reference')
        reference_layout.Add(self.source_label, 0, wx.EXPAND | wx.ALL, 4)
        self.name = self._text(reference_page, reference_layout, 'Reference &name', 'Reference name', maximum=128)
        self.speaker = self._text(reference_page, reference_layout, '&Speaker label', 'Consenting speaker label', maximum=128)
        reference_layout.Add(wx.StaticText(reference_page, label='Consent &authority'), 0, wx.ALL, 4)
        self.authority = wx.Choice(reference_page,
            choices=['I am the speaker', 'I am the speaker\'s authorized representative'])
        self.authority.SetName('Explicit consent authority')
        self.authority.SetSelection(wx.NOT_FOUND)
        reference_layout.Add(self.authority, 0, wx.EXPAND | wx.ALL, 4)
        self.rights = self._text(reference_page, reference_layout, 'Rights and permission &statement',
                                 'User asserted rights and permission', maximum=2000)
        permissions = wx.BoxSizer(wx.HORIZONTAL)
        self.uses = {}
        for key, label in (('prepare', 'Prepare this reference'), ('synthesize', 'Synthesize speech'),
                           ('export', 'Export a protected prepared package')):
            control = wx.CheckBox(reference_page, label=label)
            control.SetName(label)
            control.SetValue(key == 'prepare')
            self.uses[key] = control
            permissions.Add(control, 0, wx.ALL, 4)
        reference_layout.Add(permissions, 0, wx.EXPAND | wx.ALL, 2)
        self.expiry = self._text(reference_page, reference_layout,
            'Consent expiry UTC: YYYY-MM-DDTHH:MM:SSZ', 'Consent expiry in UTC', maximum=20)
        self.no_expiry = wx.CheckBox(reference_page, label='The asserted permission explicitly has no expiry')
        self.no_expiry.SetName('Explicit permission without expiry')
        reference_layout.Add(self.no_expiry, 0, wx.ALL, 4)
        self.attest = wx.CheckBox(reference_page,
            label='I affirm this permission and the selected uses for this speaker and reference')
        self.attest.SetName('Current consent attestation')
        reference_layout.Add(self.attest, 0, wx.ALL, 4)
        self.threshold = self._text(reference_page, reference_layout,
            'Silence threshold dBFS', 'Explicit reference silence threshold')
        self.threshold.ChangeValue('-45')
        self.minimum = self._text(reference_page, reference_layout,
            'Minimum silence seconds', 'Explicit minimum silence duration')
        self.minimum.ChangeValue('0.5')
        self._buttons(reference_page, reference_layout, (
            ('prepare', '&Prepare new reference'), ('review', 'Recheck &measurements'),
            ('preview', '&Listen to selected reference'), ('renew', 'Renew &consent'),
            ('revoke', 'Request re&vocation...'), ('delete_reference', 'Delete revoked reference...')))
        self.reference_details = wx.TextCtrl(reference_page, style=wx.TE_MULTILINE | wx.TE_READONLY,
                                             size=(-1, 170))
        self.reference_details.SetName('Reference identity, measurements and recorded consent')
        reference_layout.Add(self.reference_details, 0, wx.EXPAND | wx.ALL, 4)
        reference_page.SetSizer(reference_layout)
        self.notebook.AddPage(reference_page, 'References and consent')

        package_page = wx.ScrolledWindow(self.notebook, style=wx.VSCROLL)
        package_page.SetScrollRate(0, 12)
        package_layout = wx.BoxSizer(wx.VERTICAL)
        package_layout.Add(wx.StaticText(package_page, label=
            'Select the local Dordiai runtime and an explicitly authorized reference on the first page. '
            'Package changes pause the runtime until the complete changed installation is reviewed '
            'and admitted again.'), 0, wx.EXPAND | wx.ALL, 6)
        self.profile = wx.Choice(package_page)
        self.profile.SetName('Saved local Dordiai runtime registration')
        package_layout.Add(self.profile, 0, wx.EXPAND | wx.ALL, 4)
        self._buttons(package_page, package_layout, (
            ('engines', 'Local engine &settings...'), ('list_packages', 'List installed &versions'),
            ('inspect', 'Inspect prepared &package...')))
        self.package_list = wx.ListBox(package_page, style=wx.LB_SINGLE, size=(-1, 130))
        self.package_list.SetName('Installed owner package versions and active state')
        package_layout.Add(self.package_list, 0, wx.EXPAND | wx.ALL, 4)
        self.package_details = wx.TextCtrl(package_page, style=wx.TE_MULTILINE | wx.TE_READONLY,
                                           size=(-1, 160))
        self.package_details.SetName('Selected prepared package identity and declared provenance')
        package_layout.Add(self.package_details, 0, wx.EXPAND | wx.ALL, 4)
        self.protected = wx.CheckBox(package_page, label='The selected input is a protected voice transfer')
        self.protected.SetName('Read protected transfer with a privately entered passphrase')
        package_layout.Add(self.protected, 0, wx.ALL, 4)
        self._buttons(package_page, package_layout, (
            ('install', '&Install inspected package'), ('activate', '&Activate selected version'),
            ('deactivate', '&Deactivate and complete pending revocation'),
            ('delete_package', 'Delete selected owner package...'),
            ('export', 'Export &protected package...')))
        self.runtime_name = self._text(package_page, package_layout,
            'Reviewed local runtime name', 'Name for the reviewed runtime registration', maximum=128)
        self._buttons(package_page, package_layout, (
            ('review_runtime', 'Review complete changed &runtime'),
            ('readmit', 'Approve exact review and &readmit...')))
        self.runtime_details = wx.TextCtrl(package_page, style=wx.TE_MULTILINE | wx.TE_READONLY,
                                           size=(-1, 140))
        self.runtime_details.SetName('Complete runtime inventory proposal awaiting explicit admission')
        package_layout.Add(self.runtime_details, 0, wx.EXPAND | wx.ALL, 4)
        package_page.SetSizer(package_layout)
        self.notebook.AddPage(package_page, 'Prepared packages')
        layout.Add(self.notebook, 1, wx.EXPAND | wx.ALL, 5)
        self.status = wx.TextCtrl(window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 85))
        self.status.SetName('Voice reference operation progress and result')
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 5)
        self._buttons(window, layout, (('stop', '&Stop current operation'), ('close', '&Close')))
        window.SetSizer(layout)
        window.SetEscapeId(wx.ID_CLOSE)
        self.editors = (self.reference_list, self.name, self.speaker, self.authority, self.rights,
            *self.uses.values(), self.expiry, self.no_expiry, self.attest, self.threshold,
            self.minimum, self.profile, self.package_list, self.protected, self.runtime_name)

    def _bind(self):
        for key, handler in {
            'refresh': self.refresh, 'import': self.choose_import, 'record': self.record,
            'prepare': self.prepare, 'review': self.review, 'preview': self.preview,
            'renew': self.renew, 'revoke': self.revoke, 'delete_reference': self.delete_reference,
            'engines': self.engine_settings, 'list_packages': self.list_packages,
            'inspect': self.inspect, 'install': self.install, 'activate': self.activate,
            'deactivate': self.deactivate, 'delete_package': self.delete_package,
            'export': self.export, 'review_runtime': self.review_runtime, 'readmit': self.readmit,
            'stop': lambda event: self.session.stop(), 'close': self.close}.items():
            self.buttons[key].Bind(self.wx.EVT_BUTTON, handler)
        self.reference_list.Bind(self.wx.EVT_LISTBOX, self.reference_selected)
        self.profile.Bind(self.wx.EVT_CHOICE, self.profile_selected)
        self.package_list.Bind(self.wx.EVT_LISTBOX, self.package_selected)
        self.protected.Bind(self.wx.EVT_CHECKBOX, self.protected_changed)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)

    def report(self, message):
        if not self.session.closed and self.session.current():
            self.status.ChangeValue(str(message))
            self.status.SetInsertionPoint(0)

    def _progress(self, message):
        generation = self.session.generation
        def display():
            if generation == self.session.generation and self.session.busy:
                self.report(message)
        self.wx.CallAfter(display)

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current() and not getattr(self.frame, 'working', False)
        for control in self.editors:
            control.Enable(idle)
        for key, control in self.buttons.items():
            control.Enable(idle)
        self.buttons['close'].Enable(True)
        self.buttons['stop'].Enable(self.session.busy)
        ref_index = self.reference_list.GetSelection()
        reference = self.rows[ref_index] if 0 <= ref_index < len(self.rows) else None
        has_profile = 0 <= self.profile.GetSelection() < len(self.profiles)
        has_package = 0 <= self.package_list.GetSelection() < len(self.installed)
        self.buttons['prepare'].Enable(idle and self.source is not None)
        for key in ('review', 'preview', 'revoke'):
            self.buttons[key].Enable(idle and reference is not None and reference['status'] != 'DELETED')
        self.buttons['renew'].Enable(idle and reference is not None and reference.get('state') == 'active')
        self.buttons['delete_reference'].Enable(idle and reference is not None and
            reference['status'] in ('REVOKED', 'DELETION_PENDING'))
        for key in ('list_packages', 'inspect', 'review_runtime'):
            self.buttons[key].Enable(idle and has_profile)
        self.buttons['install'].Enable(idle and has_profile and reference is not None and self.inspected is not None)
        for key in ('activate', 'deactivate', 'delete_package', 'export'):
            self.buttons[key].Enable(idle and has_profile and reference is not None and has_package)
        self.buttons['readmit'].Enable(idle and has_profile and self.runtime_review is not None)

    def _submit(self, title, operation, complete, *, kind, total=None):
        def perform():
            try:
                return settled_voice_call(operation, on_status=self._progress)
            except BaseException as error:
                result = committed_voice_result(error)
                if result is not None:
                    return CommittedVoiceOutcome(result,
                        cancelled=isinstance(error, (KeyboardInterrupt, InterruptedError, SystemExit)))
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    raise InterruptedError('Voice operation cancelled after owned cleanup.') from error
                raise
        def arrived(value):
            if isinstance(value, CommittedVoiceOutcome):
                self._committed_result(value)
            else:
                complete(value)
        return self.session.submit(title, perform, arrived, kind=kind, total=total)

    def _committed_result(self, outcome):
        value = outcome.result
        message = ('A change was saved, but later completion needs review. ' +
                   ('Cancellation was observed after the commit. ' if outcome.cancelled else '') +
                   'Recorded outcome: ' + str(value.get('status', 'COMMITTED_REVIEW_REQUIRED')) +
                   '. No operation was retried.')
        self._clear_package_reviews()
        if all(key in value for key in ('id', 'name', 'document_sha256', 'status', 'audio')):
            self._reference_changed(value, message=message)
        else:
            self.report(message)
            self.wx.CallAfter(lambda: self.refresh(message=message) if self.session.current() else None)

    def _reference(self):
        index = self.reference_list.GetSelection()
        if not 0 <= index < len(self.rows):
            raise ValueError('Choose one saved reference on the References and consent page.')
        return self.rows[index]

    def _profile(self):
        index = self.profile.GetSelection()
        if not 0 <= index < len(self.profiles):
            raise ValueError('Choose a saved local Dordiai runtime.')
        return self.profiles[index]

    def _package(self):
        index = self.package_list.GetSelection()
        if not 0 <= index < len(self.installed):
            raise ValueError('List installed packages and choose one exact version.')
        return dict(self.installed[index]['package'])

    def _consent(self):
        selection = self.authority.GetSelection()
        if not 0 <= selection < len(_AUTHORITIES):
            raise ValueError('Choose your explicit authority for this speaker.')
        expiry = None if self.no_expiry.GetValue() else self.expiry.GetValue().strip()
        return validate_consent({
            'speaker': self.speaker.GetValue().strip(),
            'authority': _AUTHORITIES[selection],
            'rights_basis': self.rights.GetValue().strip(),
            'uses': [key for key, control in self.uses.items() if control.GetValue()],
            'issued_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'expires_utc': expiry, 'attested': bool(self.attest.GetValue())})

    def _measurement(self):
        return dict(threshold_dbfs=float(self.threshold.GetValue()),
                    minimum_seconds=float(self.minimum.GetValue()))

    def _clear_package_reviews(self):
        self.inspected = self.runtime_review = None
        self.package_details.ChangeValue('')
        self.runtime_details.ChangeValue('')

    def refresh(self, event=None, *, message=None):
        if self.session.busy:
            return
        old_reference = self.rows[self.reference_list.GetSelection()]['id'] if (
            0 <= self.reference_list.GetSelection() < len(self.rows)) else None
        old_profile = self.profiles[self.profile.GetSelection()].id if (
            0 <= self.profile.GetSelection() < len(self.profiles)) else None
        self._clear_package_reviews()
        def operation():
            return (self.references.list(cancelled=self.session.stopped),
                    self.profile_store.snapshot().profiles)
        def complete(result):
            self.rows = tuple(result[0])
            self.profiles = tuple(row for row in result[1] if row.engine == 'dordiai-voices')
            self.reference_list.SetItems([row['name'] + ' — ' + row['status'] for row in self.rows])
            self.profile.SetItems([row.name + ' — ' + ('enabled' if row.enabled else 'disabled')
                                   for row in self.profiles])
            self.installed = ()
            self.package_list.SetItems([])
            for index, row in enumerate(self.rows):
                if row['id'] == old_reference:
                    self.reference_list.SetSelection(index)
                    self.reference_selected()
                    break
            for index, row in enumerate(self.profiles):
                if row.id == old_profile:
                    self.profile.SetSelection(index)
                    self.runtime_name.ChangeValue(row.name)
                    break
            self.controls()
            self.report(message or (str(len(self.rows)) + ' saved references. '
                'Choose a reference or explicitly prepare a new one. No microphone or voice engine has started.'))
        self._submit('Reading local voice references', operation, complete, kind='list')

    def reference_selected(self, event=None):
        self._clear_package_reviews()
        self.source = None
        self.source_label.SetLabel('Choose another input to prepare a new reference.')
        self.attest.SetValue(False)
        try:
            value = self._reference()
        except ValueError:
            self.reference_details.ChangeValue('')
        else:
            self.name.ChangeValue(value['name'])
            consent = value.get('consent')
            self.speaker.ChangeValue(consent['speaker'] if consent else '')
            self.rights.ChangeValue(consent['rights_basis'] if consent else '')
            self.authority.SetSelection(_AUTHORITIES.index(consent['authority']) if consent else -1)
            self.expiry.ChangeValue(consent['expires_utc'] or '' if consent else '')
            self.no_expiry.SetValue(consent is not None and consent['expires_utc'] is None)
            for key, control in self.uses.items():
                control.SetValue(consent is not None and key in consent['uses'])
            self.reference_details.ChangeValue(reference_description(value))
        self.controls()

    def profile_selected(self, event=None):
        self._clear_package_reviews()
        self.installed = ()
        self.package_list.SetItems([])
        try:
            self.runtime_name.ChangeValue(self._profile().name)
        except ValueError:
            self.runtime_name.ChangeValue('')
        self.controls()

    def package_selected(self, event=None):
        self.inspected = None
        self.runtime_review = None
        self.runtime_details.ChangeValue('')
        index = self.package_list.GetSelection()
        self.package_details.ChangeValue(package_description(self.installed[index])
            if 0 <= index < len(self.installed) else '')
        self.controls()

    def protected_changed(self, event=None):
        self._clear_package_reviews()
        self.controls()

    def _choose_file(self, caption, *, save=False):
        flags = self.wx.FD_SAVE if save else self.wx.FD_OPEN | self.wx.FD_FILE_MUST_EXIST
        dialog = self.wx.FileDialog(self.dialog, caption, style=flags)
        try:
            return Path(dialog.GetPath()) if dialog.ShowModal() == self.wx.ID_OK else None
        finally:
            dialog.Destroy()

    def _confirm(self, caption, message):
        dialog = self.wx.MessageDialog(self.dialog, message, caption,
            self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_WARNING)
        try:
            return dialog.ShowModal() == self.wx.ID_YES
        finally:
            dialog.Destroy()

    def _secret(self, *, confirm=False):
        def prompt(caption):
            dialog = self.wx.TextEntryDialog(self.dialog,
                'Enter the protected voice-transfer passphrase.', caption,
                style=self.wx.OK | self.wx.CANCEL | self.wx.TE_PASSWORD)
            try:
                if dialog.ShowModal() != self.wx.ID_OK:
                    raise InterruptedError('Protected transfer cancelled.')
                return dialog.GetValue()
            finally:
                dialog.Destroy()
        secret = prompt('Protected voice transfer')
        if not secret:
            raise ValueError('Enter a nonempty passphrase.')
        if confirm and prompt('Confirm protected voice-transfer passphrase') != secret:
            raise ValueError('The passphrases differ.')
        return secret

    def _set_source(self, kind, value):
        self.source = (kind, value)
        self.reference_list.SetSelection(-1)
        self.attest.SetValue(False)
        self.reference_details.ChangeValue('')
        self._clear_package_reviews()
        self.source_label.SetLabel(('WAV: ' if kind == 'import' else 'Verified recording ID: ') + str(value))
        self.controls()
        self.report('Review the speaker, explicit permission, uses and measurement settings, '
                    'then choose Prepare new reference.')

    def choose_import(self, event=None):
        try:
            path = self._choose_file('Choose a local PCM WAV reference')
            if path is not None:
                self._set_source('import', path)
        except Exception as exc:
            self.report(_error_text(exc))

    def record(self, event=None):
        from .recording_dialog import show_recording
        if self.session.busy or not self.session.current():
            return
        try:
            def selected(result):
                self.session.guard()
                self._set_source('recording', result['id'])
            show_recording(self.frame, on_selected=selected, window_parent=self.dialog,
                           selection_label='Use this voice reference')
        except Exception as exc:
            self.report(_error_text(exc))

    def _reference_changed(self, value, *, message=None):
        rows = list(self.rows)
        index = next((number for number, row in enumerate(rows) if row['id'] == value['id']), len(rows))
        if index == len(rows):
            rows.append(value)
        else:
            rows[index] = value
        self.rows = tuple(rows)
        self.reference_list.SetItems([row['name'] + ' — ' + row['status'] for row in self.rows])
        self.reference_list.SetSelection(index)
        self.reference_selected()
        self.report(message or ('Reference state: ' + value['status'] + '. '
            'Measurements do not qualify a generated voice or independently verify permission.'))

    def prepare(self, event=None):
        try:
            if self.source is None:
                raise ValueError('Choose a WAV or a completed recording first.')
            kind, source = self.source
            consent, name, measurement = self._consent(), self.name.GetValue(), self._measurement()
            method = self.references.prepare_import if kind == 'import' else self.references.prepare_recording
            self._submit('Preparing verified voice reference',
                lambda: method(source, name=name, consent=consent, **measurement,
                    cancelled=self.session.stopped, on_status=self._progress),
                self._reference_changed, kind='prepare')
        except Exception as exc:
            self.report(_error_text(exc))

    def review(self, event=None):
        try:
            row, measurement = self._reference(), self._measurement()
            self._submit('Measuring selected voice reference',
                lambda: self.references.review(row['id'], expected_sha256=row['document_sha256'],
                    **measurement, cancelled=self.session.stopped, on_status=self._progress),
                lambda value: self._reference_changed(value,
                    message='Current measurements are displayed for review. The saved reference receipt is unchanged.'),
                kind='review')
        except Exception as exc:
            self.report(_error_text(exc))

    def preview(self, event=None):
        try:
            row = self._reference()
            self._submit('Playing explicitly selected reference',
                lambda: self.references.preview(row['id'], expected_sha256=row['document_sha256'],
                    cancelled=self.session.stopped, on_status=self._progress,
                    progress_hub=getattr(self.frame, 'progress_hub', None)),
                lambda value: self.report('Reference playback: ' + value['status'] +
                                          '. No voice quality verdict was produced.'), kind='preview')
        except Exception as exc:
            self.report(_error_text(exc))

    def renew(self, event=None):
        try:
            row, consent = self._reference(), self._consent()
            self._submit('Saving explicitly renewed voice consent',
                lambda: self.references.renew_consent(row['id'],
                    expected_sha256=row['document_sha256'], consent=consent,
                    cancelled=self.session.stopped), self._reference_changed, kind='consent')
        except Exception as exc:
            self.report(_error_text(exc))

    def revoke(self, event=None):
        try:
            row = self._reference()
            dialog = self.wx.TextEntryDialog(self.dialog,
                'Reason for revoking this reference. A bound package remains pending until '
                'it is deactivated under the shared runtime guard.', 'Revoke voice consent')
            try:
                reason = dialog.GetValue() if dialog.ShowModal() == self.wx.ID_OK else None
            finally:
                dialog.Destroy()
            if reason is None:
                return
            self._submit('Requesting voice consent revocation',
                lambda: self.references.request_revocation(row['id'],
                    expected_sha256=row['document_sha256'], reason=reason,
                    cancelled=self.session.stopped), self._reference_changed, kind='revoke')
        except Exception as exc:
            self.report(_error_text(exc))

    def delete_reference(self, event=None):
        try:
            row = self._reference()
            if not self._confirm('Delete the revoked local reference',
                'Delete the retained PCM and personal consent statement for "' + row['name'] +
                '" after completed revocation? The original input and earlier backups are separate copies.'):
                return
            self._submit('Deleting revoked local voice reference',
                lambda: self.references.delete_reference(row['id'],
                    expected_sha256=row['document_sha256'], cancelled=self.session.stopped),
                self._reference_changed, kind='delete')
        except Exception as exc:
            self.report(_error_text(exc))

    def engine_settings(self, event=None):
        from .engine_settings import show_engine_settings
        try:
            show_engine_settings(self.frame, parent=self.dialog)
            self.refresh()
        except Exception as exc:
            self.report(_error_text(exc))

    def list_packages(self, event=None):
        try:
            profile = self._profile()
            self._clear_package_reviews()
            def complete(value):
                self.installed = tuple(value['packages'])
                self.package_list.SetItems([str(row.get('name') or row['package']['id']) + ' — ' +
                    row['package']['version'] + ' — ' + str(row['state']) for row in self.installed])
                self.controls()
                self.report('Package inventory: ' + value['status'] + '. Choose one exact version.')
            self._submit('Reading installed voice-package versions',
                lambda: self.packages.list(profile.id, cancelled=self.session.stopped),
                complete, kind='packages')
        except Exception as exc:
            self.report(_error_text(exc))

    def inspect(self, event=None):
        try:
            profile = self._profile()
            path = self._choose_file('Choose an already prepared voice package')
            if path is None:
                return
            secret = self._secret() if self.protected.GetValue() else None
            self._clear_package_reviews()
            self.package_list.SetSelection(-1)
            def complete(value):
                self.inspected = (profile.id, path, value)
                self.package_details.ChangeValue(package_description(value))
                self.controls()
                self.report('Prepared package inspected. Review its exact identity and selected reference '
                            'before choosing Install.')
            self._submit('Inspecting prepared voice package',
                lambda: self.packages.inspect(profile.id, path, passphrase=secret,
                                               cancelled=self.session.stopped),
                complete, kind='inspect')
        except Exception as exc:
            self.report(_error_text(exc))

    def _package_changed(self, value):
        result = value.to_dict() if callable(getattr(value, 'to_dict', None)) else value
        self._clear_package_reviews()
        message = ('Package operation: ' + result['status'] + '. Review the complete runtime, '
                   'then explicitly approve readmission before using a changed installation.')
        self.report(message)
        self.wx.CallAfter(lambda: self.refresh(message=message) if self.session.current() else None)

    def install(self, event=None):
        try:
            profile, row = self._profile(), self._reference()
            if self.inspected is None or self.inspected[0] != profile.id:
                raise ValueError('Inspect the package for this exact runtime first.')
            _, path, reviewed = self.inspected
            secret = self._secret() if reviewed['protected'] else None
            self._submit('Installing explicitly reviewed prepared package',
                lambda: self.packages.install(profile.id, row['id'],
                    expected_reference_sha256=row['document_sha256'], source=path,
                    expected_source_sha256=reviewed['source_sha256'], package=dict(reviewed['package']),
                    passphrase=secret, cancelled=self.session.stopped),
                self._package_changed, kind='install')
        except Exception as exc:
            self.report(_error_text(exc))

    def _mutate_package(self, action):
        try:
            profile, row, package = self._profile(), self._reference(), self._package()
            if action == 'delete' and not self._confirm('Delete the selected owner voice package',
                'Delete "' + package['id'] + '" and all its retained installed versions? '
                'This operation uses the selected runtime owner store. Exported copies remain separate.'):
                return
            method = getattr(self.packages, action)
            self._submit('Changing prepared voice package: ' + action,
                lambda: method(profile.id, row['id'],
                    expected_reference_sha256=row['document_sha256'], package=package,
                    cancelled=self.session.stopped), self._package_changed, kind=action)
        except Exception as exc:
            self.report(_error_text(exc))

    def activate(self, event=None):
        self._mutate_package('activate')

    def deactivate(self, event=None):
        self._mutate_package('deactivate')

    def delete_package(self, event=None):
        self._mutate_package('delete')

    def export(self, event=None):
        try:
            profile, row, package = self._profile(), self._reference(), self._package()
            destination = self._choose_file('Choose a new protected voice-transfer file', save=True)
            if destination is None:
                return
            secret = self._secret(confirm=True)
            self._submit('Exporting protected prepared voice package',
                lambda: self.packages.export(profile.id, row['id'],
                    expected_reference_sha256=row['document_sha256'], package=package,
                    destination=destination, passphrase=secret, cancelled=self.session.stopped),
                lambda value: self.report('Protected voice-package export: ' +
                    str(value.get('status', 'COMPLETE')) + '. A destination already present is never replaced.'),
                kind='export')
        except Exception as exc:
            self.report(_error_text(exc))

    def review_runtime(self, event=None):
        try:
            profile = self._profile()
            self.runtime_review = None
            def complete(value):
                self.runtime_review = (profile.id, value)
                self.runtime_details.ChangeValue('Complete inventory SHA-256: ' + value['inventory_sha256'] +
                    '\nProposed manifest SHA-256: ' + value['proposed_manifest_sha256'] +
                    '\nReview these exact identities before choosing Approve exact review and readmit. '
                    'No admission has been granted by this inspection.')
                self.controls()
                self.report('Complete changed runtime reviewed. Explicit readmission is still required.')
            self._submit('Reviewing complete changed runtime inventory',
                lambda: self.packages.review(profile.id, cancelled=self.session.stopped),
                complete, kind='review-runtime')
        except Exception as exc:
            self.report(_error_text(exc))

    def readmit(self, event=None):
        try:
            profile = self._profile()
            if self.runtime_review is None or self.runtime_review[0] != profile.id:
                raise ValueError('Review this exact changed runtime before approving readmission.')
            review = self.runtime_review[1]
            name = self.runtime_name.GetValue()
            if not self._confirm('Approve exact changed runtime',
                'Admit the selected complete installation with inventory SHA-256 ' +
                review['inventory_sha256'] + ' and manifest SHA-256 ' +
                review['proposed_manifest_sha256'] + '? Any changed bytes require another review.'):
                return
            def complete(value):
                self.runtime_review = None
                self.wx.CallAfter(lambda: self.refresh(message=
                    'The exact reviewed runtime was readmitted. Current reference consent is checked again on use.')
                    if self.session.current() else None)
            self._submit('Readmitting exact reviewed runtime',
                lambda: self.packages.readmit(profile.id,
                    expected_inventory_sha256=review['inventory_sha256'],
                    expected_manifest_sha256=review['proposed_manifest_sha256'],
                    name=name, cancelled=self.session.stopped), complete, kind='readmit')
        except Exception as exc:
            self.report(_error_text(exc))

    def close(self, event=None):
        if not self.session.request_close() and event is not None and callable(
                getattr(event, 'CanVeto', None)) and event.CanVeto():
            event.Veto()

    def _finish_close(self):
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CLOSE)

    def show(self):
        try:
            return self.dialog.ShowModal()
        finally:
            self.session.closed = True
            self.session.cancel.set()
            self.dialog.Destroy()


def show_voice_profiles(frame, *, parent=None):
    if getattr(frame, 'working', False) or getattr(frame, '_closing', False):
        frame.report('Finish or stop the current operation before opening voice profiles.')
        return None
    return VoiceProfilesDialog(frame, parent=parent).show()


def install_voice_profile_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'voice_profile_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
        if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'audio'), None)
    if menu is None:
        raise ValueError('Install the shared Audio menu before voice profile actions.')
    action = lambda event=None: show_voice_profiles(frame)
    item = menu.Append(wx.ID_ANY, 'Voice references and prepared &profiles...')
    frame.Bind(wx.EVT_MENU, action, item)
    register_menu_command(frame, CommandSpec('audio.voice-profiles',
                                           'Voice references and prepared profiles', 'main'), item)
    frame.voice_profile_actions = action
    return action
