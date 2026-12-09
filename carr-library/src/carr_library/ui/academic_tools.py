"""Academic workflows composed from the existing scoped application services.

Long reads and exports use the desktop job runner. Modal choices never authorize
another library or topic, and exports never trust the displayed matrix cache.
"""
from dataclasses import dataclass

from ..research.export_file import write_export
from .export_destination import approve_export_destination
from ..research.topic_literature_matrix import build_literature_matrix, export_matrix
from ..research.outline_export import export_topic_outline as export_outline
from .literature_matrix import make_matrix_dialog
from .studio_dialog_language import dialog_translator
from .research_actions import localize_dialog_buttons


_UK = {
    "Export research outline": "Експорт плану дослідження",
    "Export the active research topic as an ordered outline. Source quotations and your research notes have separate labels.": "Експортуйте активну тему дослідження як упорядкований план. Цитати джерел і ваші дослідницькі нотатки мають окремі позначення.",
    "Include &subtopics": "Включити підтеми (&S)",
    "Include subtopics in research outline": "Включити підтеми до плану дослідження",
    "Only this exact tag; blank includes all": "Лише ця точна мітка; порожнє поле включає всі",
    "Exact tag for outline; blank includes all tags": "Точна мітка для плану; порожнє поле включає всі мітки",
    "Export format": "Формат експорту",
    "Markdown (.md)": "Markdown (.md)",
    "Plain text (.txt)": "Звичайний текст (.txt)",
    "Research outline export format": "Формат експорту плану дослідження",
    "Choose a valid outline export format.": "Виберіть чинний формат експорту плану.",
    "Save research outline": "Зберегти план дослідження",
    "Save literature review": "Зберегти огляд літератури",
    "Plain text (*.txt)|*.txt": "Звичайний текст (*.txt)|*.txt",
    "Wait for the current operation or choose Cancel current operation.": "Дочекайтеся поточної операції або виберіть «Скасувати поточну операцію».",
    "The library is closing.": "Бібліотека закривається.",
    "Open a library first.": "Спочатку відкрийте бібліотеку.",
    "Open a research topic using Library and research topic first.": "Спочатку відкрийте тему через «Бібліотека й тема дослідження».",
    "The selected library or topic changed. Open the command again.": "Вибрана бібліотека або тема змінилася. Відкрийте команду знову.",
    "Source comparison closed. Saved research is unchanged.": "Порівняння джерел закрито. Збережене дослідження не змінено.",
    "Unknown source comparison action.": "Невідома дія порівняння джерел.",
    "Source comparison: {error}": "Порівняння джерел: {error}",
    "Source comparison unavailable: {error}": "Порівняння джерел недоступне: {error}",
    "Select a saved evidence item first.": "Спочатку виберіть збережений матеріал.",
    "The saved evidence editor is no longer available.": "Редактор збережених матеріалів більше недоступний.",
    "The saved evidence section is unavailable.": "Розділ збережених матеріалів недоступний.",
    "Outline export cancelled. No file was written.": "Експорт плану скасовано. Файл не записано.",
    "Outline export unavailable: {error}": "Експорт плану недоступний: {error}",
    "Export cancelled. No file was written.": "Експорт скасовано. Файл не записано.",
    "Export saved: {path}": "Експорт збережено: {path}",
    "The selected library changed. Run the catalog check again.": "Вибрана бібліотека змінилася. Запустіть перевірку каталогу знову.",
    "Book metadata saved. Run the catalog quality check again to review the updated record.": "Метадані книжки збережено. Запустіть перевірку якості каталогу знову, щоб переглянути оновлений запис.",
    "Metadata editor unavailable: {error}": "Редактор метаданих недоступний: {error}",
}


def _tr(parent, message, **values):
    return dialog_translator(parent, _UK)(message, **values)


@dataclass(frozen=True)
class AcademicScope:
    library: object
    workspace: str
    topic: str | None

    @property
    def ids(self):
        return self.workspace, self.topic


