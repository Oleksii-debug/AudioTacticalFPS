"""Optional timed presentation of the current reader's exact source text."""
from time import monotonic

from ..reader.pacing import MAX_TEXT_CHARACTERS, PaceOptions, PacedText
from .reader_appearance import ReaderAppearance
from .studio_dialog_language import accessible_caption, dialog_translator


_PACED_LABELS = {
    "Paced reading — exact source text": "Темпове читання — точний текст джерела",
    "Optional visual pacing; no speech or text changes. Words are exact whitespace-delimited source tokens. Start is explicit. A delayed timer never skips unseen groups. Close restores the earlier selection.": "Необов’язкове відображення тексту в заданому темпі; без озвучення або зміни тексту. Слова — точні фрагменти джерела, розділені пробільними символами. Запуск лише за явною командою. Затримка таймера не пропускає невідображені групи. Закриття відновлює попереднє виділення.",
    "Source &range": "Діапазон джерела (&R)",
    "Selected text": "Виділений текст",
    "From the initial cursor": "Від початкової позиції курсора",
    "Whole current text section": "Увесь поточний розділ тексту",
    "&Words per minute": "Слів за хвилину (&W)",
    "Words per &group": "Слів у групі (&G)",
    "Current exact source group": "Поточна точна група джерела",
    "Press Start or Next.": "Натисніть «Почати» або «Далі».",
    "Pacing status": "Стан темпового читання",
    "Ready; the source selection is unchanged.": "Готово; виділення джерела не змінено.",
    "&Start / resume": "Почати / продовжити (&S)",
    "&Pause": "Призупинити (&P)",
    "Pre&vious": "Назад (&V)",
    "&Next": "Далі (&N)",
    "S&top and rewind": "Зупинити й повернутися на початок (&T)",
    "&Close": "Закрити (&C)",
    "Group {index} of {total}; source characters {start}–{end}. {state}.": "Група {index} з {total}; символи джерела {start}–{end}. {state}.",
    "Playing": "Відтворення",
    "Paused": "Призупинено",
    "Ready": "Готово",
    "Complete": "Завершено",
    "Reopen paced reading for the current source.": "Відкрийте темпове читання заново для поточного джерела.",
    "The source reader has closed.": "Читалку джерела закрито.",
    "The source text changed. Reopen paced reading.": "Текст джерела змінився. Відкрийте темпове читання заново.",
    "Choose an explicit source range.": "Явно виберіть діапазон джерела.",
    "The pacing timer could not start. Press Start to retry.": "Не вдалося запустити таймер. Натисніть «Почати», щоб повторити.",
    "Paused at the current exact source group. Start resumes here.": "Призупинено на поточній точній групі джерела. Команда «Почати» продовжить звідси.",
    "The chosen range is complete. No source words were skipped.": "Вибраний діапазон завершено. Жодного слова джерела не пропущено.",
    "Stopped and rewound; the earlier reader selection is restored.": "Зупинено й повернуто на початок; попереднє виділення в читалці відновлено.",
    "Settings changed. Press Start to use the reviewed range and pace.": "Налаштування змінено. Натисніть «Почати», щоб застосувати перевірений діапазон і темп.",
    "Choose a pacing rate between 40 and 1200 words per minute.": "Виберіть темп від 40 до 1200 слів за хвилину.",
    "Choose one to five source words per displayed group.": "Виберіть від одного до п’яти слів джерела в групі.",
    "Choose a current text section of at most 200,000 characters.": "Виберіть поточний розділ тексту обсягом не більше 200 000 символів.",
    "Paced reading requires valid Unicode source text.": "Темпове читання потребує коректного тексту Unicode.",
    "Paced reading requires the current exact reader selection.": "Темпове читання потребує точного поточного виділення читалки.",
    "Choose a nonempty exact source range and reviewed pacing settings.": "Виберіть непорожній точний діапазон джерела й перевірені налаштування темпу.",
    "Choose a smaller range with at most 50,000 source words.": "Виберіть менший діапазон, не більше 50 000 слів джерела.",
    "The selected source range contains no visible words.": "Вибраний діапазон не містить видимих слів.",
    "A finite monotonic presentation time is required.": "Потрібен скінченний монотонний час відображення.",
    "Choose the previous or next source group.": "Виберіть попередню або наступну групу джерела.",
    "The source reader is closing.": "Читалка джерела закривається.",
    "The visible source changed. Reopen paced reading.": "Відображене джерело змінилося. Відкрийте темпове читання заново.",
    "The source changed. Reopen paced reading.": "Джерело змінилося. Відкрийте темпове читання заново.",
    "The source changed. The current selection was kept.": "Джерело змінилося. Поточне виділення збережено.",
    "The reading editor is closed.": "Редактор читання закрито.",
    "The visible reading copy changed. Reopen paced reading.": "Відображена копія для читання змінилася. Відкрийте темпове читання заново.",
    "The source text changed. The current selection was kept.": "Текст джерела змінився. Поточне виділення збережено.",
}


