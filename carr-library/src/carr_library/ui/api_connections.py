"""Accessible profile management and individually reviewed provider tasks.

Opening settings never sends a request. The default remains LOCAL ONLY. A
native confirmation binds one task's exact text, profile and estimated budget.
"""
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import tempfile
import uuid

from ..providers import (BudgetLedger, JobApproval, ProfileStore, ProviderGateway,
                         ProviderProfile, ProviderRequest, ProviderError,
                         GOOGLE_TRANSLATION_ENDPOINT, GOOGLE_TRANSLATION_PROVIDERS,
                         TRANSLATION_PROVIDERS, LOCAL_TRANSLATION_PROVIDER,
                         LOCAL_TRANSLATION_PROVIDERS, QWEN_TRANSLATION_PROVIDER,
                         google_v3_parent)
from ..research.export_file import _filename, _destination, export_completion, write_export
from ..audio.jobs import publish_noreplace
from .studio_dialog_language import accessible_caption, dialog_translator
from .api_connection_labels import UK
from ..provider_preferences import ProviderPreferences, validate_mode
from .provider_preferences import (UK as PREFERENCE_UK, CAPABILITY_LABELS, mode_choices, selected_mode,
                                   default_mode_index, show_provider_preferences, show_capability_details)


TRANSLATION_CONNECTION_CHANGED = (
    'The selected translation connection changed or was removed. '
    'Reopen AI/API connections and select it again.')


def parse_budget(text):
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError('Enter a nonnegative decimal amount in USD.') from None
    message = 'Enter a USD amount from 0 to 10000 with at most six decimal places.'
    if not amount.is_finite() or amount < 0 or amount > 10000:
        raise ValueError(message)
    if amount.is_zero():
        return 0
    # Decimal multiplication uses the ambient context: rounding or underflow
    # can silently admit fractional micros or change a reviewed budget.
    # Check the exact coefficient first, before any arithmetic or large power.
    _, digits, exponent = amount.as_tuple()
    scale = exponent + 6
    if scale < 0:
        excess = -scale
        if excess >= len(digits) or any(digits[-excess:]):
            raise ValueError(message)
        digits, scale = digits[:-excess], 0
    micros = 0
    for digit in digits:
        micros = micros * 10 + digit
    return micros * 10 ** scale


class ProviderOutputSaveError(ProviderError):
    """Keep a completed request's recovery identity separate from its caption."""
    def __init__(self, recovery_path, operation, *, durable):
        self.recovery_path = str(recovery_path)
        self.operation = operation
        self.durable = durable
        state = (f'Recover the complete result from {self.recovery_path}' if durable else
                 f'A partial result may remain at {self.recovery_path}')
        super().__init__('The provider completed but its output could not be saved. '
                         f'{state}. Operation {operation}; do not repeat the paid request.')


class ConnectionsController:
    def __init__(self, root, *, vault=None, transport=None):
        self.root = Path(root)
        self.store = ProfileStore(self.root / 'api-connections.json', vault)
        self.transport = transport

    def run(self, profile, request, output, *, approved=False, estimate_micros=None,
            cancelled=lambda: False, mode='LOCAL_ONLY'):
        if approved is not True:
            raise ProviderError('Review and approve the exact task before running it.')
        validate_mode(profile, mode)
        requested = Path(output).absolute()
        _filename(requested.name)
        output, parent_identity, previous = _destination(requested, self.root)
        if previous is not None:
            raise FileExistsError('Choose a new output file in a local folder.')
        approval = JobApproval(uuid.uuid4().hex, profile.fingerprint,
            (request.fingerprint(profile),), budget_micros=estimate_micros,
            mode=mode, allow_loopback=profile.local)
        ledger = BudgetLedger(self.root / 'api-operations.sqlite')
        gateway = ProviderGateway(ledger, vault=self.store.vault, transport=self.transport)
        operation = uuid.uuid4().hex
        # Prove basic output access before incurring a provider request.
        fd, temporary = tempfile.mkstemp(prefix='.provider-result-', dir=output.parent)
        completed, durable, audio_result = False, False, None
        try:
            with os.fdopen(fd, 'wb') as stream:
                result = gateway.perform(profile, request, approval=approval, operation_id=operation,
                                         estimated_micros=estimate_micros, cancelled=cancelled)
                completed = True
                if request.capability == 'llm':
                    result = json.loads(result)['choices'][0]['message']['content'].encode('utf-8')
                elif request.capability in ('voice_cloning', 'transcription'):
                    from ..provider_audio import decode_audio_response
                    audio_result = decode_audio_response(request, result)
                stream.write(result)
                stream.flush()
                os.fsync(stream.fileno())
                durable = True
            checked, parent_now, current = _destination(requested, self.root)
            if checked != output or parent_now != parent_identity or current is not None:
                raise ValueError('The selected output destination changed while the request was running.')
            published = Path(temporary).stat()
            try:
                publish_noreplace(temporary, output)
            except OSError:
                # A directory flush can fail after the result has already
                # moved. Keep the recovery message tied to the actual file.
                if not Path(temporary).exists() and output.exists() and os.path.samestat(output.stat(), published):
                    temporary = str(output)
                raise
        except Exception as failure:
            if completed:
                raise ProviderOutputSaveError(temporary, operation, durable=durable) from None
            try:
                os.unlink(temporary)
            except OSError as cleanup_error:
                # Preserve the gateway's uncertain-charge or cancellation
                # verdict when a temporary empty result cannot be removed.
                failure.add_note('Temporary provider result cleanup failed: ' +
                                 type(cleanup_error).__name__)
            raise
        receipt = {'output': str(output), 'operation': operation,
                   'estimated_micros': estimate_micros, 'billed_cost': 'unknown', 'mode': mode}
        if audio_result is not None:
            receipt['audio_result'] = audio_result
        return receipt