class AcademicDialogs:
    def matrix(self, frame, snapshot, *, include_descendants=True, tag_filter=None):
        dialog = make_matrix_dialog(frame, snapshot, include_descendants=include_descendants,
                                    tag_filter=tag_filter)
        try:
            dialog.ShowModal()
            return dialog.command
        finally:
            dialog.Destroy()

    def outline_options(self, frame, *, include_descendants=True, tag_filter=None):
        import wx

        tr = dialog_translator(frame, _UK)
        dialog = wx.Dialog(frame, title=tr('Export research outline'), size=(570, 340))
        try:
            layout = wx.BoxSizer(wx.VERTICAL)
            description = wx.StaticText(dialog, label=tr(
                'Export the active research topic as an ordered outline. '
                'Source quotations and your research notes have separate labels.'))
            description.Wrap(520)
            layout.Add(description, 0, wx.EXPAND | wx.ALL, 8)
            descendants = wx.CheckBox(dialog, label=tr('Include &subtopics'))
            descendants.SetName(tr('Include subtopics in research outline'))
            descendants.SetValue(include_descendants)
            layout.Add(descendants, 0, wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Only this exact tag; blank includes all')),
                       0, wx.LEFT | wx.RIGHT, 8)
            tag = wx.TextCtrl(dialog, value=tag_filter or '')
            tag.SetName(tr('Exact tag for outline; blank includes all tags'))
            layout.Add(tag, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Export format')), 0, wx.LEFT | wx.RIGHT, 8)
            kind = wx.Choice(dialog, choices=[tr('Markdown (.md)'), tr('Plain text (.txt)')])
            kind.SetName(tr('Research outline export format'))
            kind.SetSelection(0)
            layout.Add(kind, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL),
                       0, wx.ALIGN_RIGHT | wx.ALL, 8)
            dialog.SetSizer(layout)
            localize_dialog_buttons(dialog, frame, wx)
            dialog.SetEscapeId(wx.ID_CANCEL)
            descendants.SetFocus()
            if dialog.ShowModal() != wx.ID_OK:
                return None
            index = kind.GetSelection()
            if type(index) is not int or index not in (0, 1):
                raise ValueError(tr('Choose a valid outline export format.'))
            return descendants.GetValue(), tag.GetValue().strip() or None, ('markdown', 'text')[index]
        finally:
            dialog.Destroy()

    def save_path(self, frame, *, kind, format):
        import wx

        tr = dialog_translator(frame, _UK)
        extension, wildcard = {
            'markdown': ('md', 'Markdown (*.md)|*.md'),
            'text': ('txt', 'Plain text (*.txt)|*.txt'),
            'csv': ('csv', 'CSV (*.csv)|*.csv'),
        }[format]
        name = 'research-outline' if kind == 'outline' else 'literature-review'
        dialog = wx.FileDialog(frame, tr('Save research outline' if kind == 'outline' else 'Save literature review'),
            defaultFile=f'{name}.{extension}', wildcard=tr(wildcard),
            style=wx.FD_SAVE)
        try:
            return dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()


