"""Accessible profile management and individually reviewed provider tasks.

Opening settings never sends a request. The default remains LOCAL ONLY. A
native confirmation binds one task's exact text, profile and estimated budget.
"""
from dataclasses import asdict, replace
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
from ..provider_preferences import (MODES, ProfileChoice, ProviderPreferenceStore, TaskPolicy)
from ..provider_capabilities import profile_capabilities
from .studio_dialog_language import accessible_caption, dialog_translator
from .api_connection_labels import UK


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


class ProviderHistorySaveError(ProviderError):
    """The selected result exists; only private history publication needs attention."""
    def __init__(self, output, operation, recovery_path=None):
        self.output, self.operation = str(output), operation
        self.recovery_path = str(recovery_path) if recovery_path else None
        super().__init__(provider_history_notice(self))


def provider_history_notice(error, translate=None):
    t = translate or (lambda key, **values: key.format(**values))
    notice = t('The provider result was saved to {output}, but its private history could not be completed. '
               'Operation {operation}. Do not repeat the paid request.', output=error.output, operation=error.operation)
    if error.recovery_path:
        notice += '\n' + t('Verified raw recovery copy: {path}', path=error.recovery_path)
    return notice


class ConnectionsController:
    def __init__(self, root, *, vault=None, transport=None):
        self.root = Path(root)
        self.store = ProfileStore(self.root / 'api-connections.json', vault)
        self.transport = transport
        self.preferences = ProviderPreferenceStore(self.root, self.store)

    def run(self, profile, request, output, *, approved=False, estimate_micros=None,
            cancelled=lambda: False, task_policy=None):
        if approved is not True:
            raise ProviderError('Review and approve the exact task before running it.')
        requested = Path(output).absolute()
        _filename(requested.name)
        output, parent_identity, previous = _destination(requested, self.root)
        if previous is not None:
            raise FileExistsError('Choose a new output file in a local folder.')
        if task_policy is not None and type(task_policy) is not TaskPolicy:
            raise ProviderError('Review the provider task policy before running it.')
        approval = (task_policy.approval(self.preferences, profile, request,
                    job_id=uuid.uuid4().hex, budget_micros=estimate_micros)
                    if task_policy is not None else
                    JobApproval(uuid.uuid4().hex, profile.fingerprint,
                        (request.fingerprint(profile),), budget_micros=estimate_micros,
                        mode='LOCAL_ONLY', allow_loopback=profile.local))
        ledger = BudgetLedger(self.root / 'api-operations.sqlite')
        gateway = ProviderGateway(ledger, vault=self.store.vault, transport=self.transport)
        from ..provider_history import ProviderHistory
        history = ProviderHistory(self.root, ledger=ledger)
        operation = uuid.uuid4().hex
        def reviewed_cancelled():
            stopped = cancelled()
            if task_policy is not None:
                # The existing transport asks again before dispatch and while
                # uploading. A changed policy must also stop those boundaries.
                task_policy.check(self.preferences, profile)
            return stopped
        # Prove basic output access before incurring a provider request.
        fd, temporary = tempfile.mkstemp(prefix='.provider-result-', dir=output.parent)
        completed, durable, audio_result, ocr_result = False, False, None, None
        try:
            with os.fdopen(fd, 'wb') as stream:
                if task_policy is not None:
                    self.preferences.record_review(task_policy, profile, request, approval, operation)
                response = history.perform(gateway, profile, request, approval=approval, operation_id=operation,
                                           estimated_micros=estimate_micros, output=output,
                                           cancelled=reviewed_cancelled)
                result = response.raw
                completed = True
                if request.capability == 'llm':
                    result = json.loads(result)['choices'][0]['message']['content'].encode('utf-8')
                elif request.capability in ('voice_cloning', 'transcription'):
                    from ..provider_audio import decode_audio_response
                    audio_result = decode_audio_response(request, result)
                elif request.capability == 'ocr':
                    from ..provider_ocr import decode_ocr_response
                    ocr_result = decode_ocr_response(result)
                    result = ocr_result['text'].encode('utf-8')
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
                raise ProviderOutputSaveError(temporary, operation, durable=durable) from None
            try:
                os.unlink(temporary)
            except OSError as cleanup_error:
                # Preserve the gateway's uncertain-charge or cancellation
                # verdict when a temporary empty result cannot be removed.
                failure.add_note('Temporary provider result cleanup failed: ' +
                                 type(cleanup_error).__name__)
            raise
        # A completed paid response is retained before decoding/publication.
        # A private-history failure must not discard the independently saved result.
        if response.retention_warning:
            raise ProviderHistorySaveError(output, operation, response.recovery_path)
        try:
            history.mark_published(operation, output)
        except Exception:
            raise ProviderHistorySaveError(output, operation) from None
        receipt = {'output': str(output), 'operation': operation,
                   'estimated_micros': estimate_micros, 'billed_cost': 'unknown',
                   'job_id': approval.job_id, 'mode': approval.mode}
        if audio_result is not None:
            receipt['audio_result'] = audio_result
        if ocr_result is not None:
            receipt['ocr_result'] = ocr_result
        return receipt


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
            self.translate = t
            active = getattr(frame, 'active', None)
            self.workspace = active[0] if isinstance(active, tuple) and active else None
            self.preference_project = self.workspace or 'library'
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
                                  ('&Import profiles', self.import_profiles),
                                  ('Test co&nnection', self.test),
                                  ('Run a re&viewed task', self.run),
                                  ('Connection &preferences', self.edit_preferences),
                                  ('Run a &default task', self.run_default),
                                  ('Reviewed provider plans (&J)', self.provider_plans),
                                  ('&History and costs', self.provider_history),
                                  ('Review restored choices (&W)', self.recover_preferences),
                                  ('Adapter capa&bilities', self.capabilities)]:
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

        def choose(self, title, items, selected=0):
            dialog = wx.SingleChoiceDialog(self, t(title), t(title), [t(item) for item in items])
            try:
                dialog.SetSelection(selected)
                return dialog.GetSelection() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()

        def edit_preferences(self, event):
            try:
                scopes = ['This library'] + (['Current workspace'] if self.workspace else [])
                scope = self.choose('Preference scope', scopes)
                if scope is None:
                    return
                project = self.workspace if scope else 'library'
                snapshot = controller.preferences.load(project)
                value = snapshot.preferences
                action = self.choose('Connection preferences', [
                    'Task network mode', 'Allowed accounts', 'Default account for a task',
                    'Clear a task default'])
                if action is None:
                    return
                if action == 0:
                    selected = self.choose('Task network mode', [
                        'LOCAL ONLY — no remote requests',
                        'APPROVED REMOTE — exact reviewed account and data only',
                        'HYBRID — explicit local or remote task choice; no fallback'], MODES.index(value.mode))
                    if selected is None:
                        return
                    value = replace(value, mode=MODES[selected])
                elif action == 1:
                    rows = controller.store.profiles()
                    dialog = wx.MultiChoiceDialog(self,
                        t('Select accounts available to project defaults. Every task still needs its own review. '
                          'An explicit task override never changes this list.'), t('Allowed accounts'),
                        [p.name + ' — ' + p.provider + ' — ' + p.model for p in rows])
                    try:
                        dialog.SetName(t('Allowed accounts'))
                        dialog.SetSelections([i for i, p in enumerate(rows) if ProfileChoice.of(p) in value.allowed])
                        if dialog.ShowModal() != wx.ID_OK:
                            return
                        indices = tuple(dialog.GetSelections())
                        if any(type(i) is not int or not 0 <= i < len(rows) for i in indices):
                            raise ProviderError('Choose distinct saved accounts for this project.')
                        value = replace(value, allowed=tuple(ProfileChoice.of(rows[i]) for i in indices))
                    finally:
                        dialog.Destroy()
                else:
                    rows = controller.store.profiles()
                    names = sorted(dict(value.defaults) if action == 3 else {c for p in rows for c in p.capabilities})
                    if not names:
                        raise ProviderError('No default account is saved for this task. Choose an account explicitly.')
                    selected = self.choose('Task', names)
                    if selected is None:
                        return
                    capability = names[selected]
                    defaults = dict(value.defaults)
                    if action == 3:
                        defaults.pop(capability)
                    else:
                        eligible = [p for p in rows if capability in p.capabilities]
                        selected = self.choose('Default account for a task', [p.name + ' — ' + p.model for p in eligible])
                        if selected is None:
                            return
                        defaults[capability] = ProfileChoice.of(eligible[selected])
                    value = replace(value, defaults=tuple(sorted(defaults.items())))
                controller.preferences.save(value, project=project, expected_token=snapshot.token)
                self.preference_project = project
                self.status.SetValue(t('Connection preferences saved. No task or network access was approved.')
                                     + (' ' + controller.preferences.warning if controller.preferences.warning else ''))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def recover_preferences(self, event):
            try:
                from .provider_preference_recovery import review_restored_choices
                result = review_restored_choices(frame, self, controller.preferences,
                    source_library=scoped_library, choose=self.choose, translate=t)
                message = ('Restored connection choices were left unchanged.' if result is None else
                           'Reviewed connection choices saved. Every task still needs separate approval.')
                self.status.SetValue(t(message) + (' ' + t(result.warning) if result and result.warning else ''))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def capabilities(self, event):
            try:
                self.status.SetValue(t('Installed adapter capabilities; model quality and provider rights require separate review.')
                                     + '\n' + json.dumps(profile_capabilities(self.selected()), ensure_ascii=False, indent=2))
                self.status.SetFocus()
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def defer_provider_dialog(self, callback):
            nonlocal translation_handoff
            def open_after_destroy():
                if not frame or getattr(frame, '_closing', False):
                    return
                if (frame.library is not scoped_library
                        or Path(frame.library.root).absolute() != controller.root.absolute()):
                    frame.report(t('The selected library changed. Reopen connections before reviewing a task.'))
                    return
                callback()
            translation_handoff = open_after_destroy
            self.EndModal(wx.ID_OK)

        def provider_plans(self, event):
            from .provider_jobs_dialog import show_provider_jobs
            from .provider_request_input import prepare_provider_request
            project = self.preference_project
            self.defer_provider_dialog(lambda: show_provider_jobs(frame,
                preference_store=controller.preferences, project=project,
                prepare_request=prepare_provider_request))

        def provider_history(self, event):
            from .provider_history_dialog import show_provider_history
            self.defer_provider_dialog(lambda: show_provider_history(frame))

        def run_default(self, event):
            try:
                if self.workspace:
                    scope = self.choose('Preference scope', ['This library', 'Current workspace'],
                                        1 if self.preference_project == self.workspace else 0)
                    if scope is None:
                        return
                    self.preference_project = self.workspace if scope else 'library'
                saved = controller.preferences.load(self.preference_project)
                names = sorted(dict(saved.preferences.defaults))
                if not names:
                    raise ProviderError('No default account is saved for this task. Choose an account explicitly.')
                selected = self.choose('Task', names)
                if selected is None:
                    return
                capability = names[selected]
                profile, policy = controller.preferences.task(capability, project=self.preference_project)
                self.refresh(profile.id)
                self.run(event, selected_profile=profile, task_policy=policy, capability=capability)
            except Exception as exc:
                self.status.SetValue(t(str(exc)))
                self.status.SetFocus()

        def task_policy(self, profile, capability, policy=None):
            if policy is not None:
                policy.check(controller.preferences, profile)
                return policy
            mode = controller.preferences.load(self.preference_project).preferences.mode
            if not profile.local and mode == 'LOCAL_ONLY':
                selected = self.choose('Mode override for this task only', [
                    'LOCAL ONLY — no remote requests',
                    'APPROVED REMOTE — exact reviewed account and data only',
                    'HYBRID — explicit local or remote task choice; no fallback'])
                if selected is None:
                    return None
                mode = MODES[selected]
            return controller.preferences.task(capability, project=self.preference_project,
                override=profile, mode=mode)[1]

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
                'ElevenLabs voice cloning (authorized recordings)',
                'OpenAI-compatible image text extraction (reviewed PNG/JPEG upload)',
                'Local research (Qwen3)'])
            if provider_index is None:
                return
            provider = ('openai-compatible', 'elevenlabs', *TRANSLATION_PROVIDERS,
                        LOCAL_TRANSLATION_PROVIDER, 'openai-compatible', 'elevenlabs',
                        'openai-compatible', 'openai-compatible')[provider_index]
            hymt3 = provider_index == 2 + len(TRANSLATION_PROVIDERS)
            transcription = provider_index == 3 + len(TRANSLATION_PROVIDERS)
            cloning = provider_index == 4 + len(TRANSLATION_PROVIDERS)
            image_text = provider_index == 5 + len(TRANSLATION_PROVIDERS)
            research = provider_index == 6 + len(TRANSLATION_PROVIDERS)
            fields = {}
            prompts = [('name', 'Friendly account name',
                        t('Local English/Ukrainian translator (Hy-MT3)') if hymt3 else
                        t('Local research (Qwen3)') if research else '')]
            if research:
                from ..research.local_model_profile import ENDPOINT, MODEL
                fields.update(endpoint=ENDPOINT, model=MODEL)
            elif provider == 'google-translation-v2':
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
                     'https://api.openai.com/v1' if transcription or image_text else
                     'http://127.0.0.1:8080/v1' if provider_index == 0 else 'https://api.elevenlabs.io/v1'),
                    ('model', 'Installed model ID or provider model ID', 'whisper-1' if transcription else '')])
            unchanged_adapter = previous is not None and previous.provider == provider
            if unchanged_adapter and provider == 'openai-compatible':
                selected_capabilities = ('ocr',) if image_text else ('transcription',) if transcription else ('llm',)
                unchanged_adapter = previous.capabilities == selected_capabilities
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
            if research:
                local, capabilities = True, ('llm',)
            elif provider_index == 0 or transcription or image_text:
                kind = self.choose('Network location', ['User-installed loopback service', 'Remote HTTPS provider; per-task approval required'])
                if kind is None:
                    return
                local = kind == 0
                capabilities = ('ocr',) if image_text else ('transcription',) if transcription else ('llm',)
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
            key = '' if research or provider in LOCAL_TRANSLATION_PROVIDERS else self.prompt('OAuth access token' if advanced else 'API key',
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
                                    and provider not in LOCAL_TRANSLATION_PROVIDERS and not research else None), **fields)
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

        def test(self, event):
            self.run(event, testing=True)

        def run(self, event, *, selected_profile=None, task_policy=None, capability=None, testing=False):
            nonlocal translation_handoff
            try:
                profile = selected_profile or self.selected()
                if profile.provider in TRANSLATION_PROVIDERS and not testing:
                    task_policy = self.task_policy(profile, 'translation', task_policy)
                    if task_policy is None:
                        return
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
                            task_policy.check(controller.preferences, current)
                            show_translation(frame, initial_profile=current, task_policy=task_policy,
                                             preference_store=controller.preferences)
                        except Exception as exc:
                            frame.report(t(str(exc)))
                    self.EndModal(wx.ID_OK)
                    # The modal loop drains pending events before returning;
                    # top-level Destroy can then defer native retirement again.
                    # The outer owner queues this only on its destroy event.
                    translation_handoff = open_translation
                    return
                if capability is None:
                    index = self.choose('Task', list(profile.capabilities))
                    if index is None:
                        return
                    capability = profile.capabilities[index]
                task_policy = self.task_policy(profile, capability, task_policy)
                if task_policy is None:
                    return
                if testing and capability in ('voice_cloning', 'transcription', 'ocr'):
                    if wx.MessageBox(t('Connection testing uses a real provider operation and may incur a charge. '
                            'You must select and review the exact permitted input. Continue to the existing task review?'),
                            t('Test connection'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                        return
                if capability in ('voice_cloning', 'transcription'):
                    from .provider_audio_tasks import run_audio_provider_task
                    run_audio_provider_task(frame, self, controller, profile, capability,
                        prompt=self.prompt, translate=t, parse_budget=parse_budget,
                        task_policy=task_policy, source_library=scoped_library)
                    return
                if capability == 'ocr':
                    from .provider_ocr_tasks import run_ocr_provider_task
                    run_ocr_provider_task(frame, self, controller, profile, capability,
                        prompt=self.prompt, translate=t, parse_budget=parse_budget,
                        task_policy=task_policy, source_library=scoped_library)
                    return
                test_details = ''
                if testing:
                    from .provider_request_input import prepare_provider_request
                    prepared = prepare_provider_request(self, profile, capability, testing=True,
                                                        task_mode=task_policy.mode)
                    if prepared is None:
                        return
                    request, test_details, filename = prepared
                    text = request.text
                else:
                    text = self.prompt('Task data', 'Only this exact text will be sent to the selected service.', multiline=True)
                if text is None:
                    return
                if not testing:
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
                    filename = 'result.txt' if capability == 'llm' else 'result.mp3'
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
                    'Task: {capability}\nText length: {characters} characters.\nEstimated cost approved: USD {value}.\n'
                    'Output: {output}\nOne request only. No automatic retry or fallback. '
                    'The provider may retain submitted text according to its terms. Send this exact task now?',
                    name=profile.name, endpoint=profile.endpoint, model=profile.model,
                    capability=capability, characters=len(text), value=value, output=output)
                notice = t('Task network mode: {mode}. Only this exact account is allowed. '
                           'Project defaults do not approve requests.\n', mode=task_policy.mode) + notice
                if test_details:
                    notice = test_details + '\n\n' + notice
                if wx.MessageBox(notice, t('Approve task data and estimated cost'),
                    wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                    return
                def execute():
                    if (frame.library is not scoped_library
                            or Path(frame.library.root).absolute() != controller.root.absolute()):
                        raise ProviderError('The selected library changed. Reopen connections before reviewing a task.')
                    try:
                        return controller.run(profile, request, output, approved=True,
                            estimate_micros=estimate, cancelled=frame.cancel_event.is_set, task_policy=task_policy)
                    except ProviderHistorySaveError as exc:
                        raise ProviderError(provider_history_notice(exc, t)) from None
                self.EndModal(wx.ID_OK)
                frame.run_job(t('Running approved provider task'), execute,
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
