"""Keyboard-first full-source reader, with page bookmarks and explicit resume.

The native controls display exact source text. Reading does not approve an
extraction or turn a bookmark into quotation evidence. The controller is
independent of wx so navigation and persistence failures can be exercised.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import stat
import threading

from ..reader.reading_desk import ReadingDesk
from ..citations.anchors import Locator
from ..reader.reading_state import MAX_BYTES, ReadingState
from ..research.export_file import write_export, export_completion
from .export_destination import approve_export_destination
from ..research.topic_tree import TopicTree
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


_READING_UK = {
    "Read book — {title}": "Читати книжку — {title}",
    "Current source location and verification status": "Поточна позиція джерела та стан перевірки",
    "Full source page or text segment": "Повна сторінка джерела або текстовий сегмент",
    "Reading operation status": "Стан операції читання",
    "Create editable reading copy...": "Створити редаговану копію для читання...",
    "Cancel reader operation": "Скасувати операцію читання",
    "Close reader": "Закрити читач",
    "Preparing editable reading copy": "Підготовка редагованої копії для читання",
    "Live reading closed. Original source text is unchanged.": "Читання вголос закрито. Оригінальний текст джерела не змінено.",
    "Wait for the current reader operation or choose Cancel reader operation.": "Дочекайтеся завершення поточної операції читання або скасуйте її.",
    "Reading operation cancelled.": "Операцію читання скасовано.",
    "Opening source location": "Відкриття позиції джерела",
    "Opening first source location": "Відкриття першої позиції джерела",
    "Returning to reading location": "Повернення до позиції читання",
    "Opening reading position": "Відкриття позиції читання",
    "Checking current source location": "Перевірка поточної позиції джерела",
    "Current source location checked.": "Поточну позицію джерела перевірено.",
    "Saving page bookmark": "Збереження закладки сторінки",
    "Page bookmark saved.": "Закладку сторінки збережено.",
    "Opening bookmarked source": "Відкриття джерела за закладкою",
    "Renaming bookmark": "Перейменування закладки",
    "Bookmark renamed.": "Закладку перейменовано.",
    "Deleting bookmark": "Видалення закладки",
    "Bookmark deleted. Source text is unchanged.": "Закладку видалено. Текст джерела не змінено.",
    "Loading page bookmarks": "Завантаження закладок сторінок",
    "Resuming source reading": "Продовження читання джерела",
    "Open a reading position first.": "Спочатку відкрийте позицію читання.",
    "Enter a whole-number reading position.": "Введіть цілу числову позицію читання.",
    "Enter a reading position from 1 to {total}.": "Введіть позицію читання від 1 до {total}.",
    "Source location loaded. Page-level resume saved. Use {shortcut} for reader shortcuts.": "Позицію джерела завантажено. Позицію продовження збережено. Натисніть {shortcut}, щоб відкрити посібник зі скорочень читача.",
    "Source location loaded. Page-level resume saved. Choose Reader keyboard guide for shortcuts.": "Позицію джерела завантажено. Позицію продовження збережено. Виберіть посібник зі скорочень читача.",
    "Export reading positions and bookmarks": "Експорт позицій читання та закладок",
    "Import reading positions and bookmarks": "Імпорт позицій читання та закладок",
    "Reading state JSON (*.json)|*.json": "Стан читання JSON (*.json)|*.json",
    "{title}; author {author}.": "{title}; автор: {author}.",
    "unknown": "невідомий",
    "Reading position {ordinal} of {total}. {locator}.": "Позиція читання {ordinal} з {total}. {locator}.",
    "Source text verified. Reading does not create or change a quotation.": "Текст джерела перевірено. Читання не створює й не змінює цитату.",
    "Extracted text is unverified and requires independent review before quotation.": "Видобутий текст не перевірено; перед цитуванням потрібна незалежна перевірка.",
    "Resume and bookmarks retain this source page or text segment, not the screen reader cursor.": "Продовження читання й закладки зберігають цю сторінку джерела або текстовий сегмент, а не курсор програми екранного доступу.",
    "Segment {index} (unpaginated)": "Сегмент {index} (без поділу на сторінки)",
    "p. {printed} (PDF page {index})": "с. {printed} (сторінка PDF {index})",
    "PDF page {index} (printed page unverified)": "Сторінка PDF {index} (друковану сторінку не перевірено)",
    "Go to reading position": "Перейти до позиції читання",
    "Position from 1 to {total} in source order. This is not an asserted printed page number.": "Позиція від 1 до {total} у порядку джерела. Це не підтверджений номер друкованої сторінки.",
    "Add page bookmark": "Додати закладку сторінки",
    "Bookmark name. The bookmark saves this source page or text segment.": "Назва закладки. Закладка зберігає цю сторінку джерела або текстовий сегмент.",
    "Bookmark management cancelled. No bookmark action was performed.": "Керування закладками скасовано. Жодної дії із закладками не виконано.",
    "This book has no page bookmarks yet. ": "У цій книжці ще немає закладок сторінок. ",
    "Use {shortcut} to add one.": "Натисніть {shortcut}, щоб додати закладку.",
    "Choose Add named page bookmark.": "Виберіть «Додати іменовану закладку сторінки».",
    "{label}; {kind} {index}; source revision {revision}": "{label}; {kind} {index}; версія джерела {revision}",
    "physical page": "фізична сторінка",
    "logical segment": "логічний сегмент",
    "Page bookmarks": "Закладки сторінок",
    "Choose a bookmark.": "Виберіть закладку.",
    "Bookmark action": "Дія із закладкою",
    "Open bookmark": "Відкрити закладку",
    "Rename bookmark": "Перейменувати закладку",
    "Delete bookmark": "Видалити закладку",
    "Bookmark name": "Назва закладки",
    "Delete the page bookmark \"{label}\"?": "Видалити закладку сторінки «{label}»?",
    "Reader keyboard guide": "Посібник зі скорочень читача",
    "Use the named reader buttons for navigation and bookmarks.": "Використовуйте кнопки читача з назвами для навігації та закладок.",
    "Tab and Shift+Tab move among named native controls.\nThe full source text is read-only; use your usual screen-reader text navigation.\n": "Tab і Shift+Tab переміщують між іменованими елементами керування.\nПовний текст джерела доступний лише для читання; користуйтеся звичною навігацією програми екранного доступу.\n",
    "Escape: close this reader and return to the library.": "Escape: закрити читач і повернутися до бібліотеки.",
    "Resume and bookmarks save the current source page or text segment, not the NVDA cursor. Unknown printed pagination remains unknown. Unverified extracted text remains unverified. Reading and bookmarks do not approve quotations.": "Продовження читання й закладки зберігають поточну сторінку джерела або текстовий сегмент, а не курсор NVDA. Невідома друкована нумерація залишається невідомою. Неперевірений видобутий текст залишається неперевіреним. Читання й закладки не підтверджують цитат.",
    "Reading, Export reading positions and bookmarks saves a separate JSON backup. Complete library backups include validated reader bookmarks, positions and live-reading cursors.": "Команда «Читання, Експортувати позиції читання й закладки» зберігає окрему резервну копію JSON. Повні резервні копії бібліотеки містять перевірені закладки читача, позиції та курсори читання вголос.",
}


def _chosen(index, values):
    if type(index) is not int or not 0 <= index < len(values):
        raise ValueError('Choose one item from the list.')
    return values[index]


@dataclass(frozen=True)
class _Navigation:
    page: object
    history_position: int | None


class _ReadingPositionError(ValueError):
    def __init__(self, total):
        self.total = total
        super().__init__(f'Enter a reading position from 1 to {total}.')


class ReaderController:
    """Validated navigation; persistence failures do not block reading."""

    def __init__(self, desk, state, guard=lambda: None, cancelled=lambda: False, *, defer_display=False):
        self.desk, self.state, self.guard, self.cancelled = desk, state, guard, cancelled
        self.defer_display = defer_display
        self.current = None
        self.history = []
        self.history_position = -1
        self.save_warning = None

    def check(self):
        self.guard()
        if self.cancelled():
            raise TimeoutError('Reading operation cancelled.')

    def _commit(self, page, *, history_position=None):
        self.check()
        if self.defer_display:
            return _Navigation(page, history_position)
        return self.accept(_Navigation(page, history_position))

    def _stopped(self):
        self.guard()
        self._authorize()
        return self.cancelled()

    def accept(self, navigation):
        """Accept an already displayed page; unseen worker results never save."""
        self.check()
        page, history_position = navigation.page, navigation.history_position
        self.save_warning = None
        try:
            self.state.remember(page.location, cancelled=self._stopped)
        except Exception as exc:
            # Reading remains usable on a full/read-only disk. Do not report
            # successful persistence or erase the earlier resume position.
            self.save_warning = f'The page is open, but its resume position could not be saved: {exc}'
        self.current = page
        if history_position is not None:
            self.history_position = history_position
        elif self.history_position < 0 or self.history[self.history_position] != page.location:
            self.history = self.history[:self.history_position + 1]
            self.history.append(page.location)
            # Session history is deliberately bounded; bookmarks remain durable.
            if len(self.history) > 200:
                self.history.pop(0)
            self.history_position = len(self.history) - 1
        return page

    def start(self):
        self.check()
        location = self.state.resume(self.desk.workspace, self.desk.edition)
        page = self.desk.validate(location) if location is not None else self.desk.page(1)
        return self._commit(page)

    def go(self, ordinal):
        self.check()
        if type(ordinal) is not int or not 1 <= ordinal <= len(self.desk.pages):
            raise _ReadingPositionError(len(self.desk.pages))
        return self._commit(self.desk.page(ordinal))

    def move(self, direction):
        if self.current is None:
            raise ValueError('Open a reading position first.')
        if type(direction) is not int or direction not in (-1, 1):
            raise ValueError('Choose Previous or Next.')
        return self.go(self.current.ordinal + direction)

    def history_move(self, direction):
        self.check()
        if type(direction) is not int or direction not in (-1, 1):
            raise ValueError('Choose Back or Forward.')
        position = self.history_position + direction
        if not 0 <= position < len(self.history):
            raise ValueError('There is no further location in this reading session.')
        return self._commit(self.desk.validate(self.history[position]), history_position=position)

    def where(self):
        self.check()
        if self.current is None:
            raise ValueError('Open a reading position first.')
        return self.desk.validate(self.current.location)

    def bookmarks(self):
        self.check()
        self._authorize()
        return self.state.bookmarks(self.desk.workspace, self.desk.edition)

    def _authorize(self):
        with self.desk.library.read(self.desk.workspace) as db:
            if self.desk.topic is not None:
                TopicTree(db, self.desk.workspace)._visible(self.desk.topic)

    def add_bookmark(self, label, location):
        self.check()
        if self.current is None or self.current.location != location:
            raise ValueError('The reading position changed. Add the bookmark again.')
        self.desk.validate(location)
        self.check()
        return self.state.add_bookmark(location, label, cancelled=self._stopped)

    def open_bookmark(self, bookmark):
        self.check()
        return self._commit(self.desk.validate(bookmark.location))

    def _unchanged_bookmark(self, bookmark):
        current = next((item for item in self.bookmarks() if item.id == bookmark.id), None)
        if current != bookmark:
            raise ValueError('The bookmark changed. Open the bookmark list again.')

    def rename_bookmark(self, bookmark, label):
        self._unchanged_bookmark(bookmark)
        self.check()
        return self.state.rename_bookmark(self.desk.workspace, self.desk.edition, bookmark.id, label,
                                          cancelled=self._stopped)

    def delete_bookmark(self, bookmark):
        self._unchanged_bookmark(bookmark)
        self.check()
        self.state.delete_bookmark(self.desk.workspace, self.desk.edition, bookmark.id,
                                   cancelled=self._stopped)


def _locator_text(locator, tr):
    # Only the existing validated locator type may supply a localized page label.
    # Never infer printed pagination from a physical index or candidate label.
    if not isinstance(locator, Locator):
        return locator.display()
    if locator.kind == 'logical_segment':
        return tr('Segment {index} (unpaginated)', index=locator.index)
    if locator.verified:
        return tr('p. {printed} (PDF page {index})', printed=locator.printed, index=locator.index)
    return tr('PDF page {index} (printed page unverified)', index=locator.index)


def location_text(page, parent=None):
    tr = dialog_translator(parent, _READING_UK)
    return '\n'.join((
        tr('{title}; author {author}.', title=page.title, author=page.author or tr('unknown')),
        tr('Reading position {ordinal} of {total}. {locator}.', ordinal=page.ordinal,
           total=page.total, locator=_locator_text(page.locator, tr)),
        tr(page.status),
        tr('Resume and bookmarks retain this source page or text segment, not the screen reader cursor.'),
    ))


class ReadingDialog:
    """Modal native reader with a cancellable worker and no late UI callbacks."""

    def __init__(self, parent, desk, state, guard):
        import wx

        self.wx, self.parent = wx, parent
        self.dialog = wx.Dialog(parent, title=self._tr('Read book — {title}', title=desk.title), size=(880, 700))
        self.dialogs = NativeDialogs()
        self.cancelled = threading.Event()
        # Native source validation must observe this dialog's cancel action,
        # independently of the host job that originally created the desk.
        desk.cancelled = self.cancelled.is_set
        self.controller = ReaderController(desk, state, guard, self.cancelled.is_set, defer_display=True)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='reading-desk')
        self.closed = self.busy = False
        self.buttons = []
        self.command_buttons = {}
        self.accelerators = []
        self._accelerator_ids = []
        layout = wx.BoxSizer(wx.VERTICAL)
        # Native edit accessibility derives its label from the preceding HWND.
        # Keep each visible label immediately before its edit in creation order.
        self.location_label = wx.StaticText(self.dialog)
        self.location_label.SetLabelText(self._tr('Current source location and verification status'))
        layout.Add(self.location_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.location = wx.TextCtrl(self.dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.location.SetName(self._tr('Current source location and verification status'))
        self.location.SetMinSize((-1, 90))
        layout.Add(self.location, 0, wx.EXPAND | wx.ALL, 8)
        self.text_label = wx.StaticText(self.dialog)
        self.text_label.SetLabelText(self._tr('Full source page or text segment'))
        layout.Add(self.text_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.text = wx.TextCtrl(self.dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.text.SetName(self._tr('Full source page or text segment'))
        layout.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        navigation = wx.WrapSizer(wx.HORIZONTAL)
        self._button(navigation, 'Previous source location', lambda _: self.navigate(-1),
                     command_id='reader.previous')
        self._button(navigation, 'Next source location', lambda _: self.navigate(1),
                     command_id='reader.next')
        self._button(navigation, 'Go to reading position...', self.go_to, command_id='reader.goto')
        self._button(navigation, 'Start at first source location', lambda _: self.go_first(),
                     command_id='reader.first')
        layout.Add(navigation, 0, wx.EXPAND | wx.ALL, 4)
        history = wx.BoxSizer(wx.HORIZONTAL)
        self._button(history, 'Back in reading session', lambda _: self.history(-1),
                     command_id='reader.back')
        self._button(history, 'Forward in reading session', lambda _: self.history(1),
                     command_id='reader.forward')
        self._button(history, 'Where am I?', self.where,
                     command_id='reader.where')
        layout.Add(history, 0, wx.EXPAND | wx.ALL, 4)
        bookmarks = wx.BoxSizer(wx.HORIZONTAL)
        self._button(bookmarks, 'Add named page bookmark...', self.add_bookmark,
                     command_id='reader.bookmark_add')
        self._button(bookmarks, 'Manage page bookmarks...', self.manage_bookmarks,
                     command_id='reader.bookmarks')
        self._button(bookmarks, 'Reader keyboard guide', self.help, command_id='reader.help')
        self._button(bookmarks, 'Find a reader command...', lambda event: self.keyboard.commands(event),
                     command_id='reader.commands')
        self._button(bookmarks, 'Reader keyboard shortcuts...', lambda event: self.keyboard.settings(event),
                     command_id='reader.settings')
        self._button(bookmarks, 'Create editable reading copy...', self.edit_reading_copy)
        self._button(bookmarks, 'Read aloud from this source...', self.read_aloud,
                     command_id='reader.speak')
        layout.Add(bookmarks, 0, wx.EXPAND | wx.ALL, 4)
        self.status_label = wx.StaticText(self.dialog)
        self.status_label.SetLabelText(self._tr('Reading operation status'))
        layout.Add(self.status_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self.dialog, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(self._tr('Reading operation status'))
        self.status.SetMinSize((-1, 65))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.cancel = wx.Button(self.dialog, label=self._tr('Cancel reader operation'))
        self.cancel.SetName(self._tr('Cancel reader operation'))
        self.cancel.Bind(wx.EVT_BUTTON, lambda _: self.cancelled.set())
        self.cancel.Disable()
        footer.Add(self.cancel, 0, wx.ALL, 4)
        close = wx.Button(self.dialog, wx.ID_CANCEL, self._tr('Close reader'))
        close.SetName(self._tr('Close reader'))
        close.Bind(wx.EVT_BUTTON, self.close)
        footer.Add(close, 0, wx.ALL, 4)
        layout.Add(footer, 0, wx.ALIGN_RIGHT)
        self.dialog.SetSizer(layout)
        self.dialog.SetEscapeId(wx.ID_CANCEL)
        from .reading_shortcuts import ReaderKeyboardAdapter
        self.keyboard = ReaderKeyboardAdapter(self, getattr(parent, 'keyboard_commands', None))
        self.dialog.Bind(wx.EVT_CLOSE, self.close)

    def _tr(self, message, **values):
        return dialog_translator(getattr(self, 'parent', None), _READING_UK)(message, **values)

    def _button(self, sizer, label, handler, modifier=None, key=None, *, command_id=None):
        wx = self.wx
        # Registered buttons retain canonical English names for the existing
        # ReaderKeyboardAdapter, which owns their translations and remaps.
        if command_id is None:
            label = self._tr(label)
        button = wx.Button(self.dialog, label=label)
        button.SetName(label)
        button.Bind(wx.EVT_BUTTON, handler)
        sizer.Add(button, 0, wx.ALL, 3)
        self.buttons.append(button)
        if command_id is not None:
            self.command_buttons[command_id] = (button, handler)
        elif modifier is not None:
            identifier = wx.NewIdRef()
            self._accelerator_ids.append(identifier)
            self.dialog.Bind(wx.EVT_MENU, handler, id=int(identifier))
            self.accelerators.append((modifier, key, int(identifier)))
        return button

    def _error(self, error):
        message = (self._tr('Enter a reading position from 1 to {total}.', total=error.total)
                   if isinstance(error, _ReadingPositionError) else self._tr(str(error)))
        self.status.ChangeValue(message)
        self.status.SetFocus()

    def edit_reading_copy(self, event=None):
        def opened(page):
            from ..reader.narration import NarrationStore, new_project
            from .narration_editor import open_narration_editor
            store = NarrationStore(self.controller.desk.library.root)
            project = new_project(page.raw_text,
                title=f'{page.title} — {page.locator.display()}'[:200], source_location=page.location)
            open_narration_editor(self.dialog, store, project, guard=self.controller.check)
            self.controller.check()
            self.text.SetFocus()
        self._run('Preparing editable reading copy', self.controller.where, opened)

    def read_aloud(self, event=None):
        if self.closed or self.busy or self.controller.current is None:
            return
        # A settled cancellation belongs to its earlier operation. This new
        # explicit command still rechecks the visible source and library guard.
        self.cancelled.clear()
        try:
            from .live_reading import show_live_reader, selected_source_offsets, source_offset
            self.controller.check()
            page, desk = self.controller.current, self.controller.desk
            selection = selected_source_offsets(self.text, page.raw_text)
            cursor = source_offset(page.raw_text, self.text.GetRange(0, self.text.GetInsertionPoint()))
            def load(ordinal, cancelled):
                previous = desk.cancelled
                desk.cancelled = lambda: previous() or cancelled()
                try:
                    self.controller.check()
                    return desk.page(ordinal)
                finally:
                    desk.cancelled = previous
            warning = show_live_reader(self.dialog, desk.library.root, page.raw_text,
                title=page.title, cursor=cursor, selection=selection, location=page.location,
                guard=self.controller.check, source_loader=load, ordinal=page.ordinal, total=page.total)
            self.controller.check()
            self.status.ChangeValue(warning or self._tr('Live reading closed. Original source text is unchanged.'))
            self.text.SetFocus()
        except Exception as exc:
            self._error(exc)

    def _run(self, title, operation, done):
        if self.closed:
            return
        if self.busy:
            self._error('Wait for the current reader operation or choose Cancel reader operation.')
            return
        self.busy = True
        self.cancelled.clear()
        for button in self.buttons:
            button.Disable()
        self.cancel.Enable()
        self.status.ChangeValue(self._tr(title) + '…')

        def work():
            self.controller.check()
            return operation()

        def finish(future):
            def apply():
                if self.closed:
                    return
                self.busy = False
                for button in self.buttons:
                    button.Enable()
                self.cancel.Disable()
                try:
                    result = future.result()
                    self.controller.check()
                    done(result)
                except Exception as exc:
                    self._error(exc)
            if not self.closed:
                self.wx.CallAfter(apply)
        try:
            self.executor.submit(work).add_done_callback(finish)
        except Exception as exc:
            self.busy = False
            for button in self.buttons:
                button.Enable()
            self.cancel.Disable()
            self._error(exc)

    def _page(self, navigation):
        self.controller.check()
        page = navigation.page
        self.text.ChangeValue(page.raw_text)
        self.text.SetInsertionPoint(0)
        self.location.ChangeValue(location_text(page, getattr(self, 'parent', None)))
        # Only this UI-thread acceptance can change resume/history. A worker
        # completed after cancellation or close never reaches this point.
        self.controller.accept(navigation)
        help_shortcut = self.keyboard.shortcut('reader.help') if hasattr(self, 'keyboard') else 'F1'
        self.status.ChangeValue(self.controller.save_warning or (
            self._tr('Source location loaded. Page-level resume saved. Use {shortcut} for reader shortcuts.',
                     shortcut=help_shortcut) if help_shortcut else
            self._tr('Source location loaded. Page-level resume saved. Choose Reader keyboard guide for shortcuts.')))
        self.text.SetFocus()

    def navigate(self, direction):
        self._run('Opening source location', lambda: self.controller.move(direction), self._page)

    def go_first(self):
        self._run('Opening first source location', lambda: self.controller.go(1), self._page)

    def history(self, direction):
        self._run('Returning to reading location', lambda: self.controller.history_move(direction), self._page)

    def go_to(self, event=None):
        if self.busy:
            return
        value = self.dialogs.text(self.dialog, self._tr('Go to reading position'),
            self._tr('Position from 1 to {total} in source order. This is not an asserted printed page number.',
                     total=len(self.controller.desk.pages)),
            str(self.controller.current.ordinal if self.controller.current else 1))
        if value is None:
            self.text.SetFocus()
            return
        try:
            if not value.strip().isascii() or not value.strip().isdecimal():
                raise ValueError('Enter a whole-number reading position.')
            position = int(value.strip())
            self._run('Opening reading position', lambda: self.controller.go(position), self._page)
        except Exception as exc:
            self._error(exc)

    def where(self, event=None):
        def show(page):
            self.location.ChangeValue(location_text(page, getattr(self, 'parent', None)))
            self.location.SetInsertionPoint(0)
            self.status.ChangeValue(self._tr('Current source location checked.'))
            self.status.SetInsertionPoint(0)
            self.location.SetFocus()
        self._run('Checking current source location', self.controller.where, show)

    def add_bookmark(self, event=None):
        if self.busy:
            return
        page = self.controller.current
        if page is None:
            self._error('Open a reading position first.')
            return
        label = self.dialogs.text(self.dialog, self._tr('Add page bookmark'),
            self._tr('Bookmark name. The bookmark saves this source page or text segment.'), page.locator.display())
        if label is None:
            self.text.SetFocus()
            return
        self._run('Saving page bookmark', lambda: self.controller.add_bookmark(label, page.location),
                  lambda _: self._message('Page bookmark saved.'))

    def _message(self, value):
        self.status.ChangeValue(self._tr(value))
        self.status.SetFocus()

    def manage_bookmarks(self, event=None):
        def continue_after_modal(accepted):
            # A nested modal can outlive the reader or its original scope.
            # Recheck before another dialog or a new operation clears cancellation.
            if self.closed:
                return False
            self.controller.check()
            if not accepted:
                self.status.ChangeValue(self._tr('Bookmark management cancelled. No bookmark action was performed.'))
                self.text.SetFocus()
                return False
            return True

        def choose(rows):
            if not rows:
                shortcut = self.keyboard.shortcut('reader.bookmark_add') if hasattr(self, 'keyboard') else 'Ctrl+B'
                self._message(self._tr('This book has no page bookmarks yet. ')
                              + (self._tr('Use {shortcut} to add one.', shortcut=shortcut) if shortcut
                                 else self._tr('Choose Add named page bookmark.')))
                return
            labels = [self._tr('{label}; {kind} {index}; source revision {revision}',
                               label=item.label, kind=self._tr(item.location.kind.replace('_', ' ')),
                               index=item.location.index, revision=item.location.revision[:12]) for item in rows]
            index = self.dialogs.choose(self.dialog, self._tr('Page bookmarks'), self._tr('Choose a bookmark.'), labels)
            if not continue_after_modal(index is not None):
                return
            item = _chosen(index, rows)
            action = self.dialogs.choose(self.dialog, self._tr('Bookmark action'), item.label,
                                         tuple(self._tr(action) for action in
                                               ('Open bookmark', 'Rename bookmark', 'Delete bookmark')))
            if not continue_after_modal(action is not None):
                return
            _chosen(action, (0, 1, 2))
            if action == 0:
                self._run('Opening bookmarked source', lambda: self.controller.open_bookmark(item), self._page)
            elif action == 1:
                label = self.dialogs.text(self.dialog, self._tr('Rename bookmark'), self._tr('Bookmark name'), item.label)
                if continue_after_modal(label is not None):
                    self._run('Renaming bookmark', lambda: self.controller.rename_bookmark(item, label),
                              lambda _: self._message('Bookmark renamed.'))
            else:
                confirmation = self.wx.MessageDialog(self.dialog,
                    self._tr('Delete the page bookmark "{label}"?', label=item.label), self._tr('Delete bookmark'),
                    self.wx.YES_NO | self.wx.NO_DEFAULT | self.wx.ICON_QUESTION)
                try:
                    accepted = confirmation.ShowModal() == self.wx.ID_YES
                finally:
                    confirmation.Destroy()
                if continue_after_modal(accepted):
                    self._run('Deleting bookmark', lambda: self.controller.delete_bookmark(item),
                              lambda _: self._message('Bookmark deleted. Source text is unchanged.'))
        self._run('Loading page bookmarks', self.controller.bookmarks, choose)

    def help(self, event=None):
        if self.busy:
            return
        shortcuts = (self.keyboard.guide() if hasattr(self, 'keyboard') else
                     self._tr('Use the named reader buttons for navigation and bookmarks.'))
        self.dialogs.show(self.dialog, self._tr('Reader keyboard guide'),
            self._tr('Tab and Shift+Tab move among named native controls.\n'
                     'The full source text is read-only; use your usual screen-reader text navigation.\n')
            + shortcuts + '\n' + self._tr('Escape: close this reader and return to the library.') + '\n\n'
            + self._tr('Resume and bookmarks save the current source page or text segment, not the NVDA cursor. '
                       'Unknown printed pagination remains unknown. Unverified extracted text remains unverified. '
                       'Reading and bookmarks do not approve quotations.') + '\n\n'
            + self._tr('Reading, Export reading positions and bookmarks saves a separate JSON backup. '
                       'Complete library backups include validated reader bookmarks, positions and live-reading cursors.'))
        self.text.SetFocus()

    def close(self, event=None):
        if self.closed:
            return
        self.closed = True
        self.cancelled.set()
        if hasattr(self, 'keyboard'):
            self.keyboard.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CANCEL)

    def show(self):
        try:
            self._run('Resuming source reading', self.controller.start, self._page)
            self.dialog.ShowModal()
        finally:
            self.close()
            self.dialog.Destroy()


@dataclass(frozen=True)
class _Scope:
    library: object
    workspace: str
    topic: str | None

    @property
    def ids(self):
        return self.workspace, self.topic


class ReadingDialogs(NativeDialogs):
    def path(self, parent, *, save):
        import wx
        tr = dialog_translator(parent, _READING_UK)
        dialog = wx.FileDialog(parent,
            tr('Export reading positions and bookmarks' if save else 'Import reading positions and bookmarks'),
            defaultFile='reading-bookmarks.json' if save else '',
            wildcard=tr('Reading state JSON (*.json)|*.json'),
            style=wx.FD_SAVE if save else (wx.FD_OPEN | wx.FD_FILE_MUST_EXIST))
        try:
            return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()


class ReadingActions:
    def __init__(self, frame, *, dialogs=None, desk_factory=ReadingDesk,
                 state_factory=ReadingState, reader_factory=ReadingDialog):
        self.frame = frame
        self.dialogs = dialogs or ReadingDialogs()
        self.desk_factory, self.state_factory, self.reader_factory = desk_factory, state_factory, reader_factory

    def _scope(self):
        frame = self.frame
        if frame.working or getattr(frame, 'busy', False):
            raise ValueError('Wait for the current operation or choose Cancel current operation.')
        if getattr(frame, '_closing', False):
            raise ValueError('The library is closing.')
        if frame.active is None:
            raise ValueError('Open a library first.')
        return _Scope(frame.library, *frame.active)

    def _guard(self, scope):
        if (self.frame.library is not scope.library or self.frame.active != scope.ids
                or getattr(self.frame, '_closing', False)):
            raise ValueError('The library or research topic changed. Open the reader again.')
        with scope.library.read(scope.workspace) as db:
            if scope.topic is not None:
                TopicTree(db, scope.workspace)._visible(scope.topic)

    def _authorize(self, scope):
        self._guard(scope)

    def _completion_guard(self, scope):
        self._guard(scope)
        if self.frame.cancel_event.is_set():
            raise TimeoutError('Reading operation cancelled.')

    def _focus(self, scope, control):
        try:
            self._guard(scope)
            if not self.frame.working:
                control.SetFocus()
        except (ValueError, AttributeError, RuntimeError):
            pass

    def _run(self, scope, operation):
        self._guard(scope)
        if self.frame.cancel_event.is_set():
            raise TimeoutError('Reading operation cancelled.')
        return operation()

    def open_book(self, event=None):
        try:
            scope = self._scope()
            panel = self.frame.book.GetPage(1) if self.frame.book is not None else None
            if panel is not None and (panel.workspace != scope.workspace or not panel.ready):
                raise ValueError('Refresh Books and Collections before reading a book.')
            selection = panel._selection() if panel is not None else (None, None, None)
            edition = selection[2]
            focus = panel.books if panel is not None else self.frame.choice

            def build(selected):
                self._guard(scope)
                self.frame.run_job('Opening source reader',
                    lambda: self._run(scope, lambda: self.desk_factory(scope.library,
                        scope.workspace, selected, topic=scope.topic,
                        cancelled=self.frame.cancel_event.is_set)), opened)

            def opened(desk):
                self._completion_guard(scope)
                # The reader owns cancellation after the initial host job ends.
                reader = self.reader_factory(self.frame, desk, self.state_factory(scope.library.root),
                                             lambda: self._guard(scope))
                try:
                    reader.show()
                finally:
                    self._focus(scope, focus)

            def choose(rows):
                self._completion_guard(scope)
                if not rows:
                    self.frame.report('This library has no books. Import a source first.')
                    return
                labels = [f'{row.title or "Untitled"}; {"; ".join(row.authors) or "unknown author"}; '
                          f'edition {row.edition or "unknown"}; ID {row.edition_id}' for row in rows[:200]]
                index = self.dialogs.choose(self.frame, 'Read a book',
                    'Choose a book.' + (' Showing the first 200 books; use Books and Collections for other books.'
                                        if len(rows) > 200 else ''), labels)
                if index is None:
                    self._focus(scope, focus)
                    return
                build(_chosen(index, rows[:200]).edition_id)

            if edition is None:
                self.frame.run_job('Loading books for reading',
                    lambda: self._run(scope, lambda: scope.library.browse(scope.workspace, limit=201)), choose)
            else:
                if edition not in panel.rows:
                    raise ValueError('The selected book changed. Refresh Books and Collections.')
                build(edition)
        except Exception as exc:
            self.frame.report(f'Reader not opened: {exc}')

    def export_state(self, event=None):
        try:
            scope = self._scope()
            path = self.dialogs.path(self.frame, save=True)
            if path is None:
                return
            approval = approve_export_destination(self.frame, path, private_root=scope.library.root)
            if approval is None:
                return
            self._guard(scope)

            def save():
                self._authorize(scope)
                state = self.state_factory(scope.library.root)
                content = state.export_state(scope.workspace)
                return self._run(scope, lambda: write_export(path, content, private_root=scope.library.root,
                    approval=approval, cancelled=self.frame.cancel_event.is_set))
            self.frame.run_job('Exporting reading state', lambda: self._run(scope, save),
                lambda receipt: self.frame.report(export_completion(
                    'Reading positions and page bookmarks exported.', receipt)))
        except Exception as exc:
            self.frame.report(f'Reading state was not exported: {exc}')

    def import_state(self, event=None):
        try:
            scope = self._scope()
            path = self.dialogs.path(self.frame, save=False)
            if path is None:
                return
            self._guard(scope)

            def load():
                self._authorize(scope)
                info = path.lstat()
                if (not stat.S_ISREG(info.st_mode) or path.is_symlink() or info.st_nlink != 1
                        or bool(getattr(info, 'st_file_attributes', 0) & 0x400)
                        or not 0 < info.st_size <= MAX_BYTES):
                    raise ValueError(f'Choose an ordinary reading-state JSON file no larger than {MAX_BYTES // 1024 // 1024} MiB.')
                with path.open('rb') as source:
                    raw = source.read(MAX_BYTES + 1)
                if len(raw) != info.st_size or len(raw) > MAX_BYTES:
                    raise ValueError('The reading-state file changed while opening it.')
                content = raw.decode('utf-8')
                state, desks = self.state_factory(scope.library.root), {}

                def validate(location):
                    self._guard(scope)
                    if self.frame.cancel_event.is_set():
                        raise TimeoutError('Reading-state import cancelled.')
                    if location.workspace != scope.workspace:
                        raise ValueError('The imported bookmark belongs to another library.')
                    if location.edition not in desks:
                        desks[location.edition] = self.desk_factory(scope.library, scope.workspace,
                            location.edition, topic=scope.topic, cancelled=self.frame.cancel_event.is_set)
                    return desks[location.edition].validate(location)
                def stopped():
                    self._guard(scope)
                    return self.frame.cancel_event.is_set()
                return self._run(scope, lambda: state.import_state(scope.workspace, content, validate,
                                                                  cancelled=stopped))

            self.frame.run_job('Importing and validating reading state', lambda: self._run(scope, load),
                lambda count: self.frame.report(f'Reading state imported: {count} entries. Existing bookmarks were kept.'))
        except Exception as exc:
            self.frame.report(f'Reading state was not imported: {exc}')


def install_reading_desk_actions(frame):
    existing = getattr(frame, 'reading_desk_actions', None)
    if existing is not None:
        return existing
    import wx
    actions = ReadingActions(frame)
    menu = wx.Menu()
    for label, handler in (
            ('&Read selected book...\tCtrl+R', actions.open_book),
            ('&Export reading positions and bookmarks...', actions.export_state),
            ('&Import reading positions and bookmarks...', actions.import_state)):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, handler, item)
    frame.GetMenuBar().Append(menu, 'Rea&ding')
    frame.reading_desk_actions = actions
    return actions