class AcademicActions:
    def __init__(self, frame, dialogs=None):
        self.frame = frame
        self.dialogs = dialogs or AcademicDialogs()

    def grounded_answer(self, event=None):
        from .grounded_research import UK, open_grounded_research
        try:
            self._scope(topic=True)
            open_grounded_research(self.frame)
        except Exception as error:
            self.frame.report(dialog_translator(self.frame, UK)(
                'Research request unavailable: {error}', error=error))

    def _scope(self, *, topic=False):
        frame = self.frame
        if frame.working or getattr(frame, 'busy', False):
            raise ValueError(_tr(self.frame, 'Wait for the current operation or choose Cancel current operation.'))
        if getattr(frame, '_closing', False):
            raise ValueError(_tr(self.frame, 'The library is closing.'))
        if frame.active is None:
            raise ValueError(_tr(self.frame, 'Open a library first.'))
        if topic and frame.active[1] is None:
            raise ValueError(_tr(self.frame, 'Open a research topic using Library and research topic first.'))
        return AcademicScope(frame.library, *frame.active)

    def _current(self, scope):
        return (not getattr(self.frame, '_closing', False)
                and self.frame.library is scope.library and self.frame.active == scope.ids)

    def _require_current(self, scope):
        if not self._current(scope):
            raise ValueError(_tr(self.frame, 'The selected library or topic changed. Open the command again.'))

    def compare_sources(self, event=None, *, include_descendants=True, tag_filter=None):
        try:
            scope = self._scope(topic=True)

            def load():
                return build_literature_matrix(scope.library, scope.workspace, scope.topic,
                    include_descendants=True, cancelled=self.frame.cancel_event.is_set)

            def done(snapshot):
                if not self._current(scope):
                    return
                try:
                    command = self.dialogs.matrix(self.frame, snapshot,
                        include_descendants=include_descendants, tag_filter=tag_filter)
                    if command is None:
                        self.frame.report(_tr(self.frame, 'Source comparison closed. Saved research is unchanged.'))
                        return
                    self._require_current(scope)
                    if command.kind == 'open_evidence':
                        self.open_evidence(scope, command.evidence)
                    elif command.kind == 'refresh':
                        self.compare_sources(include_descendants=command.include_descendants,
                                             tag_filter=command.tag_filter)
                    elif command.kind == 'outline':
                        self.outline(include_descendants=command.include_descendants,
                                     tag_filter=command.tag_filter)
                    elif command.kind in ('matrix_csv', 'matrix_markdown'):
                        self._export(scope, kind='matrix', format=command.kind.removeprefix('matrix_'),
                                     include_descendants=command.include_descendants, tag_filter=command.tag_filter)
                    else:
                        raise ValueError(_tr(self.frame, 'Unknown source comparison action.'))
                except Exception as exc:
                    self.frame.report(_tr(self.frame, 'Source comparison: {error}', error=exc))

            self.frame.run_job('Comparing saved sources', load, done)
        except Exception as exc:
            self.frame.report(_tr(self.frame, 'Source comparison unavailable: {error}', error=exc))

    def open_evidence(self, scope, evidence):
        """Use the current evidence editor, including its unsaved-note guard."""
        self._require_current(scope)
        if evidence is None:
            raise ValueError(_tr(self.frame, 'Select a saved evidence item first.'))
        wanted = scope.workspace, evidence.topic_id
        if self.frame.active != wanted:
            self.frame._open_workspace(*wanted)
        if self.frame.library is not scope.library or self.frame.active != wanted:
            # The existing host may retain an unsaved note instead of switching.
            return
        panel, book = getattr(self.frame, 'evidence', None), self.frame.book
        if panel is None or book is None or (panel.workspace, panel.topic) != wanted:
            raise ValueError(_tr(self.frame, 'The saved evidence editor is no longer available.'))
        for number in range(book.GetPageCount()):
            if book.GetPage(number) is panel:
                book.SetSelection(number)
                break
        else:
            raise ValueError(_tr(self.frame, 'The saved evidence section is unavailable.'))
        if not panel.refresh(evidence_id=evidence.evidence_id, focus=True):
            panel.note.SetFocus()

    def outline(self, event=None, *, include_descendants=True, tag_filter=None):
        try:
            scope = self._scope(topic=True)
            options = self.dialogs.outline_options(self.frame,
                include_descendants=include_descendants, tag_filter=tag_filter)
            if options is None:
                self.frame.report(_tr(self.frame, 'Outline export cancelled. No file was written.'))
                return
            self._require_current(scope)
            descendants, tag, format = options
            self._export(scope, kind='outline', format=format,
                         include_descendants=descendants, tag_filter=tag)
        except Exception as exc:
            self.frame.report(_tr(self.frame, 'Outline export unavailable: {error}', error=exc))

    def _export(self, scope, *, kind, format, include_descendants, tag_filter):
        self._require_current(scope)
        destination = self.dialogs.save_path(self.frame, kind=kind, format=format)
        if destination is None:
            self.frame.report(_tr(self.frame, 'Export cancelled. No file was written.'))
            return
        approval = approve_export_destination(self.frame, destination, private_root=scope.library.root)
        if approval is None:
            self.frame.report(_tr(self.frame, 'Export cancelled. No file was written.'))
            return
        destination = approval.requested
        self._require_current(scope)
        exporter = export_outline if kind == 'outline' else export_matrix

        def save():
            self._require_current(scope)
            text = exporter(scope.library, scope.workspace, scope.topic, format=format,
                include_descendants=include_descendants, tag_filter=tag_filter,
                cancelled=self.frame.cancel_event.is_set)
            if self.frame.cancel_event.is_set():
                raise InterruptedError('Export cancelled. No file was written.')
            self._require_current(scope)
            write_export(destination, text, private_root=scope.library.root,
                         cancelled=self.frame.cancel_event.is_set, approval=approval)
            return destination

        def done(path):
            if self._current(scope):
                self.frame.report(_tr(self.frame, 'Export saved: {path}', path=path))

        self.frame.run_job('Exporting research outline' if kind == 'outline' else 'Exporting source comparison', save, done)


