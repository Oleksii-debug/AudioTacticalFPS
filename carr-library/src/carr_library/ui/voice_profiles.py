"""Explicit current-owner reference/profile manager; no automatic microphone or model.

All controls are read on the wx thread. File hashing, package calls and preview
ownership use the existing desktop worker through TranscriptionSession. The
same library and exact index token are checked after every native modal.
"""
from contextlib import ExitStack
import json
from pathlib import Path
import time

from ..audio.voice_profiles import (VoiceProfileStore, VoiceInputRequired,
    MAX_REFERENCE_SECONDS, _check, _tree_stamps, _same_tree)
from ..audio import jobs
from ..audio.player import WavePlayer
from ..runtime_settings import EngineProfileStore
from .transcription_dialog import TranscriptionSession, _error_text
from .operation_progress import operation_progress_for

COMMAND_ID = 'engines.voice_profiles'
BUTTONS = (
    ('import_reference', '&Import reference WAV...'),
    ('record', '&Record or choose microphone input...'),
    ('review_reference', 'Review reference &permission...'),
    ('listen', '&Listen to reference'),
    ('new_profile', '&New voice version...'),
    ('prepare', 'Prepare supplied &assets...'),
    ('review_profile', 'Review prepared &version...'),
    ('activate', 'Enable reviewed voice &use...'),
    ('revoke_reference', 'Revoke reference per&mission...'),
    ('revoke_profile', 'Revo&ke voice version...'),
    ('delete_reference', 'Delete re&ference data...'),
    ('delete_profile', '&Delete voice version data...'),
    ('export', 'E&xport protected data...'),
    ('protected_import', '&Open protected data...'),
    ('refresh', 'Refre&sh list'),
    ('stop', 'S&top current operation'),
    ('close', '&Close'),
)


def preview_reference(store, identity, *, cancelled, quiet=None):
    """Hold exact reference data and its actual lease until output is silent."""
    from ..audio.cleanup import pending_cleanup
    held, player, original, transferred = ExitStack(), None, None, False
    if quiet is not None:
        held.callback(quiet.close)
    try:
        held.enter_context(store.reference_lock(identity))
        selected = store.reference_details(identity, cancelled=cancelled)
        path = Path(selected['path'])
        snapshot = store.snapshot()
        binding = _tree_stamps(path.parent)
        held.enter_context(jobs.verified_reader(path))
        player = WavePlayer()
        _check(cancelled)
        store.current()
        if store.snapshot().token != snapshot.token:
            raise ValueError('Reference permission changed before preview.')
        _same_tree(path.parent, binding)
        player.play(path)
        deadline = time.monotonic() + MAX_REFERENCE_SECONDS + 5
        while True:
            _check(cancelled)
            store.current()
            if store.snapshot().token != snapshot.token:
                raise ValueError('Reference permission changed during preview.')
            state = player.status()
            if state.state in ('error', 'unavailable', 'closed'):
                raise RuntimeError(state.error or 'The selected audio output did not start.')
            if state.state in ('completed', 'stopped', 'idle'):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('Reference preview exceeded its bounded duration.')
            time.sleep(.05)
        _check(cancelled)
        store.current()
        _same_tree(path.parent, binding)
        if store.snapshot().token != snapshot.token:
            raise ValueError('Reference permission changed before preview completion.')
        return {'reference_id': identity, 'sha256': selected['admission']['sha256'],
                'preview': 'completed', 'quality': 'not independently qualified'}
    except BaseException as error:
        original = error
        raise
    finally:
        if player is not None:
            try:
                player.close()
            except BaseException as close_error:
                # The existing retained audio cleanup owner owns player.close
                # and every input/quiet lease until actual silence is confirmed.
                transferred = True
                pending = pending_cleanup(player.close,
                    message='Voice reference preview cleanup is pending; its data lease remains held.',
                    callbacks=(held.close,))
                if original is None:
                    raise pending from close_error
                original.add_note('Preview cleanup is retained until the existing audio owner confirms silence.')
        if not transferred:
            try:
                held.close()
            except BaseException as close_error:
                if original is None:
                    raise
                original.add_note('Reference reader cleanup refused: ' + type(close_error).__name__)


