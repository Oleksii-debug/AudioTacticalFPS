"""Native review/approval workspace for Basic v2 and Advanced v3 derivatives."""
from decimal import Decimal
import json
from pathlib import Path
import threading
from uuid import uuid4

from ..assistant.translation import (
    TranslationService, language_approval, translation_approval)
from ..assistant.translation_state import MAX_SOURCE_CHARACTERS
from ..assistant.translation_review import job_digest
from ..providers import (LOCAL_TRANSLATION_PROVIDERS, QWEN_TRANSLATION_PROVIDER,
                         QWEN3_TRANSLATION_PROVIDER, HYMT3_TRANSLATION_PROVIDER)
from ..assistant.translation_structure import capture_text, source_text, structure_hash
from .api_connections import parse_budget
from .studio_dialog_language import accessible_caption, dialog_translator
from .translation_labels import UK
from . import hymt3_translation_view as hymt3_view


class TranslationController:
    """Preview is local; only a separate exact-data approval creates a job."""
    def __init__(self, root, *, service=None):
        self.service = service or TranslationService(root)
        if self.service.root != Path(root).absolute():
            raise ValueError('Translation belongs to the selected library root.')
        self.reviewed = None
        self.reviewed_runtime = None

    @staticmethod
    def selection(profile, value, source, target, budget, title, rate, glossary='', structure=None):
        return (profile.fingerprint, value, source, target, parse_budget(budget), title, rate, glossary,
                None if structure is None else structure_hash(structure))

    def preview(self, profile, value, source, target, budget, *, title='Translation', rate='', glossary='', structure=None):
        self.reviewed = None
        self.reviewed_runtime = None
        chosen = self.selection(profile, value, source, target, budget, title, rate, glossary, structure)
        options = {'glossary': glossary} if glossary or profile.provider == 'google-translation-v3' else {}
        if structure is not None:
            options['structure'] = structure
        result = self.service.preview(profile, value, source, target, rate_per_million=rate or None, **options)
        if result['estimated_cost'] is not None and Decimal(result['estimated_cost']) * 1000000 > chosen[4]:
            raise ValueError('The entered price estimate exceeds the chosen reservation budget.')
        self.reviewed = chosen
        if profile.provider == HYMT3_TRANSLATION_PROVIDER:
            self.reviewed_runtime = json.loads(json.dumps(result['runtime_binding']))
        return {**result, 'budget_micros': chosen[4], 'currency': 'USD',
                'provider_name': profile.name, 'endpoint': profile.endpoint, 'model': profile.model}

    def submit(self, profile, value, source, target, budget, *, approved=False, title='Translation', rate='',
               glossary='', structure=None, cancelled=None):
        chosen = self.selection(profile, value, source, target, budget, title, rate, glossary, structure)
        if approved is not True or chosen != self.reviewed:
            raise PermissionError('Preview and explicitly approve this exact account, text, pair and budget.')
        runtime_options = ({'runtime_binding': self.reviewed_runtime}
                           if profile.provider == HYMT3_TRANSLATION_PROVIDER else {})
        approval = translation_approval(profile, value, source, target, chosen[4],
            glossary=glossary, structure=structure, **runtime_options)
        options = {'glossary': glossary} if glossary or profile.provider == 'google-translation-v3' else {}
        if structure is not None:
            options['structure'] = structure
        if cancelled is not None:
            options['cancelled'] = cancelled
        identity = self.service.submit(profile, value, source, target, approval=approval, title=title, **options)
        self.reviewed = None
        self.reviewed_runtime = None
        return identity


