"""Accessible local research drafts through the ordinary academic workspace."""
from dataclasses import dataclass
from uuid import uuid4

from ..providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway
from ..research.local_answers import (ResearchDraft, generate_research, prepare_research,
                                      render_research, research_request,
                                      research_source_labels, save_research)
from .studio_dialog_language import dialog_translator
from .research_actions import localize_dialog_buttons


COMMAND_ID = 'research.local_draft'
TITLE = 'Answer or summarize saved evidence'
_UK = {
    TITLE: 'Відповідь або підсумок за збереженими доказами',
    'Question or summary focus': 'Запитання або тема підсумку',
    'Research task': 'Дослідницьке завдання',
    'Answer a question': 'Відповісти на запитання',
    'Summarize saved evidence': 'Підсумувати збережені докази',
    'Summarize the saved evidence.': 'Підсумуйте збережені докази.',
    'Choose answer or summary.': 'Виберіть відповідь або підсумок.',
    'Local research model': 'Локальна модель для дослідження',
    'Choose an existing local model. No model is downloaded or started here.': 'Виберіть наявну локальну модель. Моделі тут не завантажуються й не запускаються.',
    'Configure a local language-model profile in AI and API connections first.': 'Спочатку налаштуйте профіль локальної мовної моделі в підключеннях ШІ та API.',
    'Choose a valid local profile.': 'Виберіть чинний локальний профіль.',
    'Review the exact local research request': 'Перегляньте точний локальний дослідницький запит',
    'Send these source titles, edition labels, saved excerpts and the question to {endpoint} using {model}? Research notes are excluded.': 'Надіслати ці назви джерел, позначення видань, збережені уривки й запитання до {endpoint} для моделі {model}? Дослідницькі нотатки не передаються.',
    'Source title: {value}': 'Назва джерела: {value}',
    'Edition: {value}': 'Видання: {value}',
    'Not recorded': 'Не зазначено',
    'Exact excerpts approved for this local request': 'Точні уривки, дозволені для цього локального запиту',
    'Generate &locally': 'Створити локально (&L)',
    'Cancel': 'Скасувати',
    'Generated research draft and original evidence': 'Згенерована дослідницька чернетка та оригінальні докази',
    'Save as a &new research note': 'Зберегти як нову дослідницьку нотатку (&N)',
    'Close': 'Закрити',
    'Local research cancelled. No model request was sent.': 'Локальне дослідження скасовано. Запит до моделі не надсилався.',
    'Research draft closed. Saved notes are unchanged.': 'Дослідницьку чернетку закрито. Збережені нотатки не змінено.',
    'Research draft saved as a new note. Reopen it in saved research without contacting the model.': 'Дослідницьку чернетку збережено як нову нотатку. Відкрийте її у збережених дослідженнях без звернення до моделі.',
    'Local research unavailable: {error}': 'Локальне дослідження недоступне: {error}',
}


def _tr(frame, message, **values):
    return dialog_translator(frame, _UK)(message, **values)


def make_question_dialog(frame):
    import wx
    tr = dialog_translator(frame, _UK)
    dialog = wx.Dialog(frame, title=tr(TITLE), size=(620, 400))
    dialog.SetName(tr(TITLE))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=tr('Question or summary focus')), 0, wx.ALL, 8)
    question = wx.TextCtrl(dialog, style=wx.TE_MULTILINE)
    question.SetName(tr('Question or summary focus'))
    layout.Add(question, 1, wx.EXPAND | wx.ALL, 8)
    layout.Add(wx.StaticText(dialog, label=tr('Research task')), 0, wx.LEFT | wx.RIGHT, 8)
    mode = wx.Choice(dialog, choices=[tr('Answer a question'), tr('Summarize saved evidence')])
    mode.SetName(tr('Research task'))
    mode.SetSelection(0)
    layout.Add(mode, 0, wx.EXPAND | wx.ALL, 8)
    layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALIGN_RIGHT | wx.ALL, 8)
    dialog.SetSizer(layout)
    localize_dialog_buttons(dialog, frame, wx)
    dialog.SetEscapeId(wx.ID_CANCEL)
    dialog.question, dialog.mode = question, mode
    question.SetFocus()
    return dialog


