"""Native metadata editing; the existing application owns revision publication."""
import wx

from .studio_dialog_language import accessible_caption, dialog_translator


_UK = {
    'Edit book metadata': 'Редагувати метадані книжки',
    'Title and authors apply to every edition of this work.\n'
    'Language, edition and volume apply to the selected edition.\n'
    'Original texts and previously saved quotations are preserved.':
        'Назва й автори стосуються всіх видань цього твору.\n'
        'Мова, видання й том стосуються вибраного видання.\n'
        'Оригінальні тексти й раніше збережені цитати залишаються незмінними.',
    'Title': 'Назва',
    'Authors, one per line, in source order': 'Автори, по одному в рядку, у порядку джерела',
    'Language; leave blank if unknown': 'Мова; залиште порожнім, якщо невідома',
    'Edition; leave blank if unknown': 'Видання; залиште порожнім, якщо невідоме',
    'Volume; leave blank if unknown': 'Том; залиште порожнім, якщо невідомий',
    'Metadata save status': 'Стан збереження метаданих',
    '&Save metadata': 'Зберегти метадані (&S)',
    '&Cancel': 'Скасувати (&C)',
    'Enter a title of 1 to 512 characters.': 'Введіть назву від 1 до 512 символів.',
    'Enter at most 100 authors, one per line, up to 512 characters each.':
        'Введіть не більше 100 авторів, по одному в рядку, до 512 символів кожен.',
    'Language, edition and volume must be at most 4000 characters each.':
        'Мова, видання й том мають містити не більше 4000 символів кожне.',
    'Saving metadata. Please wait.': 'Збереження метаданих. Зачекайте.',
    'Metadata was not saved: {detail}': 'Метадані не збережено: {detail}',
    'Metadata was not saved: {detail}\nYour edits remain in this form.':
        'Метадані не збережено: {detail}\nВаші зміни залишилися в цій формі.',
    'Metadata is being saved. Wait for the result before closing.':
        'Метадані зберігаються. Дочекайтеся результату перед закриттям.',
    'Wait for the current operation before editing book metadata.':
        'Дочекайтеся завершення поточної операції перед редагуванням метаданих книжки.',
    'Open a library and select a book in Books and Collections.':
        'Відкрийте бібліотеку й виберіть книжку в розділі «Книжки й колекції».',
    'Refresh Books and Collections before editing a book.':
        'Оновіть розділ «Книжки й колекції» перед редагуванням книжки.',
    'Select a book in Books and Collections first.':
        'Спочатку виберіть книжку в розділі «Книжки й колекції».',
    'Book metadata saved. Search again to see the updated results.':
        'Метадані книжки збережено. Повторіть пошук, щоб побачити оновлені результати.',
    'Book metadata saved. Refresh the catalog to view it.':
        'Метадані книжки збережено. Оновіть каталог, щоб їх переглянути.',
    'Book metadata saved in the original library. The current view changed.':
        'Метадані книжки збережено в початковій бібліотеці. Поточне представлення змінилося.',
    'Book metadata saved. Catalog refresh failed: {detail}':
        'Метадані книжки збережено. Не вдалося оновити каталог: {detail}',
}


def metadata_values(title, authors, language, edition, volume):
    """Validate the form without changing author order or source text."""
    title = title.strip()
    if not title or len(title) > 512 or '\x00' in title:
        raise ValueError('Enter a title of 1 to 512 characters.')
    names = tuple(line.strip() for line in authors.splitlines() if line.strip())
    if len(names) > 100 or any(len(name) > 512 or '\x00' in name for name in names):
        raise ValueError('Enter at most 100 authors, one per line, up to 512 characters each.')
    result = dict(title=title, authors=names)
    for key, value in (('language', language), ('edition', edition), ('volume', volume)):
        value = value.strip()
        if len(value) > 4000 or '\x00' in value:
            raise ValueError('Language, edition and volume must be at most 4000 characters each.')
        result[key] = value or None
    return result