def show_translation(frame, *, initial_text='', title='Translation', service=None,
                     requested_profile_id=None):
    import wx
    t = dialog_translator(frame, UK)
    ht = hymt3_view.translator(frame)
    if (not isinstance(initial_text, str) or len(initial_text) > MAX_SOURCE_CHARACTERS
            or not isinstance(title, str) or not title.strip() or len(title) > 512):
        raise ValueError('Choose bounded selected text and a translation title.')
    if requested_profile_id is not None and (not isinstance(requested_profile_id, str)
            or not 1 <= len(requested_profile_id) <= 100):
        raise ValueError('Choose a saved translation profile identifier.')
    controller = TranslationController(frame.library.root, service=service)
    service = controller.service
    scoped_library = frame.library
    profiles, source_codes, target_codes = [], [], []
    alive, busy, current_job = True, False, None
    displayed_job_sha256 = None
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
    selected = field('Selected te&xt; originals remain unchanged', proportion=1,
                     value=initial_text, style=wx.TE_MULTILINE)
    selected.SetMaxLength(MAX_SOURCE_CHARACTERS)
    source_buttons = {}
    source_row = wx.WrapSizer(wx.HORIZONTAL)
    for key, label in (('documents', 'Choose documents or chapters...'),
                       ('structure', 'Preserve paragraph or Markdown structure...'),
                       ('editable', 'Use editable selected text')):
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
             ('review', 'Review/edit reading &copy'), ('export', '&Export derivative'), ('close', 'Cl&ose')]):
        row = wx.WrapSizer(wx.HORIZONTAL)
        for name, label in entries:
            caption = t(label)
            button = wx.Button(dialog, id=wx.ID_CLOSE if name == 'close' else wx.ID_ANY, label=caption)
            button.SetName(accessible_caption(caption))
            buttons[name] = button
            row.Add(button, 0, wx.ALL, 3)
        layout.Add(row, 0, wx.EXPAND)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CLOSE)

    def report(value):
        if alive:
            status.ChangeValue(t(str(value)))

    def check_library():
        if (frame.library is not scoped_library or Path(frame.library.root).absolute() != service.root
                or getattr(frame, '_closing', False)):
            raise ValueError('The selected library changed. Reopen translation before reviewing a request.')

    def profile():
        check_library()
        index = provider.GetSelection()
        if not 0 <= index < len(profiles):
            raise ValueError('Choose an explicit Google or local translation profile in AI/API connections.')
        return profiles[index]

    def pair():
        first, last = source.GetSelection(), target.GetSelection()
        if not 0 <= first < len(source_codes) or not 0 <= last < len(target_codes):
            raise ValueError('Explicitly fetch and choose a supported source/target language pair.')
        return source_codes[first], target_codes[last]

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
        if 0 <= index < len(profiles) and profiles[index].provider in LOCAL_TRANSLATION_PROVIDERS:
            rate.Enable(False)
            budget.Enable(False)
        for name in ('settings', 'languages', 'preview'):
            buttons[name].Enable(editable)
        for name in ('new', 'jobs', 'run'):
            buttons[name].Enable(not busy)
        buttons['pause'].Enable(busy)
        buttons['charges'].Enable(not busy and current_job is not None)
        buttons['export'].Enable(not busy and current_job is not None)
        buttons['review'].Enable(not busy and current_job is not None
                                 and displayed_job_sha256 is not None)

    def load_languages(event=None):
        nonlocal source_codes, target_codes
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
                    and profiles[provider.GetSelection()].provider in
                    (QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER, HYMT3_TRANSLATION_PROVIDER))
        source_codes = (['auto'] if auto else []) + [row['language'] for row in source_rows]
        target_codes = [row['language'] for row in target_rows]
        source.SetItems(([t('auto — detect source language')] if auto else []) +
                        [row['language'] + ' — ' + row['name'] for row in source_rows])
        source.SetSelection(0)
        target.SetItems([row['language'] + ' — ' + row['name'] for row in target_rows])
        if target_codes:
            target.SetSelection(target_codes.index('uk') if 'uk' in target_codes else 0)
        controller.reviewed = None
        index = provider.GetSelection()
        if not (0 <= index < len(profiles) and profiles[index].provider == 'google-translation-v3'):
            glossary.ChangeValue('')
        if 0 <= index < len(profiles) and profiles[index].provider in LOCAL_TRANSLATION_PROVIDERS:
            budget.ChangeValue('0')
            rate.ChangeValue('')
        controls()

    def load_profiles(*, initial=False):
        nonlocal profiles
        previous = provider.GetSelection()
        identity = (requested_profile_id if initial else
                    profiles[previous].id if 0 <= previous < len(profiles) else None)
        controller.reviewed = None
        controller.reviewed_runtime = None
        provider.SetSelection(wx.NOT_FOUND)
        check_library()
        profiles = list(service.available_profiles())
        provider.SetItems([p.name + ' — ' + p.provider + (t(' — credential not connected') if not p.local and not p.credential_ref else '') for p in profiles])
        choice = next((index for index, item in enumerate(profiles) if item.id == identity), wx.NOT_FOUND)
        if initial and identity is None and profiles:
            choice = 0
        provider.SetSelection(choice)
        load_languages()
        if not 0 <= choice < len(profiles):
            report('The selected translation connection is no longer available. Choose a connection explicitly; no other connection was selected.'
                   if identity is not None else
                   'Choose a translation connection explicitly in this window or add one in AI/API connections.')
            return False
        return True

    def begin(label, operation, complete, on_error=None):
        nonlocal busy
        if busy or not alive:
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
            if settled or not alive or cancel.is_set():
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

    def settings(event):
        if busy or not alive or current_job is not None:
            return
        try:
            check_library()
            from .api_connections import show_api_connections
            show_api_connections(frame)
            if not alive:
                return
            if load_profiles():
                report('The selected connection was refreshed. Preview again before approving a request.')
            controls()
        except Exception as exc:
            report(str(exc))

    def languages(event):
        try:
            chosen = profile()
            if wx.MessageBox(
                    (ht('Load English/Ukrainian directions for this local profile? The model does not start and no selected text is sent.')
                     if chosen.provider == HYMT3_TRANSLATION_PROVIDER else
                     t('Check the selected Qwen model at {endpoint}? No selected text is sent. '
                       'English/Ukrainian are adapter directions, not independently qualified language quality.',
                       endpoint=chosen.endpoint) if chosen.provider in (QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER) else
                     t('Contact this selected local translator at {endpoint} for its declared language pairs? '
                     'No selected text or credential is sent. This request does not attest its runtime or translation quality.',
                     endpoint=chosen.endpoint)
                     if chosen.local else
                     t('Contact Google Translation to fetch its NMT supported-language list for this account? '
                     'No selected text is sent. The account credential stays in its HTTPS header.')),
                    ht('Load local translation directions') if chosen.provider == HYMT3_TRANSLATION_PROVIDER else
                    t('Approve supported-language discovery'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                    dialog) != wx.YES:
                return
            approval = language_approval(chosen)
            def complete(rows):
                load_languages()
                report(ht('English/Ukrainian directions are ready for this profile. The model has not started; translation quality still needs human review.')
                       if chosen.provider == HYMT3_TRANSLATION_PROVIDER else
                       t('The selected Qwen model declared readiness. English/Ukrainian adapter directions cached; '
                         'model bytes and language quality are not attested by this request.')
                       if chosen.provider in (QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER) else
                       t('{count} provider-declared language codes cached for this exact profile. '
                       'This list is not a claim of independently verified translation quality.', count=len(rows)))
            begin('Fetching supported translation languages',
                  lambda: service.refresh_languages(chosen, approval=approval, cancelled=stopped), complete)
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

    def choose_documents(event=None):
        if busy or current_job is not None:
            return
        try:
            from .translation_sources import choose_translation_sources
            document = choose_translation_sources(frame, dialog)
            if document is not None:
                captured(document)
        except Exception as exc:
            report(str(exc))

    def preserve_structure(event=None):
        if busy or current_job is not None:
            return
        choice = wx.SingleChoiceDialog(dialog,
            t('Choose a tested text structure profile. Other layout is not reconstructed.'),
            t('Translation structure'), [t('Paragraph boundaries'), t('Markdown ATX headings, paragraphs and literal fenced code')])
        try:
            if choice.ShowModal() != wx.ID_OK:
                return
            markdown = choice.GetSelection() == 1
        finally:
            choice.Destroy()
        value, source_title = selected.GetValue(), job_title.GetValue()
        begin('Capturing exact translation text structure',
              lambda: capture_text(value, title=source_title, markdown=markdown, cancelled=stopped), captured)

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
        chosen = profile()
        first, last = pair()
        return (chosen, selected.GetValue(), first, last, budget.GetValue().strip())

    def preview(event=None):
        try:
            result = controller.preview(*values(), title=job_title.GetValue(), rate=rate.GetValue().strip(),
                                        glossary=glossary.GetValue().strip(), structure=structured_source)
            result_view.ChangeValue('')
            if result.get('provider') == HYMT3_TRANSLATION_PROVIDER:
                report(hymt3_view.preview(result, ht))
            else:
                report(json.dumps(result, ensure_ascii=False, indent=2) +
                       t('\n\nNo text sent. Translate asks permission for these exact data. '
                       'This budget limits local reservations; provider billing is not guaranteed by this application.'))
        except Exception as exc:
            controller.reviewed = None
            report(str(exc))

    def completed(result):
        nonlocal displayed_job_sha256
        displayed_job_sha256 = None
        selected_profile = provider.GetSelection()
        local_hymt3 = (0 <= selected_profile < len(profiles)
                       and profiles[selected_profile].provider == HYMT3_TRANSLATION_PROVIDER)
        if result['status'] == 'complete':
            job = service.jobs.load(result['id'])
            local_hymt3 = job.get('profile', {}).get('provider') == HYMT3_TRANSLATION_PROVIDER
            result_view.ChangeValue(''.join(row['text'] for row in job['receipts']))
            displayed_job_sha256 = job_digest(job)
        controls()
        if local_hymt3:
            report(hymt3_view.summary(result, ht))
        else:
            report(json.dumps(result, ensure_ascii=False, indent=2) +
                   t('\nExport creates new original, translation, bilingual, narration-draft and provenance files.') +
                   t('\nReview/edit opens a separate reading copy. Machine translation still requires checking.'))

    def run(event):
        nonlocal current_job
        try:
            chosen = exact = document = None
            if current_job is None:
                chosen = values()
                exact = controller.selection(*chosen, job_title.GetValue(), rate.GetValue().strip(),
                    glossary.GetValue().strip(), structured_source)
                if exact != controller.reviewed:
                    raise ValueError('Preview the current exact account, text, language pair and budget first.')
                local_hymt3 = chosen[0].provider == HYMT3_TRANSLATION_PROVIDER
                question = (hymt3_view.approval(chosen[0], chosen[1], chosen[2], chosen[3], ht)
                    if local_hymt3 else
                    t('Account: {account}\nEndpoint: {endpoint}\nModel: {model}\n'
                      'Glossary: {glossary}\nCharacters: {characters}\nLanguage pair: {source} → {target}\n'
                      'Approved total reservation: USD {amount}\n',
                      account=chosen[0].name, endpoint=chosen[0].endpoint, model=chosen[0].model,
                      glossary=exact[7] or t('none'), characters=len(chosen[1]),
                      source=chosen[2], target=chosen[3], amount=Decimal(exact[4]) / 1000000)
                    + (t('Send this selected text to the displayed local endpoint? Zero remote reservation. '
                       'The local API does not attest runtime identity, offline egress or language quality. ')
                       if chosen[0].local else
                       t('Send only this selected text? The provider may charge your account. '))
                    + t('No automatic retry or fallback will be made.'))
                caption = (ht('Start local machine translation') if local_hymt3
                           else t('Approve exact text transfer'))
                if wx.MessageBox(question, caption, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                        dialog) != wx.YES:
                    return
                if controller.selection(*values(), job_title.GetValue(), rate.GetValue().strip(),
                                        glossary.GetValue().strip(), structured_source) != exact:
                    controller.reviewed = None
                    raise ValueError('The selected text, account or glossary changed during approval. Preview it again.')
                # Capture the approved immutable values before entering the
                # shared worker. Source validation can hash a large original.
                document = structured_source
            identity = current_job
            def translate():
                nonlocal current_job
                selected_identity = identity
                if selected_identity is None:
                    selected_identity = controller.submit(*chosen, approved=True,
                        title=exact[5], rate=exact[6], glossary=exact[7], structure=document,
                        cancelled=stopped)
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
                return service.resume(selected_identity, cancelled=stopped, progress=advanced)
            def run_failed(error):
                prefix = '' if current_job is None else t('Saved translation {identity}: ', identity=current_job)
                report(prefix + t(str(error)))
            begin('Translating explicitly approved text', translate, completed, on_error=run_failed)
        except Exception as exc:
            controls()
            report(str(exc))

    def new(event):
        nonlocal current_job, displayed_job_sha256
        current_job = None
        displayed_job_sha256 = None
        controller.reviewed = None
        budget.ChangeValue('')
        glossary.ChangeValue('')
        result_view.ChangeValue('')
        selected_profile = load_profiles()
        controls()
        if selected_profile:
            report('New translation: review the text, supported pair and budget before approving any request.')

    def jobs(event):
        nonlocal current_job, displayed_job_sha256, source_codes, target_codes, structured_source
        if busy or not alive:
            return
        try:
            if frame.library is not scoped_library or Path(frame.library.root).absolute() != service.root:
                raise ValueError('The selected library changed. Reopen translation before selecting saved jobs.')
            rows = service.list()
            if not rows:
                report('No saved translation jobs.')
                return
            chooser = wx.SingleChoiceDialog(dialog, t('Choose a saved translation with its original binding and budget.'),
                t('Translation jobs'), [f"{j['title']}; {t(j['status'])}; {j['completed']}/{j['total']}; {j['target']}" for j in rows])
            try:
                decision = chooser.ShowModal()
                if busy or not alive or decision != wx.ID_OK:
                    return
                selection = chooser.GetSelection()
                if not 0 <= selection < len(rows):
                    return
                result = rows[selection]
                if frame.library is not scoped_library or Path(frame.library.root).absolute() != service.root:
                    raise ValueError('The selected library changed. Reopen translation before selecting saved jobs.')
                job = service.jobs.load(result['id'])
                structured_source = job.get('structure')
                source_codes, target_codes = [job['source_language']], [job['target_language']]
                source.SetItems(source_codes)
                source.SetSelection(0)
                target.SetItems(target_codes)
                target.SetSelection(0)
                provider.SetSelection(next((i for i, p in enumerate(profiles)
                                            if p.fingerprint == job['approval']['profile_fingerprint']), wx.NOT_FOUND))
                job_title.ChangeValue(job['title'])
                glossary.ChangeValue(job.get('glossary', ''))
                selected.ChangeValue(job['source_text'])
                result_view.ChangeValue(''.join(row['text'] for row in job['receipts']))
                displayed_job_sha256 = job_digest(job) if job['status'] == 'complete' else None
                budget.ChangeValue(str(Decimal(job['approval']['budget_micros']) / 1000000))
                rate.ChangeValue('')
                current_job = result['id']
                controller.reviewed = None
                if job['profile']['provider'] == HYMT3_TRANSLATION_PROVIDER:
                    report(hymt3_view.summary(result, ht, restored=True))
                else:
                    report(json.dumps(result, ensure_ascii=False, indent=2) +
                           t('\nApproved account: {account}; {endpoint}.\nSaved inputs are read-only. '
                             'Resume uses the original account, pair and reservation. '
                             'Moved libraries, changed profiles and unresolved charges cannot borrow old permission.',
                             account=job['profile']['name'], endpoint=job['profile']['endpoint']))
                controls()
            finally:
                chooser.Destroy()
        except Exception as exc:
            report(str(exc))

    def charges(event):
        try:
            report(json.dumps(service.charge_report(current_job), ensure_ascii=False, indent=2) +
                   t('\nAn unresolved or missing paid output is never resubmitted. Review the provider account '
                   'before considering a separately approved new translation.'))
        except Exception as exc:
            report(str(exc))

    def review(event=None):
        if busy or not alive:
            return
        if current_job is None or displayed_job_sha256 is None:
            report('Open a complete saved translation before preparing its reading copy.')
            return
        identity, expected = current_job, displayed_job_sha256

        def guard():
            if (not alive or stopped() or current_job != identity
                    or displayed_job_sha256 != expected):
                raise InterruptedError('The selected translation review is no longer active.')

        def prepare():
            guard()
            return service.review_draft(identity, expected_job_sha256=expected,
                                        cancelled=stopped)

        def opened(draft):
            guard()
            if draft.job_id != identity or draft.job_sha256 != expected:
                raise ValueError('The reading copy does not match the displayed translation job.')
            from ..reader.narration import NarrationStore
            from .narration_editor import open_narration_editor
            open_narration_editor(dialog, NarrationStore(service.root), draft.project, guard=guard)
            report('Reading-copy edits are separate. The original and machine receipts remain unchanged; opening the editor does not approve translation accuracy.')

        begin('Preparing a translation reading copy', prepare, opened)

    def export(event):
        if current_job is None:
            return
        chooser = wx.DirDialog(dialog, t('Choose a parent folder outside the library for a NEW translation export'))
        try:
            if chooser.ShowModal() != wx.ID_OK:
                return
            destination = Path(chooser.GetPath()) / ('Translation-' + current_job[:8] + '-' + uuid4().hex[:8])
        finally:
            chooser.Destroy()
        identity = current_job
        begin('Exporting translation derivative',
              lambda: service.export(identity, destination, cancelled=stopped),
              lambda result: report(t('New derivative and immutable original saved in: {path}', path=result['path'])))

    def close(event=None):
        nonlocal alive
        if not alive:
            return
        cancel.set()
        alive = False
        dialog.EndModal(wx.ID_CLOSE)

    handlers = {'settings': settings, 'languages': languages, 'preview': preview, 'run': run,
                'pause': lambda event: cancel.set(), 'new': new, 'jobs': jobs,
                'charges': charges, 'review': review, 'export': export, 'close': close}
    for name, handler in handlers.items():
        buttons[name].Bind(wx.EVT_BUTTON, handler)
    source_buttons['documents'].Bind(wx.EVT_BUTTON, choose_documents)
    source_buttons['structure'].Bind(wx.EVT_BUTTON, preserve_structure)
    source_buttons['editable'].Bind(wx.EVT_BUTTON, use_editable_text)
    provider.Bind(wx.EVT_CHOICE, load_languages)
    dialog.Bind(wx.EVT_CLOSE, close)
    try:
        report('The optional local translator uses only an explicitly selected loopback origin and no credentials; '
               'its runtime and language quality need separate qualification. '
               'External translation stays blocked until an exact task is explicitly approved. Basic v2 uses an API key; Advanced v3 '
               'uses an explicitly supplied IAM/ADC OAuth token and expiry in Windows Credential Manager. '
               'Advanced v3 verifies its project, location, general/nmt model and optional existing regional glossary. '
               'Choose selected text, retained documents or chapter ranges. Tested structure profiles retain paragraph boundaries and ATX heading levels; other layout and independent language quality are not guaranteed.')
        load_profiles(initial=True)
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