def make_text_dialog(frame, *, title, name, value, affirmative, enabled=True):
    import wx
    tr = dialog_translator(frame, _UK)
    dialog = wx.Dialog(frame, title=tr(title), size=(820, 650),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    dialog.SetName(tr(title))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(wx.StaticText(dialog, label=tr(name)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
    text = wx.TextCtrl(dialog, value=value, style=wx.TE_MULTILINE | wx.TE_READONLY)
    text.SetName(tr(name))
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    buttons = wx.BoxSizer(wx.HORIZONTAL)
    accept = wx.Button(dialog, wx.ID_OK, label=tr(affirmative))
    accept.SetName(tr(affirmative).replace('&', ''))
    accept.Enable(enabled)
    close = wx.Button(dialog, wx.ID_CANCEL, label=tr('Close' if affirmative.startswith('Save') else 'Cancel'))
    close.SetDefault()
    buttons.Add(accept, 0, wx.ALL, 5)
    buttons.Add(close, 0, wx.ALL, 5)
    layout.Add(buttons, 0, wx.ALIGN_RIGHT | wx.ALL, 5)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CANCEL)
    dialog.text, dialog.accept = text, accept
    text.SetInsertionPoint(0)
    text.SetFocus()
    return dialog


class ResearchDialogs:
    def options(self, frame):
        import wx
        dialog = make_question_dialog(frame)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            index = dialog.mode.GetSelection()
            if type(index) is not int or index not in (0, 1):
                raise ValueError(_tr(frame, 'Choose answer or summary.'))
            question = dialog.question.GetValue()
            if index == 1 and not question.strip():
                question = _tr(frame, 'Summarize the saved evidence.')
            return question, ('answer', 'summary')[index]
        finally:
            dialog.Destroy()

    def profile(self, frame, profiles):
        import wx
        from ..research.local_model_profile import matches_profile
        dialog = wx.SingleChoiceDialog(frame,
            _tr(frame, 'Choose an existing local model. No model is downloaded or started here.'),
            _tr(frame, 'Local research model'),
            [p.name + '; ' + p.endpoint + '; ' + p.model for p in profiles])
        dialog.SetName(_tr(frame, 'Local research model'))
        preferred = next((index for index, profile in enumerate(profiles)
                          if matches_profile(profile)), None)
        if preferred is not None:
            dialog.SetSelection(preferred)
        try:
            localize_dialog_buttons(dialog, frame, wx)
            if dialog.ShowModal() != wx.ID_OK:
                return None
            index = dialog.GetSelection()
            if type(index) is not int or not 0 <= index < len(profiles):
                raise ValueError(_tr(frame, 'Choose a valid local profile.'))
            return profiles[index]
        finally:
            dialog.Destroy()

    def approve(self, frame, selected, profile):
        import wx
        value = _tr(frame, 'Send these source titles, edition labels, saved excerpts and the question to {endpoint} using {model}? Research notes are excluded.',
                    endpoint=profile.endpoint, model=profile.model)
        value += '\n\n' + selected.question
        for row in selected.sources:
            labels = research_source_labels(row.anchor)
            display = {name: (_tr(frame, 'Not recorded') if label is None else label)
                       for name, label in labels.items()}
            value += ('\n\n' + row.key + ':\n' +
                _tr(frame, 'Source title: {value}', value=display['title']) + '\n' +
                _tr(frame, 'Edition: {value}', value=display['edition']) + '\n' + row.anchor.quote)
        dialog = make_text_dialog(frame, title='Review the exact local research request',
            name='Exact excerpts approved for this local request', value=value,
            affirmative='Generate &locally')
        try:
            return dialog.ShowModal() == wx.ID_OK
        finally:
            dialog.Destroy()

    def review(self, frame, draft):
        import wx
        dialog = make_text_dialog(frame, title=TITLE,
            name='Generated research draft and original evidence', value=render_research(draft),
            affirmative='Save as a &new research note', enabled=bool(draft.input.sources))
        try:
            return dialog.ShowModal() == wx.ID_OK and bool(draft.input.sources)
        finally:
            dialog.Destroy()


@dataclass(frozen=True)
class _DraftStageResult:
    # The answer/abstain verdict is not a worker progress state. This receipt
    # intentionally has no status: late Stop can still suppress draft review.
    draft: ResearchDraft


@dataclass(frozen=True)
class _SavedStageResult:
    # Only constructed after save_research returns its committed note identity.
    # A late Stop must not report a successfully published note as cancelled.
    identity: str
    status = 'saved'


class ResearchActions:
    def __init__(self, frame, dialogs=None, *, gateway_factory=None):
        from .academic_tools import AcademicActions
        self.frame, self.scope_actions = frame, AcademicActions(frame)
        self.dialogs = dialogs or ResearchDialogs()
        self.gateway_factory = gateway_factory or (lambda path: ProviderGateway(BudgetLedger(path)))
        self._action = None

    def _error(self, error):
        self.frame.report(_tr(self.frame, 'Local research unavailable: {error}', error=error))

    def _cancelled(self, action):
        return self._action is not action or self.frame.cancel_event.is_set()

    def _continue(self, action, scope):
        if self._action is not action or not self.scope_actions._current(scope):
            return False
        if self.frame.cancel_event.is_set():
            # run_job clears the shared event for each new stage. Settle this
            # action before another job or a modal can make an old callback live.
            self._action = None
            return False
        return True

    def open(self, event=None):
        try:
            scope = self.scope_actions._scope(topic=True)
            action = self._action = object()
            options = self.dialogs.options(self.frame)
            if self._action is not action:
                return
            if options is None:
                self._action = None
                self.frame.report(_tr(self.frame, 'Local research cancelled. No model request was sent.'))
                return
            self.scope_actions._require_current(scope)
            question, mode = options
            language = getattr(self.frame, 'ui_language', 'en')
            def prepare():
                self.scope_actions._require_current(scope)
                return prepare_research(scope.library, scope.workspace, scope.topic, question,
                    mode=mode, language=language, cancelled=lambda: self._cancelled(action))
            def prepared(selected):
                if self._continue(action, scope):
                    try:
                        self._generate(scope, selected, action)
                    except Exception as exc:
                        self._error(exc)
            self.frame.run_job('Preparing local research evidence', prepare, prepared)
        except Exception as exc:
            self._error(exc)

    def _generate(self, scope, selected, action):
        if not self._continue(action, scope):
            return
        store = profile = approval = gateway = None
        operation = uuid4().hex
        if selected.sources:
            store = ProfileStore(scope.library.root / 'api-connections.json')
            profiles = tuple(p for p in store.profiles() if p.local
                and p.provider == 'openai-compatible' and p.capabilities == ('llm',))
            if not profiles:
                raise ValueError(_tr(self.frame, 'Configure a local language-model profile in AI and API connections first.'))
            profile = self.dialogs.profile(self.frame, profiles)
            if not self._continue(action, scope):
                return
            self.scope_actions._require_current(scope)
            if profile is None:
                self._action = None
                return
            if profile not in profiles:
                raise ValueError(_tr(self.frame, 'Choose a valid local profile.'))
            approved = self.dialogs.approve(self.frame, selected, profile)
            if not self._continue(action, scope):
                return
            if not approved:
                self._action = None
                self.frame.report(_tr(self.frame, 'Local research cancelled. No model request was sent.'))
                return
            self.scope_actions._require_current(scope)
            request = research_request(selected)
            approval = JobApproval(uuid4().hex, profile.fingerprint,
                (request.fingerprint(profile),), allow_loopback=True)
            gateway = self.gateway_factory(scope.library.root / 'api-operations.sqlite')
        def generate():
            self.scope_actions._require_current(scope)
            return _DraftStageResult(generate_research(scope.library, selected, gateway, profile,
                approval=approval, operation_id=operation, profile_store=store,
                cancelled=lambda: self._cancelled(action)))
        def done(result):
            if not self._continue(action, scope):
                return
            try:
                draft = result.draft
                accepted = self.dialogs.review(self.frame, draft)
                if not self._continue(action, scope):
                    return
                if not accepted:
                    self._action = None
                    self.frame.report(_tr(self.frame, 'Research draft closed. Saved notes are unchanged.'))
                    return
                self.scope_actions._require_current(scope)
                def save():
                    self.scope_actions._require_current(scope)
                    return _SavedStageResult(save_research(
                        scope.library, draft, cancelled=lambda: self._cancelled(action)))
                def saved(result):
                    # A returned save receipt means publication already committed;
                    # late Stop must not hide that result or cause another save.
                    if self._action is action and self.scope_actions._current(scope):
                        self._action = None
                        self.frame.report(_tr(self.frame, 'Research draft saved as a new note. Reopen it in saved research without contacting the model.'))
                self.frame.run_job('Saving generated research note', save, saved)
            except Exception as exc:
                self._error(exc)
        if self._continue(action, scope):
            self.frame.run_job('Generating local research draft', generate, done)


def install_research_answers(frame, menu):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    actions = ResearchActions(frame)
    item = menu.Append(wx.ID_ANY, TITLE + '...')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    register_menu_command(frame, CommandSpec(COMMAND_ID, TITLE, 'main'), item)
    frame.research_answer_actions = actions
    return actions