def show_api_connections(frame):
    import wx
    t = dialog_translator(frame, {**UK, **PREFERENCE_UK})
    scoped_library = frame.library
    controller = ConnectionsController(scoped_library.root)
    translation_handoff = None

    class Dialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=t('AI and API connections'), size=(800, 650))
            self.SetName(t('AI and API connections'))
            self.rows = []
            self.layout = wx.BoxSizer(wx.VERTICAL)
            self.layout.Add(wx.StaticText(self, label=t('Profiles do not approve requests. Choose and review the mode for each task.')), 0, wx.ALL, 8)
            self.layout.Add(wx.StaticText(self, label=t('Saved provider accounts')), 0, wx.ALL, 8)
            self.profiles = wx.ListBox(self)
            self.profiles.SetName(t('Saved provider accounts'))
            self.layout.Add(self.profiles, 1, wx.EXPAND | wx.ALL, 8)
            self.layout.Add(wx.StaticText(self, label=t('Task mode')), 0, wx.ALL, 4)
            self.task_mode = wx.Choice(self, choices=mode_choices(t))
            self.task_mode.SetName(t('Task mode'))
            self.task_mode.SetSelection(default_mode_index(controller.root))
            self.layout.Add(self.task_mode, 0, wx.EXPAND | wx.ALL, 4)
            self.layout.Add(wx.StaticText(self, label=t('Connection status')), 0, wx.ALL, 8)
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName(t('Connection status'))
            self.layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 8)
            buttons = wx.WrapSizer(wx.HORIZONTAL)
            for label, action in [('&Add profile', self.add), ('&Edit profile', self.edit),
                                  ('&Remove profile and key', self.remove), ('E&xport profiles', self.export),
                                  ('&Import profiles', self.import_profiles),
                                  ('Capability &defaults', self.defaults), ('Capability de&tails', self.capabilities),
                                  ('Run a default ta&sk', self.run_default), ('Run a re&viewed task', self.run)]:
                caption = t(label)
                button = wx.Button(self, label=caption)
                button.SetName(accessible_caption(caption))
                button.Bind(wx.EVT_BUTTON, action)
                buttons.Add(button, 0, wx.ALL, 4)
            self.layout.Add(buttons, 0, wx.EXPAND)
            self.layout.Add(self.CreateButtonSizer(wx.CLOSE), 0, wx.ALL, 8)
            close = self.FindWindow(wx.ID_CLOSE)
            if close is not None:
                close.SetLabel(t('Cl&ose'))
                close.SetName(accessible_caption(t('Cl&ose')))
            self.SetEscapeId(wx.ID_CLOSE)
            self.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)
            self.SetSizer(self.layout)
            self.profiles.Bind(wx.EVT_LISTBOX, self.describe)
            self.refresh()

        def refresh(self, preferred_id=None):
            previous_index = self.profiles.GetSelection()
            if preferred_id is None and 0 <= previous_index < len(self.rows):
                preferred_id = self.rows[previous_index].id
            self.rows = list(controller.store.profiles())
            self.profiles.SetItems([t('{name}: {provider}, {model}, {scope}',
                name=p.name, provider=p.provider, model=p.model,
                scope=t('local service' if p.local else 'remote, approval required')) for p in self.rows])
            if self.rows:
                fallback = max(0, min(previous_index, len(self.rows) - 1))
                selection = next((index for index, profile in enumerate(self.rows)
                                  if profile.id == preferred_id), fallback)
                self.profiles.SetSelection(selection)
            self.describe()

        def selected(self):
            choice = self.profiles.GetSelection()
            if not 0 <= choice < len(self.rows):
                raise ValueError('Select a saved provider profile.')
            return self.rows[choice]

        def defaults(self, event):
            try:
                result = show_provider_preferences(frame, parent=self, root=controller.root)
                if result['saved']:
                    self.task_mode.SetSelection(default_mode_index(controller.root))
                    self.status.ChangeValue(t(result['warning'] or 'Provider defaults saved. No task or data transfer was approved.'))
                    self.status.SetFocus()
            except Exception as exc:
                self.status.ChangeValue(t(str(exc)))
                self.status.SetFocus()

        def capabilities(self, event):
            try:
                show_capability_details(frame, self.selected(), parent=self)
            except Exception as exc:
                self.status.ChangeValue(t(str(exc)))
                self.status.SetFocus()

        def run_default(self, event):
            try:
                preferences = ProviderPreferences(controller.root)
                choices = tuple(preferences.effective()['defaults'])
                if not choices:
                    raise ProviderError('Choose a task with a saved default account.')
                index = self.choose('Task', [CAPABILITY_LABELS[capability] for capability in choices])
                if index is None:
                    return
                capability = choices[index]
                profile, mode = preferences.selection(capability, mode=selected_mode(self.task_mode))
                self.refresh(preferred_id=profile.id)
                self.run(event, task_capability=capability)
            except Exception as exc:
                self.status.ChangeValue(t(str(exc)))
                self.status.SetFocus()

        def describe(self, event=None):
            if not self.rows:
                self.status.ChangeValue(t('No profiles. Local voices and local music do not require API keys.'))
                return
            p = self.selected()
            self.status.ChangeValue(t('{name}\nEndpoint: {endpoint}\nModel: {model}\n'
                'Capabilities: {capabilities}\nCredential: {credential}\n'
                'No requests have been sent by opening this dialog.',
                name=p.name, endpoint=p.endpoint, model=p.model, capabilities=', '.join(t(value) for value in p.capabilities),
                credential=t('stored in Windows vault' if p.credential_ref else 'not connected')))

        def prompt(self, title, label, value='', *, password=False, multiline=False):
            style = wx.OK | wx.CANCEL | (wx.TE_PASSWORD if password else 0) | (wx.TE_MULTILINE if multiline else 0)
            dialog = wx.TextEntryDialog(self, t(label), t(title), value, style=style)
            try:
                return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()

        def choose(self, title, items):
            dialog = wx.SingleChoiceDialog(self, t(title), t(title), [t(item) for item in items])
            try:
                return dialog.GetSelection() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()

        def configure(self, previous=None):
            provider_index = self.choose('Provider adapter', [
                'Local or remote OpenAI-compatible text model',
                'ElevenLabs speech, music and sound effects',
                'Google Cloud Translation Basic v2 (NMT)',
                'Google Cloud Translation Advanced v3 (NMT; IAM/ADC OAuth)',
                'Local LibreTranslate service (explicit loopback; no credentials)',
                'Local Qwen 2.5 translation (English/Ukrainian; reviewed runtime)',
                'Local English/Ukrainian translator (Hy-MT3)',
                'OpenAI-compatible speech recognition (reviewed audio upload)',
                'ElevenLabs voice cloning (authorized recordings)'])
            if provider_index is None:
                return
            provider = ('openai-compatible', 'elevenlabs', *TRANSLATION_PROVIDERS,
                        LOCAL_TRANSLATION_PROVIDER, 'openai-compatible', 'elevenlabs')[provider_index]
            hymt3 = provider_index == 2 + len(TRANSLATION_PROVIDERS)
            transcription = provider_index == 3 + len(TRANSLATION_PROVIDERS)
            cloning = provider_index == 4 + len(TRANSLATION_PROVIDERS)
            fields = {}
            prompts = [('name', 'Friendly account name',
                        t('Local English/Ukrainian translator (Hy-MT3)') if hymt3 else '')]
            if provider == 'google-translation-v2':
                # This adapter never accepts an arbitrary host, model or API key URL.
                fields.update(endpoint=GOOGLE_TRANSLATION_ENDPOINT, model='nmt')
            elif provider == 'google-translation-v3':
                parent = (google_v3_parent(previous.endpoint).split('/')
                          if previous is not None and previous.provider == provider else None)
                project = self.prompt('Advanced v3 project', 'Google Cloud numeric project number', parent[1] if parent else '')
                if project is None:
                    return
                location = self.prompt('Advanced v3 location',
                    'Model location: global, or the same region as your existing glossary (for example us-central1)',
                    parent[3] if parent else 'global')
                if location is None:
                    return
                fields.update(endpoint='https://translation.googleapis.com/v3/projects/' + project.strip()
                              + '/locations/' + location.strip(), model='general/nmt')
                google_v3_parent(fields['endpoint'])
            elif provider == QWEN_TRANSLATION_PROVIDER:
                from ..assistant.translation_qwen import MODEL
                fields['model'] = MODEL
                prompts.append(('endpoint', 'Selected llama.cpp b6000 origin; explicit loopback IP and port',
                                'http://127.0.0.1:18089'))
            elif provider == LOCAL_TRANSLATION_PROVIDER:
                if hymt3:
                    from ..providers import HYMT_CONTEXT_MODEL
                    fields['model'] = HYMT_CONTEXT_MODEL
                    prompts.append(('endpoint', 'Address shown by your local translator',
                                    'http://127.0.0.1:18090'))
                else:
                    prompts.extend([
                        ('endpoint', 'Selected local translator origin; loopback IP and port', 'http://127.0.0.1:5000'),
                        ('model', 'Your reviewed local runtime label; the API does not attest model files', '')])
            elif cloning:
                fields.update(model='instant-voice-cloning', endpoint='https://api.elevenlabs.io/v1')
            else:
                prompts.extend([
                    ('endpoint', 'API base URL (loopback IP for local service)',
                     'https://api.openai.com/v1' if transcription else
                     'http://127.0.0.1:8080/v1' if provider_index == 0 else 'https://api.elevenlabs.io/v1'),
                    ('model', 'Installed model ID or provider model ID', 'whisper-1' if transcription else '')])
            unchanged_adapter = previous is not None and previous.provider == provider
            if unchanged_adapter and provider == 'openai-compatible':
                unchanged_adapter = (previous.capabilities == ('transcription',)) == transcription
            if unchanged_adapter and provider == 'elevenlabs':
                unchanged_adapter = (previous.capabilities == ('voice_cloning',)) == cloning
            if unchanged_adapter and provider == LOCAL_TRANSLATION_PROVIDER:
                # The generic and Hy-MT3 choices share a provider ID but not
                # their default endpoint or model. Retain the old values only
                # when the selected local runtime is unchanged.
                from ..providers import HYMT_CONTEXT_MODEL
                unchanged_adapter = (previous.model == HYMT_CONTEXT_MODEL) == hymt3
            for key, label, default in prompts:
                value = self.prompt('Connection profile', label,
                    getattr(previous, key, default) if unchanged_adapter or key == 'name' else default)
                if value is None:
                    return
                fields[key] = value.strip()
            if provider_index == 0 or transcription:
                kind = self.choose('Network location', ['User-installed loopback service', 'Remote HTTPS provider; per-task approval required'])
                if kind is None:
                    return
                local, capabilities = kind == 0, ('transcription',) if transcription else ('llm',)
            elif cloning:
                local, capabilities = False, ('voice_cloning',)
            elif provider in TRANSLATION_PROVIDERS:
                local, capabilities = provider in LOCAL_TRANSLATION_PROVIDERS, ('translation',)
            else:
                cap = self.choose('Capability for this profile and model', ['Speech synthesis', 'Music generation', 'Sound effects'])
                if cap is None:
                    return
                local, capabilities = False, (('tts', 'music', 'sound_effects')[cap],)
            advanced = provider == 'google-translation-v3'
            key = '' if provider in LOCAL_TRANSLATION_PROVIDERS else self.prompt('OAuth access token' if advanced else 'API key',
                ('IAM/ADC OAuth access token (masked), not an API key or JSON file. '
                 'Leave blank only to keep an unchanged profile credential.' if advanced else
                 'API key (masked). Leave blank for local access or to keep an unchanged profile key.'),
                password=True)
            if key is None:
                return
            try:
                profile = ProviderProfile(previous.id if previous else uuid.uuid4().hex,
                    provider=provider, capabilities=capabilities, local=local,
                    credential_ref=(previous.credential_ref if previous and (not key or advanced)
                                    and provider not in LOCAL_TRANSLATION_PROVIDERS else None), **fields)
                if advanced and key:
                    expires = self.prompt('OAuth token expiry',
                        'Actual expiry with UTC offset, for example 2026-11-27T15:30:00Z. '
                        'This app does not discover ADC files, run gcloud or refresh tokens.')
                    if expires is None:
                        return
                    renewal = False
                    if previous is not None and previous.credential_ref and previous.fingerprint == profile.fingerprint:
                        decision = self.choose('OAuth credential update', [
                            'Replace credential; require fresh approval for saved jobs',
                            'I confirm this renews the same account; preserve exact existing approvals'])
                        if decision is None:
                            return
                        renewal = decision == 1
                    controller.store.save_google_token(profile, key, expires, renew_same_account=renewal)
                else:
                    controller.store.save(profile, secret=key or None)
            finally:
                key = ''
            self.refresh(profile.id)
            self.status.SetValue(t('Profile saved. No credential test or generation request was sent.')
                                 + (' ' + controller.store.warning if controller.store.warning else ''))
            self.status.SetFocus()

        def add(self, event):
            try:
                self.configure()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def edit(self, event):
            try:
                self.configure(self.selected())
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def remove(self, event):
            try:
                profile = self.selected()
                if wx.MessageBox(t('Remove {name} and its saved API key?', name=profile.name), t('Remove connection'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                controller.store.remove(profile.id)
                self.refresh()
                self.status.SetValue(t('Profile removed.')
                                     + (' ' + controller.store.warning if controller.store.warning else ''))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def export(self, event):
            dialog = wx.FileDialog(self, t('Export profiles without API keys'), wildcard=t('JSON files (*.json)|*.json'), style=wx.FD_SAVE)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                path = dialog.GetPath()
            finally:
                dialog.Destroy()
            try:
                content = json.dumps(controller.store.export_profiles(), ensure_ascii=False, indent=2)
                receipt = write_export(path, content, private_root=controller.root, require_absent=True)
                self.status.SetValue(export_completion(t('Profiles exported without keys or credential references. Reconnect on the destination computer.'), receipt))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def import_profiles(self, event):
            dialog = wx.FileDialog(self, t('Import profiles without API keys'),
                wildcard=t('JSON files (*.json)|*.json'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                path = Path(dialog.GetPath())
            finally:
                dialog.Destroy()
            try:
                reviewed = controller.store.preview_import(path)
                profiles = '\n\n'.join(t('{name}\nEndpoint: {endpoint}\nModel: {model}\n'
                    'Capabilities: {capabilities}\nLocation: {scope}',
                    name=p.name, endpoint=p.endpoint, model=p.model,
                    capabilities=', '.join(p.capabilities),
                    scope=t('local service' if p.local else 'remote, approval required'))
                    for p in reviewed)
                notice = t('Add {count} connection profiles?\n\n{profiles}\n\n'
                    'Existing profiles will be kept. Keys and task approvals are not imported. '
                    'Reconnect external accounts before use. Every task still needs separate approval.',
                    count=len(reviewed), profiles=profiles)
                if wx.MessageBox(notice, t('Review imported connection profiles'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                imported = controller.store.import_profiles(reviewed, approved=True)
                self.refresh()
                self.status.SetValue(t('Imported {count} profiles. No requests were sent. '
                    'Reconnect external accounts and review each task before running it.', count=len(imported))
                    + (' ' + t(controller.store.warning) if controller.store.warning else ''))
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
            self.status.SetFocus()

        def run(self, event, *, task_capability=None):
            nonlocal translation_handoff
            try:
                profile = self.selected()
                mode = selected_mode(self.task_mode)
                if profile.provider in TRANSLATION_PROVIDERS:
                    from .translation_dialog import show_translation
                    def open_translation():
                        # Keep only the original library and immutable profile;
                        # a changed account must never fall back to the first row.
                        if not frame or getattr(frame, '_closing', False):
                            return
                        try:
                            if (frame.library is not scoped_library
                                    or Path(frame.library.root).absolute() != controller.root.absolute()):
                                raise ProviderError('The selected library changed. Reopen translation before reviewing a request.')
                            current = next((item for item in controller.store.profiles()
                                            if item.id == profile.id), None)
                            if current is None or current.fingerprint != profile.fingerprint:
                                raise ProviderError(TRANSLATION_CONNECTION_CHANGED)
                            show_translation(frame, initial_profile=current, initial_mode=mode)
                        except Exception as exc:
                            frame.report(t(str(exc)))
                    self.EndModal(wx.ID_OK)
                    # The modal loop and native retirement may both defer.
                    # The outer owner queues the exact-mode handoff only after
                    # its own top-level destroy event.
                    translation_handoff = open_translation
                    return
                validate_mode(profile, mode)
                if task_capability is None:
                    index = self.choose('Task', list(profile.capabilities))
                    if index is None:
                        return
                    capability = profile.capabilities[index]
                else:
                    capability = task_capability
                    if capability not in profile.capabilities:
                        raise ProviderError('Choose an explicit saved account for this task capability.')
                if capability in ('voice_cloning', 'transcription'):
                    from .provider_audio_tasks import run_audio_provider_task
                    run_audio_provider_task(frame, self, controller, profile, capability,
                        prompt=self.prompt, translate=t, parse_budget=parse_budget, mode=mode)
                    return
                text = self.prompt('Task data', 'Only this exact text will be sent to the selected service.', multiline=True)
                if text is None:
                    return
                voice = self.prompt('Voice', 'Provider voice ID') if capability == 'tts' else None
                if capability == 'tts' and voice is None:
                    return
                duration = None
                if capability in ('music', 'sound_effects'):
                    value = self.prompt('Duration', 'Duration in seconds for this request', '10')
                    if value is None:
                        return
                    duration = int(value)
                request = ProviderRequest(capability, text, voice, duration)
                value = self.prompt('Approved estimated cost', 'Enter your reviewed maximum estimate in USD. Provider billing can differ; unknown cost requires review.', '0' if profile.local else '')
                if value is None:
                    return
                estimate = parse_budget(value)
                dialog = wx.FileDialog(self, t('Choose a new result file'), defaultFile='result.txt' if capability == 'llm' else 'result.mp3', style=wx.FD_SAVE)
                try:
                    if dialog.ShowModal() != wx.ID_OK:
                        return
                    output = Path(dialog.GetPath())
                finally:
                    dialog.Destroy()
                notice = t('Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\n'
                    'Task: {capability}\nText length: {characters} characters.\nEstimated cost approved: USD {value}.\n'
                    'Output: {output}\nOne request only. No automatic retry or fallback. '
                    'The provider may retain submitted text according to its terms. Send this exact task now?',
                    name=profile.name, endpoint=profile.endpoint, model=profile.model,
                    capability=capability, characters=len(text), value=value, output=output)
                notice = t('Task mode: {mode}', mode=mode) + '\n' + notice
                if wx.MessageBox(notice, t('Approve task data and estimated cost'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                self.EndModal(wx.ID_OK)
                frame.run_job(t('Running approved provider task'), lambda: controller.run(profile, request, output,
                    approved=True, estimate_micros=estimate, cancelled=frame.cancel_event.is_set, mode=mode),
                    done=lambda result: frame.report(t('Provider output saved: {output}. '
                        'Recorded cost is an estimate; actual billing was not supplied by the provider.',
                        output=result['output'])))
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

    dialog = Dialog()
    # Destruction can expose a different base-class wx wrapper; the framework
    # window ID captured while it is live remains the same throughout it.
    dialog_id = dialog.GetId()
    def after_settings_destroyed(event):
        nonlocal translation_handoff
        if event.GetId() == dialog_id and translation_handoff is not None:
            callback, translation_handoff = translation_handoff, None
            # Run after this owner's destructor returns. Child destroy events
            # cannot release the handoff, and it can only be scheduled once.
            wx.CallAfter(callback)
        event.Skip()
    try:
        dialog.ShowModal()
        if translation_handoff is not None:
            dialog.Bind(wx.EVT_WINDOW_DESTROY, after_settings_destroyed, id=dialog_id)
    finally:
        dialog.Destroy()


def install_api_connection_actions(frame):
    import wx
    menu = wx.Menu()
    item = menu.Append(wx.ID_ANY, 'AI and API &connections...')
    frame.Bind(wx.EVT_MENU, lambda event: show_api_connections(frame), item)
    frame.menu_bar.Append(menu, 'S&ettings')
