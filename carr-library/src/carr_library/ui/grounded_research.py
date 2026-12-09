"""Native review and one-call local research over explicitly selected evidence."""
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from uuid import uuid4

from ..citations.anchors import format_citation
from ..providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway
from ..research.grounded_answers import (
    EvidenceSelection, MAX_INSTRUCTION_CHARS, MAX_SELECTIONS,
    generate_grounded_answer, prepare_grounded_request)
from .studio_dialog_language import dialog_translator


UK = {
    'Answers from saved sources': 'Відповіді за збереженими джерелами',
    'Choose saved quotations and a local model. Preview the exact material before approving one local request. Personal notes are excluded.': 'Виберіть збережені цитати й локальну модель. Перегляньте точні матеріали перед дозволом на один локальний запит. Особисті нотатки не передаються.',
    'Task': 'Завдання',
    'Answer a question': 'Відповідь на запитання',
    'Summarize selected evidence': 'Підсумок вибраних матеріалів',
    'Question or summary instructions': 'Запитання або вказівки для підсумку',
    'Summarize the selected source excerpts and cite the evidence for each point.': 'Підсумуй вибрані уривки джерел і наведи підтвердження для кожного пункту.',
    'Local model connection': 'Підключення локальної моделі',
    'Saved quotations; Space selects, maximum {count}': 'Збережені цитати; пробіл перемикає вибір, не більше {count}',
    'Selected source excerpt and exact reference': 'Вибраний уривок джерела й точне посилання',
    'Exact request preview': 'Точний попередній перегляд запиту',
    'Generated analysis and cited evidence': 'Згенерований аналіз і цитовані матеріали',
    'Cited sources; select to verify and read the quotation': 'Цитовані джерела; виберіть, щоб перевірити й прочитати цитату',
    'Loading cited source': 'Завантаження цитованого джерела',
    'Cited source verified. The exact quotation and reference are shown.': 'Цитоване джерело перевірено. Показано точну цитату й посилання.',
    'Reviewed local request': 'Переглянутий локальний запит',
    'Approve one local request': 'Дозволити один локальний запит',
    'Cancel': 'Скасувати',
    'Research request status': 'Стан дослідницького запиту',
    'AI and API connections...': 'Підключення ШІ та API...',
    'Preview selected sources': 'Переглянути вибрані джерела',
    'Approve one local request...': 'Дозволити один локальний запит...',
    'Stop': 'Зупинити',
    'Close': 'Закрити',
    'Loading saved source excerpts': 'Завантаження збережених уривків джерел',
    'Preparing the exact research request': 'Підготовка точного дослідницького запиту',
    'Requesting local research analysis': 'Запит дослідницького аналізу до локальної моделі',
    'Choose quotations, enter a question or summary instruction, and select a local model. Nothing has been sent.': 'Позначте цитати, введіть запитання або вказівки для підсумку й виберіть локальну модель. Нічого ще не передано.',
    'Add a local language-model connection in AI and API connections. No model is downloaded or started automatically.': 'Додайте підключення локальної мовної моделі в «Підключення ШІ та API». Модель не завантажується й не запускається автоматично.',
    'Select a local model connection, then preview the selected sources again.': 'Виберіть підключення локальної моделі, а потім знову перегляньте вибрані джерела.',
    'Preview ready. Review the exact excerpts and references, then approve one local request.': 'Попередній перегляд готовий. Перевірте точні уривки й посилання, а потім дозвольте один локальний запит.',
    'No sources selected. No model request was made.': 'Джерела не вибрано. Запит до моделі не надсилався.',
    'Inputs changed. Preview the selected sources again.': 'Вхідні дані змінено. Перегляньте вибрані джерела знову.',
    'Request cancelled before approval. Nothing was sent.': 'Запит скасовано до надання дозволу. Нічого не передано.',
    'Cancellation requested. Waiting for the current operation to stop.': 'Надіслано запит на скасування. Очікуємо зупинки поточної операції.',
    'Research operation cancelled. No result was published in this dialog.': 'Дослідницьку операцію скасовано. Результат у цьому діалозі не оприлюднено.',
    'Research result ready. Generated analysis remains separate from exact source quotations.': 'Дослідницький результат готовий. Згенерований аналіз відокремлено від точних цитат джерел.',
    'The selected library or topic changed. Reopen this command.': 'Вибрана бібліотека або тема змінилася. Відкрийте цю команду знову.',
    'Open a research topic first.': 'Спочатку відкрийте тему дослідження.',
    'Wait for the current operation or cancel it first.': 'Дочекайтеся поточної операції або спочатку скасуйте її.',
    'Choose a valid research task.': 'Виберіть допустиме дослідницьке завдання.',
    'Choose an available local language-model connection.': 'Виберіть доступне підключення локальної мовної моделі.',
    'Choose at most {count} saved evidence records.': 'Виберіть не більше {count} збережених матеріалів.',
    'Preview and approve the unchanged question, sources and model first.': 'Спочатку перегляньте й схваліть незмінені запитання, джерела та модель.',
    'Research operation not completed: {error}': 'Дослідницьку операцію не завершено: {error}',
    'Research request unavailable: {error}': 'Дослідницький запит недоступний: {error}',
    'Source {number}': 'Джерело {number}',
    'Question / instruction': 'Запитання / вказівки',
    'Exact source quotations and references': 'Точні цитати й посилання на джерела',
    'Approve this local research request': 'Дозвіл на цей локальний дослідницький запит',
    'Send the reviewed question, {count} source excerpts and their references to {endpoint} using {model}?\n\nThis authorizes one local request. Personal notes and unselected sources are excluded. The response is generated analysis for your review.': 'Передати переглянуте запитання, уривки джерел ({count}) та посилання до {endpoint}, використовуючи модель {model}?\n\nЦе дозвіл на один локальний запит. Особисті нотатки й невибрані джерела не передаються. Відповідь є згенерованим аналізом для вашої перевірки.',
}


