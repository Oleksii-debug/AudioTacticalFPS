"""Accessible local bibliography exchange and verified research-outline actions.

Reuse the catalog's optimistic metadata editor and atomic export publisher.
External reference data is a reviewed suggestion, never a source identity.
"""
from pathlib import Path
import os
import stat

import wx

from ..catalog.reference_exchange import preview_references
from ..research.export_file import write_export, export_completion
from .export_destination import approve_export_destination
from .catalog_metadata_dialog import MetadataDialog, metadata_values
from .catalog_metadata_dialog import _UK as _METADATA_UK
from .studio_dialog_language import accessible_caption, dialog_translator
from .research_actions import localize_dialog_buttons


_UK = _METADATA_UK | {
    'Review reference metadata': 'Перевірити бібліографічні метадані',
    'Reference review: current values, suggestions and unsupported fields':
        'Перевірка бібліографічного запису: поточні значення, пропозиції й непідтримувані поля',
    'Suggestions from an external reference file; not verified against the book.':
        'Пропозиції із зовнішнього бібліографічного файла; їх не звірено з книжкою.',
    'Use a reference button for each field you want to replace, or edit the fields below.':
        'Для кожного поля, яке хочете замінити, натисніть відповідну кнопку або відредагуйте поле нижче.',
    'Save metadata applies the displayed fields. Cancel leaves the book unchanged.':
        '«Зберегти метадані» застосовує показані поля. «Скасувати» залишає книжку незмінною.',
    'Title and authors apply to every edition of this work. Saved quotations keep their original metadata.':
        'Назва й автори стосуються всіх видань твору. Збережені цитати зберігають початкові метадані.',
    'Current catalog metadata:': 'Поточні метадані каталогу:',
    'Title: {value}': 'Назва: {value}',
    'Authors: {value}': 'Автори: {value}',
    'Language: {value}': 'Мова: {value}',
    'Edition: {value}': 'Видання: {value}',
    'Volume: {value}': 'Том: {value}',
    'Unknown': 'Невідомо',
    'Reference suggestions:': 'Пропозиції бібліографічного запису:',
    'Not supplied': 'Не надано',
    'Fields not stored in this catalog: ': 'Поля, які не зберігаються в цьому каталозі: ',
    'Review notes:': 'Примітки до перевірки:',
    'title': 'назва', 'authors': 'автори', 'language': 'мова', 'edition': 'видання', 'volume': 'том',
    'Authors': 'Автори', 'Language': 'Мова', 'Edition': 'Видання', 'Volume': 'Том',
    'Reference {field} candidates; full values are in Reference review':
        'Варіанти поля «{field}»; повні значення наведено в перевірці бібліографічного запису',
    'Use reference {field}': 'Застосувати поле «{field}» з бібліографічного запису',
    'No metadata changes selected. Use a reference button, edit a field, or Cancel.':
        'Зміни метаданих не вибрано. Застосуйте поле з бібліографічного запису, відредагуйте поле або скасуйте.',
    'The library is closing.': 'Бібліотека закривається.',
    'Wait for the current operation or cancel it first.': 'Дочекайтеся завершення поточної операції або спочатку скасуйте її.',
    'Choose a regular RIS or CSL-JSON file.': 'Виберіть звичайний файл RIS або CSL-JSON.',
    'Reference files must be no larger than 4 MiB.': 'Розмір бібліографічного файла не має перевищувати 4 МіБ.',
    'Reference preview cancelled.': 'Попередній перегляд бібліографічного запису скасовано.',
    'Refresh Books and Collections before importing metadata.': 'Оновіть «Книжки й колекції» перед імпортом метаданих.',
    'Choose reference metadata for the selected book': 'Виберіть бібліографічні метадані для вибраної книжки',
    'Choose RIS or CSL-JSON.': 'Виберіть RIS або CSL-JSON.',
    'Book selection changed. Open the reference command again.': 'Вибрана книжка змінилася. Відкрийте команду бібліографічних метаданих знову.',
    'Reference preview discarded because the book selection changed or the operation was cancelled.':
        'Попередній перегляд відкинуто, оскільки вибрана книжка змінилася або операцію скасовано.',
    'No reference records found. The book was not changed.': 'Бібліографічних записів не знайдено. Книжку не змінено.',
    'Choose a reference to review for the selected book. Nothing is saved yet.':
        'Виберіть бібліографічний запис для перевірки щодо вибраної книжки. Зміни ще не збережено.',
    'Reference records': 'Бібліографічні записи',
    'Record {number}: {title}': 'Запис {number}: {title}',
    'Title not supplied': 'Назву не надано',
    'Choose a reference record.': 'Виберіть бібліографічний запис.',
    'Reviewed reference metadata saved. Search again to use the updated metadata.':
        'Перевірені бібліографічні метадані збережено. Повторіть пошук, щоб використати оновлені дані.',
    'Reviewed reference metadata saved. Refresh Books and Collections to view it.':
        'Перевірені бібліографічні метадані збережено. Оновіть «Книжки й колекції», щоб їх переглянути.',
    'Reading reference metadata': 'Читання бібліографічних метаданих',
    'Reference metadata was not imported: {detail}': 'Бібліографічні метадані не імпортовано: {detail}',
    'All books in this library': 'Усі книжки в цій бібліотеці',
    'Collection {number}: {name}': 'Колекція {number}: {name}',
    'Choose which books to include.': 'Виберіть, які книжки включити.',
    'Export bibliography': 'Експортувати бібліографію',
    'Choose the library or a collection.': 'Виберіть бібліотеку або колекцію.',
    'Save bibliography': 'Зберегти бібліографію',
    'Choose a bibliography format.': 'Виберіть формат бібліографії.',
    'Library selection changed. Open the bibliography command again.': 'Вибрана бібліотека змінилася. Відкрийте команду бібліографії знову.',
    'Export cancelled; the destination was not changed.': 'Експорт скасовано; файл призначення не змінено.',
    'Bibliography exported with known catalog metadata and separate editions.':
        'Бібліографію експортовано з відомими метаданими каталогу й окремими виданнями.',
    'Exporting bibliography': 'Експорт бібліографії',
    'Bibliography was not exported: {detail}': 'Бібліографію не експортовано: {detail}',
    'Export active topic and its nonarchived subtopics': 'Експортувати активну тему та її неархівовані підтеми',
    'Topic selection changed. Open the outline command again.': 'Вибрана тема змінилася. Відкрийте команду плану знову.',
    'Research outline exported with active subtopics, verified quotations and separate research notes.':
        'План дослідження експортовано з активними підтемами, перевіреними цитатами й окремими дослідницькими нотатками.',
    'Exporting verified research outline': 'Експорт перевіреного плану дослідження',
    'Research outline was not exported: {detail}': 'План дослідження не експортовано: {detail}',
}


