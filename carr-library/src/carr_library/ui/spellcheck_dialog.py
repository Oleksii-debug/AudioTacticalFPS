"""Explicit local spelling review within the existing narration editor."""
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from ..reader.narration import NarrationProject
from ..reader.spellcheck import SpellingReview, review_spelling, text_value, verify_dictionary
from .studio_dialog_language import accessible_caption, dialog_translator
from .language_setup import LANGUAGE_UK, choose_language_component


_SPELLING_LABELS = {
    "Review spelling in reading copy": "Перевірка правопису в копії для читання",
    "Selected &dictionary file": "Вибраний файл словника (&D)",
    "Review &scope": "Обсяг перевірки (&S)",
    "Whole reading copy": "Уся копія для читання",
    "Original selected text": "Початково виділений текст",
    "&Words to review": "Слова для перевірки (&W)",
    "Suggested rep&lacement": "Запропонована заміна (&L)",
    "Current word": "Поточне слово",
    "Proposed correction": "Запропоноване виправлення",
    "Spelling review status": "Стан перевірки правопису",
    "Choose dictionary…": "Вибрати словник…",
    "&Review spelling": "Перевірити правопис (&R)",
    "&Preview correction": "Переглянути виправлення (&P)",
    "&Apply reviewed correction": "Застосувати переглянуте виправлення (&A)",
    "&Undo last correction": "Скасувати останнє виправлення (&U)",
    "Cancel review": "Скасувати перевірку",
    "Close": "Закрити",
    "Choose your local Hunspell .aff/.dic pair. A saved choice is shown without running a review. Nothing is downloaded automatically. Suggestions depend on that dictionary and the reviewed Spylls backend; this is not a grammar check. Preview and apply one correction at a time; each change is undoable.": "Виберіть локальну пару файлів Hunspell .aff/.dic. Збережений вибір показано без запуску перевірки. Нічого не завантажується автоматично. Пропозиції залежать від словника та перевіреного рушія Spylls; це не перевірка граматики. Переглядайте й застосовуйте по одному виправленню; кожну зміну можна скасувати.",
    "Choose a same-name .aff/.dic pair that you are permitted to use. Review at most 200,000 characters and 3,000 words per operation. A partial result is identified explicitly.": "Виберіть дозволену пару файлів .aff/.dic з однаковою назвою. За одну операцію перевіряється не більше 200 000 символів і 3 000 слів. Частковий результат позначається явно.",
    "Choose Hunspell dictionary": "Вибрати словник Hunspell",
    "Hunspell dictionary (*.aff;*.dic)|*.aff;*.dic": "Словник Hunspell (*.aff;*.dic)|*.aff;*.dic",
    "Spelling review cancelled.": "Перевірку правопису скасовано.",
    "Finish or cancel the current reader operation first.": "Спочатку завершіть або скасуйте поточну операцію читалки.",
    "Choose the reading scope.": "Виберіть обсяг читання.",
    "The selected text changed. Close and select the passage again.": "Виділений текст змінився. Закрийте вікно й виділіть уривок знову.",
    "Choose a nonempty reading passage.": "Виберіть непорожній уривок для читання.",
    "The text, selection or dictionary choice changed. Review again.": "Текст, виділення або вибір словника змінилися. Повторіть перевірку.",
    "{number}. {word} — character {position}": "{number}. {word} — символ {position}",
    "Checked {checked} of {total} words; {issues} words need review. ": "Перевірено {checked} із {total} слів; слів для перегляду: {issues}. ",
    "The chosen scope was completely checked. ": "Вибраний обсяг повністю перевірено. ",
    "Partial result: the issue limit was reached. Review a smaller passage for the remainder. ": "Частковий результат: досягнуто ліміту зауважень. Для решти перевірте менший уривок. ",
    "Dictionary: {name}. ": "Словник: {name}. ",
    "Selected text. ": "Виділений текст. ",
    "Whole reading copy. ": "Уся копія для читання. ",
    "Review the current reading text before choosing a correction.": "Перевірте поточний текст для читання, перш ніж вибрати виправлення.",
    "Choose a word and one of its suggested corrections.": "Виберіть слово й одне із запропонованих виправлень.",
    "Review this one correction, then apply explicitly.": "Перегляньте це виправлення, а потім явно застосуйте його.",
    "Preview the current spelling correction first.": "Спочатку перегляньте поточне виправлення правопису.",
    "The spelling preview changed. Review it again.": "Попередній перегляд правопису змінився. Перегляньте його знову.",
    "One spelling correction applied to the reading copy. ": "Одне виправлення правопису застосовано до копії для читання. ",
    "No spelling correction is available to undo here.": "Тут немає виправлення правопису, яке можна скасувати.",
    "Spelling correction undone. ": "Виправлення правопису скасовано. ",
    "Cancelling spelling review. No correction is applied by cancellation.": "Скасування перевірки правопису. Скасування не застосовує виправлень.",
    "Waiting for the spelling worker to finish cleanup.": "Очікуємо завершення очищення процесу перевірки правопису.",
    "The selected library changed during spelling review.": "Вибрана бібліотека змінилася під час перевірки правопису.",
    "The reading copy or selection changed. Review spelling again.": "Копія для читання або виділення змінилися. Повторіть перевірку правопису.",
    "Choose a suggestion from this exact spelling review.": "Виберіть пропозицію саме з цієї перевірки правопису.",
    "Preview this spelling correction before applying it.": "Перегляньте це виправлення правопису перед застосуванням."
}


