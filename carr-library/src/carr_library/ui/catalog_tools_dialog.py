"""Native, read-only library reports and checked exports.

Application services own the authorized snapshots and report/export limits.
This dialog captures one library and workspace, runs work through the desktop
job runner, and never publishes a partial report or a stale-scope export.
"""
from pathlib import Path

import wx

from ..research.export_file import write_export, export_completion
from .export_destination import approve_export_destination
from .studio_dialog_language import dialog_translator, accessible_caption


CATALOG_TOOLS_UK = {
    "Library tools": "Інструменти бібліотеки",
    "Library tools could not be closed: {error}": "Не вдалося закрити інструменти бібліотеки: {error}",
    "Review metadata and indexing readiness for this library or one collection.\nBibliography and inventory exports describe sources. The review matrix contains\nverified saved evidence and separate research notes. Duplicate warnings do not merge books.": "Перевірте метадані й готовність індексації бібліотеки або колекції.\nБібліографія та інвентаризація описують джерела. Матриця огляду містить\nперевірені збережені свідчення й окремі нотатки. Попередження про дублікати не об’єднують книжки.",
    "Report and export scope": "Область звіту й експорту",
    "Entire current library": "Уся поточна бібліотека",
    "Collection: {name}": "Колекція: {name}",
    "Library overview and quality report": "Огляд бібліотеки та звіт про якість",
    "Bibliography export format": "Формат експорту бібліографії",
    "&Refresh report": "Оновити звіт (&R)",
    "Export &bibliography…": "Експортувати бібліографію… (&B)",
    "Export source &inventory…": "Експортувати опис джерел… (&I)",
    "Export review &matrix…": "Експортувати матрицю огляду… (&M)",
    "Choose a scope, then refresh the report or export.": "Виберіть область, а потім оновіть звіт або виконайте експорт.",
    "Library tools status": "Стан інструментів бібліотеки",
    "Cancel &operation": "Скасувати операцію (&O)",
    "&Close": "Закрити (&C)",
    "Open a library first.": "Спочатку відкрийте бібліотеку.",
    "Collection choices changed. Refresh the library and try again.": "Список колекцій змінився. Оновіть бібліотеку та повторіть спробу.",
    "The selected collection is no longer active. Open Library tools again.": "Вибрана колекція більше не активна. Відкрийте інструменти бібліотеки знову.",
    "Choose the library or one active collection.": "Виберіть бібліотеку або одну активну колекцію.",
    "An operation is already running. Wait or choose Cancel operation.": "Операція вже виконується. Дочекайтеся завершення або виберіть «Скасувати операцію».",
    "The selected library changed. Close Library tools and open it again.": "Вибрана бібліотека змінилася. Закрийте й знову відкрийте інструменти бібліотеки.",
    "Scope changed. Refresh the report to read this scope.": "Область змінилася. Оновіть звіт для цієї області.",
    "Operation cancelled before completion.": "Операцію скасовано до завершення.",
    "The selected library or scope changed. Refresh before another operation.": "Вибрана бібліотека або область змінилася. Оновіть перед наступною операцією.",
    "Export completed before the selected library or scope changed. Check the chosen destination.": "Експорт завершено до зміни бібліотеки або області. Перевірте вибране місце збереження.",
    "{title} was not completed: {error}": "Не завершено операцію «{title}»: {error}",
    "Report cancelled. No report was displayed.": "Звіт скасовано. Звіт не показано.",
    "Export completed, but its result could not be displayed: {error}": "Експорт завершено, але результат не вдалося показати: {error}",
    "The operation could not be started. Try again.": "Не вдалося запустити операцію. Повторіть спробу.",
    "Report cancelled.": "Звіт скасовано.",
    "The report service did not return readable text.": "Служба звітів не повернула придатного для читання тексту.",
    "The complete report exceeds 500,000 characters. Choose a smaller collection.": "Повний звіт перевищує 500 000 символів. Виберіть меншу колекцію.",
    "The complete report could not be displayed. Choose a smaller collection.": "Не вдалося показати повний звіт. Виберіть меншу колекцію.",
    "Complete report loaded for the selected scope.": "Повний звіт для вибраної області завантажено.",
    "Refreshing library report": "Оновлення звіту бібліотеки",
    "Export {name}": "Експорт: {name}",
    "Export cancelled. No file was written.": "Експорт скасовано. Файл не записано.",
    "Export was not started: {error}": "Експорт не розпочато: {error}",
    "The export destination dialog did not confirm closure.": "Закриття діалогу вибору місця експорту не підтверджено.",
    "Export destination dialog cleanup also failed: {error}": "Також не вдалося закрити діалог вибору місця експорту: {error}",
    "The selected library or scope changed. Choose the export destination again.": "Вибрана бібліотека або область змінилася. Виберіть місце експорту знову.",
    "Export cancelled; the destination was not changed.": "Експорт скасовано; файл призначення не змінено.",
    "Verified quotations and research notes are in separate columns.": "Перевірені цитати та дослідницькі нотатки містяться в окремих стовпцях.",
    "This file contains source metadata; it does not include saved quotations or notes.": "Файл містить метадані джерел, без збережених цитат і нотаток.",
    "{name} exported to {path}.\n{detail}": "Експорт «{name}» завершено: {path}.\n{detail}",
    "Exporting {name}": "Експорт: {name}",
    "Choose RIS, BibTeX or CSL JSON for the bibliography.": "Виберіть RIS, BibTeX або CSL JSON для бібліографії.",
    "{label} bibliography": "Бібліографія {label}",
    "Source inventory": "Опис джерел",
    "Literature-review matrix": "Матриця огляду літератури",
    "Cancellation requested. Waiting for the running operation to finish.": "Запитано скасування. Очікується завершення поточної операції.",
    "Wait for the current operation before opening Library tools.": "Дочекайтеся завершення поточної операції, перш ніж відкрити інструменти бібліотеки.",
    "The selected library changed. Open Library tools again.": "Вибрана бібліотека змінилася. Відкрийте інструменти бібліотеки знову.",
    "Library tools could not be opened: {error}": "Не вдалося відкрити інструменти бібліотеки: {error}",
}


