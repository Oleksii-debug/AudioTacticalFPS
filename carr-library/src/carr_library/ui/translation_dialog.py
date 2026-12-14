"""Native review/approval workspace for Basic v2 and Advanced v3 derivatives."""
from decimal import Decimal
import json
from pathlib import Path
import threading
from uuid import uuid4

from ..assistant.translation import (
    TranslationService, language_approval, translation_approval, terminology_fragments)
from .translation_terminology import edit_terminology, terminology_key
from ..assistant.translation_state import MAX_SOURCE_CHARACTERS, rendered_translation, text_hash
from ..assistant.models import canonical
from ..providers import (HYMT_CONTEXT_MODEL, LOCAL_TRANSLATION_PROVIDER,
                         LOCAL_TRANSLATION_PROVIDERS, QWEN_TRANSLATION_PROVIDER,
                         ProviderProfile)
from ..provider_preferences import MODES, ProfileChoice, ProviderPreferenceStore, TaskPolicy
from ..assistant.translation_structure import capture_text, source_text, structure_hash
from .api_connections import parse_budget
from .studio_dialog_language import accessible_caption, dialog_translator
from .translation_labels import UK


def supports_background(profile):
    return (profile.provider == LOCAL_TRANSLATION_PROVIDER and profile.model == HYMT_CONTEXT_MODEL
            and profile.local and not profile.credential_ref)


class TranslationController:
    """Preview is local; only a separate exact-data approval creates a job."""
    def __init__(self, root, *, service=None, task_policy=None, preference_store=None):
        self.service = service or TranslationService(root)
        if self.service.root != Path(root).absolute():
            raise ValueError('Translation belongs to the selected library root.')
        self.reviewed = None
        self._reviewed_catalog = None
        self.terminology_selection = None
        self.task_policy = task_policy
        self.preferences = preference_store
        if task_policy is not None and (type(task_policy) is not TaskPolicy or preference_store is None):
            raise ValueError('Review the exact translation task policy.')
        if preference_store is not None and preference_store.root != self.service.root:
            raise ValueError('Translation preferences belong to another library.')

    def check_policy(self, profile=None):
        if self.preferences is None:
            return
        if self.task_policy is None:
            raise ValueError('Review the task network mode for the selected translation account.')
        if profile is None:
            profile = self.task_policy.allowed[0].current(self.preferences.profiles.profiles())
        self.task_policy.check(self.preferences, profile)

    @staticmethod
    def selection(profile, value, source, target, budget, title, rate, glossary='', structure=None,
                  background=None, terminology=None):
        return (profile.fingerprint, value, source, target, parse_budget(budget), title, rate, glossary,
                None if structure is None else structure_hash(structure), background,
                None if terminology is None else canonical(terminology))

    def preview(self, profile, value, source, target, budget, *, title='Translation', rate='', glossary='',
                structure=None, background=None, terminology=None):
        self.reviewed = None
        self._reviewed_catalog = None
        self.check_policy(profile)
        chosen = self.selection(profile, value, source, target, budget, title, rate, glossary, structure, background, terminology)
        options = {'glossary': glossary} if glossary or profile.provider == 'google-translation-v3' else {}
        if structure is not None:
            options['structure'] = structure
        if background is not None:
            if not supports_background(profile):
                raise ValueError('Explicit background is available only for the selected local Hy-MT3 translator.')
            options['background'] = background
        if terminology is not None:
            if not supports_background(profile) or chosen[4] != 0 or background is not None:
                raise ValueError('Terminology requires the selected local Hy-MT3, zero budget and no background.')
            options['terminology'] = json.loads(chosen[10])
        result = self.service.preview(profile, value, source, target, rate_per_million=rate or None, **options)
        if background is not None and result.get('background') != background:
            raise ValueError('The preview did not preserve the exact translation background.')
        if terminology is not None and (canonical(result.get('terminology')) != chosen[10]
                or result.get('terminology_sha256') != text_hash(chosen[10])):
            raise ValueError('The preview did not preserve the exact terminology inventory.')
        if result['estimated_cost'] is not None and Decimal(result['estimated_cost']) * 1000000 > chosen[4]:
            raise ValueError('The entered price estimate exceeds the chosen reservation budget.')
        self._reviewed_catalog = result['language_catalog_sha256']
        self.reviewed = chosen
        policy = {} if self.task_policy is None else {
            'project': self.task_policy.project, 'task_policy_mode': self.task_policy.mode,
            'call_approval': 'LOCAL_ONLY' if profile.local else 'APPROVED_REMOTE'}
        return {**result, **policy, 'budget_micros': chosen[4], 'currency': 'USD',
                'provider_name': profile.name, 'endpoint': profile.endpoint, 'model': profile.model}

    def submit(self, profile, value, source, target, budget, *, approved=False, title='Translation', rate='',
               glossary='', structure=None, cancelled=None, background=None, terminology=None):
        chosen = self.selection(profile, value, source, target, budget, title, rate, glossary, structure, background, terminology)
        if approved is not True or chosen != self.reviewed or self._reviewed_catalog is None:
            raise PermissionError('Preview and explicitly approve this exact account, text, pair and budget.')
        self.check_policy(profile)
        context = {} if background is None else {'background': background}
        if background is not None and not supports_background(profile):
            raise ValueError('Explicit background is available only for the selected local Hy-MT3 translator.')
        if terminology is not None:
            if not supports_background(profile) or chosen[4] != 0 or background is not None:
                raise ValueError('Terminology requires the selected local Hy-MT3, zero budget and no background.')
            context['terminology'] = json.loads(chosen[10])
        approval = translation_approval(profile, value, source, target, chosen[4], glossary=glossary,
                                        structure=structure, **context)
        options = {'glossary': glossary} if glossary or profile.provider == 'google-translation-v3' else {}
        if structure is not None:
            options['structure'] = structure
        if self.preferences is not None:
            def reviewed_cancelled():
                stopped = cancelled() if cancelled is not None else False
                self.check_policy(profile)
                return stopped
            options['cancelled'] = reviewed_cancelled
        elif cancelled is not None:
            options['cancelled'] = cancelled
        # Consume this reviewed admission before invoking the service. A
        # failed commit or changed inventory requires another explicit preview.
        options['expected_language_catalog_sha256'] = self._reviewed_catalog
        self.reviewed = self._reviewed_catalog = None
        if self.task_policy is not None:
            self.preferences.record_job_review(self.task_policy, profile, 'translation', approval)
        return self.service.submit(profile, value, source, target, approval=approval, title=title, **options, **context)