@dataclass(frozen=True)
class SpellingSnapshot:
    identity: int
    signature: int
    text: str
    selection: tuple[int, int]
    owner: object = field(compare=False, repr=False)
    project: NarrationProject = field(compare=False, repr=False)

    def __post_init__(self):
        if (type(self.identity) is not int or self.identity != id(self.owner)
                or not isinstance(self.project, NarrationProject)
                or self.signature != id(self.project) or type(self.text) is not str
                or type(self.selection) is not tuple or len(self.selection) != 2
                or any(type(value) is not int for value in self.selection)
                or not 0 <= self.selection[0] <= self.selection[1] <= len(self.text)):
            raise ValueError('Capture the current reading copy and its exact selection.')


def capture_spelling(controller, selection):
    from .narration_editor import NarrationController
    if not isinstance(controller, NarrationController):
        raise TypeError('Use the existing reading-copy controller.')
    controller.guard()
    return SpellingSnapshot(id(controller), id(controller.project), controller.pending_text,
                            selection, controller, controller.project)


@dataclass(frozen=True)
class SpellPreview:
    snapshot: SpellingSnapshot
    review: SpellingReview
    bounds: tuple[int, int]
    issue_index: int
    replacement: str

    @property
    def start(self):
        return self.bounds[0] + self.review.issues[self.issue_index].start

    @property
    def end(self):
        return self.bounds[0] + self.review.issues[self.issue_index].end


def preview_spelling(snapshot, review, bounds, issue_index, replacement):
    if (not isinstance(snapshot, SpellingSnapshot) or not isinstance(review, SpellingReview)
            or type(bounds) is not tuple or len(bounds) != 2
            or any(type(n) is not int for n in bounds)
            or not 0 <= bounds[0] < bounds[1] <= len(snapshot.text)
            or sha256(snapshot.text[bounds[0]:bounds[1]].encode('utf-8')).hexdigest() != review.text_sha256
            or type(issue_index) is not int or not 0 <= issue_index < len(review.issues)):
        raise ValueError('Review the current reading scope before choosing a correction.')
    text_value(replacement, 'Reviewed spelling replacement', maximum=128)
    issue = review.issues[issue_index]
    if (replacement not in issue.suggestions or replacement == issue.word
            or snapshot.text[bounds[0] + issue.start:bounds[0] + issue.end] != issue.word):
        raise ValueError('Choose a suggestion from this exact spelling review.')
    return SpellPreview(snapshot, review, bounds, issue_index, replacement)


def _current(controller, snapshot, current):
    from .narration_editor import NarrationController
    if (not isinstance(controller, NarrationController) or not isinstance(snapshot, SpellingSnapshot)
            or current != snapshot or controller is not snapshot.owner
            or controller.project is not snapshot.project
            or controller.pending_text != snapshot.text):
        raise ValueError('The reading copy or selection changed. Review spelling again.')
    controller.guard()


