"""Bind the native EPUB reader to the current catalog selection and scope."""
from dataclasses import dataclass

from ..reader.ebook_contents import open_ebook, read_chapter
from .ebook_dialog import show_ebook
from .ebook_locale import ebook_translator
from .ebook_reader import _authorized_scope


@dataclass(frozen=True)
class _BookSelection:
    library: object
    workspace: str
    topic: str | None
    notebook: object
    panel: object
    selection: tuple
    row: object

    @property
    def edition(self):
        return self.selection[2]


class EbookActions:
    def __init__(self, frame, *, reader=None):
        self.frame = frame
        self.reader = show_ebook if reader is None else reader
        self._background_chapters = reader is None

    def _selected(self):
        frame = self.frame
        if getattr(frame, '_closing', False):
            raise ValueError('The library is closing.')
        if frame.working or getattr(frame, 'busy', False):
            raise ValueError('An operation is already running. Wait or choose Cancel current operation.')
        if frame.active is None:
            raise ValueError('Open a library first.')
        if frame.book is None:
            raise ValueError('Open Books and Collections and select an imported EPUB first.')
        workspace, topic = frame.active
        panel = frame.book.GetPage(1)
        if panel.workspace != workspace or not panel.ready:
            raise ValueError('Refresh Books and Collections before opening an electronic book.')
        selection = panel._selection()
        row = panel.rows.get(selection[2])
        if row is None:
            raise ValueError('Select an imported EPUB in Books and Collections first.')
        return _BookSelection(frame.library, workspace, topic, frame.book, panel, selection, row)

    def _current(self, selected):
        frame = self.frame
        try:
            return (not getattr(frame, '_closing', False)
                    and frame.library is selected.library
                    and frame.active == (selected.workspace, selected.topic)
                    and frame.book is selected.notebook
                    and frame.book.GetPage(1) is selected.panel
                    and selected.panel.workspace == selected.workspace and selected.panel.ready
                    and selected.panel._selection() == selected.selection
                    and selected.panel.rows.get(selected.edition) == selected.row
                    # A worker may finish just before another operation archives
                    # the library/topic. Reauthorize before accepting its result
                    # or rendering already loaded text, even if frame IDs match.
                    and _authorized_scope(selected.library, selected.workspace, selected.topic))
        except (AttributeError, RuntimeError, IndexError):
            return False

    def _guard(self, selected):
        if not self._current(selected):
            raise ValueError('The selected book, library or topic changed. Open the reader again.')

    def _restore_focus(self, selected):
        def current():
            return (self._current(selected) and not self.frame.working
                    and not getattr(self.frame, 'busy', False))

        if not current():
            return
        status_target = False
        try:
            page = selected.notebook.GetSelection()
            # Native selection queries and focus delivery can reenter the
            # desktop. Never retarget a replacement scope or a busy owner.
            if not current():
                return
            status_target = page != 1
            target = self.frame.status if status_target else selected.panel.books
            target.SetFocus()
        except (AttributeError, RuntimeError) as primary:
            if not current():
                return
            if status_target:
                raise  # The status control was already attempted.
            try:
                self.frame.status.SetFocus()
            except (AttributeError, RuntimeError) as cleanup:
                primary.add_note('Fallback focus also failed: ' + type(cleanup).__name__)
                raise primary from cleanup

    def open(self, event=None):
        t = ebook_translator(self.frame)
        try:
            selected = self._selected()
            cancelled = self.frame.cancel_event.is_set
            self._guard(selected)

            def load():
                # This runs on the worker. Captured identities, not wx controls
                # or a later active scope, reach the authorization service.
                return open_ebook(selected.library, selected.workspace, selected.edition,
                                  authorized_topic=selected.topic, cancelled=cancelled)

            def ready(contents):
                self._guard(selected)
                if cancelled():
                    raise InterruptedError('Reading the electronic book was cancelled.')
                revision = contents['revision']

                def load_contents():
                    self._guard(selected)
                    return contents

                def load_chapter(ordinal):
                    if not self._background_chapters:
                        # Injected synchronous readers retain their original contract.
                        self._guard(selected)
                    elif not _authorized_scope(selected.library, selected.workspace, selected.topic):
                        raise ValueError('The selected book, library or topic changed. Open the reader again.')
                    return read_chapter(selected.library, selected.workspace, selected.edition,
                                        revision, ordinal, authorized_topic=selected.topic,
                                        cancelled=cancelled)

                try:
                    background = (dict(run_job=self.frame.run_job, cancel_event=self.frame.cancel_event)
                                  if self._background_chapters else {})
                    self.reader(self.frame, load_contents, load_chapter,
                                still_current=lambda: self._current(selected), **background)
                except BaseException as primary:
                    try:
                        self._restore_focus(selected)
                    except Exception as cleanup:
                        primary.add_note('EPUB focus restoration also failed: ' + type(cleanup).__name__)
                    raise
                else:
                    self._restore_focus(selected)

            self.frame.run_job(t('Loading electronic-book contents'), load, ready)
        except Exception as exc:
            self.frame.report(t('Electronic-book reader not opened: {error}', error=t(str(exc))))


def install_ebook_actions(frame):
    """Add one Library menu command and retain its handler for the frame."""
    existing = getattr(frame, 'ebook_actions', None)
    if existing is not None:
        return existing
    import wx

    index = frame.menu_bar.FindMenu('Library')
    if index < 0:
        raise ValueError('The Library menu is required for electronic-book reading.')
    actions = EbookActions(frame)
    menu = frame.menu_bar.GetMenu(index)
    menu.AppendSeparator()
    item = menu.Append(wx.ID_ANY, 'Read electronic book contents\tCtrl+Shift+O')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    frame.ebook_actions = actions
    return actions