def eligible_profile(profile):
    return (profile.local is True and profile.provider == 'openai-compatible'
            and profile.capabilities == ('llm',) and not profile.credential_ref)


@dataclass(frozen=True)
class ResearchInputs:
    selections: tuple
    instruction: str
    mode: str
    profile: object | None

    @property
    def identity(self):
        return (self.selections, self.instruction, self.mode,
                self.profile.fingerprint if self.profile is not None else None)


def preview_text(prepared, translate):
    parts = [translate('Question / instruction'), prepared.instruction,
             translate('Exact source quotations and references')]
    for source in prepared.sources:
        parts.extend((source.source_id, source.citation, source.anchor.quote))
    return '\n\n'.join(parts)


class GroundedResearchController:
    """Existing scoped services and desktop worker, with single-use UI approval."""

    def __init__(self, frame, view, *, store=None, gateway_factory=None):
        self.frame, self.view = frame, view
        self.library, self.active = frame.library, frame.active
        if self.active is None or self.active[1] is None:
            raise ValueError('Open a research topic first.')
        self.root = Path(self.library.root).absolute()
        self.data_identity = (self.library.root, self.library.database, self.library.assets.root)
        self.store = store or ProfileStore(self.root / 'api-connections.json')
        self.gateway_factory = gateway_factory or (
            lambda: ProviderGateway(BudgetLedger(self.root / 'api-operations.sqlite')))
        self.translate = dialog_translator(frame, UK)
        self.alive, self.busy = True, False
        self.cancel = Event()
        self.records, self.profiles = (), ()
        self.prepared = self.reviewed = None
        self.last_result = None
        self.cited_sources = ()
        self.epoch = 0

    def current(self):
        return (not getattr(self.frame, '_closing', False)
                and self.frame.library is self.library and self.frame.active == self.active
                and (self.library.root, self.library.database, self.library.assets.root) == self.data_identity)

    def stopped(self):
        return (not self.alive or not self.current() or self.cancel.is_set()
                or self.frame.cancel_event.is_set())

    def ready(self):
        if not self.alive or not self.current():
            raise ValueError(self.translate('The selected library or topic changed. Reopen this command.'))
        if self.busy or self.frame.working or getattr(self.frame, 'busy', False):
            raise ValueError(self.translate('Wait for the current operation or cancel it first.'))

    def report_error(self, error):
        if self.alive:
            self.view.report(self.translate('Research operation not completed: {error}', error=error))

    def _job(self, title, operation, done):
        self.ready()
        self.busy = True
        self.cancel.clear()
        epoch = self.epoch
        settled = False
        self.view.set_busy(True)
        self.view.report(self.translate(title) + '…')

        def finish():
            nonlocal settled
            if settled or not self.alive:
                return False
            settled = True
            self.busy = False
            self.view.set_busy(False)
            if not self.current():
                self.view.report(self.translate('The selected library or topic changed. Reopen this command.'))
                return False
            if self.stopped() or self.epoch != epoch:
                self.view.report(self.translate('Research operation cancelled. No result was published in this dialog.'))
                return False
            return True

        def failed(error):
            if finish():
                self.report_error(error)

        def complete(value):
            if finish():
                try:
                    done(value)
                except Exception as error:
                    self.report_error(error)

        def guarded():
            if self.stopped() or self.epoch != epoch:
                raise InterruptedError('Research operation cancelled before execution.')
            return operation()

        try:
            started = self.frame.run_job(self.translate(title), guarded, done=complete, failed=failed)
            if started is False or (not self.frame.working and not settled):
                failed(RuntimeError('The desktop worker did not start this operation.'))
        except Exception as error:
            failed(error)

    def load(self):
        def read():
            records = self.library.evidence(*self.active, cancelled=self.stopped)
            profiles = tuple(p for p in self.store.profiles() if eligible_profile(p))
            return records, profiles

        def done(value):
            self.records, self.profiles = value
            self.view.loaded(self.records, self.profiles)
            self.view.report(self.translate(
                'Choose quotations, enter a question or summary instruction, and select a local model. Nothing has been sent.'
                if self.profiles else
                'Add a local language-model connection in AI and API connections. No model is downloaded or started automatically.'))

        self._job('Loading saved source excerpts', read, done)

    def changed(self):
        self.epoch += 1
        self.prepared = self.reviewed = None
        self.last_result = None
        self.cited_sources = ()
        if self.busy:
            self.cancel.set()
        if self.alive:
            self.view.set_review('', ready=False)
            self.view.show_result('')
            self.view.set_citations(())
            self.view.report(self.translate('Inputs changed. Preview the selected sources again.'))

    def preview(self):
        try:
            self.ready()
            inputs = self.view.inputs(self.records, self.profiles)
            self.changed()

            def prepare():
                prepared = prepare_grounded_request(self.library, self.active[0], inputs.selections,
                    inputs.instruction, mode=inputs.mode,
                    language=getattr(self.frame, 'ui_language', 'en'), cancelled=self.stopped)
                if prepared.request is None:
                    return prepared, generate_grounded_answer(self.library, prepared, None, None,
                        profile_store=self.store, approval=None, operation_id=uuid4().hex,
                        cancelled=self.stopped)
                return prepared, None

            def done(value):
                prepared, empty = value
                if self.view.inputs(self.records, self.profiles).identity != inputs.identity:
                    self.changed()
                    return
                if empty is not None:
                    self.view.show_result(empty.render_text())
                    self.view.report(self.translate('No sources selected. No model request was made.'))
                    return
                self.prepared, self.reviewed = prepared, inputs.identity
                self.view.set_review(preview_text(prepared, self.translate), ready=inputs.profile is not None)
                self.view.report(self.translate(
                    'Preview ready. Review the exact excerpts and references, then approve one local request.'
                    if inputs.profile is not None else
                    'Select a local model connection, then preview the selected sources again.' if self.profiles else
                    'Add a local language-model connection in AI and API connections. No model is downloaded or started automatically.'))

            self._job('Preparing the exact research request', prepare, done)
        except Exception as error:
            self.report_error(error)

    def run(self):
        try:
            self.ready()
            inputs = self.view.inputs(self.records, self.profiles)
            prepared = self.prepared
            if (prepared is None or self.reviewed != inputs.identity or inputs.profile is None
                    or not eligible_profile(inputs.profile)):
                raise PermissionError(self.translate('Preview and approve the unchanged question, sources and model first.'))
            if not self.view.confirm(prepared, inputs.profile):
                self.view.report(self.translate('Request cancelled before approval. Nothing was sent.'))
                return
            self.ready()
            if (self.prepared is not prepared or self.reviewed != inputs.identity
                    or self.view.inputs(self.records, self.profiles).identity != inputs.identity):
                raise PermissionError(self.translate('Preview and approve the unchanged question, sources and model first.'))
            approval = JobApproval(uuid4().hex, inputs.profile.fingerprint,
                (prepared.request.fingerprint(inputs.profile),), mode='LOCAL_ONLY',
                max_calls=1, budget_micros=0, allow_loopback=True)
            # Consume review before queuing. Errors never permit an implicit retry.
            self.prepared = self.reviewed = None
            self.view.set_review(preview_text(prepared, self.translate), ready=False)
            operation_id = uuid4().hex

            def generate():
                return generate_grounded_answer(self.library, prepared, self.gateway_factory(), inputs.profile,
                    profile_store=self.store, approval=approval, operation_id=operation_id,
                    cancelled=self.stopped)

            def done(result):
                self.last_result = result
                cited = {support.source_id for claim in result.claims for support in claim.supports}
                self.cited_sources = tuple(source for source in result.sources if source.source_id in cited)
                self.view.show_result(result.render_text(), focus=True)
                self.view.set_citations(self.cited_sources)
                self.view.report(self.translate('Research result ready. Generated analysis remains separate from exact source quotations.'),
                                 focus=False)

            self._job('Requesting local research analysis', generate, done)
        except Exception as error:
            self.report_error(error)

    def open_citation(self, index):
        try:
            self.ready()
            if self.last_result is None or type(index) is not int or not 0 <= index < len(self.cited_sources):
                raise ValueError('Select a cited source first.')
            source = self.cited_sources[index]
            language = self.last_result.language

            def read():
                selection = EvidenceSelection(source.topic_id, source.evidence_id, source.checksum)
                fresh = prepare_grounded_request(self.library, self.active[0], (selection,),
                    'Show this selected saved source.', language=language,
                    cancelled=self.stopped)
                if not any(row.anchor == source.anchor for row in fresh.sources):
                    raise ValueError('The cited source changed. Prepare the research request again.')
                return source.citation + '\n\n' + source.anchor.quote

            def done(text):
                self.view.show_source(text, focus=True)
                self.view.report(self.translate('Cited source verified. The exact quotation and reference are shown.'),
                                 focus=False)

            self._job('Loading cited source', read, done)
        except Exception as error:
            self.report_error(error)

    def stop(self):
        if self.alive and self.busy:
            self.cancel.set()
            self.frame.cancel_event.set()
            self.view.report(self.translate('Cancellation requested. Waiting for the current operation to stop.'))

    def dispose(self):
        self.alive = False
        self.cancel.set()
        self.prepared = self.reviewed = None