REPORT_MAX_CHARACTERS = 500_000
BIBLIOGRAPHY_FORMATS = (
    ('ris', 'RIS', '.ris'),
    ('bibtex', 'BibTeX', '.bib'),
    ('csl-json', 'CSL JSON', '.json'),
)


def _workspace(frame):
    current = getattr(frame, 'current_workspace', None)
    identity = (current() if callable(current) else current) if current is not None else frame._workspace()
    if not isinstance(identity, str) or not identity:
        raise ValueError('Open a library first.')
    return identity


def _collection_choices(rows):
    choices = tuple(rows)
    identifiers = set()
    for row in choices:
        if (not isinstance(row, (tuple, list)) or len(row) != 2 or
                not all(isinstance(value, str) and value.strip() for value in row) or
                row[0] in identifiers):
            raise ValueError('Collection choices changed. Refresh the library and try again.')
        identifiers.add(row[0])
    return choices


class LibraryToolsDialog(wx.Dialog):
    def __init__(self, frame, workspace, collections, *, collection=None):
        tr = self._tr = dialog_translator(frame, CATALOG_TOOLS_UK)
        super().__init__(frame, title=tr('Library tools'), size=(800, 760))
        self.frame, self.library, self.workspace = frame, frame.library, workspace
        self.private_root = Path(self.library.root)
        self.pending = False
        self._export_selecting = False
        self._dismissing = False
        self._closed = False
        self._close_when_idle = False
        self._request = 0
        rows = _collection_choices(collections)
        self.scope_ids = [None, *(row[0] for row in rows)]
        if collection not in self.scope_ids:
            raise ValueError('The selected collection is no longer active. Open Library tools again.')
        self._collection = collection

        layout = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(self, label=tr(
            'Review metadata and indexing readiness for this library or one collection.\n'
            'Bibliography and inventory exports describe sources. The review matrix contains\n'
            'verified saved evidence and separate research notes. Duplicate warnings do not merge books.'))
        layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=tr('Report and export scope')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.scope = wx.Choice(self, choices=[tr('Entire current library'), *(tr('Collection: {name}', name=name) for _, name in rows)])
        self.scope.SetName(tr('Report and export scope'))
        self.scope.SetSelection(self.scope_ids.index(collection))
        self.scope.Bind(wx.EVT_CHOICE, self.on_scope_changed)
        layout.Add(self.scope, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        layout.Add(wx.StaticText(self, label=tr('Library overview and quality report')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.report = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.report.SetName(tr('Library overview and quality report'))
        self.report.SetMaxLength(REPORT_MAX_CHARACTERS)
        layout.Add(self.report, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=tr('Bibliography export format')), 0, wx.LEFT | wx.RIGHT, 8)
        self.format = wx.Choice(self, choices=[f'{name} ({extension})' for _, name, extension in BIBLIOGRAPHY_FORMATS])
        self.format.SetName(tr('Bibliography export format'))
        self.format.SetSelection(2)
        layout.Add(self.format, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.refresh_button = wx.Button(self, label=tr('&Refresh report'))
        self.refresh_button.SetName(accessible_caption(tr('&Refresh report')))
        self.bibliography_button = wx.Button(self, label=tr('Export &bibliography…'))
        self.bibliography_button.SetName(accessible_caption(tr('Export &bibliography…')))
        self.inventory_button = wx.Button(self, label=tr('Export source &inventory…'))
        self.inventory_button.SetName(accessible_caption(tr('Export source &inventory…')))
        self.matrix_button = wx.Button(self, label=tr('Export review &matrix…'))
        self.matrix_button.SetName(accessible_caption(tr('Export review &matrix…')))
        actions = ((self.refresh_button, self.refresh_report),
                   (self.bibliography_button, self.export_bibliography),
                   (self.inventory_button, self.export_inventory),
                   (self.matrix_button, self.export_matrix))
        for button, handler in actions:
            button.Bind(wx.EVT_BUTTON, handler)
            layout.Add(button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)
        layout.Add(wx.StaticText(self, label=tr('Library tools status')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self, value=tr('Choose a scope, then refresh the report or export.'),
                                  style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(tr('Library tools status'))
        self.status.SetMinSize((-1, 64))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.cancel_button = wx.Button(self, label=tr('Cancel &operation'))
        self.cancel_button.SetName(accessible_caption(tr('Cancel &operation')))
        self.close_button = wx.Button(self, wx.ID_CANCEL, tr('&Close'))
        self.close_button.SetName(accessible_caption(tr('&Close')))
        self.cancel_button.Bind(wx.EVT_BUTTON, self.cancel_operation)
        self.close_button.Bind(wx.EVT_BUTTON, self.close)
        buttons.Add(self.cancel_button, 0, wx.ALL, 8)
        buttons.Add(self.close_button, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetMinSize((650, 650))
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._enabled(True)
        self.scope.SetFocus()

    def _same_host(self):
        try:
            return (self.frame.library is self.library and _workspace(self.frame) == self.workspace
                    and not getattr(self.frame, '_closing', False))
        except (AttributeError, ValueError, RuntimeError):
            return False

    def _selected_collection(self):
        index = self.scope.GetSelection()
        if not 0 <= index < len(self.scope_ids):
            raise ValueError('Choose the library or one active collection.')
        return self.scope_ids[index]

    def _enabled(self, enabled):
        for control in (self.scope, self.format, self.refresh_button, self.bibliography_button,
                        self.inventory_button, self.matrix_button, self.close_button):
            control.Enable(enabled)
        self.cancel_button.Enable(not enabled)

    def _message(self, text):
        self.status.SetValue(self._tr(text))
        self.status.SetFocus()

    def _available(self):
        if self._closed or self._export_selecting or self._dismissing:
            return False
        if self.pending or self.frame.working or getattr(self.frame, 'busy', False):
            self._message('An operation is already running. Wait or choose Cancel operation.')
            return False
        if not self._same_host():
            self.report.SetValue('')
            self._message('The selected library changed. Close Library tools and open it again.')
            return False
        return True

    def on_scope_changed(self, event=None):
        try:
            collection = self._selected_collection()
        except ValueError as exc:
            self._message(str(exc))
            return
        if collection != self._collection:
            self._collection = collection
            self.report.SetValue('')
            if self.pending:
                self.frame.cancel_event.set()
            self._message('Scope changed. Refresh the report to read this scope.')

    def _start(self, title, collection, operation, complete, *, committed=False):
        if not self._available():
            return False
        self._request += 1
        request = self._request
        self._collection = collection
        self.pending = True
        self._enabled(False)
        self._message(title + '…')

        def cancelled():
            return (self._closed or not self.pending or self.frame.cancel_event.is_set()
                    or not self._same_host() or request != self._request
                    or self._collection != collection)

        def work():
            if cancelled():
                raise TimeoutError('Operation cancelled before completion.')
            return operation(cancelled)

        def finish(result=None, error=None):
            if self._closed or not self.pending or request != self._request:
                return
            cancel_requested = self.frame.cancel_event.is_set()
            self.pending = False
            self._enabled(True)
            if not self._same_host() or self._collection != collection:
                self.report.SetValue('')
                if committed and error is None:
                    self._message('Export completed before the selected library or scope changed. Check the chosen destination.')
                else:
                    self._message('The selected library or scope changed. Refresh before another operation.')
            elif error is not None:
                self._message(self._tr('{title} was not completed: {error}',
                                       title=title, error=self._tr(str(error))))
            elif cancel_requested and not committed:
                self.report.SetValue('')
                self._message('Report cancelled. No report was displayed.')
            else:
                try:
                    complete(result)
                except Exception as exc:
                    if committed:
                        self._message(self._tr('Export completed, but its result could not be displayed: {error}',
                                               error=self._tr(str(exc))))
                    else:
                        self._message(self._tr('{title} was not completed: {error}',
                                               title=title, error=self._tr(str(exc))))
            if self._close_when_idle:
                self.close()

        try:
            self.frame.run_job(title, work, lambda value: finish(result=value),
                               lambda error: finish(error=error))
            if self.pending and not self.frame.working:
                finish(error=RuntimeError('The operation could not be started. Try again.'))
                return False
        except Exception as exc:
            finish(error=exc)
            return False
        return True

    def refresh_report(self, event=None):
        if not self._available():
            return False
        try:
            collection = self._selected_collection()
        except ValueError as exc:
            self._message(str(exc))
            return False

        def generate(cancelled):
            value = self.library.catalog_report(self.workspace, collection=collection, cancelled=cancelled)
            if cancelled():
                raise TimeoutError('Report cancelled.')
            if not isinstance(value, str):
                raise ValueError('The report service did not return readable text.')
            if len(value) > REPORT_MAX_CHARACTERS:
                raise ValueError('The complete report exceeds 500,000 characters. Choose a smaller collection.')
            return value

        def show(value):
            self.report.SetValue(value)
            if self.report.GetValue().replace('\r\n', '\n') != value.replace('\r\n', '\n'):
                self.report.SetValue('')
                raise ValueError('The complete report could not be displayed. Choose a smaller collection.')
            self.status.SetValue(self._tr('Complete report loaded for the selected scope.'))
            self.report.SetInsertionPoint(0)
            self.report.SetFocus()

        self.report.SetValue('')
        return self._start(self._tr('Refreshing library report'), collection, generate, show)

    def _export(self, kind, format, name, extension, button):
        if not self._available():
            return False
        # Native picker and confirmation can process nested desktop events.
        # Reserve admission until both have settled, without moving modal focus.
        self._export_selecting = True
        try:
            def same_scope():
                if self._closed:
                    return False
                try:
                    return self._same_host() and self._selected_collection() == collection
                except ValueError:
                    return False

            try:
                collection = self._selected_collection()
                self._collection = collection
                dialog = wx.FileDialog(self, self._tr('Export {name}', name=name), defaultFile=f'{kind}{extension}',
                    wildcard=f'{name} (*{extension})|*{extension}',
                    style=wx.FD_SAVE)

                def destroy():
                    if dialog.Destroy() is False:
                        raise RuntimeError(self._tr('The export destination dialog did not confirm closure.'))

                try:
                    accepted = dialog.ShowModal() == wx.ID_OK
                    selected_path = dialog.GetPath() if accepted else None
                except BaseException as error:
                    try:
                        destroy()
                    except BaseException as cleanup:
                        error.add_note(self._tr('Export destination dialog cleanup also failed: {error}', error=cleanup))
                    raise
                else:
                    destroy()

                # No overwrite question or work may outlive an unsettled picker.
                if self._closed:
                    return False
                if not accepted:
                    self.status.SetValue(self._tr('Export cancelled. No file was written.'))
                    button.SetFocus()
                    return False
                if not same_scope():
                    self._message('The selected library or scope changed. Choose the export destination again.')
                    return False
                path = Path(selected_path)
                approval = approve_export_destination(self, path, private_root=self.private_root)
                if self._closed:
                    return False
                if approval is None:
                    self.status.SetValue(self._tr('Export cancelled. No file was written.'))
                    button.SetFocus()
                    return False
            except Exception as exc:
                if not self._closed:
                    detail = ' '.join((self._tr(str(exc)), *getattr(exc, '__notes__', ())))
                    self._message(self._tr('Export was not started: {error}', error=detail))
                return False
            if not same_scope():
                if not self._closed:
                    self._message('The selected library or scope changed. Choose the export destination again.')
                return False
        finally:
            self._export_selecting = False

        def publish(cancelled):
            if kind == 'review-matrix':
                value = self.library.export_review_matrix(self.workspace, collection=collection, cancelled=cancelled)
            else:
                value = self.library.export_catalog(self.workspace, collection=collection,
                                                     format=format, cancelled=cancelled)
            if cancelled():
                raise TimeoutError('Export cancelled; the destination was not changed.')
            return write_export(path, value, private_root=self.private_root,
                                cancelled=cancelled, approval=approval)

        def exported(receipt):
            detail = ('Verified quotations and research notes are in separate columns.' if kind == 'review-matrix'
                      else 'This file contains source metadata; it does not include saved quotations or notes.')
            self._message(export_completion(self._tr('{name} exported to {path}.\n{detail}',
                                                     name=name, path=receipt.path,
                                                     detail=self._tr(detail)), receipt))

        return self._start(self._tr('Exporting {name}', name=name), collection, publish, exported, committed=True)

    def export_bibliography(self, event=None):
        index = self.format.GetSelection()
        if not 0 <= index < len(BIBLIOGRAPHY_FORMATS):
            self._message('Choose RIS, BibTeX or CSL JSON for the bibliography.')
            return False
        format, label, extension = BIBLIOGRAPHY_FORMATS[index]
        return self._export('source-bibliography', format, self._tr('{label} bibliography', label=label), extension,
                            self.bibliography_button)

    def export_inventory(self, event=None):
        return self._export('source-inventory', 'csv', self._tr('Source inventory'), '.csv', self.inventory_button)

    def export_matrix(self, event=None):
        return self._export('review-matrix', 'csv', self._tr('Literature-review matrix'), '.csv', self.matrix_button)

    def cancel_operation(self, event=None):
        if self.pending:
            self.frame.cancel_event.set()
            self._message('Cancellation requested. Waiting for the running operation to finish.')

    def close(self, event=None):
        if self._closed or self._dismissing or self._export_selecting:
            return
        if self.pending:
            self._close_when_idle = True
            self.cancel_operation()
            return
        # Native dismissal may raise or process nested desktop events. Only
        # retire the dialog after it succeeds; a failed deferred close must
        # not silently close a subsequent, explicitly retried operation.
        self._close_when_idle = False
        self._dismissing = True
        try:
            self.EndModal(wx.ID_CANCEL)
        except Exception as exc:
            # Keep the already reported publication/cancellation outcome.
            detail = self._tr('Library tools could not be closed: {error}', error=self._tr(str(exc)))
            previous = self.status.GetValue()
            self._message(f'{previous}\n{detail}' if previous else detail)
        else:
            self._closed = True
        finally:
            self._dismissing = False

    def on_close(self, event):
        if self.pending and event.CanVeto():
            event.Veto()
            self.close()
            return
        self.dispose()
        event.Skip()

    def dispose(self):
        self._closed = True
        if self.pending:
            self.frame.cancel_event.set()


def show_catalog_tools(frame):
    """Open one workspace's tools with fresh active collection choices."""
    tr = dialog_translator(frame, CATALOG_TOOLS_UK)
    dialog = None
    library = workspace = None
    try:
        if frame.working or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
            raise ValueError('Wait for the current operation before opening Library tools.')
        workspace, library = _workspace(frame), frame.library
        collections = _collection_choices(library.collections(workspace))
        if frame.library is not library or _workspace(frame) != workspace:
            raise ValueError('The selected library changed. Open Library tools again.')
        collection = None
        if frame.book is not None:
            panel = frame.book.GetPage(1)
            if panel.workspace == workspace and panel.ready:
                selected = panel._selection()[0]
                if selected in {identity for identity, _ in collections}:
                    collection = selected
        dialog = LibraryToolsDialog(frame, workspace, collections, collection=collection)
        wx.CallAfter(dialog.refresh_report)
        dialog.ShowModal()
    except Exception as exc:
        frame.report(tr('Library tools could not be opened: {error}', error=tr(str(exc))))
    finally:
        if dialog is not None:
            dialog.dispose()
            dialog.Destroy()
        if (library is not None and frame.library is library and not frame.working and
                not getattr(frame, '_closing', False)):
            try:
                if _workspace(frame) == workspace:
                    frame.status.SetFocus()
            except (AttributeError, ValueError, RuntimeError):
                pass
