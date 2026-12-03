"""Keyboard-first EPUB reader using the existing background-job controller.

All source reads run off the UI thread. A section is loaded again under fresh
authorization on each visit; changing the active library invalidates callbacks.
The dialog never approves, edits or exports extracted text as a quotation.
"""
import sqlite3

from ..reader.ebook import EbookSection, list_ebooks, read_ebook_section
from ..research.topic_tree import TopicTree
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator, accessible_caption


def _authorized_scope(library, workspace, topic):
    """Reject an archived scope even after a worker has returned its text."""
    try:
        with library.read(workspace) as db:
            if topic is not None:
                TopicTree(db, workspace)._visible(topic)
        return True
    except (OSError, ValueError, sqlite3.Error):
        return False


_EPUB_UK = {
    'Read EPUB book': 'Читати книжку EPUB',
    'An operation is already running. Wait or choose Cancel current operation.':
        'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
    'This library has no imported EPUB books. Choose Library, Import books first.':
        'У цій бібліотеці немає імпортованих книжок EPUB. Спочатку виберіть «Бібліотека», «Імпортувати книжки».',
    'Choose a book to read by section.': 'Виберіть книжку для читання за розділами.',
    'Choose an EPUB book from the list.': 'Виберіть книжку EPUB зі списку.',
    'The active library changed. Reopen the EPUB book.':
        'Активна бібліотека змінилася. Відкрийте книжку EPUB знову.',
    'Opening EPUB book': 'Відкриття книжки EPUB',
    'Listing EPUB books': 'Список книжок EPUB',
    'EPUB reader: {error}': 'Читалка EPUB: {error}',
    'EPUB section': 'Розділ EPUB',
    'Section information': 'Відомості про розділ',
    'Extracted section text — unverified': 'Вилучений текст розділу — не перевірено',
    'Authored image descriptions — separate from quotation text': 'Авторські описи зображень — окремо від тексту цитати',
    '&Previous section': 'Попередній розділ (&P)',
    '&Next section': 'Наступний розділ (&N)',
    '&Back': 'Назад (&B)',
    '&Cancel loading': 'Скасувати завантаження (&C)',
    'The EPUB section is unavailable or changed. Return to the library and reopen the book.': 'Розділ EPUB недоступний або змінився. Поверніться до бібліотеки та відкрийте книжку знову.',
    ' (supplementary)': ' (додатковий)',
    'EPUB section {position} of {count}: {title}': 'Розділ EPUB {position} з {count}: {title}',
    'Extracted text is unverified. Printed pages are unknown.': 'Вилучений текст не перевірено. Друковані сторінки невідомі.',
    'This is supplementary content from the reading order.': 'Це додатковий матеріал із порядку читання.',
    'Reading notes: ': 'Примітки до читання: ',
    'Image {number}: {description}': 'Зображення {number}: {description}',
    'No authored image descriptions in this section.': 'У цьому розділі немає авторських описів зображень.',
    'Loading the selected EPUB section…': 'Завантаження вибраного розділу EPUB…',
    'Loading EPUB section': 'Завантаження розділу EPUB',
    'Loading could not start. Return to the library and reopen the book.': 'Не вдалося почати завантаження. Поверніться до бібліотеки та відкрийте книжку знову.',
    'Cancellation requested. Waiting for the section loader to finish.': 'Запит на скасування надіслано. Очікування завершення завантажувача розділу.',
    'Loading cancelled. Return to the library and reopen the book.': 'Завантаження скасовано. Поверніться до бібліотеки та відкрийте книжку знову.',
}


class EbookSession:
    def __init__(self, book, current_scope):
        self.book = book
        self.current_scope = current_scope
        self.position = 1
        self.chapters = None

    def accept(self, section, position):
        if (not self.current_scope() or not isinstance(section, EbookSection)
                or type(position) is not int or not 1 <= position <= section.count
                or section.position != position or section.verified
                or (section.identity.workspace, section.identity.edition_id, section.identity.revision)
                   != (self.book.workspace, self.book.edition_id, self.book.revision)
                or section.count != self.book.section_count or len(section.chapters) != section.count
                or (self.chapters is not None and section.chapters != self.chapters)):
            raise ValueError('The EPUB section or library changed. Reopen the book.')
        self.chapters = section.chapters
        self.position = position
        return section


