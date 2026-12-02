"""Academic workflows composed from the existing scoped application services.

Long reads and exports use the desktop job runner. Modal choices never authorize
another library or topic, and exports never trust the displayed matrix cache.
"""
from dataclasses import dataclass
from pathlib import Path

from ..research.export_file import write_export
from .export_destination import approve_export_destination
from ..research.topic_literature_matrix import build_literature_matrix, export_matrix
from ..research.outline_export import export_topic_outline as export_outline
from .literature_matrix import make_matrix_dialog
from .studio_dialog_language import accessible_caption, dialog_translator


_UK = {
    'Export research outline': 'Експортувати план дослідження',
    'Export the active research topic as an ordered outline. '
    'Source quotations and your research notes have separate labels.':
        'Експортувати активну тему дослідження як упорядкований план. '
        'Цитати з джерел і ваші дослідницькі нотатки мають окремі позначки.',
    'Include &subtopics': 'Включити підтеми (&S)',
    'Include subtopics in research outline': 'Включити підтеми до плану дослідження',
    'Only this exact tag; blank includes all': 'Лише ця точна мітка; порожнє поле включає всі',
    'Exact tag for outline; blank includes all tags': 'Точна мітка для плану; порожнє поле включає всі мітки',
    'Export format': 'Формат експорту',
    'Plain text (.txt)': 'Звичайний текст (.txt)',
    'Research outline export format': 'Формат експорту плану дослідження',
    '&Export': 'Експортувати (&E)',
    '&Cancel': 'Скасувати (&C)',
    'Plain text (*.txt)|*.txt': 'Звичайний текст (*.txt)|*.txt',
    'Save research outline': 'Зберегти план дослідження',
    'Save literature review': 'Зберегти огляд літератури',
    'Wait for the current operation or choose Cancel current operation.':
        'Дочекайтеся завершення поточної операції або виберіть «Скасувати поточну операцію».',
    'The library is closing.': 'Бібліотека закривається.',
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
    'Open a research topic using Library and research topic first.':
        'Спочатку відкрийте тему дослідження через «Бібліотека й тема дослідження».',
    'The selected library or topic changed. Open the command again.':
        'Вибрана бібліотека або тема змінилася. Відкрийте команду знову.',
    'Source comparison closed. Saved research is unchanged.':
        'Порівняння джерел закрито. Збережене дослідження не змінено.',
    'Unknown source comparison action.': 'Невідома дія порівняння джерел.',
    'Source comparison: {detail}': 'Порівняння джерел: {detail}',
    'Comparing saved sources': 'Порівняння збережених джерел',
    'Source comparison unavailable: {detail}': 'Порівняння джерел недоступне: {detail}',
    'Select a saved evidence item first.': 'Спочатку виберіть збережений доказ.',
    'The saved evidence editor is no longer available.': 'Редактор збережених доказів більше недоступний.',
    'The saved evidence section is unavailable.': 'Розділ збережених доказів недоступний.',
    'Outline export cancelled. No file was written.': 'Експорт плану скасовано. Файл не записано.',
    'Outline export unavailable: {detail}': 'Експорт плану недоступний: {detail}',
    'Export cancelled. No file was written.': 'Експорт скасовано. Файл не записано.',
    'Export saved: {path}': 'Експорт збережено: {path}',
    'Exporting research outline': 'Експорт плану дослідження',
    'Exporting source comparison': 'Експорт порівняння джерел',
    'The selected library changed. Run the catalog check again.':
        'Вибрана бібліотека змінилася. Повторіть перевірку каталогу.',
    'Book metadata saved. Run the catalog quality check again to review the updated record.':
        'Метадані книжки збережено. Повторіть перевірку якості каталогу, щоб переглянути оновлений запис.',
    'Loading book metadata': 'Завантаження метаданих книжки',
    'Metadata editor unavailable: {detail}': 'Редактор метаданих недоступний: {detail}',
}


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
        dialog = wx.Dialog(frame, title=tr('Export research outline'), size=(570, 380))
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
            kind = wx.Choice(dialog, choices=['Markdown (.md)', tr('Plain text (.txt)')])
            kind.SetName(tr('Research outline export format'))
            kind.SetSelection(0)
            layout.Add(kind, 0, wx.EXPAND | wx.ALL, 8)
            buttons = wx.BoxSizer(wx.HORIZONTAL)
            for identity, caption in ((wx.ID_OK, '&Export'), (wx.ID_CANCEL, '&Cancel')):
                button = wx.Button(dialog, identity, tr(caption))
                button.SetName(accessible_caption(tr(caption)))
                if identity == wx.ID_OK:
                    button.SetDefault()
                buttons.Add(button, 0, wx.ALL, 8)
            layout.Add(buttons, 0, wx.ALIGN_RIGHT)
            dialog.SetSizer(layout)
            dialog.SetEscapeId(wx.ID_CANCEL)
            descendants.SetFocus()
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return descendants.GetValue(), tag.GetValue().strip() or None, ('markdown', 'text')[kind.GetSelection()]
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
        title = 'Save research outline' if kind == 'outline' else 'Save literature review'
        dialog = wx.FileDialog(frame, tr(title),
            defaultFile=f'{name}.{extension}', wildcard=tr(wildcard),
            style=wx.FD_SAVE)
        try:
            return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()


