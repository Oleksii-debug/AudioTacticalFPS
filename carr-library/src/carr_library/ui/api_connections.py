"""Accessible profile management and individually reviewed provider tasks.

Opening settings never sends a request. The default remains LOCAL ONLY. A
native confirmation binds one task's exact text, profile and estimated budget.
"""
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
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
                         google_v3_parent, translation_request)
from ..provider_defaults import ProviderDefaults
from ..provider_capabilities import capability_manifest
from ..research.export_file import _filename, _destination, export_completion, write_export
from ..audio.jobs import publish_noreplace
from .studio_dialog_language import accessible_caption, dialog_translator
from .api_connection_labels import UK


TRANSLATION_CONNECTION_CHANGED = (
    'The selected translation connection changed or was removed. '
    'Reopen AI/API connections and select it again.')
TEST_TEXT = 'Connection test. Please return a short confirmation.'
TEST_MUSIC = 'A quiet, short instrumental tone.'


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


class ConnectionsController:
    def __init__(self, root, *, vault=None, transport=None):
        self.root = Path(root)
        self.store = ProfileStore(self.root / 'api-connections.json', vault)
        self.defaults = ProviderDefaults(self.root)
        self.transport = transport

    def run(self, profile, request, output, *, approved=False, estimate_micros=None,
            cancelled=lambda: False):
        if approved is not True:
            raise ProviderError('Review and approve the exact task before running it.')
        requested = Path(output).absolute()
        _filename(requested.name)
        output, parent_identity, previous = _destination(requested, self.root)
        if previous is not None:
            raise FileExistsError('Choose a new output file in a local folder.')
        approval = JobApproval(uuid.uuid4().hex, profile.fingerprint,
            (request.fingerprint(profile),), budget_micros=estimate_micros,
            mode='LOCAL_ONLY' if profile.local else 'APPROVED_REMOTE', allow_loopback=profile.local)
        ledger = BudgetLedger(self.root / 'api-operations.sqlite')
        gateway = ProviderGateway(ledger, vault=self.store.vault, transport=self.transport)
        operation = uuid.uuid4().hex
        # Prove basic output access before incurring a provider request.
        fd, temporary = tempfile.mkstemp(prefix='.provider-result-', dir=output.parent)
        completed, durable = False, False
        try:
            with os.fdopen(fd, 'wb') as stream:
                result = gateway.perform(profile, request, approval=approval, operation_id=operation,
                                         estimated_micros=estimate_micros, cancelled=cancelled)
                completed = True
                if request.capability == 'llm':
                    result = json.loads(result)['choices'][0]['message']['content'].encode('utf-8')
                elif request.capability == 'stt':
                    from ..provider_transcription import decode_transcription_response
                    result = decode_transcription_response(result).encode('utf-8')
                elif request.capability == 'ocr':
                    from ..provider_media import decode_ocr_response
                    result = decode_ocr_response(result)['text'].encode('utf-8')
                elif request.capability == 'voice_clone':
                    from ..provider_media import decode_voice_clone_response
                    result = json.dumps(decode_voice_clone_response(result), ensure_ascii=False,
                                        indent=2).encode('utf-8')
                elif request.capability == 'translation':
                    from ..providers import decode_translation_response
                    result = decode_translation_response(request, result, profile=profile)['text'].encode('utf-8')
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
                state = f'Recover the complete result from {temporary}' if durable else f'A partial result may remain at {temporary}'
                raise ProviderError(f'The provider completed but its output could not be saved. '
                    f'{state}. Operation {operation}; do not repeat the paid request.') from None
            try:
                os.unlink(temporary)
            except OSError as cleanup_error:
                # Preserve the gateway's uncertain-charge or cancellation
                # verdict when a temporary empty result cannot be removed.
                failure.add_note('Temporary provider result cleanup failed: ' +
                                 type(cleanup_error).__name__)
            raise
        return {'output': str(output), 'operation': operation,
                'estimated_micros': estimate_micros, 'billed_cost': 'unknown',
                'no_speech': request.capability == 'stt' and not result}