class NativeGroundedResearch:
    def __init__(self, frame):
        import wx
        from .federated_search import _library_accessibility
        self.wx, self.frame = wx, frame
        self.t = t = dialog_translator(frame, UK)
        self.controller = GroundedResearchController(frame, self)
        self.window = wx.Dialog(frame, title=t('Answers from saved sources'), size=(900, 850),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.window.SetName(t('Answers from saved sources'))
        self.window.SetMinSize((700, 600))
        self.review_ready = False
        outer = wx.BoxSizer(wx.VERTICAL)
        description = wx.StaticText(self.window, label=t(
            'Choose saved quotations and a local model. Preview the exact material before approving one local request. Personal notes are excluded.'))
        description.Wrap(840)
        outer.Add(description, 0, wx.ALL | wx.EXPAND, 6)

        def field(label, create, *, proportion=0):
            caption = t(label)
            outer.Add(wx.StaticText(self.window, label=caption), 0, wx.LEFT | wx.RIGHT, 6)
            control = create()
            control.SetName(caption)
            outer.Add(control, proportion, wx.ALL | wx.EXPAND, 6)
            return control

        self.task = field('Task', lambda: wx.Choice(self.window,
            choices=[t('Answer a question'), t('Summarize selected evidence')]))
        self.task.SetSelection(0)
        self.instruction = field('Question or summary instructions', lambda: wx.TextCtrl(
            self.window, style=wx.TE_MULTILINE, size=(-1, 60)))
        self.instruction.SetMaxLength(MAX_INSTRUCTION_CHARS)
        self.model = field('Local model connection', lambda: wx.Choice(self.window, choices=[]))
        source_label = t('Saved quotations; Space selects, maximum {count}', count=MAX_SELECTIONS)
        self.evidence = field(source_label, lambda: wx.CheckListBox(self.window, choices=[], size=(-1, 95)))
        self._evidence_accessible = _library_accessibility(wx, self.evidence)
        self.source = field('Selected source excerpt and exact reference', lambda: wx.TextCtrl(
            self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 75)))
        self.review = field('Exact request preview', lambda: wx.TextCtrl(
            self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 90)), proportion=1)
        self.result = field('Generated analysis and cited evidence', lambda: wx.TextCtrl(
            self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 110)), proportion=1)
        self.citations = field('Cited sources; select to verify and read the quotation', lambda:
            wx.ListBox(self.window, choices=[], size=(-1, 55)))
        self.status = field('Research request status', lambda: wx.TextCtrl(
            self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 55)))
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.buttons = {}
        for key, label in (('settings', 'AI and API connections...'), ('preview', 'Preview selected sources'),
                           ('run', 'Approve one local request...'), ('stop', 'Stop'), ('close', 'Close')):
            button = wx.Button(self.window, id=wx.ID_CANCEL if key == 'close' else wx.ID_ANY, label=t(label))
            button.SetName(t(label))
            row.Add(button, 0, wx.ALL, 4)
            self.buttons[key] = button
        outer.Add(row, 0, wx.EXPAND)
        self.window.SetSizer(outer)
        self.window.SetEscapeId(wx.ID_CANCEL)
        self.buttons['preview'].Bind(wx.EVT_BUTTON, lambda event: self.controller.preview())
        self.buttons['run'].Bind(wx.EVT_BUTTON, lambda event: self.controller.run())
        self.buttons['stop'].Bind(wx.EVT_BUTTON, lambda event: self.controller.stop())
        self.buttons['settings'].Bind(wx.EVT_BUTTON, self.settings)
        self.buttons['close'].Bind(wx.EVT_BUTTON, self.close)
        self.window.Bind(wx.EVT_CLOSE, self.close)
        self.task.Bind(wx.EVT_CHOICE, self.task_changed)
        self.model.Bind(wx.EVT_CHOICE, lambda event: self.controller.changed())
        self.instruction.Bind(wx.EVT_TEXT, lambda event: self.controller.changed())
        self.evidence.Bind(wx.EVT_LISTBOX, self.source_selected)
        self.evidence.Bind(wx.EVT_CHECKLISTBOX, self.evidence_changed)
        self.citations.Bind(wx.EVT_LISTBOX, lambda event: self.controller.open_citation(self.citations.GetSelection()))
        self.set_busy(False)

    def report(self, text, *, focus=True):
        self.status.ChangeValue(text)
        self.status.SetInsertionPoint(0)
        if focus:
            self.status.SetFocus()

    def set_busy(self, busy):
        for control in (self.task, self.instruction, self.model, self.evidence, self.citations,
                        self.buttons['settings'], self.buttons['preview']):
            control.Enable(not busy)
        self.buttons['run'].Enable(not busy and self.review_ready)
        self.buttons['stop'].Enable(busy)

    def loaded(self, records, profiles):
        self.evidence.SetItems([self.t('Source {number}', number=index + 1) + ': ' +
            ' '.join(format_citation(record.anchor).split()) for index, record in enumerate(records)])
        self.model.SetItems([profile.name + '; ' + profile.endpoint + '; ' + profile.model for profile in profiles])
        # Selection is deliberate. Neither a source nor a model is auto-approved.
        self.model.SetSelection(self.wx.NOT_FOUND)
        self.instruction.SetFocus()

    def inputs(self, records, profiles):
        index, model = self.task.GetSelection(), self.model.GetSelection()
        if type(index) is not int or index not in (0, 1):
            raise ValueError(self.t('Choose a valid research task.'))
        if type(model) is not int or not -1 <= model < len(profiles):
            raise ValueError(self.t('Choose an available local language-model connection.'))
        selected = tuple(record for i, record in enumerate(records) if self.evidence.IsChecked(i))
        if len(selected) > MAX_SELECTIONS:
            raise ValueError(self.t('Choose at most {count} saved evidence records.', count=MAX_SELECTIONS))
        return ResearchInputs(tuple(EvidenceSelection(row.topic_id, row.evidence_id, row.checksum)
                                    for row in selected), self.instruction.GetValue(),
                              ('answer', 'summary')[index], profiles[model] if model >= 0 else None)

    def set_review(self, text, *, ready):
        self.review_ready = ready
        self.review.ChangeValue(text)
        self.review.SetInsertionPoint(0)
        self.buttons['run'].Enable(ready and not self.controller.busy)

    def show_result(self, text, *, focus=False):
        self.result.ChangeValue(text)
        self.result.SetInsertionPoint(0)
        if focus:
            self.result.SetFocus()

    def set_citations(self, sources):
        self.citations.SetItems([source.source_id + ': ' + source.citation for source in sources])

    def show_source(self, text, *, focus=False):
        self.source.ChangeValue(text)
        self.source.SetInsertionPoint(0)
        if focus:
            self.source.SetFocus()

    def confirm(self, prepared, profile):
        wx = self.wx
        message = self.t(
            'Send the reviewed question, {count} source excerpts and their references to {endpoint} using {model}?\n\nThis authorizes one local request. Personal notes and unselected sources are excluded. The response is generated analysis for your review.',
            count=len(prepared.sources), endpoint=profile.endpoint, model=profile.model)
        dialog = wx.Dialog(self.window, title=self.t('Approve this local research request'), size=(650, 330))
        dialog.SetName(self.t('Approve this local research request'))
        layout = wx.BoxSizer(wx.VERTICAL)
        label = self.t('Reviewed local request')
        layout.Add(wx.StaticText(dialog, label=label), 0, wx.ALL, 6)
        details = wx.TextCtrl(dialog, value=message, style=wx.TE_MULTILINE | wx.TE_READONLY)
        details.SetName(label)
        layout.Add(details, 1, wx.ALL | wx.EXPAND, 6)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        approve = wx.Button(dialog, id=wx.ID_OK, label=self.t('Approve one local request'))
        approve.SetName(self.t('Approve one local request'))
        cancel = wx.Button(dialog, id=wx.ID_CANCEL, label=self.t('Cancel'))
        cancel.SetName(self.t('Cancel'))
        cancel.SetDefault()
        for button in (approve, cancel):
            buttons.Add(button, 0, wx.ALL, 6)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        self.confirmation = (dialog, details, approve, cancel)
        cancel.SetFocus()
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            self.confirmation = None
            dialog.Destroy()

    def source_selected(self, event=None):
        index = self.evidence.GetSelection()
        records = self.controller.records
        text = '' if not 0 <= index < len(records) else '\n\n'.join(
            format_citation(anchor) + '\n' + anchor.quote for anchor in records[index].anchors)
        self.source.ChangeValue(text)
        self.source.SetInsertionPoint(0)

    def evidence_changed(self, event):
        self.controller.changed()
        self.source_selected()
        if self._evidence_accessible is not None:
            index = event.GetInt()
            if 0 <= index < self.evidence.GetCount():
                self.wx.Accessible.NotifyEvent(self.wx.ACC_EVENT_OBJECT_STATECHANGE,
                    self.evidence, self.wx.OBJID_CLIENT, index + 1)

    def task_changed(self, event=None):
        if self.task.GetSelection() == 1 and not self.instruction.GetValue().strip():
            self.instruction.ChangeValue(self.t(
                'Summarize the selected source excerpts and cite the evidence for each point.'))
        self.controller.changed()

    def settings(self, event=None):
        try:
            self.controller.ready()
            from .api_connections import show_api_connections
            show_api_connections(self.frame)
            self.controller.ready()
            self.controller.changed()
            self.controller.load()
        except Exception as error:
            self.controller.report_error(error)

    def close(self, event=None):
        if not self.controller.alive:
            return
        self.controller.dispose()
        self.window.EndModal(self.wx.ID_CANCEL)

    def show(self):
        try:
            self.controller.load()
            self.window.ShowModal()
        finally:
            self.controller.dispose()
            self.window.Destroy()


def open_grounded_research(frame):
    if frame.working or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
        raise ValueError(dialog_translator(frame, UK)('Wait for the current operation or cancel it first.'))
    if frame.active is None or frame.active[1] is None:
        raise ValueError(dialog_translator(frame, UK)('Open a research topic first.'))
    NativeGroundedResearch(frame).show()