def show_translation(frame, *, initial_text='', title='Translation', service=None,
                     initial_profile=None, task_policy=None, preference_store=None):
    import wx
    t = dialog_translator(frame, UK)
    if (not isinstance(initial_text, str) or len(initial_text) > MAX_SOURCE_CHARACTERS
            or not isinstance(title, str) or not title.strip() or len(title) > 512):
        raise ValueError('Choose bounded selected text and a translation title.')
    if initial_profile is not None and (not isinstance(initial_profile, ProviderProfile)
            or initial_profile.capabilities != ('translation',)):
        raise ValueError('Choose an explicit Google or local translation profile in AI/API connections.')
    service = service or TranslationService(frame.library.root)
    preference_store = preference_store or ProviderPreferenceStore(service.root, service.profiles)
    active = getattr(frame, 'active', None)
    preference_project = (task_policy.project if task_policy is not None else
                          active[0] if isinstance(active, tuple) and active else 'library')
    controller = TranslationController(frame.library.root, service=service,
        task_policy=task_policy, preference_store=preference_store)
    service = controller.service
    scoped_library = frame.library
    profiles, source_codes, target_codes = [], [], []
    profiles_loaded = False
    policy_admission_failed = False
    alive, busy, current_job = True, False, None
    closing = False
    export_request = None
    history_request = None
    structured_source = None
    cancel = threading.Event()
    dialog = wx.Dialog(frame, title=t('Translation — selected text derivatives'), size=(900, 900),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(t('Translation workspace'))
    layout = wx.BoxSizer(wx.VERTICAL)

    def field(label, factory=wx.TextCtrl, proportion=0, **kwargs):
        caption = t(label)
        layout.Add(wx.StaticText(dialog, label=caption), 0, wx.ALL, 4)
        control = factory(dialog, **kwargs)
        control.SetName(accessible_caption(caption))
        layout.Add(control, proportion, wx.EXPAND | wx.ALL, 4)
        return control

    provider = field('Translation &connection; Google Basic, Advanced or local', wx.Choice, choices=[])
    job_title = field('Translation &title', value=title)
    source = field('&Source language', wx.Choice, choices=[])
    target = field('Target &language', wx.Choice, choices=[])
    glossary = field('Advanced v3 &glossary resource; blank for none', value='')
    glossary.SetMaxLength(512)
    background = field('Optional translation &background for local Hy-MT3; up to 2048 UTF-8 bytes',
                       value='', style=wx.TE_MULTILINE, size=(-1, 80))
    selected = field('Selected te&xt; originals remain unchanged', proportion=1,
                     value=initial_text, style=wx.TE_MULTILINE)
    selected.SetMaxLength(MAX_SOURCE_CHARACTERS)
    source_buttons = {}
    source_row = wx.WrapSizer(wx.HORIZONTAL)
    for key, label in (('documents', 'Choose documents or chapters...'),
                       ('structure', 'Preserve paragraph or Markdown structure...'),
                       ('editable', 'Use editable selected text'),
                       ('terminology', 'Review local &terminology...')):
        caption = t(label)
        button = wx.Button(dialog, label=caption)
        button.SetName(accessible_caption(caption))
        source_row.Add(button, 0, wx.ALL, 3)
        source_buttons[key] = button
    layout.Add(source_row, 0, wx.EXPAND)
    rate = field('Optional current contract price per million characters in USD', value='')
    budget = field('Maximum approved reservation in USD; no default price', value='')
    result_view = field('Accepted translation derivative; not a source quotation', proportion=1,
                        style=wx.TE_MULTILINE | wx.TE_READONLY)
    status = field('Preview, language inventory and charge status', proportion=1,
                   style=wx.TE_MULTILINE | wx.TE_READONLY)
    buttons = {}
    for entries in (
            [('settings', 'AI/API &connections'), ('languages', '&Fetch languages'),
             ('preview', '&Preview'), ('run', 'T&ranslate / resume'), ('pause', 'Pa&use')],
            [('new', '&New translation'), ('jobs', 'Saved &jobs'), ('charges', 'Charge &history'),
             ('export', '&Export derivative'), ('close', 'Cl&ose')]):
        row = wx.BoxSizer(wx.HORIZONTAL)
        for name, label in entries:
            caption = t(label)
            button = wx.Button(dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=caption)
            button.SetName(accessible_caption(caption))
            buttons[name] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND)
    if preference_store is not None:
        caption = t('Task network &mode')
        button = wx.Button(dialog, label=caption)
        button.SetName(accessible_caption(caption))
        buttons['policy'] = button
        layout.Add(button, 0, wx.ALL, 4)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CLOSE)

    def report(value):
        if alive:
            status.ChangeValue(t(str(value)))

    def profile():
        if frame.library is not scoped_library or Path(frame.library.root).absolute() != service.root:
            raise ValueError('The selected library changed. Reopen translation before reviewing a request.')
        index = provider.GetSelection()
        if not 0 <= index < len(profiles):
            raise ValueError('Choose an explicit Google or local translation profile in AI/API connections.')
        return profiles[index]

    def pair():
        first, last = source.GetSelection(), target.GetSelection()
        if not 0 <= first < len(source_codes) or not 0 <= last < len(target_codes):
            raise ValueError('Explicitly fetch and choose a supported source/target language pair.')
        return source_codes[first], target_codes[last]

    def select_policy(event=None):
        """An explicit mode/account choice creates a new review, never a grant."""
        nonlocal policy_admission_failed
        if preference_store is None:
            return
        previous = controller.task_policy
        project = preference_project
        try:
            mode = (previous.mode if previous is not None else
                    preference_store.load(project).preferences.mode)
        except Exception as exc:
            report(str(exc))
            return
        chooser = wx.SingleChoiceDialog(dialog, t('Choose a mode for this exact task. No request is approved.'),
            t('Task network mode'), [t('LOCAL ONLY'), t('APPROVED REMOTE'), t('HYBRID; no automatic fallback')])
        try:
            chooser.SetSelection(MODES.index(mode))
            if chooser.ShowModal() != wx.ID_OK:
                return
            choice = chooser.GetSelection()
            if type(choice) is not int or not 0 <= choice < len(MODES):
                report('Review the task network mode for the selected translation account.')
                return
            mode = MODES[choice]
        finally:
            chooser.Destroy()
        controller.reviewed = None
        controller.task_policy = None
        policy_admission_failed = True
        try:
            _, controller.task_policy = preference_store.task('translation', project=project,
                                                              override=profile(), mode=mode)
            policy_admission_failed = False
            report(t('Task policy: {mode}. Only the selected account is allowed; preview and approval are still required.',
                     mode=mode))
        except Exception as exc:
            report(str(exc))

    def controls():
        if not alive:
            return
        editable = not busy and current_job is None
        for control in (provider, job_title, source, target, selected, rate, budget):
            control.Enable(editable)
        for control in source_buttons.values():
            control.Enable(editable)
        selected.SetEditable(editable and structured_source is None)
        index = provider.GetSelection()
        glossary.Enable(editable and 0 <= index < len(profiles) and profiles[index].provider == 'google-translation-v3')
        context_editable = editable and 0 <= index < len(profiles) and supports_background(profiles[index])
        background.Enable(context_editable or (not busy and current_job is not None and bool(background.GetValue())))
        background.SetEditable(context_editable)
        source_buttons['terminology'].Enable(editable and (context_editable or controller.terminology_selection is not None))
        if 0 <= index < len(profiles) and profiles[index].provider in LOCAL_TRANSLATION_PROVIDERS:
            rate.Enable(False)
            budget.Enable(False)
        for name in ('settings', 'languages', 'preview'):
            buttons[name].Enable(editable)
        if 'policy' in buttons:
            buttons['policy'].Enable(editable)
        for name in ('new', 'jobs', 'run'):
            buttons[name].Enable(not busy)
        buttons['pause'].Enable(busy)
        buttons['charges'].Enable(not busy and current_job is not None)
        buttons['export'].Enable(not busy and current_job is not None)

    def load_languages(event=None):
        nonlocal source_codes, target_codes, policy_admission_failed
        if event is not None and preference_store is not None:
            previous = controller.task_policy
            controller.task_policy = None
            controller.reviewed = None
            policy_admission_failed = True
            try:
                _, controller.task_policy = preference_store.task('translation',
                    project=preference_project, override=profile(),
                    mode=previous.mode if previous is not None else None)
                policy_admission_failed = False
            except Exception as exc:
                report(str(exc))
        rows = ()
        if profiles:
            try:
                rows = service.languages(profile())
            except Exception as exc:
                report(str(exc))
        source_rows = [row for row in rows if row.get('source', bool(row.get('targets', True)))]
        local_targets = ({target for row in rows for target in row['targets']}
                         if rows and all('targets' in row for row in rows) else None)
        target_rows = [row for row in rows if row.get('target', True)
                       and (local_targets is None or row['language'] in local_targets)]
        auto = not (profiles and 0 <= provider.GetSelection() < len(profiles)
                    and (profiles[provider.GetSelection()].provider == QWEN_TRANSLATION_PROVIDER
                         or supports_background(profiles[provider.GetSelection()])))
        source_codes = (['auto'] if auto else []) + [row['language'] for row in source_rows]
        target_codes = [row['language'] for row in target_rows]
        source.SetItems(([t('auto — detect source language')] if auto else []) +
                        [row['language'] + ' — ' + row['name'] for row in source_rows])
        if source_codes:
            source.SetSelection(0)
        target.SetItems([row['language'] + ' — ' + row['name'] for row in target_rows])
        if target_codes:
            target.SetSelection(target_codes.index('uk') if 'uk' in target_codes else 0)
        controller.reviewed = None
        index = provider.GetSelection()
        if not (0 <= index < len(profiles) and profiles[index].provider == 'google-translation-v3'):
            glossary.ChangeValue('')
        if not (0 <= index < len(profiles) and supports_background(profiles[index])):
            background.ChangeValue('')
        if 0 <= index < len(profiles) and profiles[index].provider in LOCAL_TRANSLATION_PROVIDERS:
            budget.ChangeValue('0')
            rate.ChangeValue('')
        controls()

    def load_profiles():
        nonlocal profiles, profiles_loaded, policy_admission_failed
        previous = provider.GetSelection()
        selected_profile = (profiles[previous] if 0 <= previous < len(profiles)
                            else initial_profile if not profiles_loaded else None)
        profiles = list(service.available_profiles())
        policy_error, unavailable_default = None, False
        if not profiles_loaded and initial_profile is None:
            try:
                saved = preference_store.load(preference_project)
                default = dict(saved.preferences.defaults).get('translation')
                if default is not None:
                    unavailable_default = True
                    selected_profile = default.current(profiles)
                    unavailable_default = False
                    _, controller.task_policy = preference_store.task(
                        'translation', project=preference_project)
            except Exception as exc:
                controller.task_policy = None
                policy_admission_failed = True
                policy_error = str(exc)
                # A foreign-root or stale saved default must never silently
                # turn into the first account in a reordered list.
                unavailable_default = selected_profile is None
        provider.SetItems([p.name + ' — ' + p.provider + (t(' — credential not connected') if not p.local and not p.credential_ref else '') for p in profiles])
        # A settings handoff or refresh must retain the exact account the user
        # chose, including its endpoint/model/credential binding. A changed or
        # removed connection requires another explicit choice, never the first
        # remaining account. Ordinary menu opening retains its initial default.
        if selected_profile is not None:
            selection = next((index for index, row in enumerate(profiles)
                              if row.id == selected_profile.id
                              and row.fingerprint == selected_profile.fingerprint), wx.NOT_FOUND)
        else:
            selection = (0 if profiles and not profiles_loaded and not unavailable_default
                         else wx.NOT_FOUND)
        provider.SetSelection(selection)
        profiles_loaded = True
        if selection != wx.NOT_FOUND:
            try:
                if controller.task_policy is None:
                    # Initial selection, New translation and Settings refresh
                    # cannot turn a refused default into a task override. Only
                    # an actual account/mode choice above clears this refusal.
                    if policy_admission_failed:
                        raise ValueError('Review the task network mode for the selected translation account.')
                    _, controller.task_policy = preference_store.task(
                        'translation', project=preference_project, override=profile())
                else:
                    controller.check_policy(profile())
            except Exception as exc:
                controller.task_policy = None
                policy_admission_failed = True
                policy_error = str(exc)
        load_languages()
        if policy_error is not None:
            report(policy_error)
        elif selection == wx.NOT_FOUND:
            report('Choose an explicit Google or local translation profile in AI/API connections.')
        return selection != wx.NOT_FOUND

    def scope_current():
        return (frame.library is scoped_library
                and Path(frame.library.root).absolute() == service.root)

    def begin(label, operation, complete, on_error=None):
        nonlocal busy
        if busy or not alive or closing:
            return False
        if not scope_current():
            report('The selected library changed. Reopen translation before reviewing a request.')
            return False
        if getattr(frame, 'working', False) or getattr(frame, '_closing', False):
            report('Another operation is active. Finish or cancel it before starting translation.')
            return False
        busy = True
        settled = False
        cancel.clear()
        controls()
        def settle():
            nonlocal busy, settled
            if settled or not alive:
                return False
            settled = True
            busy = False
            controls()
            if not scope_current():
                report('The selected library changed. Reopen translation before reviewing a request.')
                return False
            return True
        def finish(result):
            if not settle():
                return
            try:
                complete(result)
            except Exception as error:
                if on_error is not None:
                    on_error(error)
                else:
                    report(str(error))
        def failed(error):
            if not settle():
                return
            if on_error is not None:
                on_error(error)
            else:
                report(str(error))
        def guarded_operation():
            if settled or not alive or cancel.is_set() or not scope_current():
                raise InterruptedError('Translation operation cancelled before execution.')
            return operation()
        try:
            started = frame.run_job(t(label), guarded_operation, done=finish, failed=failed)
        except Exception as error:
            failed(error)
            return False
        if started is False or (not getattr(frame, 'working', False) and not settled):
            settle()
            return False
        return True

    def stopped():
        return (cancel.is_set() or frame.cancel_event.is_set() or frame.library is not scoped_library
                or Path(frame.library.root).absolute() != service.root)

    def provider_stopped():
        is_stopped = stopped()
        controller.check_policy()
        return is_stopped

    def settings(event):
        try:
            from .api_connections import show_api_connections
            show_api_connections(frame)
            load_profiles()
            controls()
        except Exception as exc:
            report(str(exc))

    def languages(event):
        try:
            chosen = profile()
            controller.check_policy(chosen)
            if wx.MessageBox(
                    (t('Check the selected Qwen model at {endpoint}? No selected text is sent. '
                       'English/Ukrainian are adapter directions, not independently qualified language quality.',
                       endpoint=chosen.endpoint) if chosen.provider == QWEN_TRANSLATION_PROVIDER else
                     t('Contact this selected local translator at {endpoint} for its declared language pairs? '
                     'No selected text or credential is sent. This request does not attest its runtime or translation quality.',
                     endpoint=chosen.endpoint)
                     if chosen.local else
                     t('Contact Google Translation to fetch its NMT supported-language list for this account? '
                     'No selected text is sent. The account credential stays in its HTTPS header.')),
                    t('Approve supported-language discovery'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                    dialog) != wx.YES:
                return
            approval = language_approval(chosen)
            def complete(rows):
                load_languages()
                report(t('The selected Qwen model declared readiness. English/Ukrainian adapter directions cached; '
                         'model bytes and language quality are not attested by this request.')
                       if chosen.provider == QWEN_TRANSLATION_PROVIDER else
                       t('{count} provider-declared language codes cached for this exact profile. '
                       'This list is not a claim of independently verified translation quality.', count=len(rows)))
            def discover():
                controller.check_policy(chosen)
                return service.refresh_languages(chosen, approval=approval, cancelled=provider_stopped)
            begin('Fetching supported translation languages', discover, complete)
        except Exception as exc:
            report(str(exc))

    def captured(document):
        nonlocal structured_source
        structured_source = document
        controller.reviewed = None
        selected.ChangeValue(source_text(document))
        selected.SetEditable(False)
        report(t('Prepared {count} ordered document selection(s). '
               'Original sections and source identity are retained. Preview before approving transfer.',
               count=len(document['documents'])))
        controls()

    def source_selection_snapshot():
        return (selected.GetValue(), job_title.GetValue(), structured_source, controller.reviewed)

    def source_selection_current(snapshot):
        # A nested native dialog can return after the parent has selected a
        # saved job, closed, switched libraries or reviewed a different source.
        # Do not replace that newer authority with the retired chooser result.
        return (alive and not busy and current_job is None and scope_current()
                and selected.GetValue() == snapshot[0] and job_title.GetValue() == snapshot[1]
                and structured_source is snapshot[2] and controller.reviewed is snapshot[3])

    def choose_documents(event=None):
        if not alive or busy or current_job is not None or not scope_current():
            return
        snapshot = source_selection_snapshot()
        try:
            from .translation_sources import choose_translation_sources
            document = choose_translation_sources(frame, dialog)
            if document is not None and source_selection_current(snapshot):
                captured(document)
        except Exception as exc:
            if source_selection_current(snapshot):
                report(str(exc))

    def preserve_structure(event=None):
        if not alive or busy or current_job is not None or not scope_current():
            return
        snapshot = source_selection_snapshot()
        choice = wx.SingleChoiceDialog(dialog,
            t('Choose a tested text structure profile. Other layout is not reconstructed.'),
            t('Translation structure'), [t('Paragraph boundaries'), t('Markdown ATX headings, paragraphs and literal fenced code')])
        try:
            if choice.ShowModal() != wx.ID_OK or not source_selection_current(snapshot):
                return
            markdown = choice.GetSelection() == 1
        finally:
            choice.Destroy()
        if not source_selection_current(snapshot):
            return
        value, source_title = snapshot[:2]

        def captured_current(document):
            if source_selection_current(snapshot):
                captured(document)

        begin('Capturing exact translation text structure',
              lambda: capture_text(value, title=source_title, markdown=markdown, cancelled=stopped),
              captured_current)

    def use_editable_text(event=None):
        nonlocal structured_source
        if busy or current_job is not None:
            return
        structured_source = None
        controller.reviewed = None
        selected.SetEditable(True)
        report('Editable selected text. A new preview is required; retained document links are no longer attached.')
        controls()

    def values():
        first, last = pair()
        return (profile(), selected.GetValue(), first, last, budget.GetValue().strip())

    def selected_terminology():
        saved = controller.terminology_selection
        if saved is None:
            return None
        account, value, first, last, _ = values()
        if saved[0] != terminology_key(account, value, first, last, structured_source):
            raise ValueError('The terminology source, account or language pair changed. Review or clear terminology.')
        return json.loads(saved[1])

    def review_terms(event=None):
        if not alive or busy or current_job is not None or not scope_current():
            return
        snapshot = source_selection_snapshot()
        saved = controller.terminology_selection
        policy = controller.task_policy
        try:
            account, value, first, last, _ = values()
            controller.check_policy(account)
            key = terminology_key(account, value, first, last, structured_source)

            def review_current():
                # Neither a terminology edit nor a clear confirmation may
                # borrow a newer job, preview, policy or terminology review.
                if (not source_selection_current(snapshot)
                        or controller.terminology_selection is not saved
                        or controller.task_policy is not policy):
                    return False
                account_now, value_now, first_now, last_now, _ = values()
                return key == terminology_key(account_now, value_now, first_now, last_now, structured_source)

            if not supports_background(account):
                if saved is not None and wx.MessageBox(
                        t('Clear the previous local terminology review?'), t('Local terminology'),
                        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, dialog) == wx.YES and review_current():
                    controller.check_policy(profile())
                    controller.terminology_selection = controller.reviewed = None
                    report('Local terminology cleared. Preview again.')
                    controls()
                return
            fragments = terminology_fragments(account, value, structure=structured_source)
            previous = json.loads(saved[1]) if saved is not None and saved[0] == key else None
            accepted, terms = edit_terminology(dialog, t, fragments, previous)
            if not accepted or not review_current():
                return
            controller.check_policy(profile())
            controller.terminology_selection = None if terms is None else (key, canonical(terms))
            controller.reviewed = None
            if terms is None:
                report('Local terminology cleared. Preview again.')
            else:
                report(t('Reviewed local terminology; preview before approval.\n{terms}',
                         terms=json.dumps(terms, ensure_ascii=False, indent=2)))
            controls()
        except Exception as exc:
            if source_selection_current(snapshot):
                report(str(exc))

    def preview(event=None):
        try:
            result = controller.preview(*values(), title=job_title.GetValue(), rate=rate.GetValue().strip(),
                                        glossary=glossary.GetValue().strip(), structure=structured_source,
                                        background=background.GetValue() or None, terminology=selected_terminology())
            result_view.ChangeValue('')
            report(json.dumps(result, ensure_ascii=False, indent=2) +
                   t('\n\nNo text sent. Translate asks permission for these exact data. '
                   'This budget limits local reservations; provider billing is not guaranteed by this application.'))
        except Exception as exc:
            controller.reviewed = None
            report(str(exc))

    def completed(result):
        if result['status'] == 'complete':
            job = service.jobs.load(result['id'])
            result_view.ChangeValue(rendered_translation(job))
        report(json.dumps(result, ensure_ascii=False, indent=2) +
               t('\nExport creates new original, translation, bilingual, narration-draft and provenance files.'))

    def run(event):
        nonlocal current_job
        try:
            if controller.preferences is not None:
                controller.check_policy(profile())
            identity = current_job
            reviewed_policy = controller.task_policy
            chosen = exact = document = reviewed_selection = reviewed_catalog = None
            if identity is None:
                chosen = values()
                exact = controller.selection(*chosen, job_title.GetValue(), rate.GetValue().strip(),
                    glossary.GetValue().strip(), structured_source, background.GetValue() or None, selected_terminology())
                if exact != controller.reviewed:
                    raise ValueError('Preview the current exact account, text, language pair and budget first.')
                reviewed_selection = controller.reviewed
                reviewed_catalog = controller._reviewed_catalog
                policy_notice = ('' if controller.task_policy is None else t(
                    'Task policy: {mode}. Only the selected account is allowed; preview and approval are still required.',
                    mode=controller.task_policy.mode) + '\n')
                if wx.MessageBox(policy_notice +
                        t('Account: {account}\nEndpoint: {endpoint}\nModel: {model}\n'
                          'Glossary: {glossary}\nCharacters: {characters}\nLanguage pair: {source} → {target}\n'
                          'Approved total reservation: USD {amount}\n',
                          account=chosen[0].name, endpoint=chosen[0].endpoint, model=chosen[0].model,
                          glossary=exact[7] or t('none'), characters=len(chosen[1]),
                          source=chosen[2], target=chosen[3], amount=Decimal(exact[4]) / 1000000)
                        + (t('Explicit translation background (sent only to the selected local endpoint):\n{background}\n',
                             background=exact[9]) if exact[9] is not None else '')
                         + (t('Explicit reviewed local terminology SHA-256: {digest}\n',
                              digest=text_hash(exact[10])) if exact[10] is not None else '')
                        + (t('Send this selected text to the displayed local endpoint? Zero remote reservation. '
                           'The local API does not attest runtime identity, offline egress or language quality. ')
                           if chosen[0].local else
                           t('Send only this selected text? The provider may charge your account. '))
                        + t('No automatic retry or fallback will be made.'),
                        t('Approve exact text transfer'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                        dialog) != wx.YES:
                    return
                current_exact = controller.selection(*values(), job_title.GetValue(), rate.GetValue().strip(),
                                    glossary.GetValue().strip(), structured_source, background.GetValue() or None, selected_terminology())
                if current_exact != exact:
                    controller.reviewed = None
                    if current_exact[10] != exact[10]:
                        raise ValueError('The terminology changed during approval. Preview it again.')
                    if current_exact[9] != exact[9]:
                        raise ValueError('The translation background changed during approval. Preview it again.')
                    raise ValueError('The selected text, account or glossary changed during approval. Preview it again.')
                # The modal can process another saved-job selection or preview
                # even if every visible text/account field remains identical.
                # Never turn the approval of a new request into a resume of
                # that other job, or borrow a newer preview/catalog/policy.
                if (current_job != identity or controller.reviewed is not reviewed_selection
                        or controller._reviewed_catalog != reviewed_catalog
                        or controller.task_policy is not reviewed_policy):
                    raise ValueError('Preview the current exact account, text, language pair and budget first.')
                # Capture the approved immutable values before entering the
                # shared worker. Source validation can hash a large original.
                document = structured_source
            def translate():
                nonlocal current_job
                if (current_job != identity or controller.task_policy is not reviewed_policy
                        or (identity is None and (controller.reviewed is not reviewed_selection
                            or controller._reviewed_catalog != reviewed_catalog))):
                    raise PermissionError('Preview the current exact account, text, language pair and budget first.')
                controller.check_policy()
                selected_identity = identity
                if selected_identity is None:
                    selected_identity = controller.submit(*chosen, approved=True,
                        title=exact[5], rate=exact[6], glossary=exact[7], structure=document,
                        cancelled=provider_stopped if controller.preferences is not None else stopped,
                        background=exact[9], terminology=None if exact[10] is None else json.loads(exact[10]))
                    # Commit ownership before resume or later inspection can
                    # fail. Only UI-thread completion callbacks touch widgets.
                    current_job = selected_identity
                progress = getattr(frame, 'operation_progress', None)
                token = progress.event.token if progress is not None else None
                def advanced(done, total, phase):
                    phase = t(phase)
                    if progress is not None:
                        progress.update(done, total, phase, token=token)
                    wx.CallAfter(report, f'{done}/{total}: {phase}')
                return service.resume(selected_identity,
                    cancelled=provider_stopped if controller.preferences is not None else stopped, progress=advanced)
            def run_failed(error):
                prefix = '' if current_job is None else t('Saved translation {identity}: ', identity=current_job)
                report(prefix + t(str(error)))
            begin('Translating explicitly approved text', translate, completed, on_error=run_failed)
        except Exception as exc:
            controls()
            report(str(exc))

    def new(event):
        nonlocal current_job, export_request, history_request
        history_request = None
        export_request = None
        current_job = None
        controller.reviewed = None
        controller.terminology_selection = None
        budget.ChangeValue('')
        glossary.ChangeValue('')
        background.ChangeValue('')
        result_view.ChangeValue('')
        selected_account_available = load_profiles()
        controls()
        if selected_account_available:
            report('New translation: review the text, supported pair and budget before approving any request.')

    def jobs(event):
        nonlocal current_job, source_codes, target_codes, structured_source, policy_admission_failed, export_request, history_request
        if (busy or not alive or history_request is not None
                or getattr(frame, 'working', False) or getattr(frame, '_closing', False)):
            return
        if not scope_current():
            report('The selected library changed. Reopen translation before selecting saved jobs.')
            return
        request = history_request = object()
        original_job, original_structure = current_job, structured_source
        original_review, original_policy = controller.reviewed, controller.task_policy
        original_export, original_profiles = export_request, profiles
        original_terminology = controller.terminology_selection
        original_source_codes, original_target_codes = source_codes, target_codes
        original_inputs = None

        def input_snapshot():
            # History can replace every editable input, even in an unsaved
            # workspace with no job, structure or preview to invalidate.
            return (selected.GetValue(), job_title.GetValue(), glossary.GetValue(),
                    background.GetValue(), budget.GetValue(), rate.GetValue(),
                    source.GetSelection(), target.GetSelection(), provider.GetSelection())

        def owns():
            if not (alive and not busy and history_request is request
                    and current_job == original_job and structured_source is original_structure
                    and controller.reviewed is original_review and controller.task_policy is original_policy
                    and controller.terminology_selection is original_terminology
                    and source_codes is original_source_codes and target_codes is original_target_codes
                    and export_request is original_export and profiles is original_profiles
                    and not getattr(frame, 'working', False) and not getattr(frame, '_closing', False)
                    and original_inputs is not None):
                return False
            try:
                return input_snapshot() == original_inputs
            except Exception:
                # A native control may have been destroyed by a parent callback.
                return False

        def admitted():
            if not owns():
                return False
            if not scope_current():
                report('The selected library changed. Reopen translation before selecting saved jobs.')
                return False
            return True

        try:
            original_inputs = input_snapshot()
            if not admitted():
                return
            rows = service.list()
            if not admitted():
                return
            if not rows:
                report('No saved translation jobs.')
                return
            chooser = wx.SingleChoiceDialog(dialog, t('Choose a saved translation with its original binding and budget.'),
                t('Translation jobs'), [f"{j['title']}; {t(j['status'])}; {j['completed']}/{j['total']}; {j['target']}" for j in rows])
            try:
                if not admitted():
                    return
                decision = chooser.ShowModal()
                if not admitted() or decision != wx.ID_OK:
                    return
                selection = chooser.GetSelection()
                if not admitted() or not 0 <= selection < len(rows):
                    return
                result = rows[selection]
            finally:
                chooser.Destroy()
            # Native destruction may deliver queued parent commands. Do not
            # read or publish the retired choice until its modal is gone.
            if not admitted():
                return
            job = service.jobs.load(result['id'])
            if not admitted():
                return
            # Rendering can reject an old oversized derivative even after
            # checkpoint loading succeeds. Prepare every fallible value
            # before changing the displayed inputs or the selected job.
            derivative = rendered_translation(job)
            reservation = str(Decimal(job['approval']['budget_micros']) / 1000000)
            provider_index = next((i for i, p in enumerate(profiles)
                                   if p.fingerprint == job['approval']['profile_fingerprint']), wx.NOT_FOUND)
            # History selects this job's original account, not the current
            # default. Bind a fresh policy only if that exact account is
            # still allowed by the current saved scope and network mode.
            # Reading an unavailable job remains possible without giving
            # it the policy of another account or replacing its approval.
            saved_policy, policy_error = None, None
            try:
                if not 0 <= provider_index < len(profiles):
                    raise ValueError('Choose an explicit Google or local translation profile in AI/API connections.')
                saved_profile = profiles[provider_index]
                snapshot = preference_store.load(preference_project)
                if ((not saved_profile.local or snapshot.preferences.allowed)
                        and ProfileChoice.of(saved_profile) not in snapshot.preferences.allowed):
                    raise ValueError('This account is outside the reviewed provider task.')
                _, saved_policy = preference_store.task('translation',
                    project=preference_project, override=saved_profile)
                if saved_policy.preference_token != snapshot.token:
                    raise ValueError('Provider preferences changed after review. Review the task again.')
                saved_policy.check(preference_store, saved_profile)
            except Exception as exc:
                saved_policy = None
                policy_error = str(exc)
            saved_source, saved_target = job['source_language'], job['target_language']
            saved_title, saved_text = job['title'], job['source_text']
            saved_glossary = job.get('glossary', '')
            saved_background = job.get('background', '')
            message = json.dumps(result, ensure_ascii=False, indent=2) + t(
                '\nApproved account: {account}; {endpoint}.\nSaved inputs are read-only. '
                'Resume uses the original account, pair and reservation. '
                'Moved libraries, changed profiles and unresolved charges cannot borrow old permission.',
                account=job['profile']['name'], endpoint=job['profile']['endpoint'])
            if 'terminology' in job:
                message += '\n' + t('Saved local terminology (read-only):\n{terms}',
                                     terms=json.dumps(job['terminology'], ensure_ascii=False, indent=2))
            if policy_error is not None:
                message += '\n' + t(policy_error)
            if not admitted():
                return
            structured_source = job.get('structure')
            source_codes, target_codes = [saved_source], [saved_target]
            source.SetItems(source_codes)
            source.SetSelection(0)
            target.SetItems(target_codes)
            target.SetSelection(0)
            provider.SetSelection(provider_index)
            job_title.ChangeValue(saved_title)
            glossary.ChangeValue(saved_glossary)
            background.ChangeValue(saved_background)
            selected.ChangeValue(saved_text)
            result_view.ChangeValue(derivative)
            budget.ChangeValue(reservation)
            rate.ChangeValue('')
            export_request = None
            current_job = result['id']
            controller.reviewed = None
            controller.terminology_selection = None
            controller.task_policy = saved_policy
            policy_admission_failed = saved_policy is None
            report(message)
            controls()
        except Exception as exc:
            if owns() and scope_current():
                report(str(exc))
            elif (original_inputs is None and alive and history_request is request
                  and not busy and not getattr(frame, 'working', False)
                  and not getattr(frame, '_closing', False) and scope_current()):
                report(str(exc))
        finally:
            if history_request is request:
                history_request = None

    def charges(event):
        if busy or not alive or current_job is None:
            return
        if not scope_current():
            report('The selected library changed. Reopen translation before reviewing a request.')
            return
        try:
            report(json.dumps(service.charge_report(current_job), ensure_ascii=False, indent=2) +
                   t('\nAn unresolved or missing paid output is never resubmitted. Review the provider account '
                   'before considering a separately approved new translation.'))
        except Exception as exc:
            report(str(exc))

    def export(event):
        nonlocal export_request
        if (busy or not alive or current_job is None or export_request is not None
                or getattr(frame, 'working', False) or getattr(frame, '_closing', False)):
            return
        if not scope_current():
            report('The selected library changed. Reopen translation before reviewing a request.')
            return
        identity, export_service, root = current_job, service, service.root
        request = export_request = object()
        submitted = False
        # A new explicit export may follow a completed Pause operation. A new
        # pause during the chooser must still revoke this export request.
        cancel.clear()

        def reviewed_current():
            # Also used by the worker: read Python state, never native controls.
            return (alive and export_request is request and current_job == identity
                    and service is export_service and service.root == root and scope_current()
                    and not getattr(frame, '_closing', False))

        def modal_current():
            if not scope_current():
                # The still-current chooser must explain a changed library.
                # A closed dialog, new job or superseding operation owns its own feedback.
                if (alive and export_request is request and current_job == identity
                        and service is export_service and service.root == root
                        and not busy and not cancel.is_set()
                        and not getattr(frame, 'working', False) and not getattr(frame, '_closing', False)):
                    report('The selected library changed. Reopen translation before reviewing a request.')
                return False
            return (reviewed_current() and not busy and not cancel.is_set()
                    and not getattr(frame, 'working', False) and not getattr(frame, '_closing', False))

        def release():
            nonlocal export_request
            if export_request is request:
                export_request = None

        def copy_outputs():
            return export_service.export(identity, destination,
                cancelled=lambda: stopped() or not reviewed_current())

        def exported(result):
            current = reviewed_current()
            release()
            if current:
                report(t('New derivative and immutable original saved in: {path}', path=result['path']))

        def failed(error):
            current = reviewed_current()
            release()
            if current:
                report(str(error))

        try:
            chooser = wx.DirDialog(dialog, t('Choose a parent folder outside the library for a NEW translation export'))
            try:
                if not modal_current():
                    return
                decision = chooser.ShowModal()
                if not modal_current() or decision != wx.ID_OK:
                    return
                parent = Path(chooser.GetPath())
                if not modal_current():
                    return
            finally:
                chooser.Destroy()
            if not modal_current():
                return
            destination = parent / ('Translation-' + identity[:8] + '-' + uuid4().hex[:8])
            submitted = begin('Exporting translation derivative', copy_outputs, exported, on_error=failed)
        except Exception as exc:
            if reviewed_current():
                report(str(exc))
        finally:
            if not submitted:
                release()

    def close(event=None):
        nonlocal alive, closing
        if not alive or closing:
            return
        # Keep the workspace and its pending operation usable if native
        # dismissal fails. Reentrant Close or new work cannot borrow this
        # dismissal; an existing Stop remains in force independently.
        closing = True
        try:
            dialog.EndModal(wx.ID_CLOSE)
        except Exception as exc:
            closing = False
            report(str(exc))
            return
        cancel.set()
        alive = False

    handlers = {'settings': settings, 'languages': languages, 'preview': preview, 'run': run,
                'pause': lambda event: cancel.set(), 'new': new, 'jobs': jobs,
                'charges': charges, 'export': export, 'close': close}
    for name, handler in handlers.items():
        buttons[name].Bind(wx.EVT_BUTTON, handler)
    if 'policy' in buttons:
        buttons['policy'].Bind(wx.EVT_BUTTON, select_policy)
    source_buttons['documents'].Bind(wx.EVT_BUTTON, choose_documents)
    source_buttons['structure'].Bind(wx.EVT_BUTTON, preserve_structure)
    source_buttons['editable'].Bind(wx.EVT_BUTTON, use_editable_text)
    source_buttons['terminology'].Bind(wx.EVT_BUTTON, review_terms)
    provider.Bind(wx.EVT_CHOICE, load_languages)
    dialog.Bind(wx.EVT_CLOSE, close)
    try:
        report('The optional local translator uses only an explicitly selected loopback origin and no credentials; '
               'its runtime and language quality need separate qualification. '
               'External translation stays blocked until an exact task is explicitly approved. Basic v2 uses an API key; Advanced v3 '
               'uses an explicitly supplied IAM/ADC OAuth token and expiry in Windows Credential Manager. '
               'Advanced v3 verifies its project, location, general/nmt model and optional existing regional glossary. '
               'Choose selected text, retained documents or chapter ranges. Tested structure profiles retain paragraph boundaries and ATX heading levels; other layout and independent language quality are not guaranteed.')
        load_profiles()
        controls()
        dialog.ShowModal()
    finally:
        alive = False
        cancel.set()
        dialog.Destroy()



class TranslationActions:
    def __init__(self, frame):
        self.frame = frame

    def open(self, event=None):
        show_translation(self.frame)


def install_translation_actions(frame):
    """Register one stable command before or after keyboard settings installation."""
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    existing = getattr(frame, 'translation_actions', None)
    if existing is not None:
        return existing
    menu = next((frame.menu_bar.GetMenu(index) for index in range(frame.menu_bar.GetMenuCount())
                 if frame.menu_bar.GetMenuLabel(index).replace('&', '').casefold() == 'tools'), None)
    if menu is None:
        raise ValueError('Install the shared Tools menu before translation actions.')
    actions = TranslationActions(frame)
    item = menu.Append(wx.ID_ANY, 'Translate selected te&xt...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec('translation.text', 'Translate selected text', 'main'), item)
    frame.translation_actions = actions
    return actions