class AcademicActions:
    def __init__(self, frame, dialogs=None):
        self.frame = frame
        self.dialogs = dialogs or AcademicDialogs()

    def tr(self, message, **values):
        # Actions survive an interface-language change; each new command uses it.
        return dialog_translator(self.frame, _UK)(message, **values)

    def _scope(self, *, topic=False):
        frame = self.frame
        if frame.working or getattr(frame, 'busy', False):
            raise ValueError(self.tr('Wait for the current operation or choose Cancel current operation.'))
        if getattr(frame, '_closing', False):
            raise ValueError(self.tr('The library is closing.'))
        if frame.active is None:
            raise ValueError(self.tr('Open a library first.'))
        if topic and frame.active[1] is None:
            raise ValueError(self.tr('Open a research topic using Library and research topic first.'))
        return AcademicScope(frame.library, *frame.active)

    def _current(self, scope):
        return (not getattr(self.frame, '_closing', False)
                and self.frame.library is scope.library and self.frame.active == scope.ids)

    def _require_current(self, scope):
        if not self._current(scope):
            raise ValueError(self.tr('The selected library or topic changed. Open the command again.'))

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
                        self.frame.report(self.tr('Source comparison closed. Saved research is unchanged.'))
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
                        raise ValueError(self.tr('Unknown source comparison action.'))
                except Exception as exc:
                    self.frame.report(self.tr('Source comparison: {detail}', detail=self.tr(str(exc))))

            self.frame.run_job(self.tr('Comparing saved sources'), load, done)
        except Exception as exc:
            self.frame.report(self.tr('Source comparison unavailable: {detail}', detail=self.tr(str(exc))))

    def open_evidence(self, scope, evidence):
        """Use the current evidence editor, including its unsaved-note guard."""
        self._require_current(scope)
        if evidence is None:
            raise ValueError(self.tr('Select a saved evidence item first.'))
        wanted = scope.workspace, evidence.topic_id
        if self.frame.active != wanted:
            self.frame._open_workspace(*wanted)
        if self.frame.library is not scope.library or self.frame.active != wanted:
            # The existing host may retain an unsaved note instead of switching.
            return
        panel, book = getattr(self.frame, 'evidence', None), self.frame.book
        if panel is None or book is None or (panel.workspace, panel.topic) != wanted:
            raise ValueError(self.tr('The saved evidence editor is no longer available.'))
        for number in range(book.GetPageCount()):
            if book.GetPage(number) is panel:
                book.SetSelection(number)
                break
        else:
            raise ValueError(self.tr('The saved evidence section is unavailable.'))
        if not panel.refresh(evidence_id=evidence.evidence_id, focus=True):
            panel.note.SetFocus()

    def outline(self, event=None, *, include_descendants=True, tag_filter=None):
        try:
            scope = self._scope(topic=True)
            options = self.dialogs.outline_options(self.frame,
                include_descendants=include_descendants, tag_filter=tag_filter)
            if options is None:
                self.frame.report(self.tr('Outline export cancelled. No file was written.'))
                return
            self._require_current(scope)
            descendants, tag, format = options
            self._export(scope, kind='outline', format=format,
                         include_descendants=descendants, tag_filter=tag)
        except Exception as exc:
            self.frame.report(self.tr('Outline export unavailable: {detail}', detail=self.tr(str(exc))))

    def _export(self, scope, *, kind, format, include_descendants, tag_filter):
        self._require_current(scope)
        destination = self.dialogs.save_path(self.frame, kind=kind, format=format)
        if destination is None:
            self.frame.report(self.tr('Export cancelled. No file was written.'))
            return
        approval = approve_export_destination(self.frame, destination, private_root=scope.library.root)
        if approval is None:
            self.frame.report(self.tr('Export cancelled. No file was written.'))
            return
        self._require_current(scope)
        exporter = export_outline if kind == 'outline' else export_matrix

        def save():
            self._require_current(scope)
            text = exporter(scope.library, scope.workspace, scope.topic, format=format,
                include_descendants=include_descendants, tag_filter=tag_filter,
                cancelled=self.frame.cancel_event.is_set)
            if self.frame.cancel_event.is_set():
                raise InterruptedError(self.tr('Export cancelled. No file was written.'))
            self._require_current(scope)
            write_export(destination, text, private_root=scope.library.root,
                         cancelled=self.frame.cancel_event.is_set, approval=approval)
            return destination

        def done(path):
            if self._current(scope):
                self.frame.report(self.tr('Export saved: {path}', path=path))

        self.frame.run_job(self.tr('Exporting research outline' if kind == 'outline' else 'Exporting source comparison'), save, done)


def edit_catalog_edition(frame, workspace, edition_id):
    """Open the existing native metadata form for a quality-review selection."""
    actions = AcademicActions(frame)
    try:
        scope = actions._scope()
        if scope.workspace != workspace:
            raise ValueError(actions.tr('The selected library changed. Run the catalog check again.'))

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
                frame.report(actions.tr('Book metadata saved. Run the catalog quality check again to review the updated record.'))

        frame.run_job(actions.tr('Loading book metadata'), lambda: scope.library.edition_metadata(workspace, edition_id), done)
    except Exception as exc:
        frame.report(actions.tr('Metadata editor unavailable: {detail}', detail=actions.tr(str(exc))))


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
    # Preserve existing menus and their handlers, including post-merge fixes.
    if academic_index < 0:
        help_index = frame.menu_bar.FindMenu('Help')
        frame.menu_bar.Insert(help_index if help_index >= 0 else frame.menu_bar.GetMenuCount(), menu, '&Academic')
    frame.academic_actions = actions
    return actions