class VoiceProfilesDialog:
    def __init__(self, frame, *, store=None, parent=None):
        import wx
        self.wx, self.frame = wx, frame
        self.store = store or VoiceProfileStore(frame.library.root)
        if self.store.library != Path(frame.library.root).absolute():
            raise ValueError('The voice manager must belong to the selected library.')
        self.references, self.profiles, self.media_request = (), (), None
        self.dialog = wx.Dialog(parent or frame, title='Consented voice references and profiles',
            size=(940, 820), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dialog.SetName('Consented local voice reference and version manager')
        try:
            self._build()
            self.session = TranscriptionSession(frame, dispatch=wx.CallAfter,
                changed=self.controls, report=self.report, close=self._finish_close)
            self._bind()
            self.refresh()
        except BaseException:
            self.dialog.Destroy()
            raise

    def _build(self):
        wx = self.wx
        body = wx.ScrolledWindow(self.dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        body.SetScrollRate(0, 12)
        layout = wx.BoxSizer(wx.VERTICAL)
        notice = wx.StaticText(body, label=(
            'Only import audio you are permitted to use. A local copy and recorded permission do not prove '
            'speaker identity or legal authority. Review the transcript and listen before approving a reference. '
            'Holos/OpenVoice require genuine prepared NPY assets; OmniVoice uses a reference WAV and transcript. '
            'This manager does not train a model or download private weights. Restored voices remain inactive.'))
        notice.Wrap(850)
        layout.Add(notice, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(body, label='Retained references'), 0, wx.ALL, 4)
        self.reference_list = wx.ListBox(body, style=wx.LB_SINGLE, size=(-1, 100))
        self.reference_list.SetName('Retained references and current permission state')
        layout.Add(self.reference_list, 0, wx.EXPAND | wx.ALL, 4)
        layout.Add(wx.StaticText(body, label='Named voice versions'), 0, wx.ALL, 4)
        self.profile_list = wx.ListBox(body, style=wx.LB_SINGLE, size=(-1, 110))
        self.profile_list.SetName('Named voice versions and activation state')
        layout.Add(self.profile_list, 0, wx.EXPAND | wx.ALL, 4)
        self.details = wx.TextCtrl(body, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 200))
        self.details.SetName('Exact reference, profile, consent and immutable receipt details')
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 5)
        self.status = wx.TextCtrl(body, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 75))
        self.status.SetName('Voice manager operation status and errors')
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 5)
        self.buttons = {}
        row = wx.WrapSizer(wx.HORIZONTAL)
        for key, label in BUTTONS:
            button = wx.Button(body, id=wx.ID_CLOSE if key == 'close' else wx.ID_ANY, label=label)
            button.SetName(label.replace('&', '').replace('...', ''))
            self.buttons[key] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND | wx.ALL, 4)
        body.SetSizer(layout)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(body, 1, wx.EXPAND)
        self.dialog.SetSizer(outer)
        self.dialog.SetEscapeId(wx.ID_CLOSE)
        self.buttons['close'].SetDefault()

    def _bind(self):
        for key, _ in BUTTONS:
            self.buttons[key].Bind(self.wx.EVT_BUTTON, getattr(self, key))
        self.reference_list.Bind(self.wx.EVT_LISTBOX, self.selected)
        self.profile_list.Bind(self.wx.EVT_LISTBOX, self.selected)
        self.dialog.Bind(self.wx.EVT_CLOSE, self.close)

    def report(self, value):
        if not self.session.closed:
            self.status.ChangeValue(str(value))
            self.status.SetInsertionPoint(0)

    def _current(self, expected=None):
        self.session.guard()
        self.store.current()
        if expected is not None and self.store.snapshot().token != expected:
            raise ValueError('Voice records changed while the dialog was open. Refresh and review them again.')

    def _capture(self):
        self._current()
        if self.session.busy:
            raise ValueError('Stop or finish the current voice operation first.')
        return self.store.snapshot().token

    def _reference(self):
        index = self.reference_list.GetSelection()
        if not 0 <= index < len(self.references):
            raise ValueError('Choose one retained reference.')
        return dict(self.references[index])

    def _profile(self):
        index = self.profile_list.GetSelection()
        if not 0 <= index < len(self.profiles):
            raise ValueError('Choose one named voice version.')
        return dict(self.profiles[index])

    def controls(self):
        if self.session.closed:
            return
        idle = not self.session.busy and self.session.current()
        ref = 0 <= self.reference_list.GetSelection() < len(self.references)
        profile = 0 <= self.profile_list.GetSelection() < len(self.profiles)
        self.reference_list.Enable(idle)
        self.profile_list.Enable(idle)
        for key, _ in BUTTONS:
            self.buttons[key].Enable(idle)
        for key in ('review_reference', 'listen', 'new_profile', 'revoke_reference', 'delete_reference'):
            self.buttons[key].Enable(idle and ref)
        for key in ('prepare', 'review_profile', 'activate', 'revoke_profile', 'delete_profile'):
            self.buttons[key].Enable(idle and profile)
        self.buttons['export'].Enable(idle and (ref or profile))
        self.buttons['stop'].Enable(self.session.busy)
        self.buttons['close'].Enable(True)

    def refresh(self, event=None):
        if self.session.busy:
            return
        try:
            self._current()
            snapshot = self.store.snapshot()
            self.references, self.profiles = snapshot.references, snapshot.profiles
            self.reference_list.SetItems([row['id'] + ' — ' +
                ('revoked' if row['revoked'] else 'restored; review required' if row['dormant']
                 else 'reviewed' if row['reviewed'] else 'unreviewed') for row in self.references])
            self.profile_list.SetItems([row['name'] + ' — ' + row['version'] + ' — ' +
                row['engine'] + ' — ' + row['state'] for row in self.profiles])
            self.details.ChangeValue('')
            self.controls()
            self.report(f'{len(self.references)} retained references; {len(self.profiles)} named versions. '
                'Use explicit review and activation. No engine or audio device has started.')
        except Exception as error:
            self.report(_error_text(error))
            self.controls()

    def selected(self, event=None):
        try:
            data = {}
            if 0 <= self.reference_list.GetSelection() < len(self.references):
                data['reference'] = self._reference()
            if 0 <= self.profile_list.GetSelection() < len(self.profiles):
                data['profile'] = self._profile()
            self.details.ChangeValue(json.dumps(data, ensure_ascii=False, indent=2))
            self.controls()
        except Exception as error:
            self.report(_error_text(error))

    def _completed(self, value):
        self.refresh()
        self.details.ChangeValue(json.dumps(value, ensure_ascii=False, indent=2, default=str))
        self.report('The operation returned. Review the exact result; physical voice quality is not inferred.')

    def _run(self, title, operation, *, expected, done=None, kind='voice', rejected=None):
        def perform():
            try:
                self._current(expected)
            except BaseException:
                if rejected is not None:
                    rejected()
                raise
            return operation(self.session.stopped)
        return self.session.submit(title, perform, done or self._completed, kind=kind)

    def _confirm(self, title, text, expected):
        wx = self.wx
        self._current(expected)
        dialog = wx.MessageDialog(self.dialog, text, title, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)
        dialog.SetName(title)
        try:
            approved = dialog.ShowModal() == wx.ID_YES
        finally:
            dialog.Destroy()
        self._current(expected)
        return approved

    def _file(self, title, expected, *, save=False, wildcard='All files (*.*)|*.*'):
        wx = self.wx
        self._current(expected)
        picker = wx.FileDialog(self.dialog, title, wildcard=wildcard,
            style=wx.FD_SAVE if save else wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            result = picker.GetPath() if picker.ShowModal() == wx.ID_OK else None
        finally:
            picker.Destroy()
        self._current(expected)
        return result

    def _form(self, title, specifications, expected):
        """Capture immutable values; no submitted worker reads native controls."""
        wx = self.wx
        self._current(expected)
        dialog = wx.Dialog(self.dialog, title=title, size=(760, 700),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        controls = {}
        try:
            dialog.SetName(title)
            body = wx.ScrolledWindow(dialog, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
            body.SetScrollRate(0, 12)
            layout = wx.BoxSizer(wx.VERTICAL)
            for key, label, kind, initial in specifications:
                layout.Add(wx.StaticText(body, label=label), 0, wx.ALL, 4)
                if kind == 'check':
                    control = wx.CheckBox(body, label=label)
                    control.SetValue(False)
                elif kind == 'choice':
                    control = wx.Choice(body, choices=list(initial))
                    if initial:
                        control.SetSelection(0)
                else:
                    control = wx.TextCtrl(body, value=initial,
                        style=wx.TE_PASSWORD if kind == 'password' else wx.TE_MULTILINE if kind == 'long' else 0)
                    control.SetMaxLength(16000 if kind == 'long' else 4096)
                control.SetName(label)
                controls[key] = control
                layout.Add(control, 0, wx.EXPAND | wx.ALL, 4)
            row = wx.BoxSizer(wx.HORIZONTAL)
            cancel = wx.Button(body, wx.ID_CANCEL, 'Cancel')
            cancel.SetName('Cancel without changing voice data')
            cancel.SetDefault()
            accept = wx.Button(body, wx.ID_OK, 'Review captured values')
            accept.SetName('Review captured voice values')
            row.Add(cancel, 0, wx.ALL, 5)
            row.Add(accept, 0, wx.ALL, 5)
            layout.Add(row, 0, wx.ALL, 4)
            body.SetSizer(layout)
            outer = wx.BoxSizer(wx.VERTICAL)
            outer.Add(body, 1, wx.EXPAND)
            dialog.SetSizer(outer)
            dialog.SetEscapeId(wx.ID_CANCEL)
            if dialog.ShowModal() != wx.ID_OK:
                return None
            values = {}
            for key, label, kind, initial in specifications:
                if kind == 'choice':
                    index = controls[key].GetSelection()
                    if not 0 <= index < len(initial):
                        raise ValueError('Choose ' + label + '.')
                    values[key] = initial[index]
                else:
                    values[key] = controls[key].GetValue()
            self._current(expected)
            return values
        finally:
            for key, _, kind, _ in specifications:
                if kind == 'password' and key in controls:
                    try:
                        controls[key].ChangeValue('')
                    except RuntimeError:
                        pass
            dialog.Destroy()

    @staticmethod
    def _permission_fields(*, transcript=True):
        fields = [('name', 'Reference display name', 'text', ''),
            ('speaker', 'Speaker identity or recorded provenance', 'text', ''),
            ('authority', 'Who granted permission and how it was verified', 'long', ''),
            ('source', 'Reference source and permission record', 'long', ''),
            ('license', 'Reference license or permission terms', 'long', ''),
            ('permitted_use', 'Permitted uses and limitations', 'long', '')]
        if transcript:
            fields.append(('transcript', 'Exact reference transcript', 'long', ''))
        fields += [('permission_confirmed', 'I have permission for this local reference use', 'check', False),
                   ('export_allowed', 'The recorded permission explicitly allows protected export', 'check', False)]
        return fields

    @staticmethod
    def _permission(values):
        return {key: values[key] for key in ('speaker', 'authority', 'source', 'license',
            'permitted_use', 'permission_confirmed', 'export_allowed')}

    def import_reference(self, event=None):
        try:
            expected = self._capture()
            path = self._file('Choose a permitted 16-bit PCM reference, at most 120 seconds', expected,
                              wildcard='PCM WAV (*.wav)|*.wav')
            if path is None:
                return
            values = self._form('Record reference permission and transcript', self._permission_fields(), expected)
            if values is None or not self._confirm('Retain this reference?', path +
                    '\nA separate local copy will be made. Your original is preserved.', expected):
                return
            permission = self._permission(values)
            self._run('Retaining consented voice reference', lambda stop: self.store.import_reference(path,
                name=values['name'], transcript=values['transcript'], consent=permission, cancelled=stop),
                expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def record(self, event=None):
        try:
            from .recording_dialog import show_recording
            expected = self._capture()
            selected = show_recording(self.frame)
            self._current(expected)
            if selected is None:
                return
            values = self._form('Record permission for the selected microphone take',
                                self._permission_fields(), expected)
            if values is None or not self._confirm('Retain selected microphone reference?',
                    'A separate bounded reference copy will be made. The saved take remains unchanged.', expected):
                return
            identity = selected['id']
            permission = self._permission(values)
            self._run('Retaining selected microphone reference',
                lambda stop: self.store.import_recording(identity, name=values['name'],
                    transcript=values['transcript'], consent=permission, cancelled=stop), expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def listen(self, event=None):
        try:
            expected, row = self._capture(), self._reference()
            progress = operation_progress_for(self.frame)
            if progress is None or progress.closed:
                raise ValueError('Open reference preview from the current desktop progress host.')
            def start():
                self._current(expected)
                quiet = progress.hold_audio()
                try:
                    started = self._run('Playing retained voice reference',
                        lambda stop: preview_reference(self.store, row['id'], cancelled=stop, quiet=quiet),
                        expected=expected, kind='voice-preview', rejected=quiet.close)
                    if not started:
                        quiet.close()
                except BaseException:
                    quiet.close()
                    raise
            self.media_request = progress.media_action(start, alive=self.session.current,
                failed=lambda error: self.report(_error_text(error)), timeout=5)
        except Exception as error:
            self.report(_error_text(error))

    def review_reference(self, event=None):
        try:
            expected, row = self._capture(), self._reference()
            def reviewed(result):
                current = self._capture()
                self.details.ChangeValue(json.dumps(result['record'], ensure_ascii=False, indent=2))
                if self._confirm('Approve this exact reference?',
                    'Confirm you listened to this exact reference, checked its transcript and current permission.\n'
                    'Recorded reference SHA-256: ' + result['admission']['sha256'] +
                    '\nThis acknowledgment is not independent speaker or legal verification.', current):
                    self._run('Recording reference review', lambda stop: self.store.review_reference(
                        row['id'], expected_sha256=result['admission']['sha256'],
                        acknowledged=True, cancelled=stop), expected=current)
            self._run('Verifying exact reference for review',
                lambda stop: self.store.reference_details(row['id'], cancelled=stop),
                expected=expected, done=reviewed)
        except Exception as error:
            self.report(_error_text(error))

    def _runtimes(self):
        return tuple(row for row in EngineProfileStore(self.store.library).snapshot().profiles
                     if row.engine == 'dordiai-voices' and row.enabled)

    def new_profile(self, event=None):
        try:
            expected, reference = self._capture(), self._reference()
            runtimes = self._runtimes()
            names = tuple(row.id + ' — ' + row.name for row in runtimes)
            if not names:
                raise VoiceInputRequired('WAITING_INPUT: register and enable an exact installed Dordiai runtime first.')
            values = self._form('Name a new prepared voice version', [
                ('runtime', 'Reviewed installed runtime', 'choice', names),
                ('identity', 'Stable voice identifier (lowercase letters, digits, hyphen)', 'text', ''),
                ('name', 'Voice display name', 'text', ''),
                ('version', 'Voice version', 'text', '1.0.0'),
                ('engine', 'Actual prepared reference backend', 'choice', ('holos', 'openvoice', 'omnivoice')),
                ('languages', 'Exact language IDs, comma separated', 'text', 'uk'),
                ('license', 'Prepared asset license', 'long', ''),
                ('permitted_use', 'Prepared voice permitted uses and limitations', 'long', ''),
                ('export_allowed', 'The recorded permission allows protected custom-profile export', 'check', False)
            ], expected)
            if values is None or not self._confirm('Create a pending voice version?',
                    'This records a pending version only. Genuine prepared assets are required before use.', expected):
                return
            runtime = runtimes[names.index(values['runtime'])].id
            arguments = {key: values[key] for key in ('identity', 'name', 'version', 'engine',
                                                     'license', 'permitted_use', 'export_allowed')}
            arguments.update(runtime_id=runtime, reference_id=reference['id'],
                languages=[item.strip() for item in values['languages'].split(',')])
            self._run('Creating pending voice version',
                lambda stop: self.store.create_profile(**arguments, cancelled=stop), expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def prepare(self, event=None):
        try:
            expected, row = self._capture(), self._profile()
            choice = self._form('Choose genuine preparation input', [
                ('kind', 'Input type', 'choice', ('Prepared assets', 'Plain custom package', 'Protected custom package')),
                ('optional', 'Include an optional second prepared embedding', 'check', False)], expected)
            if choice is None:
                return
            arguments, protected = {}, None
            if choice['kind'] != 'Prepared assets':
                package = self._file('Select exact custom voice package', expected)
                if package is None:
                    return
                fields = [('digest', 'Independently reviewed plaintext package SHA-256', 'text', '')]
                if choice['kind'] == 'Protected custom package':
                    fields.append(('password', 'Protected package passphrase', 'password', ''))
                values = self._form('Review selected package identity', fields, expected)
                if values is None:
                    return
                if choice['kind'] == 'Protected custom package':
                    protected = (package, values['password'], values['digest'])
                else:
                    arguments = dict(package=package, expected_package_sha256=values['digest'])
            else:
                assets = {}
                if row['engine'] != 'omnivoice':
                    role = 'holos_profile' if row['engine'] == 'holos' else 'target_embedding'
                    selected = self._file('Choose genuine prepared ' + role, expected, wildcard='NumPy data (*.npy)|*.npy')
                    if selected is None:
                        return
                    assets[role] = selected
                    if choice['optional']:
                        role = 'target_embedding' if row['engine'] == 'holos' else 'english_embedding'
                        selected = self._file('Choose genuine optional ' + role, expected, wildcard='NumPy data (*.npy)|*.npy')
                        if selected is None:
                            return
                        assets[role] = selected
                elif choice['optional']:
                    raise ValueError('OmniVoice uses the selected reference WAV and transcript, not a prepared embedding.')
                arguments = dict(prepared_assets=assets)
            if not self._confirm('Prepare this exact voice version?',
                row['name'] + ' ' + row['version'] + '\nOnly the reviewed installed package API will run. '
                'The version remains inactive until explicit review and activation.', expected):
                return
            if protected is not None:
                package, password, digest = protected
                operation = lambda stop: self.store.import_protected_profile(package, password,
                    row['id'], row['version'], expected_plaintext_sha256=digest, cancelled=stop)
            else:
                operation = lambda stop: self.store.prepare_profile(row['id'], row['version'],
                                                                     **arguments, cancelled=stop)
            self._run('Preparing genuine supplied voice assets', operation, expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def review_profile(self, event=None):
        try:
            expected, row = self._capture(), self._profile()
            runtime_id = None
            if row['state'] == 'dormant':
                runtimes = self._runtimes()
                names = tuple(item.id + ' — ' + item.name for item in runtimes)
                if not names:
                    raise VoiceInputRequired('WAITING_INPUT: register the exact restored runtime manifest first.')
                values = self._form('Review the restored runtime binding',
                    [('runtime', 'Current installed runtime with the identical manifest digest', 'choice', names)], expected)
                if values is None:
                    return
                runtime_id = runtimes[names.index(values['runtime'])].id
            def reviewed(result):
                current = self._capture()
                profile, receipt, _ = result
                self.details.ChangeValue(json.dumps(receipt, ensure_ascii=False, indent=2))
                if self._confirm('Approve this exact prepared version?',
                    profile['name'] + ' ' + profile['version'] + '\nReceipt: ' + profile['receipt_sha256'] +
                    '\nConfirm the assets, permission, runtime and language declarations. This does not certify acoustic quality.',
                    current):
                    self._run('Recording prepared voice review',
                        lambda stop: self.store.review_profile(row['id'], row['version'],
                            expected_receipt_sha256=profile['receipt_sha256'], acknowledged=True,
                            runtime_id=runtime_id, cancelled=stop), expected=current)
            self._run('Verifying prepared voice version',
                lambda stop: self.store.verify_profile(row['id'], row['version'],
                    restored_runtime_id=runtime_id, cancelled=stop), expected=expected, done=reviewed)
        except Exception as error:
            self.report(_error_text(error))

    def activate(self, event=None):
        try:
            expected, row = self._capture(), self._profile()
            if not self._confirm('Enable this reviewed voice version?',
                row['name'] + ' ' + row['version'] +
                '\nFuture speech requests will recheck this exact version and permission. Refresh the existing voice list after activation.',
                expected):
                return
            self._run('Activating reviewed voice version', lambda stop: self.store.activate(
                row['id'], row['version'], expected_receipt_sha256=row['receipt_sha256'],
                cancelled=stop), expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def _revoke(self, reference):
        expected = self._capture()
        row = self._reference() if reference else self._profile()
        values = self._form('Record revocation reason',
            [('reason', 'Reason and current permission decision', 'long', '')], expected)
        if values is None or not self._confirm('Revoke this exact permission?',
            'Fresh use and final publication will be refused. Running owners observe revocation at their bounded checks. '
            'Data is retained until you explicitly delete it.', expected):
            return
        if reference:
            operation = lambda stop: self.store.revoke_reference(row['id'], reason=values['reason'], cancelled=stop)
        else:
            operation = lambda stop: self.store.revoke(row['id'], row['version'], reason=values['reason'], cancelled=stop)
        self._run('Revoking recorded voice permission', operation, expected=expected)

    def revoke_reference(self, event=None):
        try:
            self._revoke(True)
        except Exception as error:
            self.report(_error_text(error))

    def revoke_profile(self, event=None):
        try:
            self._revoke(False)
        except Exception as error:
            self.report(_error_text(error))

    def _delete(self, reference):
        expected = self._capture()
        row = self._reference() if reference else self._profile()
        def inspected(inventory):
            current = self._capture()
            if not self._confirm('Delete the reviewed private data?',
                json.dumps(inventory, ensure_ascii=False, indent=2) +
                '\nOnly these private files will be removed after all owners settle. Originals, installed runtime and '
                'revocation tombstones are preserved.', current):
                return
            if reference:
                operation = lambda stop: self.store.delete_reference(row['id'], acknowledged=True,
                    expected_tree_sha256=inventory['tree_sha256'], cancelled=stop)
            else:
                operation = lambda stop: self.store.delete(row['id'], row['version'], acknowledged=True,
                    expected_tree_sha256=inventory['tree_sha256'], cancelled=stop)
            self._run('Deleting explicitly reviewed voice data', operation, expected=current)
        operation = (lambda stop: self.store.inspect_reference_deletion(row['id'], cancelled=stop)) if reference else (
            lambda stop: self.store.inspect_deletion(row['id'], row['version'], cancelled=stop))
        self._run('Inspecting exact private deletion inventory', operation, expected=expected, done=inspected)

    def delete_reference(self, event=None):
        try:
            self._delete(True)
        except Exception as error:
            self.report(_error_text(error))

    def delete_profile(self, event=None):
        try:
            self._delete(False)
        except Exception as error:
            self.report(_error_text(error))

    def export(self, event=None):
        try:
            expected = self._capture()
            values = self._form('Select protected export', [
                ('kind', 'Selected data', 'choice', ('Reference', 'Custom profile package')),
                ('password', 'Strong protected export passphrase', 'password', ''),
                ('repeat', 'Repeat protected export passphrase', 'password', '')], expected)
            if values is None:
                return
            if not values['password'] or values['password'] != values['repeat']:
                raise ValueError('Enter and repeat the same strong passphrase.')
            reference = values['kind'] == 'Reference'
            row = self._reference() if reference else self._profile()
            destination = self._file('Choose a new protected export filename', expected, save=True)
            if destination is None or not self._confirm('Export this permitted private data?',
                'Only explicitly permitted reference or custom-package data is encrypted. '
                'Model weights, runtime programs and local baseline voices are excluded. '
                'Save the returned plaintext digest separately for the recipient.', expected):
                return
            if reference:
                operation = lambda stop: self.store.export_reference(row['id'], destination,
                    values['password'], acknowledged=True, cancelled=stop)
            else:
                operation = lambda stop: self.store.export_profile(row['id'], row['version'], destination,
                    values['password'], acknowledged=True, cancelled=stop)
            self._run('Writing protected voice export', operation, expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def protected_import(self, event=None):
        try:
            expected = self._capture()
            source = self._file('Choose a protected reference transfer', expected)
            if source is None:
                return
            values = self._form('Import protected reference with new local permission',
                self._permission_fields(transcript=False) + [
                    ('digest', 'Independently saved plaintext reference archive SHA-256', 'text', ''),
                    ('password', 'Protected reference passphrase', 'password', '')], expected)
            if values is None or not self._confirm('Retain this protected reference?',
                'The imported permission is not adopted. The new local permission entered above applies; '
                'the reference still needs explicit preview/transcript review. Import profile packages through Prepare supplied assets.',
                expected):
                return
            permission = self._permission(values)
            self._run('Importing protected reference data',
                lambda stop: self.store.import_protected_reference(source, values['password'],
                    expected_plaintext_sha256=values['digest'], name=values['name'],
                    consent=permission, cancelled=stop), expected=expected)
        except Exception as error:
            self.report(_error_text(error))

    def stop(self, event=None):
        if self.media_request is not None:
            self.media_request.close()
            self.media_request = None
        self.session.stop()

    def close(self, event=None):
        if self.media_request is not None:
            self.media_request.close()
            self.media_request = None
        finished = self.session.request_close()
        if not finished and event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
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
            if self.media_request is not None:
                self.media_request.close()
            self.dialog.Destroy()


def show_voice_profiles(frame, *, parent=None):
    return VoiceProfilesDialog(frame, parent=parent).show()