def _cleanup_paced_actions(actions, *, primary=None):
    """Attempt each independent cleanup once without masking the first error."""
    error = primary
    for label, action in actions:
        try:
            action()
        except BaseException as exc:
            if error is None:
                error = exc
            else:
                notes = tuple(getattr(exc, '__notes__', ())) if exc is not error else ()
                error.add_note(f'Paced reading {label} also failed ({type(exc).__name__}).')
                for note in notes:
                    error.add_note(note)
    if primary is None and error is not None:
        raise error


def create_paced_reader(parent, root, text, selection, *, current_text, highlight,
                        restore_selection, guard=lambda: None, wx_module=None):
    if wx_module is None:
        import wx as wx_module
    wx = wx_module
    translate = dialog_translator(parent, _PACED_LABELS)
    if type(text) is not str or not 0 < len(text) <= MAX_TEXT_CHARACTERS or '\0' in text:
        raise ValueError(translate('Choose a current text section of at most 200,000 characters.'))
    try:
        text.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError(translate('Paced reading requires valid Unicode source text.')) from exc
    if (type(selection) not in (tuple, list) or len(selection) != 2
            or any(type(value) is not int for value in selection)
            or not 0 <= selection[0] <= selection[1] <= len(text)
            or any(not callable(value) for value in (current_text, highlight, restore_selection, guard))):
        raise ValueError(translate('Paced reading requires the current exact reader selection.'))

    class PacedDialog(wx.Dialog):
        def __init__(self):
            guard()
            super().__init__(parent, title=translate('Paced reading — exact source text'), size=(760, 640),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self.wx = wx
            self._native_id = self.GetId()
            self.alive, self.invalid, self._destroy_requested = True, False, False
            self.model = self.timer = self.appearance = None
            self._timed_display_depth = 0
            self._closing = False
            try:
                self._build()
            except BaseException as error:
                _cleanup_paced_actions((('destruction', self.Destroy),), primary=error)
                raise

        def _check(self):
            if self.invalid:
                raise ValueError('Reopen paced reading for the current source.')
            try:
                if not self.alive or not self or not parent:
                    raise ValueError('The source reader has closed.')
                guard()
                if current_text() != text:
                    raise ValueError('The source text changed. Reopen paced reading.')
            except (OSError, ValueError, RuntimeError):
                # Once this view loses its source authority, an identical
                # later text or a restored guard cannot revive its selection.
                self.invalid = True
                raise

        def _appearance_guard(self):
            try:
                self._check()
            except (OSError, ValueError, RuntimeError) as exc:
                if self.alive and self and self.timer is not None:
                    self._error(exc)
                raise

        def _build(self):
            self._check()
            panel = wx.ScrolledWindow(self, style=wx.VSCROLL)
            panel.SetScrollRate(0, 12)
            box = wx.BoxSizer(wx.VERTICAL)
            notice = wx.StaticText(panel, label=translate('Optional visual pacing; no speech or text changes. '
                'Words are exact whitespace-delimited source tokens. Start is explicit. '
                'A delayed timer never skips unseen groups. Close restores the earlier selection.'))
            notice.Wrap(690)
            box.Add(notice, 0, wx.ALL | wx.EXPAND, 6)
            def field(label, factory=wx.TextCtrl, **kwargs):
                label = translate(label)
                if 'choices' in kwargs:
                    kwargs['choices'] = [translate(choice) for choice in kwargs['choices']]
                if 'value' in kwargs:
                    kwargs['value'] = translate(kwargs['value'])
                box.Add(wx.StaticText(panel, label=label), 0, wx.ALL, 4)
                control = factory(panel, **kwargs)
                control.SetName(accessible_caption(label))
                box.Add(control, 0, wx.ALL | wx.EXPAND, 4)
                return control
            self.range = field('Source &range', wx.Choice,
                choices=['Selected text', 'From the initial cursor', 'Whole current text section'])
            self.range.SetSelection(0 if selection[0] != selection[1] else 1)
            self.rate = field('&Words per minute', wx.SpinCtrl, min=40, max=1200, initial=240)
            self.group = field('Words per &group', wx.SpinCtrl, min=1, max=5, initial=1)
            self.preview = field('Current exact source group', value='Press Start or Next.',
                                 style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 180))
            self.status = field('Pacing status', value='Ready; the source selection is unchanged.',
                                style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 85))
            row = wx.WrapSizer(wx.HORIZONTAL)
            self.buttons = {}
            for key, label, action in (
                    ('start', '&Start / resume', self.on_start), ('pause', '&Pause', self.on_pause),
                    ('previous', 'Pre&vious', lambda event: self.on_step(-1)),
                    ('next', '&Next', lambda event: self.on_step(1)),
                    ('stop', 'S&top and rewind', self.on_stop), ('close', '&Close', self.on_close)):
                label = translate(label)
                button = wx.Button(panel, wx.ID_CANCEL if key == 'close' else wx.ID_ANY, label)
                button.SetName(accessible_caption(label))
                button.Bind(wx.EVT_BUTTON, action)
                row.Add(button, 0, wx.ALL, 4)
                self.buttons[key] = button
            box.Add(row, 0, wx.EXPAND)
            panel.SetSizer(box)
            layout = wx.BoxSizer(wx.VERTICAL)
            layout.Add(panel, 1, wx.EXPAND)
            self.SetSizer(layout)
            self.SetEscapeId(wx.ID_CANCEL)
            self.Bind(wx.EVT_CLOSE, self.on_close)
            self.Bind(wx.EVT_WINDOW_DESTROY, self.on_destroy)
            self.range.Bind(wx.EVT_CHOICE, self.on_change)
            for control in (self.rate, self.group):
                control.Bind(wx.EVT_SPINCTRL, self.on_change)
                control.Bind(wx.EVT_TEXT, self.on_change)
            self.timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, self.on_tick, self.timer)
            self.appearance = ReaderAppearance(self, self.preview, root,
                guard=self._appearance_guard, alive=lambda: self.alive, report=self.report, wx_module=wx)
            panel.FitInside()
            self._controls()
            if self.appearance.notice:
                self.report(self.appearance.notice)
            self.buttons['start'].SetFocus()

        def report(self, value):
            if self.alive and self:
                self.status.ChangeValue(translate(str(value)))

        def _controls(self):
            if not self.alive or not self:
                return
            playing = not self.invalid and self.model is not None and self.model.state == 'playing'
            enabled = {'start': not playing and not self.invalid, 'pause': playing,
                       'previous': not self.invalid, 'next': not self.invalid,
                       'stop': not self.invalid and self.model is not None}
            # Enable the destination and move focus before disabling its old
            # owner. Never steal focus from the source preview or settings.
            lost_focus = any(not value and self.buttons[key].HasFocus()
                             for key, value in enabled.items())
            for key, value in enabled.items():
                if value:
                    self.buttons[key].Enable(True)
            if lost_focus:
                destination = 'pause' if playing else 'start' if enabled['start'] else 'close'
                self.buttons[destination].SetFocus()
            for key, value in enabled.items():
                if not value:
                    self.buttons[key].Enable(False)

        def _model(self):
            self._check()
            if self.model is None:
                selected = self.range.GetSelection()
                if selected == 0:
                    first, last = selection
                elif selected == 1:
                    first, last = selection[0], len(text)
                elif selected == 2:
                    first, last = 0, len(text)
                else:
                    raise ValueError('Choose an explicit source range.')
                self.model = PacedText(text, first, last,
                    PaceOptions(self.rate.GetValue(), self.group.GetValue()))
            return self.model

        def _show(self, frame):
            model = self.model
            self._check()
            if model is None or self.model is not model or model.current != frame:
                return False
            highlight(frame.start, frame.end)
            # Highlight may synchronously dispatch reader callbacks. Recheck
            # source ownership and the exact frame before publishing text.
            self._check()
            if self.model is not model or model.current != frame:
                return False
            self.preview.ChangeValue(frame.text)
            self.report(translate('Group {index} of {total}; source characters {start}–{end}. {state}.',
                        index=frame.index + 1, total=frame.total, start=frame.start + 1, end=frame.end,
                        state=translate(self.model.state.capitalize())))
            self._controls()
            return True

        def _error(self, error):
            if self.model is not None:
                self.model.pause()
            if self.timer is not None:
                self.timer.Stop()
            if self.invalid:
                self.model = None
                if self.alive and self:
                    self.preview.ChangeValue(translate('Reopen paced reading for the current source.'))
            self.report(error)
            self._controls()

        def _show_timed(self, model, frame):
            self._timed_display_depth += 1
            try:
                if (self._show(frame) and self.alive and self and self.model is model
                        and model.state == 'playing' and model.current == frame):
                    # Time spent checking/highlighting/publishing is not time the
                    # user has had to read the newly displayed group.
                    model.play(monotonic())
                    return True
                return False
            finally:
                self._timed_display_depth -= 1

        def on_start(self, event=None):
            if not self.alive or not self:
                return
            try:
                model = self._model()
                if model.state == 'playing':
                    return  # A queued duplicate Start must not reset the deadline.
                if not self._show_timed(model, model.play(monotonic())):
                    return
                if not self.timer.Start(25):
                    raise RuntimeError('The pacing timer could not start. Press Start to retry.')
            except (OSError, ValueError, RuntimeError) as exc:
                self._error(exc)

        def on_pause(self, event=None):
            if not self.alive or not self:
                return
            try:
                self._check()
                if self.model is not None and self.model.state == 'playing':
                    self.model.pause()
                    self.timer.Stop()
                    self.report('Paused at the current exact source group. Start resumes here.')
                    self._controls()
            except (OSError, ValueError, RuntimeError) as exc:
                self._error(exc)

        def on_step(self, direction):
            if not self.alive or not self:
                return
            try:
                self.timer.Stop()
                self._show(self._model().step(direction))
            except (OSError, ValueError, RuntimeError) as exc:
                self._error(exc)

        def on_tick(self, event=None):
            if (not self.alive or not self or self._timed_display_depth
                    or self.model is None or self.model.state != 'playing'):
                return
            model = self.model
            if monotonic() < model.deadline:
                return
            try:
                self._check()
                if not self.alive or not self or self.model is not model or model.state != 'playing':
                    return
                frame = model.tick(monotonic())
                if frame is not None:
                    self._show_timed(model, frame)
                elif model.state == 'complete':
                    self.timer.Stop()
                    self.report('The chosen range is complete. No source words were skipped.')
                    self._controls()
            except (OSError, ValueError, RuntimeError) as exc:
                self.invalid = True
                self._error(exc)

        def on_stop(self, event=None):
            if not self.alive or not self:
                return
            if self.timer is not None:
                self.timer.Stop()
            if self.model is not None:
                self.model.stop()
            self.model = None
            self.preview.ChangeValue(translate('Press Start or Next.'))
            try:
                self._check()
                restore_selection()
                self._check()
                self.report('Stopped and rewound; the earlier reader selection is restored.')
            except (OSError, ValueError, RuntimeError) as exc:
                self.invalid = True
                self._error(exc)
                return
            self._controls()

        def on_change(self, event=None):
            if self.alive:
                self.on_stop()
                if not self.invalid:
                    self.report('Settings changed. Press Start to use the reviewed range and pace.')

        def dispose(self):
            if not self.alive:
                return
            # Reentrant native callbacks cannot act on a retiring reader.
            self.alive = False
            actions = []
            if self.timer is not None:
                actions.append(('timer stop', self.timer.Stop))
            if self.model is not None:
                actions.append(('model stop', self.model.stop))
            if self.appearance is not None:
                actions.append(('appearance close', self.appearance.close))
            _cleanup_paced_actions(actions)

        def on_destroy(self, event):
            try:
                if event.GetId() == self._native_id:
                    self.dispose()
            finally:
                event.Skip()

        def on_close(self, event=None):
            if self._closing:
                return
            self._closing = True
            try:
                def end_modal():
                    if self and self.IsModal():
                        self.EndModal(wx.ID_CANCEL)

                actions = []
                if self.alive:
                    actions.append(('stop', self.on_stop))
                actions.extend((('disposal', self.dispose), ('modal exit', end_modal)))
                _cleanup_paced_actions(actions)
            finally:
                self._closing = False

        def Destroy(self):
            if self._destroy_requested or not self:
                self.dispose()
                return False
            self._destroy_requested = True
            try:
                self.dispose()
            except BaseException as error:
                if self:
                    _cleanup_paced_actions((('native destruction', super().Destroy),),
                                           primary=error)
                raise
            return super().Destroy() if self else False

    return PacedDialog()


def show_paced_reader(parent, root, text, selection, *, on_ready=None, **kwargs):
    dialog = create_paced_reader(parent, root, text, selection, **kwargs)
    cleanup = (('disposal', dialog.dispose),
               ('destruction', lambda: dialog.Destroy() if dialog else None))
    try:
        if on_ready is not None:
            dialog.wx.CallAfter(on_ready, dialog)
        dialog.ShowModal()
    except BaseException as error:
        _cleanup_paced_actions(cleanup, primary=error)
        raise
    else:
        _cleanup_paced_actions(cleanup)