def show_api_connections(frame):
    import wx
    t = dialog_translator(frame, UK)
    scoped_library = frame.library
    controller = ConnectionsController(scoped_library.root)
    translation_handoff = None

    class Dialog(wx.Dialog):
        def __init__(self):
            super().__init__(frame, title=t('AI and API connections'), size=(800, 650))
            self.SetName(t('AI and API connections'))
            self.rows = []
            self.task_override = None
            self.default_problem = None
            self.layout = wx.BoxSizer(wx.VERTICAL)
            self.layout.Add(wx.StaticText(self, label=t('Default: LOCAL ONLY. Profiles do not enable automatic external requests.')), 0, wx.ALL, 8)
            self.layout.Add(wx.StaticText(self, label=t('Saved provider accounts')), 0, wx.ALL, 8)
            self.profiles = wx.ListBox(self)
            self.profiles.SetName(t('Saved provider accounts'))
            self.layout.Add(self.profiles, 1, wx.EXPAND | wx.ALL, 8)
            self.layout.Add(wx.StaticText(self, label=t('Connection status')), 0, wx.ALL, 8)
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
            self.status.SetName(t('Connection status'))
            self.layout.Add(self.status, 1, wx.EXPAND | wx.ALL, 8)
            buttons = wx.WrapSizer(wx.HORIZONTAL)
            for label, action in [('&Add profile', self.add), ('&Edit profile', self.edit),
                                  ('&Remove profile and key', self.remove), ('E&xport profiles', self.export),
                                  ('&Test connection', self.test),
                                  ('Set task &default', self.set_default),
                                  ('Use saved defa&ult', self.use_default),
                                  ('C&lear saved default', self.clear_default),
                                  ('Run a re&viewed task', self.run)]:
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
            self.profiles.Bind(wx.EVT_LISTBOX, self.select_override)
            self.refresh()

        def refresh(self, preferred_id=None, *, explicit=False):
            previous_index = self.profiles.GetSelection()
            if preferred_id is None and 0 <= previous_index < len(self.rows):
                preferred_id = self.rows[previous_index].id
            self.rows = list(controller.store.profiles())
            self.profiles.SetItems([t('{name}: {provider}, {model}, {scope}',
                name=p.name, provider=p.provider, model=p.model,
                scope=t('local service' if p.local else 'remote, approval required')) for p in self.rows])
            self.default_problem = None
            self.profiles.SetSelection(-1)
            if explicit:
                self.task_override = next((p for p in self.rows if p.id == preferred_id), None)
            try:
                if self.task_override is not None:
                    current = controller.defaults.resolve(self.task_override.capabilities[0],
                                                          override=self.task_override)
                    preferred_id = current.id
                else:
                    saved = controller.defaults.snapshot()
                    capability = saved['active_capability']
                    if capability in saved['defaults']:
                        preferred_id = controller.defaults.resolve(capability).id
            except Exception as exc:
                self.default_problem = str(exc)
            if self.rows and not self.default_problem:
                fallback = max(0, min(previous_index, len(self.rows) - 1))
                selection = next((index for index, profile in enumerate(self.rows)
                                  if profile.id == preferred_id), fallback)
                self.profiles.SetSelection(selection)
            self.describe()

        def selected(self):
            choice = self.profiles.GetSelection()
            if not 0 <= choice < len(self.rows):
                raise ValueError(self.default_problem or 'Select a saved provider profile.')
            return self.rows[choice]

        def select_override(self, event):
            self.task_override = self.selected()
            self.default_problem = None
            self.describe()

        def describe(self, event=None):
            if self.default_problem:
                self.status.ChangeValue(t(self.default_problem))
                return
            if not self.rows:
                self.status.ChangeValue(t('No profiles. Local voices and local music do not require API keys.'))
                return
            if not 0 <= self.profiles.GetSelection() < len(self.rows):
                self.status.ChangeValue(t('Select a saved provider profile.'))
                return
            p = self.selected()
            text = t('{name}\nEndpoint: {endpoint}\nModel: {model}\n'
                'Capabilities: {capabilities}\nCredential: {credential}\n'
                'No requests have been sent by opening this dialog.',
                name=p.name, endpoint=p.endpoint, model=p.model, capabilities=', '.join(p.capabilities),
                credential=t('stored in Windows vault' if p.credential_ref else 'not connected'))
            if self.task_override is not None:
                text += '\n' + t('Task override selected. Saved defaults are unchanged.')
            else:
                saved = controller.defaults.snapshot()
                matching = [cap for cap, reference in saved['defaults'].items()
                            if reference['profile_id'] == p.id and reference['profile_fingerprint'] == p.fingerprint]
                if matching:
                    text += '\n' + t('Saved default for: {capabilities}. Every task still needs approval.',
                                     capabilities=', '.join(matching))
            for capability in capability_manifest(p)['capabilities']:
                if capability.get('input_formats'):
                    maximum = capability.get('app_selected_audio_bytes', capability.get('app_selected_image_bytes'))
                    summary = t('Input formats: {formats}. Selected data limit: {bytes} bytes.',
                        formats=', '.join(name.upper() for name in capability['input_formats']), bytes=maximum)
                elif 'app_text_utf8_bytes' in capability:
                    summary = t('Text limit: {bytes} bytes in UTF-8.', bytes=capability['app_text_utf8_bytes'])
                else:
                    summary = t('Text limit: {characters} characters.',
                        characters=capability.get('app_text_characters', capability.get('app_prompt_characters')))
                if 'app_duration_seconds_max' in capability:
                    summary += ' ' + t('Duration: {minimum} to {maximum} seconds.',
                        minimum=capability['app_duration_seconds_min'], maximum=capability['app_duration_seconds_max'])
                text += '\n' + capability['capability'] + ': ' + summary
            text += '\n' + t('These are application limits; the selected model or account may have lower limits.')
            self.status.ChangeValue(text)

        def set_default(self, event):
            try:
                profile = self.selected()
                index = self.choose('Default task capability', list(profile.capabilities))
                if index is None:
                    return
                capability = profile.capabilities[index]
                controller.defaults.set_default(capability, profile)
                self.task_override = None
                self.refresh()
                self.status.SetValue(t('Default saved for {capability}: {name}. This grants no permission to send a request.',
                    capability=capability, name=profile.name) + (' ' + t(controller.defaults.warning) if controller.defaults.warning else ''))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def use_default(self, event):
            try:
                capabilities = list(controller.defaults.snapshot()['defaults'])
                if not capabilities:
                    raise ProviderError('No default connection is saved. Select a profile and set its task default.')
                index = self.choose('Default task capability', capabilities)
                if index is None:
                    return
                capability = capabilities[index]
                self.task_override = None
                # Only the visible task kind changes. A stale account reference
                # never falls back to another saved account.
                controller.defaults.remember_capability(capability)
                self.refresh()
                if self.default_problem:
                    raise ProviderError(self.default_problem)
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def clear_default(self, event):
            try:
                capabilities = list(controller.defaults.snapshot()['defaults'])
                if not capabilities:
                    raise ProviderError('No default connection is saved. Select a profile and set its task default.')
                index = self.choose('Default task capability', capabilities)
                if index is None:
                    return
                controller.defaults.clear_default(capabilities[index])
                self.task_override, self.default_problem = None, None
                self.profiles.SetSelection(-1)
                self.status.SetValue(t('Default cleared. Select a profile for the next task. No request was sent.')
                    + (' ' + t(controller.defaults.warning) if controller.defaults.warning else ''))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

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
                'Local or remote OpenAI-compatible speech recognition',
                'Local or remote OpenAI-compatible image text extraction'])
            if provider_index is None:
                return
            provider = ('openai-compatible', 'elevenlabs', *TRANSLATION_PROVIDERS,
                        LOCAL_TRANSLATION_PROVIDER, 'openai-compatible', 'openai-compatible')[provider_index]
            hymt3 = provider_index == 2 + len(TRANSLATION_PROVIDERS)
            openai_capability = {0: 'llm', 7: 'stt', 8: 'ocr'}.get(provider_index)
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
            else:
                prompts.extend([
                    ('endpoint', 'API base URL (loopback IP for local service)',
                     'http://127.0.0.1:8080/v1' if provider == 'openai-compatible' else 'https://api.elevenlabs.io/v1'),
                    ('model', 'Installed model ID or provider model ID', '')])
            unchanged_adapter = previous is not None and previous.provider == provider
            if unchanged_adapter and provider == 'openai-compatible':
                unchanged_adapter = previous.capabilities == (openai_capability,)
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
            if provider == 'openai-compatible':
                kind = self.choose('Network location', ['User-installed loopback service', 'Remote HTTPS provider; per-task approval required'])
                if kind is None:
                    return
                local, capabilities = kind == 0, (openai_capability,)
            elif provider in TRANSLATION_PROVIDERS:
                local, capabilities = provider in LOCAL_TRANSLATION_PROVIDERS, ('translation',)
            else:
                cap = self.choose('Capability for this profile and model', ['Speech synthesis', 'Music generation', 'Sound effects', 'Voice cloning with rights confirmation'])
                if cap is None:
                    return
                local, capabilities = False, (('tts', 'music', 'sound_effects', 'voice_clone')[cap],)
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
            self.refresh(profile.id, explicit=True)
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
                if self.task_override is not None and self.task_override.id == profile.id:
                    self.task_override = None
                self.refresh()
                self.status.SetValue(t('Profile removed.')
                                     + (' ' + controller.store.warning if controller.store.warning else '')
                                     + (' ' + t(self.default_problem) if self.default_problem else ''))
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

        def input_files(self, title, wildcard, *, multiple=False):
            style = wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | (wx.FD_MULTIPLE if multiple else 0)
            dialog = wx.FileDialog(self, t(title), wildcard=t(wildcard), style=style)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return None
                return tuple(Path(path) for path in (dialog.GetPaths() if multiple else [dialog.GetPath()]))
            finally:
                dialog.Destroy()

        def request_for(self, profile, capability, *, testing=False):
            """Snapshot exactly the data which the subsequent consent reviews."""
            prefix = (t('Connection test: this is a real provider operation and may incur a charge. '
                        'It is not a free credential-only check.') + '\n') if testing else ''
            if capability == 'stt':
                from ..provider_transcription import TranscriptionRequest
                files = self.input_files('Choose the exact audio to transcribe',
                    'Audio files (*.wav;*.mp3;*.flac;*.mp4;*.mpeg;*.mpga;*.m4a;*.ogg;*.webm)|*.wav;*.mp3;*.flac;*.mp4;*.mpeg;*.mpga;*.m4a;*.ogg;*.webm')
                if files is None:
                    return None
                request = TranscriptionRequest.from_path(files[0])
                details = t('Audio upload: {path}\nFormat: {format}; bytes: {size}\nSHA-256: {digest}\n'
                            'Only these selected audio bytes will be uploaded. An empty transcript can mean no speech.',
                            path=files[0], format=request.format, size=request.size_bytes, digest=request.audio_sha256)
                return request, prefix + details, 'transcript.txt'
            if capability == 'ocr':
                from ..provider_media import OcrRequest
                files = self.input_files('Choose the exact image for text extraction',
                    'PNG and JPEG images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg')
                if files is None:
                    return None
                request = OcrRequest.from_path(files[0])
                details = t('Image upload: {path}\nType: {format}; bytes: {size}\nSHA-256: {digest}\n'
                            'The result is unverified extracted text. Review it against the original image.',
                            path=files[0], format=request.media_type, size=request.size_bytes, digest=request.image_sha256)
                return request, prefix + details, 'extracted-text.txt'
            if capability == 'voice_clone':
                from ..provider_media import VoiceSample, VoiceCloneRequest
                name = self.prompt('Cloned voice name', 'Name to send to the provider for this cloned voice')
                if name is None:
                    return None
                files = self.input_files('Choose voice samples you have permission to clone',
                    'WAV and MP3 voice samples (*.wav;*.mp3)|*.wav;*.mp3', multiple=True)
                if files is None:
                    return None
                if not 1 <= len(files) <= 10:
                    raise ProviderError('Select 1 to 10 immutable WAV/MP3 voice samples.')
                samples = tuple(VoiceSample.from_path(path) for path in files)
                details = t('Create a cloned voice named: {name}\nSelected samples:', name=name)
                for path, sample in zip(files, samples):
                    details += '\n' + t('{path}; {size} bytes; SHA-256: {digest}',
                        path=path, size=sample.metadata['size_bytes'], digest=sample.metadata['sha256'])
                if wx.MessageBox(t('I have the rights to these recordings and the speaker has consented to this voice cloning. '
                    'This creates a voice with the provider; it may require further verification.\n{details}\nConfirm these rights?',
                    details=details), t('Confirm voice cloning rights'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return None
                request = VoiceCloneRequest(name, samples, rights_confirmed=True)
                details += '\n' + t('The saved result includes the voice ID and verification requirement. '
                    'No speech will be generated automatically.')
                return request, prefix + details, 'voice-clone.json'
            text = (TEST_MUSIC if capability in ('music', 'sound_effects') else TEST_TEXT) if testing else self.prompt(
                'Task data', 'Only this exact text will be sent to the selected service.', multiline=True)
            if text is None:
                return None
            details = t('Text length: {characters} characters. SHA-256: {digest}',
                        characters=len(text), digest=sha256(text.encode('utf-8')).hexdigest())
            if testing:
                details += '\n' + t('Exact synthetic test text: {text}', text=text)
            if capability == 'translation':
                request = translation_request(profile, text, 'en', 'uk')
                details += '\n' + t('Translate this English test text to Ukrainian.')
                return request, prefix + details, 'translation-test.txt'
            voice = self.prompt('Voice', 'Provider voice ID') if capability == 'tts' else None
            if capability == 'tts' and voice is None:
                return None
            duration = None
            if capability in ('music', 'sound_effects'):
                value = self.prompt('Duration', 'Duration in seconds for this request', '10')
                if value is None:
                    return None
                duration = int(value)
            request = ProviderRequest(capability, text, voice, duration)
            if voice is not None:
                details += '\n' + t('Provider voice ID: {voice}', voice=voice)
            if duration is not None:
                details += '\n' + t('Duration: {seconds} seconds', seconds=duration)
            return request, prefix + details, 'result.txt' if capability == 'llm' else 'result.mp3'

        def test(self, event):
            self.run(event, testing=True)

        def run(self, event, *, testing=False):
            nonlocal translation_handoff
            try:
                profile = self.selected()
                if profile.provider in TRANSLATION_PROVIDERS and not testing:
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
                            show_translation(frame, initial_profile=current)
                        except Exception as exc:
                            frame.report(t(str(exc)))
                    self.EndModal(wx.ID_OK)
                    # The modal loop drains pending wx events before returning.
                    # Queue the next dialog only after the outer finally has
                    # destroyed this one, never from that draining loop.
                    translation_handoff = open_translation
                    return
                index = self.choose('Task', list(profile.capabilities))
                if index is None:
                    return
                capability = profile.capabilities[index]
                if self.task_override is None and capability in controller.defaults.snapshot()['defaults']:
                    controller.defaults.remember_capability(capability)
                    self.refresh()
                    profile = self.selected()
                profile = controller.defaults.resolve(capability, override=profile)
                prepared = self.request_for(profile, capability, testing=testing)
                if prepared is None:
                    return
                request, details, filename = prepared
                value = self.prompt('Approved estimated cost', 'Enter your reviewed maximum estimate in USD. Provider billing can differ; unknown cost requires review.', '0' if profile.local else '')
                if value is None:
                    return
                estimate = parse_budget(value)
                dialog = wx.FileDialog(self, t('Choose a new result file'), defaultFile=filename, style=wx.FD_SAVE)
                try:
                    if dialog.ShowModal() != wx.ID_OK:
                        return
                    output = Path(dialog.GetPath())
                finally:
                    dialog.Destroy()
                notice = t('Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\n'
                    'Task: {capability}\n{details}\nEstimated cost approved: USD {value}.\n'
                    'Output: {output}\nOne request only. No automatic retry or fallback. '
                    'The provider may retain submitted data according to its terms. Send this exact task now?',
                    name=profile.name, endpoint=profile.endpoint, model=profile.model,
                    capability=capability, details=details, value=value, output=output)
                if wx.MessageBox(notice, t('Approve task data and estimated cost'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                self.EndModal(wx.ID_OK)
                def completed(result):
                    message = t('Provider output saved: {output}. '
                        'Recorded cost is an estimate; actual billing was not supplied by the provider.', output=result['output'])
                    if result.get('no_speech'):
                        message += ' ' + t('No speech was detected; the empty transcript was saved.')
                    if capability == 'ocr':
                        message += ' ' + t('Extracted text is unverified. Review it against the original image.')
                    if capability == 'voice_clone':
                        message += ' ' + t('Review the returned voice ID and verification requirement before using the voice.')
                    frame.report(message)
                frame.run_job(t('Running approved connection test' if testing else 'Running approved provider task'),
                    lambda: controller.run(profile, request, output,
                    approved=True, estimate_micros=estimate, cancelled=frame.cancel_event.is_set),
                    done=completed)
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

    dialog = Dialog()
    try:
        dialog.ShowModal()
    finally:
        dialog.Destroy()
    if translation_handoff is not None:
        wx.CallAfter(translation_handoff)


def install_api_connection_actions(frame):
    import wx
    menu = wx.Menu()
    item = menu.Append(wx.ID_ANY, 'AI and API &connections...')
    frame.Bind(wx.EVT_MENU, lambda event: show_api_connections(frame), item)
    frame.menu_bar.Append(menu, 'S&ettings')