def edit_catalog_edition(frame, workspace, edition_id):
    """Open the existing native metadata form for a quality-review selection."""
    actions = AcademicActions(frame)
    try:
        scope = actions._scope()
        if scope.workspace != workspace:
            raise ValueError(_tr(frame, 'The selected library changed. Run the catalog check again.'))

        def done(current):
            if not actions._current(scope):
                return
            import wx
            from .catalog_metadata_dialog import MetadataDialog

            def save(**values):
                actions._require_current(scope)
                return scope.library.update_metadata(scope.workspace, edition_id,
                    expected_metadata=current, **values)

            dialog = MetadataDialog(frame, current, save=save, executor=frame.executor)
            try:
                saved = dialog.ShowModal() == wx.ID_OK
            finally:
                dialog.Destroy()
            if saved and actions._current(scope):
                if frame.book is not None:
                    frame.book.GetPage(1).refresh()
                    frame.book.GetPage(0).refresh_collections()
                frame.report(_tr(frame, 'Book metadata saved. Run the catalog quality check again to review the updated record.'))

        frame.run_job('Loading book metadata', lambda: scope.library.edition_metadata(workspace, edition_id), done)
    except Exception as exc:
        frame.report(_tr(frame, 'Metadata editor unavailable: {error}', error=exc))


def install_academic_actions(frame):
    import wx
    from .bibliography_import import open_bibliography_import
    from .catalog_quality import open_catalog_quality

    actions = AcademicActions(frame)
    academic_index = frame.menu_bar.FindMenu('Academic')
    menu = (frame.menu_bar.GetMenu(academic_index)
            if academic_index >= 0 else wx.Menu())
    commands = (
        ('Compare sources in active topic\tCtrl+Alt+M', actions.compare_sources),
        ('Export research outline with subtopics', actions.outline),
        ('Import bibliographic metadata from RIS', lambda event: open_bibliography_import(frame)),
        ('Check catalog quality', lambda event: open_catalog_quality(frame,
            edit_edition=lambda workspace, edition: edit_catalog_edition(frame, workspace, edition))),
    )
    for title, handler in commands:
        item = menu.Append(wx.ID_ANY, title)
        frame.Bind(wx.EVT_MENU, handler, item)
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    item = menu.Append(wx.ID_ANY, 'Answers from saved so&urces...')
    frame.Bind(wx.EVT_MENU, actions.grounded_answer, item)
    # Preserve existing menus and their handlers, including post-merge fixes.
    if academic_index < 0:
        help_index = frame.menu_bar.FindMenu('Help')
        frame.menu_bar.Insert(help_index if help_index >= 0 else frame.menu_bar.GetMenuCount(), menu, '&Academic')
    register_menu_command(frame, CommandSpec('research.grounded_answer', 'Answers from saved sources', 'main'), item)
    frame.academic_actions = actions
    return actions
