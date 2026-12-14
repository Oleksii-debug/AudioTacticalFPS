"""Native evidence/notes candidate backed by authorized SavedEvidenceStore transactions."""
from uuid import uuid4

import wx
from ..citations.anchors import format_citation


class EvidencePanel(wx.Panel):
    """One fixed workspace/topic. Destroy on scope switch; never retarget in place."""
    # Fixed UI strings only; source quotations, notes and citation data are never translated.
    _EVIDENCE_UK = {
        'Saved evidence': 'Збережені докази',
        'Evidence source page or segment': 'Сторінка або сегмент джерела доказу',
        'Exact quotation (read only)': 'Точна цитата (лише читання)',
        'Source citation (read only)': 'Посилання на джерело (лише читання)',
        'Research note (editable)': 'Дослідницька нотатка (редагування)',
        'Evidence operation status': 'Стан операції з доказами',
        'Save note': 'Зберегти нотатку',
        'Refresh evidence (discard unsaved note)': 'Оновити докази (відкинути незбережену нотатку)',
        'Source part {position} of {total}; {location}': 'Частина джерела {position} з {total}; {location}',
        'Discard the unsaved note and load the saved evidence?': 'Відкинути незбережену нотатку й завантажити збережені докази?',
        'Unsaved note': 'Незбережена нотатка',
        'Unsaved note retained. Save it before refreshing, or choose Refresh and confirm discard.': 'Незбережену нотатку збережено в редакторі. Збережіть її перед оновленням або виберіть оновлення й підтвердьте відкидання.',
        '{count} saved evidence items.': 'Кількість збережених доказів: {count}.',
        ' Read only.': ' Лише читання.',
        'Evidence unavailable. Your unsaved note is retained. Check the library and source, then retry.': 'Докази недоступні. Незбережена нотатка залишилася в редакторі. Перевірте бібліотеку й джерело та повторіть спробу.',
        'Evidence unavailable. Check the active library and source.': 'Докази недоступні. Перевірте активну бібліотеку й джерело.',
        'Discard the unsaved note?': 'Відкинути незбережену нотатку?',
        'Selection unavailable. Refresh evidence.': 'Вибраний доказ недоступний. Оновіть докази.',
        'Note not saved. Your draft is retained. Shift+Tab returns to the draft. Retry, or copy it before refreshing the saved note.': 'Нотатку не збережено. Чернетка залишилася в редакторі. Shift+Tab повертає до чернетки. Повторіть спробу або скопіюйте її перед оновленням збереженої нотатки.',
        'Note saved.': 'Нотатку збережено.',
        'Note saved, but the evidence could not be refreshed. The displayed draft is retained.': 'Нотатку збережено, але докази не вдалося оновити. Відображена чернетка залишилася в редакторі.',
        'Evidence not saved. Check the source and active topic.': 'Доказ не збережено. Перевірте джерело й активну тему.',
        'Quotation saved. Your current unsaved note is retained; save it before refreshing evidence.': 'Цитату збережено. Поточна незбережена нотатка залишилася в редакторі; збережіть її перед оновленням доказів.',
        'Recover research note draft...': 'Відновити чернетку дослідницької нотатки...',
        'Recover or discard a locally saved research note draft': 'Відновити або відкинути локально збережену чернетку дослідницької нотатки',
        'Recovery copy could not be saved. Your editor text is retained. Save the note or copy it before closing. {error}': 'Не вдалося зберегти копію для відновлення. Текст залишився в редакторі. Збережіть або скопіюйте нотатку перед закриттям. {error}',
        'Recovery file was published, but directory durability could not be confirmed. Save or copy your note before closing.': 'Файл для відновлення опубліковано, але не вдалося підтвердити довговічність запису каталогу. Збережіть або скопіюйте нотатку перед закриттям.',
        'Recovery copy saved locally. Use Save note to commit your research note.': 'Копію для відновлення збережено локально. Виберіть «Зберегти нотатку», щоб зафіксувати дослідницьку нотатку.',
        'The saved note is safe, but its recovery copy could not be removed. {error}': 'Збережена нотатка не пошкоджена, але не вдалося видалити копію для відновлення. {error}',
        'A newer recovery copy was retained; use Recover research note draft to review it.': 'Новішу копію для відновлення залишено; перегляньте її командою відновлення чернетки.',
        'The recovery copy could not be discarded. Your note is retained. {error}': 'Не вдалося відкинути копію для відновлення. Нотатка залишилася в редакторі. {error}',
        'Open the current library and wait for its operation to finish.': 'Відкрийте поточну бібліотеку й дочекайтеся завершення її операції.',
        'Select the evidence whose research note you want to recover.': 'Виберіть доказ, дослідницьку нотатку якого потрібно відновити.',
        'The active library changed.': 'Активна бібліотека змінилася.',
        'The saved note or source changed. Refresh evidence before recovering its draft.': 'Збережена нотатка або джерело змінилися. Оновіть докази перед відновленням чернетки.',
        'Recovery copy from an earlier saved note': 'Копія для відновлення попередньої збереженої нотатки',
        'This copy is not attached to the current evidence. Copy any text you want to keep.': 'Ця копія не прикріплена до поточного доказу. Скопіюйте текст, який бажаєте залишити.',
        'Recovered research note, read only; current saved note is unchanged': 'Відновлена дослідницька нотатка, лише читання; поточна збережена нотатка не змінена',
        'Close recovery copy': 'Закрити копію для відновлення',
        'No recovery draft exists for this research note.': 'Чернетки для відновлення цієї дослідницької нотатки немає.',
        'Save or copy your current unsaved note before opening its recovery copy.': 'Збережіть або скопіюйте поточну незбережену нотатку перед відкриттям копії для відновлення.',
        'A local recovery copy is available. Recovering opens an unsaved note; use Save note to commit it.': 'Доступна локальна копія для відновлення. Відновлення відкриває незбережену нотатку; виберіть «Зберегти нотатку», щоб зафіксувати її.',
        'The saved note or source changed after this recovery copy was recorded. Review and copy it without replacing the current saved note.': 'Збережена нотатка або джерело змінилися після створення копії для відновлення. Перегляньте й скопіюйте її без заміни поточної збереженої нотатки.',
        'Recover unsaved draft': 'Відновити незбережену чернетку',
        'Review earlier recovery copy (read only)': 'Переглянути попередню копію для відновлення (лише читання)',
        'Discard this recovery copy': 'Відкинути цю копію для відновлення',
        'Keep recovery copy for later': 'Залишити копію для відновлення на потім',
        'Recover research note': 'Відновити дослідницьку нотатку',
        'The note or recovery copy changed. Nothing was replaced; try again.': 'Нотатка або копія для відновлення змінилася. Нічого не замінено; повторіть спробу.',
        'Research note draft recovered. Review it and choose Save note. Source quotations are unchanged.': 'Чернетку дослідницької нотатки відновлено. Перегляньте її та виберіть «Зберегти нотатку». Цитати джерела не змінено.',
        'Earlier recovery copy retained. The current saved note is unchanged.': 'Попередню копію для відновлення залишено. Поточна збережена нотатка не змінена.',
        'A newer recovery draft was retained. Try again.': 'Новішу чернетку для відновлення залишено. Повторіть спробу.',
        'Recovery copy discarded. The current saved note is unchanged.': 'Копію для відновлення відкинуто. Поточна збережена нотатка не змінена.',
        'Recovery copy kept. Use Recover research note draft to return to it.': 'Копію для відновлення залишено. Поверніться до неї командою відновлення чернетки.',
        'Recovery unavailable; your note and recovery copy were retained. {error}': 'Відновлення недоступне; нотатка й копія для відновлення залишилися без змін. {error}',
        ' Your unsaved note is retained. Shift+Tab returns to the draft.': ' Незбережена нотатка залишилася в редакторі. Shift+Tab повертає до чернетки.',
        'An operation is already running. Wait or choose Cancel current operation.': 'Операція вже виконується. Дочекайтеся її завершення або виберіть скасування поточної операції.',
        'A newer unsaved note is retained. Save it before refreshing evidence.': 'Новіша незбережена нотатка залишилася в редакторі. Збережіть її перед оновленням доказів.',
        'The recovery copy changed or could not be removed. Your unsaved note is retained.': 'Копія для відновлення змінилася або її не вдалося видалити. Незбережена нотатка залишилася в редакторі.',
        'Evidence unavailable. Check the library and original source.': 'Докази недоступні. Перевірте бібліотеку й оригінальне джерело.',
        'The main window is closing; the draft is retained.': 'Головне вікно закривається; чернетку залишено.',
        'Select the evidence whose note you want to save. Your draft is retained.': 'Виберіть доказ, нотатку якого бажаєте зберегти. Чернетка залишилася в редакторі.',
        'The note was committed, but its view changed. Review the retained draft before closing.': 'Нотатку зафіксовано, але її подання змінилося. Перегляньте залишену чернетку перед закриттям.',
        'Note saved. Your newer unsaved edits are retained.': 'Нотатку збережено. Новіші незбережені зміни залишилися в редакторі.',
        'Note not saved. Check the library and original source, then retry.': 'Нотатку не збережено. Перевірте бібліотеку й оригінальне джерело та повторіть спробу.',
        'The note save could not start; the draft is retained.': 'Не вдалося розпочати збереження нотатки; чернетку залишено.',
    }

    def _tr(self, message, **values):
        from carr_library.ui.studio_dialog_language import dialog_translator
        return dialog_translator(getattr(self, 'frame', self), self._EVIDENCE_UK)(message, **values)

    def __init__(self, parent, workspace, topic, transaction):
        super().__init__(parent)
        self.workspace, self.topic, self.transaction = workspace, topic, transaction
        self.rows = ()
        self.displayed = None
        self._language_names = []
        self._language_labels = []
        self.items = wx.ListBox(self, style=wx.LB_SINGLE)
        self._name_control(self.items, 'Saved evidence')
        self.page_choice = wx.Choice(self)
        self._name_control(self.page_choice, 'Evidence source page or segment')
        self.quote = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.citation = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.note = wx.TextCtrl(self, style=wx.TE_MULTILINE)
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY)
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(self.items, 1, wx.EXPAND)
        layout.Add(self._label_control(wx.StaticText(self), 'Evidence source page or segment'))
        layout.Add(self.page_choice, 0, wx.EXPAND)
        for label, control in [('Exact quotation (read only)', self.quote),
                               ('Source citation (read only)', self.citation),
                               ('Research note (editable)', self.note),
                               ('Evidence operation status', self.status)]:
            self._name_control(control, label)
            layout.Add(self._label_control(wx.StaticText(self), label))
            layout.Add(control, 1 if control is not self.status else 0, wx.EXPAND)
        for label, handler in [('Save note', self.save_note),
                               ('Refresh evidence (discard unsaved note)', self.refresh)]:
            button = wx.Button(self, label=self._tr(label))
            self._label_control(button, label)
            self._name_control(button, label)
            button.Bind(wx.EVT_BUTTON, handler)
            layout.Add(button)
            if handler == self.save_note:
                self.save_button = button
        self.items.Bind(wx.EVT_LISTBOX, self.select)
        self.page_choice.Bind(wx.EVT_CHOICE, self.show_page)
        self.SetSizer(layout)
        self.refresh()

    def _name_control(self, control, label):
        self._language_names.append((control, label))
        control.SetName(self._tr(label))

    def _label_control(self, control, label):
        self._language_labels.append((control, label))
        control.SetLabel(self._tr(label))
        return control

    def _part_label(self, position, total, anchor):
        return self._tr('Source part {position} of {total}; {location}', position=position,
                        total=total, location=anchor.locator.display())

    def apply_catalog_language(self):
        """Use the existing workspace-page relabel hook, without a new read or focus change."""
        for control, label in self._language_labels:
            control.SetLabel(self._tr(label))
        for control, label in self._language_names:
            control.SetName(self._tr(label))
        row = self.displayed
        anchors = getattr(row, 'anchors', (row.anchor,)) if row is not None else ()
        if self.page_choice.GetCount() == len(anchors):
            selected = self.page_choice.GetSelection()
            for index, anchor in enumerate(anchors):
                label = self._part_label(index + 1, len(anchors), anchor)
                if self.page_choice.GetString(index) != label:
                    self.page_choice.SetString(index, label)
            if self.page_choice.GetSelection() != selected:
                self.page_choice.SetSelection(selected)
        self.Layout()

    def _selected(self):
        i = self.items.GetSelection()
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def _dirty(self):
        return self.displayed is not None and self.note.GetValue() != self.displayed.note

    def _clear_source(self):
        self.page_choice.Clear()
        self.page_choice.Enable(False)
        self.quote.SetValue('')
        self.citation.SetValue('')

    def _clear_details(self):
        self.displayed = None
        self._clear_source()
        self.note.SetValue('')
        self.note.Enable(False)
        self.save_button.Enable(False)

    def _clear(self):
        self.rows = ()
        self.items.Clear()
        self._clear_details()

    def _live(self, service):
        if service.workspace != self.workspace:
            raise ValueError('workspace changed')
        rows = tuple(service.list_saved(self.topic))
        if any(r.topic_id != self.topic or r.anchor.identity.workspace != self.workspace for r in rows):
            raise ValueError('scope mismatch')
        if len({r.evidence_id for r in rows}) != len(rows):
            raise ValueError('duplicate identity')
        editable = any(t.id == self.topic for t in service.tree.list_topics())
        return rows, editable

    def _show(self, row, editable):
        self._clear_details()
        self.displayed = row
        anchors = getattr(row, 'anchors', (row.anchor,))
        for position, anchor in enumerate(anchors, 1):
            self.page_choice.Append(self._part_label(position, len(anchors), anchor))
        self.page_choice.SetSelection(0)
        self.page_choice.Enable(len(anchors) > 1)
        self.show_page()
        self.note.SetValue(row.note)
        self.note.Enable(editable)
        self.save_button.Enable(editable)

    def show_page(self, event=None):
        """Keep source slices separate; changing page leaves the shared draft intact."""
        row = self.displayed
        anchors = getattr(row, 'anchors', (row.anchor,)) if row is not None else ()
        index = self.page_choice.GetSelection()
        if not 0 <= index < len(anchors):
            self.quote.SetValue('')
            self.citation.SetValue('')
            return
        anchor = anchors[index]
        self.quote.SetValue(anchor.quote)
        self.citation.SetValue(format_citation(anchor))

    def refresh(self, event=None, *, evidence_id=None, discard=False):
        if self._dirty() and not discard:
            if event is None or wx.MessageBox(self._tr('Discard the unsaved note and load the saved evidence?'),
                    self._tr('Unsaved note'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                self.status.SetValue(self._tr('Unsaved note retained. Save it before refreshing, or choose Refresh and confirm discard.'))
                self.note.SetFocus()
                return False
        if evidence_id is None:
            selected = self._selected()
            evidence_id = selected.evidence_id if selected else None
        try:
            with self.transaction() as service:
                rows, editable = self._live(service)
            # Commit/authorization may fail on context-manager exit. Replace the
            # visible note only after the entire fresh read has succeeded.
            self._clear()
            self.rows = rows
            for i, row in enumerate(rows, 1):
                self.items.Append(f'{i}. {format_citation(row.anchor)}')
            if rows:
                i = next((i for i, r in enumerate(rows) if r.evidence_id == evidence_id), 0)
                self.items.SetSelection(i)
                self._show(rows[i], editable)
            self.status.SetValue(self._tr('{count} saved evidence items.', count=len(rows)) + ('' if editable else self._tr(' Read only.')))
            return True
        except Exception:
            if self._dirty():
                self._clear_source()
                self.status.SetValue(self._tr('Evidence unavailable. Your unsaved note is retained. Check the library and source, then retry.'))
                self.status.SetFocus()
            else:
                self._clear()
                self.status.SetValue(self._tr('Evidence unavailable. Check the active library and source.'))
            return False

    def select(self, event=None):
        row = self._selected()
        previous = self.displayed
        if row == previous and self._dirty():
            self.note.SetFocus()
            return
        if previous is not None and row != previous and self.note.GetValue() != previous.note:
            if wx.MessageBox(self._tr('Discard the unsaved note?'), self._tr('Unsaved note'),
                             wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                if previous in self.rows:
                    self.items.SetSelection(self.rows.index(previous))
                    self.note.SetFocus()
                    return
                self._clear()
                self.status.SetValue(self._tr('Selection unavailable. Refresh evidence.'))
                return
        self.refresh(evidence_id=row.evidence_id if row else None, discard=True)

    def save_note(self, event=None):
        row = self._selected()
        try:
            if row is None or row != self.displayed:
                raise ValueError('no current evidence selected')
            note = self.note.GetValue()
            with self.transaction() as service:
                rows, editable = self._live(service)
                if not editable or row not in rows:
                    raise ValueError('archived or stale evidence')
                service.edit_note(self.topic, row.evidence_id, note)
        except Exception:
            self._clear_source()
            self.status.SetValue(self._tr('Note not saved. Your draft is retained. Shift+Tab returns to the draft. Retry, or copy it before refreshing the saved note.'))
            self.status.SetFocus()
            return
        if self.refresh(evidence_id=row.evidence_id, discard=True):
            self.status.SetValue(self._tr('Note saved.'))
            self.note.SetFocus()
        else:
            self.status.SetValue(self._tr('Note saved, but the evidence could not be refreshed. The displayed draft is retained.'))

    def save_anchor(self, anchor, note=''):
        """Trusted search controller supplies an anchor; store revalidates before saving."""
        evidence_id = uuid4().hex
        try:
            with self.transaction() as service:
                _, editable = self._live(service)
                if not editable or anchor.identity.workspace != self.workspace:
                    raise ValueError('invalid scope or archived topic')
                service.save(self.topic, evidence_id, anchor, note)
        except Exception:
            self.status.SetValue(self._tr('Evidence not saved. Check the source and active topic.'))
            return None
        if self._dirty():
            self.status.SetValue(self._tr('Quotation saved. Your current unsaved note is retained; save it before refreshing evidence.'))
            self.note.SetFocus()
        else:
            self.refresh(evidence_id=evidence_id)
        return evidence_id