class MetadataDialog(wx.Dialog):
    """Keep typed edits on failure and run the atomic save off the UI thread."""
    def __init__(self, parent, current, *, save, executor):
        tr = dialog_translator(parent, _UK)
        super().__init__(parent, title=tr('Edit book metadata'), size=(620, 650))
        try:
            self._initialize_metadata_state(parent, save=save, executor=executor)
            self._build_metadata_form(current)
        except Exception:
            # The caller cannot destroy an instance whose constructor failed.
            # Preserve the original diagnostic even if native cleanup fails.
            try:
                self.Destroy()
            except Exception:
                pass
            raise

    def _build_metadata_form(self, current):
        layout = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(self, label=self.tr(
            'Title and authors apply to every edition of this work.\n'
            'Language, edition and volume apply to the selected edition.\n'
            'Original texts and previously saved quotations are preserved.'))
        layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        fields = (
            ('title', 'Title', current.title or '', False),
            ('authors', 'Authors, one per line, in source order', '\n'.join(current.authors), True),
            ('language', 'Language; leave blank if unknown', current.language or '', False),
            ('edition', 'Edition; leave blank if unknown', current.edition or '', False),
            ('volume', 'Volume; leave blank if unknown', current.volume or '', False),
        )
        for key, label, value, multiline in fields:
            label = self.tr(label)
            layout.Add(wx.StaticText(self, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            control = wx.TextCtrl(self, value=value, style=wx.TE_MULTILINE if multiline else 0)
            control.SetName(label)
            if multiline:
                control.SetMinSize((-1, 110))
            self.fields[key] = control
            layout.Add(control, 1 if multiline else 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        # Windows associates native edit controls with their preceding static label.
        layout.Add(wx.StaticText(self, label=self.tr('Metadata save status')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(self.tr('Metadata save status'))
        self.status.SetMinSize((-1, 64))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.save_button = wx.Button(self, wx.ID_SAVE, self.tr('&Save metadata'))
        self.save_button.SetName(accessible_caption(self.tr('&Save metadata')))
        self.save_button.SetDefault()
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, self.tr('&Cancel'))
        self.cancel_button.SetName(accessible_caption(self.tr('&Cancel')))
        self.save_button.Bind(wx.EVT_BUTTON, self.on_save)
        buttons.Add(self.save_button, 0, wx.ALL, 8)
        buttons.Add(self.cancel_button, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetMinSize((520, 590))
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.fields['title'].SetFocus()

    def _initialize_metadata_state(self, parent, *, save, executor):
        """Share save ownership with dialogs that build their own metadata form."""
        self.tr = dialog_translator(parent, _UK)
        self.save = save
        self.executor = executor
        self.pending = False
        self._save_token = None
        self._closing = False
        self.fields = {}

    def _enabled(self, enabled):
        for control in (*self.fields.values(), self.save_button, self.cancel_button):
            control.Enable(enabled)

    def on_save(self, event=None):
        if self.pending or self._closing:
            return
        try:
            values = metadata_values(**{key: control.GetValue() for key, control in self.fields.items()})
        except (ValueError, UnicodeError) as exc:
            self.status.SetValue(self.tr(str(exc)))
            self.status.SetFocus()
            return
        token = self._save_token = object()
        self.pending = True
        self._enabled(False)
        self.status.SetValue(self.tr('Saving metadata. Please wait.'))
        self.status.SetFocus()
        try:
            future = self.executor.submit(self.save, **values)
        except Exception as exc:
            self._save_token = None
            self.pending = False
            self._enabled(True)
            self.status.SetValue(self.tr('Metadata was not saved: {detail}', detail=str(exc)))
            self.status.SetFocus()
            return

        def completed(result):
            if self._closing:
                return
            # SQLite connections are created by the existing application service.
            # A queued or duplicate completion must not settle a newer attempt.
            def show_result():
                if self._closing or self._save_token is not token:
                    return
                self._save_token = None
                self.pending = False
                self._enabled(True)
                try:
                    result.result()
                except Exception as exc:
                    self.status.SetValue(self.tr(
                        'Metadata was not saved: {detail}\nYour edits remain in this form.',
                        detail=str(exc)))
                    self.status.SetFocus()
                else:
                    self._closing = True
                    self.EndModal(wx.ID_OK)
            wx.CallAfter(show_result)
        future.add_done_callback(completed)

    def on_close(self, event):
        if self.pending and event.CanVeto():
            event.Veto()
            self.status.SetValue(self.tr('Metadata is being saved. Wait for the result before closing.'))
            self.status.SetFocus()
            return
        # A forced OS close cannot be vetoed. Do not claim the atomic write was
        # cancelled and do not touch controls from a subsequent completion.
        self._closing = True
        self._save_token = None
        event.Skip()


def edit_selected_book(frame):
    """Use the existing Books selection and retain that selection after editing."""
    tr = dialog_translator(frame, _UK)
    dialog = None
    panel = None
    try:
        if frame.working or frame.busy:
            raise ValueError('Wait for the current operation before editing book metadata.')
        workspace = frame._workspace()
        book = frame.book
        library = frame.library
        if book is None:
            raise ValueError('Open a library and select a book in Books and Collections.')
        panel = book.GetPage(1)
        if panel.workspace != workspace or not panel.ready:
            raise ValueError('Refresh Books and Collections before editing a book.')
        selection = panel._selection()
        identity = selection[2]
        if identity is None:
            raise ValueError('Select a book in Books and Collections first.')
        current = library.edition_metadata(workspace, identity)
        tab_selection = getattr(book, 'GetSelection', None)
        opened_tab = tab_selection() if callable(tab_selection) else None

        def save(**values):
            return library.update_metadata(workspace, identity,
                expected_metadata=current, **values)

        def current_view():
            # Modal event loops and delayed callbacks can change the active view.
            # Keep the committed write bound to its original edition, but never
            # refresh or focus a different selection on return from the dialog.
            try:
                return (not getattr(frame, '_closing', False) and
                        frame.library is library and frame.book is book and
                        book.GetPage(1) is panel and panel.workspace == workspace and
                        panel.ready and frame._workspace() == workspace and
                        panel._selection() == selection and
                        (opened_tab is None or tab_selection() == opened_tab))
            except (RuntimeError, ValueError, IndexError):
                return False

        dialog = MetadataDialog(frame, current, save=save, executor=frame.executor)
        if dialog.ShowModal() == wx.ID_OK:
            try:
                if not current_view():
                    frame.report(tr('Book metadata saved in the original library. The current view changed.'))
                    return
                if panel.refresh(selection=selection):
                    panel.status.SetValue(tr('Book metadata saved. Search again to see the updated results.'))
                else:
                    panel.status.SetValue(tr('Book metadata saved. Refresh the catalog to view it.'))
                panel.status.SetFocus()
            except Exception as exc:
                frame.report(tr('Book metadata saved. Catalog refresh failed: {detail}', detail=str(exc)))
        elif current_view():
            panel.books.SetFocus()
    except Exception as exc:
        frame.report(tr(str(exc)))
    finally:
        if dialog is not None:
            dialog.Destroy()