MAX_REFERENCE_BYTES = 4 * 1024 * 1024


def read_reference_file(path, *, format, cancelled=lambda: False):
    """Read only the selected bounded regular file; never follow attachment URLs."""
    if cancelled():
        raise InterruptedError('Reference preview cancelled.')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Choose a regular RIS or CSL-JSON file.')
        if info.st_size > MAX_REFERENCE_BYTES:
            raise ValueError('Reference files must be no larger than 4 MiB.')
        payload = stream.read(MAX_REFERENCE_BYTES + 1)
    if len(payload) > MAX_REFERENCE_BYTES:
        raise ValueError('Reference files must be no larger than 4 MiB.')
    if cancelled():
        raise InterruptedError('Reference preview cancelled.')
    return preview_references(payload, format=format)


def reference_candidates(hint):
    """One candidate per field, except RIS fields that explicitly have alternatives."""
    return {
        'title': hint.titles,
        'authors': ('\n'.join(hint.authors),) if hint.authors else (),
        'language': hint.languages,
        'edition': hint.editions,
        'volume': hint.volumes,
    }


def reference_summary(current, hint, *, translate=None):
    tr = translate or dialog_translator(None, {})
    lines = [hint.origin, tr('Suggestions from an external reference file; not verified against the book.'),
             tr('Use a reference button for each field you want to replace, or edit the fields below.'),
             tr('Save metadata applies the displayed fields. Cancel leaves the book unchanged.'), '',
             tr('Title and authors apply to every edition of this work. Saved quotations keep their original metadata.'), '',
             tr('Current catalog metadata:'), tr('Title: {value}', value=current.title),
             tr('Authors: {value}', value='; '.join(current.authors) or tr('Unknown')),
             tr('Language: {value}', value=current.language or tr('Unknown')),
             tr('Edition: {value}', value=current.edition or tr('Unknown')),
             tr('Volume: {value}', value=current.volume or tr('Unknown')), '', tr('Reference suggestions:')]
    for key, values in reference_candidates(hint).items():
        lines.append(tr(key.capitalize()) + ': ' + (' | '.join(values) if values else tr('Not supplied')))
    if hint.unsupported_fields:
        lines.extend(('', tr('Fields not stored in this catalog: ') + ', '.join(hint.unsupported_fields)))
    if hint.warnings:
        lines.extend(('', tr('Review notes:'), *hint.warnings))
    return '\n'.join(lines)