def apply_spelling_preview(controller, preview, current):
    if not isinstance(preview, SpellPreview):
        raise ValueError('Preview this spelling correction before applying it.')
    _current(controller, preview.snapshot, current)
    preview_spelling(current, preview.review, preview.bounds, preview.issue_index, preview.replacement)
    controller.apply(current.text[:preview.start] + preview.replacement + current.text[preview.end:],
                     label='Reviewed spelling correction')
    return True


def undo_spelling_preview(controller, applied, current):
    _current(controller, applied, current)
    controller.undo()
    return True


def create_spellcheck_dialog(parent, *, library_root, capture, apply, undo, guard,
                             run, cancel, stopped=lambda: False, request_close=None, wx_module=None):
    if wx_module is None:
        import wx as wx_module
    wx = wx_module
    tr = dialog_translator(parent, _SPELLING_LABELS | LANGUAGE_UK)

    class SpellcheckDialog(wx.Dialog):
        def __init__(self):
            super().__init__(parent, title=tr('Review spelling in reading copy'), size=(850, 740),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self._native_id, self._destroy_requested = self.GetId(), False
            self.alive, self.busy = True, False
            self.review = self.snapshot = self.bounds = self.preview = self.applied = None
            try:
                self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
                guard()
                self.initial = capture()
                panel = wx.ScrolledWindow(self, style=wx.VSCROLL)
                panel.SetScrollRate(0, 12)
                box = wx.BoxSizer(wx.VERTICAL)
                notice = wx.StaticText(panel, label=tr('Choose your local Hunspell .aff/.dic pair. '
                    'A saved choice is shown without running a review. Nothing is downloaded automatically. '
                    'Suggestions depend on that dictionary '
                    'and the reviewed Spylls backend; this is not a grammar check. '
                    'Preview and apply one correction at a time; each change is undoable.'))
                notice.Wrap(780); box.Add(notice, 0, wx.ALL | wx.EXPAND, 5)

                def field(label, factory=wx.TextCtrl, **kwargs):
                    label = tr(label)
                    box.Add(wx.StaticText(panel, label=label), 0, wx.ALL, 3)
                    control = factory(panel, **kwargs); control.SetName(accessible_caption(label))
                    box.Add(control, 0, wx.ALL | wx.EXPAND, 3)
                    return control

                self.dictionary = field('Selected &dictionary file')
                from ..preferences import selected_spelling_dictionary
                selection_error = False
                try:
                    saved_dictionary = selected_spelling_dictionary()
                except (OSError, ValueError, RuntimeError):
                    selection_error = True
                else:
                    if saved_dictionary is not None:
                        self.dictionary.ChangeValue(str(saved_dictionary))
                self.scope = field('Review &scope', wx.Choice, choices=[tr('Whole reading copy'), tr('Original selected text')])
                self.scope.SetSelection(int(self.initial.selection[0] != self.initial.selection[1]))
                self.issues = field('&Words to review', wx.Choice, choices=[])
                self.suggestions = field('Suggested rep&lacement', wx.Choice, choices=[])
                self.before = field('Current word', style=wx.TE_READONLY)
                self.after = field('Proposed correction', style=wx.TE_READONLY)
                self.status = field('Spelling review status', style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 140))
                panel.SetSizer(box)
                layout = wx.BoxSizer(wx.VERTICAL); layout.Add(panel, 1, wx.EXPAND)
                self.buttons = {}
                for row in ((('choose', 'Choose dictionary…', self.on_choose),
                             ('dictionary_setup', 'Install dictionary...', self.on_dictionary_setup),
                             ('review', '&Review spelling', self.on_review)),
                            (('preview', '&Preview correction', self.on_preview),
                             ('apply', '&Apply reviewed correction', self.on_apply),
                             ('undo', '&Undo last correction', self.on_undo)),
                            (('cancel', 'Cancel review', self.on_cancel), ('close', 'Close', self.on_close))):
                    line = wx.BoxSizer(wx.HORIZONTAL)
                    for key, label, handler in row:
                        label = tr(label)
                        button = wx.Button(self, label=label); button.SetName(accessible_caption(label))
                        button.Bind(wx.EVT_BUTTON, handler)
                        self.buttons[key] = button; line.Add(button, 0, wx.ALL, 3)
                    layout.Add(line, 0, wx.EXPAND)
                self.SetSizer(layout); panel.FitInside()
                self.dictionary.Bind(wx.EVT_TEXT, self.on_change)
                self.scope.Bind(wx.EVT_CHOICE, self.on_change)
                self.issues.Bind(wx.EVT_CHOICE, self.on_issue)
                self.suggestions.Bind(wx.EVT_CHOICE, self.on_suggestion)
                self.Bind(wx.EVT_CLOSE, self.on_close)
                self.report('Choose a same-name .aff/.dic pair that you are permitted to use. '
                    'Review at most 200,000 characters and 3,000 words per operation. '
                    'A partial result is identified explicitly.')
                if selection_error:
                    self.report('The saved language component choice could not be read. Choose a local component or install it again.')
                self.controls(); self.dictionary.SetFocus()

            except BaseException:
                try:
                    self.Destroy()
                except Exception:
                    pass
                raise

        def report(self, value):
            if self.alive:
                self.status.ChangeValue(tr(str(value)))

        def controls(self):
            if not self.alive:
                return
            for control in (self.dictionary, self.scope, self.issues, self.suggestions):
                control.Enable(not self.busy)
            for key, button in self.buttons.items():
                button.Enable(not self.busy if key not in ('close', 'cancel') else key == 'close' or self.busy)
            self.buttons['apply'].Enable(not self.busy and self.preview is not None)
            self.buttons['undo'].Enable(not self.busy and self.applied is not None)

        def form(self):
            return self.dictionary.GetValue(), self.scope.GetSelection()

        def stopping(self):
            return not self.alive or cancel.is_set() or stopped()

        def invalidate(self):
            self.review = self.preview = self.snapshot = self.bounds = None
            if self.alive:
                self.issues.Clear(); self.suggestions.Clear()
                self.before.ChangeValue(''); self.after.ChangeValue('')

        def on_change(self, event=None):
            if self.alive:
                self.invalidate(); self.controls()

        def on_choose(self, event=None):
            if self.busy or not self.alive:
                return
            chooser = None
            try:
                guard()
                chooser = wx.FileDialog(self, tr('Choose Hunspell dictionary'),
                    wildcard=tr('Hunspell dictionary (*.aff;*.dic)|*.aff;*.dic'),
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                result = chooser.ShowModal()
                if not self.alive or not chooser or result != wx.ID_OK:
                    return
                path = chooser.GetPath()
                guard()
                if self.alive:
                    self.dictionary.SetValue(path)
            except Exception as exc:
                self.report(exc)
            finally:
                if chooser:
                    chooser.Destroy()

        def on_dictionary_setup(self, event=None):
            if self.busy or not self.alive:
                return
            try:
                def current():
                    guard()
                    return self.alive and not self.busy
                selected = choose_language_component(self, wx, current=current)
                if selected is None or not current():
                    return
                approved_plan, destination = selected
                from ..reader.language_setup import install
                cancel.clear()
                self.report('Downloading and verifying the selected language component. Cancel remains available.')
                def installed(root):
                    name = 'uk_UA.aff' if approved_plan['component'] == 'uk-dictionary' else 'en_US.aff'
                    self.dictionary.SetValue(str(root / name))
                    self.invalidate()
                    self.report('The dictionary is installed and selected. Choose Review spelling to check the current passage.')
                self.begin(lambda: install(library_root, destination, approved_plan, approved=True,
                                          cancelled=self.stopping), installed)
            except Exception as exc:
                self.report(exc)
                self.controls()

        def begin(self, work, done):
            if self.busy or not self.alive:
                return False
            self.busy = True; self.controls()
            def completed(value):
                self.busy = False
                if not self.alive:
                    return
                try:
                    if self.stopping():
                        raise InterruptedError('Spelling review cancelled.')
                    guard(); done(value)
                except Exception as exc:
                    self.report(exc)
                self.controls()
            def failed(error):
                self.busy = False
                if self.alive:
                    self.report(error); self.controls()
            try:
                guard()
                if run(work, completed, on_failed=failed) is False:
                    failed('Finish or cancel the current reader operation first.')
                    return False
            except Exception as exc:
                failed(exc); return False
            return True

        def on_review(self, event=None):
            if self.busy or not self.alive:
                return
            try:
                guard(); snapshot, form = capture(), self.form()
                if form[1] not in (0, 1):
                    raise ValueError('Choose the reading scope.')
                bounds = (0, len(snapshot.text))
                if form[1]:
                    if (snapshot.identity != self.initial.identity or snapshot.signature != self.initial.signature
                            or snapshot.text != self.initial.text):
                        raise ValueError('The selected text changed. Close and select the passage again.')
                    bounds = self.initial.selection
                if bounds[0] == bounds[1]:
                    raise ValueError('Choose a nonempty reading passage.')
                self.invalidate()
                def done(review):
                    if capture() != snapshot or self.form() != form:
                        raise ValueError('The text, selection or dictionary choice changed. Review again.')
                    self.review, self.snapshot, self.bounds = review, snapshot, bounds
                    self.issues.SetItems([tr('{number}. {word} — character {position}', number=i + 1,
                                             word=item.word, position=bounds[0] + item.start + 1)
                                          for i, item in enumerate(review.issues)])
                    if review.issues:
                        self.issues.SetSelection(0); self.on_issue()
                    status = tr('Checked {checked} of {total} words; {issues} words need review. ',
                                checked=review.checked_tokens, total=review.total_tokens, issues=len(review.issues))
                    status += tr('The chosen scope was completely checked. ' if review.complete else
                                 'Partial result: the issue limit was reached. Review a smaller passage for the remainder. ')
                    status += tr('Dictionary: {name}. ', name=review.dictionary.aff_path.name)
                    status += tr('Selected text. ' if form[1] else 'Whole reading copy. ')
                    self.report(status + review.notice)
                self.begin(lambda: review_spelling(snapshot.text[bounds[0]:bounds[1]], form[0],
                    library_root=library_root, cancelled=self.stopping), done)
            except Exception as exc:
                self.report(exc); self.controls()

        def on_issue(self, event=None):
            if not self.alive or self.busy:
                return
            self.preview = None
            index = self.issues.GetSelection()
            values = ()
            if self.review is not None and 0 <= index < len(self.review.issues):
                values = self.review.issues[index].suggestions
            self.suggestions.SetItems(list(values))
            if values:
                self.suggestions.SetSelection(0)
            self.before.ChangeValue(''); self.after.ChangeValue(''); self.controls()

        def on_suggestion(self, event=None):
            if self.alive and not self.busy:
                self.preview = None; self.after.ChangeValue(''); self.controls()

        def on_preview(self, event=None):
            if self.busy or not self.alive:
                return
            try:
                guard()
                if self.review is None or capture() != self.snapshot:
                    raise ValueError('Review the current reading text before choosing a correction.')
                index, suggestion = self.issues.GetSelection(), self.suggestions.GetSelection()
                if not 0 <= index < len(self.review.issues) or not 0 <= suggestion < len(self.review.issues[index].suggestions):
                    raise ValueError('Choose a word and one of its suggested corrections.')
                self.preview = preview_spelling(self.snapshot, self.review, self.bounds, index,
                                                 self.review.issues[index].suggestions[suggestion])
                self.before.ChangeValue(self.review.issues[index].word)
                self.after.ChangeValue(self.preview.replacement)
                self.report('Review this one correction, then apply explicitly.')
            except Exception as exc:
                self.report(exc)
            self.controls()

        def on_apply(self, event=None):
            if self.busy or not self.alive:
                return
            try:
                guard()
                preview, form = self.preview, self.form()
                if preview is None or capture() != preview.snapshot:
                    raise ValueError('Preview the current spelling correction first.')
                def done(_):
                    if self.preview is not preview or capture() != preview.snapshot or self.form() != form:
                        raise ValueError('The spelling preview changed. Review it again.')
                    self.applied, warning = apply(preview)
                    if not self.alive:
                        return
                    self.initial = self.applied
                    self.scope.SetSelection(0); self.invalidate()
                    self.report(tr('One spelling correction applied to the reading copy. ') + warning)
                self.begin(lambda: verify_dictionary(preview.review.dictionary, cancelled=self.stopping), done)
            except Exception as exc:
                self.report(exc); self.controls()

        def on_undo(self, event=None):
            if self.busy or not self.alive:
                return
            try:
                guard()
                if self.applied is None:
                    raise ValueError('No spelling correction is available to undo here.')
                warning = undo(self.applied)
                if not self.alive:
                    return
                self.applied = None; self.initial = capture()
                self.scope.SetSelection(0); self.invalidate()
                self.report(tr('Spelling correction undone. ') + warning)
            except Exception as exc:
                self.report(exc)
            self.controls()

        def on_cancel(self, event=None):
            if self.alive and self.busy:
                cancel.set(); self.report('Cancelling spelling review. No correction is applied by cancellation.')

        def dispose(self):
            self.alive = False
            if getattr(self, 'busy', False):
                cancel.set()

        def on_destroy(self, event):
            if event.GetId() == self._native_id:
                self._destroy_requested = True; self.dispose()
            event.Skip()

        def Destroy(self):
            self.dispose()
            if getattr(self, '_destroy_requested', False) or not self:
                return False
            self._destroy_requested = True
            return super().Destroy()

        def finish_close(self):
            self.dispose()
            if self:
                if self.IsModal():
                    self.EndModal(wx.ID_CANCEL)
                else:
                    self.Hide()

        def on_close(self, event=None):
            if not self.alive:
                return
            if request_close is None or request_close():
                if self.alive:
                    self.finish_close()
            elif event is not None and callable(getattr(event, 'CanVeto', None)) and event.CanVeto():
                event.Veto()

    return SpellcheckDialog()



def show_spellcheck_dialog(parent, *, frame, library_root, capture, apply, undo,
                          guard, wx_module=None, on_ready=None):
    """Reuse the current frame executor and close only after native cleanup."""
    if wx_module is None:
        import wx as wx_module
    wx = wx_module
    from .transcription_dialog import TranscriptionSession
    root = Path(library_root).absolute()
    if Path(frame.library.root).absolute() != root:
        raise ValueError('Spelling review belongs to the currently selected library.')
    holder = {}

    def check():
        guard()
        session = holder.get('session')
        if session is not None:
            session.guard()
            if session.root != root:
                raise InterruptedError('The selected library changed during spelling review.')

    def report(error):
        if 'view' in holder:
            holder['view'].report(error)

    def run(work, done, *, on_failed):
        session = holder['session']
        def perform():
            try:
                return True, work()
            except Exception as exc:
                from ..audio.capture_types import AudioCleanupPending
                if isinstance(exc, AudioCleanupPending):
                    from ..audio.capture_process import wait_for_cleanup
                    wx.CallAfter(report, 'Waiting for the spelling worker to finish cleanup.')
                    wait_for_cleanup(exc)
                return False, exc
        def completed(result):
            succeeded, value = result
            done(value) if succeeded else on_failed(value)
        return session.submit('Review spelling', perform, completed, kind='spelling')

    def stopping():
        session = holder.get('session')
        return session is not None and session.stopped()

    def close():
        session = holder.get('session')
        return session is None or session.request_close()

    # Build the view without importing an optional backend on the GUI thread.
    # Construction failures dispose any partly created native controls below.
    import threading
    cancellation = threading.Event()
    view = create_spellcheck_dialog(parent, library_root=root, capture=capture,
        apply=apply, undo=undo, guard=check, run=run, cancel=cancellation,
        stopped=stopping, request_close=close, wx_module=wx)
    holder['view'] = view
    try:
        session = TranscriptionSession(frame, dispatch=wx.CallAfter, changed=view.controls,
            report=report, close=view.finish_close, request_stop=cancellation.set)
        session.cancel = cancellation
        holder['session'] = session
        check()
        if on_ready is not None:
            wx.CallAfter(on_ready, view, session)
        view.ShowModal()
    finally:
        cancellation.set()
        # Forced destruction invalidates queued UI callbacks. Native process
        # cleanup and its stage/resource lease remain owned by run_process.
        if 'session' in holder:
            holder['session'].closed = True
        view.Destroy()


def spelling_frame(parent, library_root):
    """Locate the existing executor; nested reader modals never create another."""
    root, seen, current = Path(library_root).absolute(), set(), parent
    for _ in range(64):
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        if callable(getattr(current, 'run_job', None)) and getattr(current, 'library', None) is not None:
            if Path(current.library.root).absolute() != root:
                raise ValueError('The reading copy belongs to a different selected library.')
            return current
        get_parent = getattr(current, 'GetParent', None)
        current = get_parent() if callable(get_parent) else None
    raise ValueError('Open spelling review from the current library reading window.')