def show_ebook_reader(parent, book, current_scope, load_section, run_job, initial_section):
    import wx

    tr = dialog_translator(parent, _EPUB_UK)
    session = EbookSession(book, current_scope)
    dialog = wx.Dialog(parent, title=tr('Read EPUB book'), size=(820, 680))
    alive = True
    loading = False
    pending = None
    available = False
    cancellation_requested = False
    cancel_event = getattr(parent, 'cancel_event', None)
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=tr('EPUB section')), 0, wx.ALL, 6)
        chooser = wx.Choice(dialog)
        chooser.SetName(tr('EPUB section'))
        layout.Add(chooser, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        layout.Add(wx.StaticText(dialog, label=tr('Section information')), 0, wx.ALL, 6)
        status = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        status.SetName(tr('Section information'))
        status.SetMinSize((-1, 100))
        layout.Add(status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        layout.Add(wx.StaticText(dialog, label=tr('Extracted section text — unverified')), 0, wx.ALL, 6)
        text = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        text.SetName(tr('Extracted section text — unverified'))
        layout.Add(text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        layout.Add(wx.StaticText(dialog, label=tr('Authored image descriptions — separate from quotation text')),
                   0, wx.ALL, 6)
        alternatives = wx.TextCtrl(dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        alternatives.SetName(tr('Authored image descriptions — separate from quotation text'))
        alternatives.SetMinSize((-1, 65))
        layout.Add(alternatives, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        previous = wx.Button(dialog, label=tr('&Previous section'))
        following = wx.Button(dialog, label=tr('&Next section'))
        cancel = wx.Button(dialog, label=tr('&Cancel loading'))
        back = wx.Button(dialog, wx.ID_CANCEL, tr('&Back'))
        cancel.Enable(False)
        for button in (previous, following, cancel, back):
            button.SetName(accessible_caption(button.GetLabel()))
            buttons.Add(button, 0, wx.ALL, 6)
        layout.Add(buttons, 0)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)

        def unavailable(message=None):
            nonlocal loading, available
            if not alive:
                return
            loading = False
            available = False
            cancel.Enable(False)
            text.ChangeValue('')
            alternatives.ChangeValue('')
            chooser.Enable(False)
            previous.Enable(False)
            following.Enable(False)
            status.ChangeValue(message or tr('The EPUB section is unavailable or changed. Return to the library and reopen the book.'))
            status.SetInsertionPoint(0)
            status.SetFocus()

        def display(section, position):
            nonlocal loading, available
            if not alive:
                return
            loading = False
            cancel.Enable(False)
            try:
                value = session.accept(section, position)
            except Exception:
                unavailable()
                return
            available = True
            chooser.SetItems([f'{c.position}. {c.title}' + (tr(' (supplementary)') if not c.linear else '')
                              for c in value.chapters])
            chooser.SetSelection(position - 1)
            chooser.Enable(True)
            information = (value.book_title + '\n' + tr('EPUB section {position} of {count}: {title}',
                           position=position, count=value.count, title=value.title) + '\n'
                           + tr('Extracted text is unverified. Printed pages are unknown.'))
            if not value.linear:
                information += '\n' + tr('This is supplementary content from the reading order.')
            if value.warnings:
                information += '\n' + tr('Reading notes: ') + '; '.join(w.replace('_', ' ') for w in value.warnings)
            status.ChangeValue(information)
            text.ChangeValue(value.raw_text)
            text.SetInsertionPoint(0)
            alternatives.ChangeValue('\n\n'.join(tr('Image {number}: {description}', number=number, description=description)
                                                  for number, description in value.alternatives)
                                     or tr('No authored image descriptions in this section.'))
            alternatives.SetInsertionPoint(0)
            previous.Enable(position > 1)
            following.Enable(position < value.count)
            status.SetInsertionPoint(0)
            status.SetFocus()

        def navigate(position):
            nonlocal loading, pending, cancellation_requested
            if not alive or loading or not available:
                return
            if (not current_scope() or type(position) is not int
                    or not 1 <= position <= book.section_count):
                unavailable()
                return
            loading = True
            ticket = pending = object()
            cancellation_requested = False
            cancel.Enable(cancel_event is not None)
            chooser.Enable(False)
            previous.Enable(False)
            following.Enable(False)
            text.ChangeValue('')
            alternatives.ChangeValue('')
            status.ChangeValue(tr('Loading the selected EPUB section…'))
            status.SetInsertionPoint(0)
            status.SetFocus()

            def settle(value=None, error=None, *, refused=False):
                nonlocal pending
                if not alive or pending is not ticket:
                    return
                pending = None
                if cancellation_requested or (cancel_event is not None and cancel_event.is_set()):
                    unavailable(tr('Loading cancelled. Return to the library and reopen the book.'))
                elif refused:
                    unavailable(tr('Loading could not start. Return to the library and reopen the book.'))
                elif error is not None:
                    unavailable()
                else:
                    try:
                        display(value, position)
                    except Exception:
                        unavailable()

            def work():
                if not alive or pending is not ticket or cancellation_requested:
                    raise InterruptedError('EPUB section loading no longer active.')
                return load_section(position)

            try:
                accepted = run_job(tr('Loading EPUB section'), work, settle,
                                   lambda error: settle(error=error))
                if accepted is None:
                    settle(refused=True)
            except Exception as exc:
                settle(error=exc, refused=True)

        def request_cancel(event):
            nonlocal cancellation_requested
            if alive and pending is not None and cancel_event is not None:
                cancellation_requested = True
                cancel_event.set()
                cancel.Enable(False)
                status.ChangeValue(tr('Cancellation requested. Waiting for the section loader to finish.'))
                status.SetInsertionPoint(0)
                status.SetFocus()

        cancel.Bind(wx.EVT_BUTTON, request_cancel)

        chooser.Bind(wx.EVT_CHOICE, lambda event: navigate(chooser.GetSelection() + 1))
        previous.Bind(wx.EVT_BUTTON, lambda event: navigate(session.position - 1))
        following.Bind(wx.EVT_BUTTON, lambda event: navigate(session.position + 1))
        display(initial_section, 1)
        dialog.ShowModal()
    finally:
        alive = False
        dialog.Destroy()


class EbookReaderActions:
    def __init__(self, frame, *, dialogs=None, show=show_ebook_reader):
        self.frame = frame
        self.dialogs = dialogs or NativeDialogs()
        self.show = show

    def read(self, event=None):
        frame = self.frame
        tr = dialog_translator(frame, _EPUB_UK)
        if frame.working:
            frame.report(tr('An operation is already running. Wait or choose Cancel current operation.'))
            return
        try:
            workspace = frame._workspace()
            scope = frame.active
            topic = scope[1]
            library = frame.library

            def current_scope():
                return (not frame._closing and frame.library is library and frame.active == scope
                        and _authorized_scope(library, workspace, topic))

            def chosen(books):
                if not current_scope() or frame.cancel_event.is_set():
                    return
                if not books:
                    frame.report(tr('This library has no imported EPUB books. Choose Library, Import books first.'))
                    return
                index = self.dialogs.choose(frame, tr('Read EPUB book'), tr('Choose a book to read by section.'),
                    [f'{i}. {book.title} — {book.author}' + (f' — {book.edition}' if book.edition else '')
                     for i, book in enumerate(books, 1)])
                if index is None or not current_scope():
                    return
                if type(index) is not int or not 0 <= index < len(books):
                    raise ValueError(tr('Choose an EPUB book from the list.'))
                book = books[index]

                def load(position):
                    if not current_scope():
                        raise ValueError(tr('The active library changed. Reopen the EPUB book.'))
                    return read_ebook_section(library, workspace, book.edition_id, book.revision, position,
                        authorized_topic=topic, cancelled=frame.cancel_event.is_set)

                def opened(section):
                    if not current_scope() or frame.cancel_event.is_set():
                        return
                    self.show(frame, book, current_scope, load, frame.run_job, section)
                    if current_scope() and not frame.working and frame.choice.IsEnabled():
                        frame.choice.SetFocus()

                frame.run_job(tr('Opening EPUB book'), lambda: load(1), opened)

            frame.run_job(tr('Listing EPUB books'), lambda: list_ebooks(library, workspace,
                authorized_topic=topic, cancelled=frame.cancel_event.is_set), chosen)
        except Exception as exc:
            frame.report(tr('EPUB reader: {error}', error=str(exc)))


def install_ebook_reader(frame):
    import wx

    actions = EbookReaderActions(frame)
    item = frame.menu_bar.GetMenu(0).Append(wx.ID_ANY, 'Read EPUB book\tCtrl+Shift+R')
    frame.Bind(wx.EVT_MENU, actions.read, item)
    frame.ebook_reader_actions = actions