class ReferenceMetadataDialog(MetadataDialog):
    """Keep current values until a named reference button explicitly applies a field."""
    def __init__(self, parent, current, hint, *, save, executor):
        tr = dialog_translator(parent, _UK)
        self.reference_controls = []
        self.current = current
        wx.Dialog.__init__(self, parent, title=tr('Review reference metadata'), size=(760, 700))
        self._initialize_metadata_state(parent, save=save, executor=executor)
        self.tr = tr
        outer = wx.BoxSizer(wx.VERTICAL)
        form = wx.ScrolledWindow(self, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        form.SetScrollRate(0, 12)
        layout = wx.BoxSizer(wx.VERTICAL)
        preview_label = tr('Reference review: current values, suggestions and unsupported fields')
        layout.Add(wx.StaticText(form, label=preview_label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        preview = wx.TextCtrl(form, value=reference_summary(current, hint, translate=tr),
                              style=wx.TE_READONLY | wx.TE_MULTILINE)
        preview.SetName(preview_label)
        preview.SetMinSize((-1, 150))
        layout.Add(preview, 0, wx.EXPAND | wx.ALL, 8)
        self.reference_controls.append(preview)
        candidates = reference_candidates(hint)
        for key, label, value, multiline in (
            ('title', 'Title', current.title or '', False),
            ('authors', 'Authors, one per line, in source order', '\n'.join(current.authors), True),
            ('language', 'Language; leave blank if unknown', current.language or '', False),
            ('edition', 'Edition; leave blank if unknown', current.edition or '', False),
            ('volume', 'Volume; leave blank if unknown', current.volume or '', False),
        ):
            label = tr(label)
            layout.Add(wx.StaticText(form, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            target = wx.TextCtrl(form, value=value, style=wx.TE_MULTILINE if multiline else 0)
            target.SetName(label)
            if multiline:
                target.SetMinSize((-1, 85))
            self.fields[key] = target
            layout.Add(target, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            values = candidates[key]
            if values:
                candidate_label = tr('Reference {field} candidates; full values are in Reference review', field=tr(key))
                layout.Add(wx.StaticText(form, label=candidate_label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
                row = wx.BoxSizer(wx.HORIZONTAL)
                choice = wx.Choice(form, choices=[
                    f'{i + 1}: ' + ' '.join(item.split())[:160] for i, item in enumerate(values)])
                choice.SetName(candidate_label)
                choice.SetSelection(0)
                button = wx.Button(form, label=tr('Use reference {field}', field=tr(key)))
                button.SetName(tr('Use reference {field}', field=tr(key)))

                def apply(event, *, candidate=choice, candidates=values, field=target):
                    index = candidate.GetSelection()
                    if self.pending or not 0 <= index < len(candidates):
                        return
                    field.SetValue(candidates[index])
                    field.SetFocus()

                button.Bind(wx.EVT_BUTTON, apply)
                row.Add(choice, 1, wx.RIGHT, 8)
                row.Add(button, 0)
                layout.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
                self.reference_controls.extend((choice, button))
        form.SetSizer(layout)
        form.FitInside()
        outer.Add(form, 1, wx.EXPAND)
        outer.Add(wx.StaticText(self, label=tr('Metadata save status')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(tr('Metadata save status'))
        self.status.SetMinSize((-1, 60))
        outer.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.save_button = wx.Button(self, wx.ID_SAVE, tr('&Save metadata'))
        self.save_button.SetName(accessible_caption(tr('&Save metadata')))
        self.save_button.SetDefault()
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, tr('&Cancel'))
        self.cancel_button.SetName(accessible_caption(tr('&Cancel')))
        self.save_button.Bind(wx.EVT_BUTTON, self.on_save)
        buttons.Add(self.save_button, 0, wx.ALL, 8)
        buttons.Add(self.cancel_button, 0, wx.ALL, 8)
        outer.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(outer)
        self.SetMinSize((560, 450))
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        preview.SetInsertionPoint(0)
        preview.SetFocus()

    def _enabled(self, enabled):
        super()._enabled(enabled)
        for control in self.reference_controls:
            control.Enable(enabled)

    def on_save(self, event=None):
        if self.pending:
            return
        before = dict(title=self.current.title, authors=self.current.authors,
                      language=self.current.language, edition=self.current.edition,
                      volume=self.current.volume)
        try:
            after = metadata_values(**{key: control.GetValue() for key, control in self.fields.items()})
        except (ValueError, UnicodeError):
            return super().on_save(event)
        if after == before:
            self.status.SetValue(self.tr('No metadata changes selected. Use a reference button, edit a field, or Cancel.'))
            self.status.SetFocus()
            return
        super().on_save(event)


def _idle(frame):
    if getattr(frame, '_closing', False):
        raise ValueError('The library is closing.')
    if frame.working or frame.busy:
        raise ValueError('Wait for the current operation or cancel it first.')


def _current_scope(frame, library, workspace):
    return (not getattr(frame, '_closing', False) and frame.library is library
            and frame.active is not None and frame.active[0] == workspace)


def _same_book(frame, library, workspace, panel, selection):
    return (_current_scope(frame, library, workspace) and frame.book is not None
            and frame.book.GetPage(1) is panel and panel.ready
            and panel._selection() == selection)


def import_reference_metadata(frame):
    """Preview a reference file, choose one record, then use the existing guarded save."""
    tr = dialog_translator(frame, _UK)
    try:
        _idle(frame)
        workspace = frame._workspace()
        library = frame.library
        if frame.book is None:
            raise ValueError('Select a book in Books and Collections first.')
        panel = frame.book.GetPage(1)
        if panel.workspace != workspace or not panel.ready:
            raise ValueError('Refresh Books and Collections before importing metadata.')
        selection = panel._selection()
        identity = selection[2]
        if identity is None:
            raise ValueError('Select a book in Books and Collections first.')
        current = library.edition_metadata(workspace, identity)
        dialog = wx.FileDialog(frame, tr('Choose reference metadata for the selected book'),
            wildcard='RIS (*.ris)|*.ris|CSL-JSON (*.json)|*.json', style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                panel.books.SetFocus()
                return
            path = Path(dialog.GetPath())
            index = dialog.GetFilterIndex()
            if not 0 <= index < 2:
                raise ValueError('Choose RIS or CSL-JSON.')
            format = {'.ris': 'ris', '.json': 'csl-json'}.get(path.suffix.lower(), ('ris', 'csl-json')[index])
        finally:
            dialog.Destroy()
        if not _same_book(frame, library, workspace, panel, selection):
            raise ValueError('Book selection changed. Open the reference command again.')

        def done(hints):
            if (not _same_book(frame, library, workspace, panel, selection)
                    or frame.cancel_event.is_set()):
                frame.report(tr('Reference preview discarded because the book selection changed or the operation was cancelled.'))
                return
            if not hints:
                frame.report(tr('No reference records found. The book was not changed.'))
                return
            chooser = wx.SingleChoiceDialog(frame,
                tr('Choose a reference to review for the selected book. Nothing is saved yet.'),
                tr('Reference records'), [tr('Record {number}: {title}', number=h.record_number,
                    title=' '.join(h.titles[0].split())[:140] if h.titles else tr('Title not supplied')) for h in hints])
            localize_dialog_buttons(chooser, frame, wx)
            try:
                if chooser.ShowModal() != wx.ID_OK:
                    panel.books.SetFocus()
                    return
                selected = chooser.GetSelection()
                if not 0 <= selected < len(hints):
                    raise ValueError('Choose a reference record.')
                hint = hints[selected]
            finally:
                chooser.Destroy()
            if not _same_book(frame, library, workspace, panel, selection):
                raise ValueError('Book selection changed. Open the reference command again.')

            def save(**values):
                return library.update_metadata(workspace, identity, expected_metadata=current, **values)

            review = ReferenceMetadataDialog(frame, current, hint, save=save, executor=frame.executor)
            try:
                if review.ShowModal() == wx.ID_OK:
                    if panel.refresh(selection=selection):
                        panel.status.SetValue(tr('Reviewed reference metadata saved. Search again to use the updated metadata.'))
                    else:
                        panel.status.SetValue(tr('Reviewed reference metadata saved. Refresh Books and Collections to view it.'))
                    panel.status.SetFocus()
                else:
                    panel.books.SetFocus()
            finally:
                review.Destroy()

        frame.run_job(tr('Reading reference metadata'),
            lambda: read_reference_file(path, format=format, cancelled=frame.cancel_event.is_set), done,
            lambda error: frame.report(tr('Reference metadata was not imported: {detail}', detail=tr(str(error)))))
    except Exception as exc:
        frame.report(tr('Reference metadata was not imported: {detail}', detail=tr(str(exc))))


def export_bibliography(frame):
    """Export a selected catalog scope without requiring quotations or topic membership."""
    tr = dialog_translator(frame, _UK)
    try:
        _idle(frame)
        workspace = frame._workspace()
        library = frame.library
        collections = library.collections(workspace)
        choices = [tr('All books in this library')] + [
            tr('Collection {number}: {name}', number=i + 1, name=name) for i, (_, name) in enumerate(collections)]
        chooser = wx.SingleChoiceDialog(frame, tr('Choose which books to include.'), tr('Export bibliography'), choices)
        localize_dialog_buttons(chooser, frame, wx)
        try:
            if chooser.ShowModal() != wx.ID_OK:
                return
            index = chooser.GetSelection()
            if not 0 <= index < len(choices):
                raise ValueError('Choose the library or a collection.')
            collection = None if index == 0 else collections[index - 1][0]
        finally:
            chooser.Destroy()
        dialog = wx.FileDialog(frame, tr('Save bibliography'), defaultFile='bibliography.json',
            wildcard='CSL-JSON (*.json)|*.json|RIS (*.ris)|*.ris|BibTeX (*.bib)|*.bib',
            style=wx.FD_SAVE)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
            index = dialog.GetFilterIndex()
            if not 0 <= index < 3:
                raise ValueError('Choose a bibliography format.')
            format = ('csl-json', 'ris', 'bibtex')[index]
        finally:
            dialog.Destroy()
        def selected_scope():
            if not _current_scope(frame, library, workspace):
                raise ValueError('Library selection changed. Open the bibliography command again.')

        selected_scope()
        approval = approve_export_destination(frame, path, private_root=library.root)
        if approval is None:
            return
        path = approval.requested
        selected_scope()

        def export_cancelled():
            selected_scope()
            return frame.cancel_event.is_set()

        def operation():
            selected_scope()
            text = library.export_bibliography(workspace, collection=collection, format=format,
                                               cancelled=frame.cancel_event.is_set)
            selected_scope()
            if frame.cancel_event.is_set():
                raise InterruptedError('Export cancelled; the destination was not changed.')
            return write_export(path, text, private_root=library.root,
                                cancelled=export_cancelled, approval=approval)

        def done(result):
            if _current_scope(frame, library, workspace):
                frame.report(export_completion(
                    tr('Bibliography exported with known catalog metadata and separate editions.'), result))

        frame.run_job(tr('Exporting bibliography'), operation, done,
            lambda error: frame.report(tr('Bibliography was not exported: {detail}', detail=tr(str(error)))))
    except Exception as exc:
        frame.report(tr('Bibliography was not exported: {detail}', detail=tr(str(exc))))


def export_research_outline(frame):
    tr = dialog_translator(frame, _UK)
    try:
        _idle(frame)
        workspace, topic = frame._topic()
        library = frame.library
        dialog = wx.FileDialog(frame, tr('Export active topic and its nonarchived subtopics'),
            defaultFile='research-outline.md', wildcard='Markdown (*.md)|*.md',
            style=wx.FD_SAVE)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
        finally:
            dialog.Destroy()
        def selected_scope():
            if not _current_scope(frame, library, workspace) or frame.active != (workspace, topic):
                raise ValueError('Topic selection changed. Open the outline command again.')

        selected_scope()
        approval = approve_export_destination(frame, path, private_root=library.root)
        if approval is None:
            return
        path = approval.requested
        selected_scope()

        def export_cancelled():
            selected_scope()
            return frame.cancel_event.is_set()

        def operation():
            selected_scope()
            text = library.export_outline(workspace, topic, cancelled=frame.cancel_event.is_set)
            selected_scope()
            if frame.cancel_event.is_set():
                raise InterruptedError('Export cancelled; the destination was not changed.')
            return write_export(path, text, private_root=library.root,
                                cancelled=export_cancelled, approval=approval)

        def done(result):
            if frame.library is library and frame.active == (workspace, topic):
                frame.report(export_completion(
                    tr('Research outline exported with active subtopics, verified quotations and separate research notes.'), result))

        frame.run_job(tr('Exporting verified research outline'), operation, done,
            lambda error: frame.report(tr('Research outline was not exported: {detail}', detail=tr(str(error)))))
    except Exception as exc:
        frame.report(tr('Research outline was not exported: {detail}', detail=tr(str(exc))))


def install_academic_actions(frame):
    menu = wx.Menu()
    for title, action in (
        ('Review reference metadata for selected book', import_reference_metadata),
        ('Export library or collection bibliography', export_bibliography),
    ):
        item = menu.Append(wx.ID_ANY, title)
        frame.Bind(wx.EVT_MENU, lambda event, run=action: run(frame), item)
    frame.menu_bar.Insert(2, menu, '&Bibliography')
    research = frame.menu_bar.GetMenu(1)
    item = research.Append(wx.ID_ANY, 'Export topic and subtopics\tCtrl+Shift+E')
    frame.Bind(wx.EVT_MENU, lambda event: export_research_outline(frame), item)
