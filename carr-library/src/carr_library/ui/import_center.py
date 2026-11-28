"""Accessible, persistent file-import plans in the existing desktop host."""
import unicodedata
from ..extract.document_formats import file_dialog_wildcard


def readable(value):
    """Keep filenames readable without allowing control characters to add rows."""
    return ''.join(' ' if unicodedata.category(c) in ('Cc', 'Cf') else c
                   for c in str(value)).strip()


def batch_summary(batch):
    counts = batch.get('counts', {})
    labels = [('complete', 'imported'), ('queued', 'queued'), ('running', 'running'),
              ('duplicate', 'exact duplicates'), ('rejected', 'not accepted'),
              ('failed', 'failed'), ('quarantined', 'need page review'), ('excluded', 'excluded')]
    detail = ', '.join(f'{counts.get(key, 0)} {label}' for key, label in labels if counts.get(key, 0))
    summary = f'{batch.get("total", len(batch.get("rows", ())))} files: {detail or "none"}.'
    scan = batch.get('scan')
    if isinstance(scan, dict):
        summary += (f' Scan page {scan["page"]}: {scan["scanned_entries"]} directory entries checked; '
                    f'{scan["examined_files"]} supported files examined. ')
        if scan['next_cursor'] is None:
            summary += 'Selected folder scan complete.'
        elif not scan['resumable']:
            summary += ('Archived folder continuation is inactive. Saved next pages can be opened; '
                        'select roots again before scanning new external files.')
        else:
            summary += 'More entries may remain. Choose Continue folder scan to save the next page.'
    return summary


def row_details(row):
    states = {'queued': 'Ready to import', 'running': 'Importing', 'complete': 'Imported',
              'duplicate': 'Exact file duplicate; not imported', 'rejected': 'Not accepted',
              'failed': 'Import failed', 'quarantined': 'Independent page review required',
              'excluded': 'Excluded from this batch'}
    lines = ['File: ' + readable(row['file']),
             'Status: ' + states.get(row['state'], readable(row['state']))]
    if row.get('message'):
        lines.append('Details: ' + readable(row['message']))
    result = row.get('result') or {}
    message = result.get('message') or result.get('error')
    if message and message != row.get('message'):
        lines.append('Result: ' + readable(message))
    warnings = result.get('warnings', ())
    if isinstance(warnings, (list, tuple)) and warnings:
        wording = {
            'logical_locator_not_page': 'Locations are logical segments, not verified printed pages.',
            'layout_not_verified': 'The document visual layout has not been verified.',
            'html_active_or_nontext_content_omitted': 'HTML scripts and active or nontext content were omitted.',
            'html_hidden_content_omitted': 'Hidden HTML content was omitted.',
            'html_styles_not_applied': 'HTML styles were not applied; text hidden only by a stylesheet may appear.',
            'html_images_and_media_not_transcribed': 'Images and media were not transcribed.',
            'email_headers_not_authenticated': 'Email header metadata has not been authenticated.',
            'email_attachments_omitted': 'Email attachments were omitted and were not opened.',
            'email_attached_messages_omitted': 'Attached email messages were omitted.',
            'email_related_resources_omitted': 'Related email resources were omitted.',
            'formula_cells_not_read': 'Cells containing formulas were omitted.',
            'formula_cells_not_evaluated': 'Spreadsheet formulas were not calculated.',
            'stored_cell_values_not_formatted': 'Stored cell values are shown without spreadsheet display formatting.',
            'hidden_sheets_not_read': 'Hidden sheets were omitted.',
            'hidden_rows_not_read': 'Hidden rows were omitted.',
            'hidden_columns_not_read': 'Hidden columns were omitted.',
            'hidden_slides_not_read': 'Hidden slides were omitted.',
            'external_resources_not_loaded': 'External resources were not loaded.',
            'speaker_notes_master_slides_not_read': 'Speaker notes and master slides were omitted.',
            'slide_shape_order_not_visual_order': 'Slide text follows stored shape order, which can differ from visual order.',
            'inline_notes_images_not_read': 'Inline notes and images were omitted.',
            'markdown_markup_preserved': 'Markdown notation is preserved as literal source text.',
            'long_text_split_without_changing_characters': 'Long text was split into readable segments without changing characters.',
        }
        lines.append('Extraction notes:')
        for warning in warnings[:100]:
            if isinstance(warning, str):
                lines.append(wording.get(warning, readable(warning[:256].replace('_', ' ')).capitalize() + '.'))
    if row.get('duplicate_of'):
        lines.append('Matches: ' + readable(row['duplicate_of']))
    if row.get('manifest'):
        lines.append('Size: ' + str(row['manifest']['size']) + ' bytes')
    if row['state'] == 'quarantined':
        lines.append('Close Import Center and choose Library, Review pending imported page. '
                     'After independent comparison, return here and refresh the batch.')
    return '\n'.join(lines)


def batch_report(batch):
    """A user-requested report contains filenames/results, never source passages."""
    return ('Import report\n' + batch_summary(batch) + '\n\n' +
            '\n\n'.join(row_details(row) for row in batch.get('rows', ())) + '\n')


class ImportCenterActions:
    """Handlers separated from native construction for meaningful event tests."""
    def _bound(self):
        if (self.closed or getattr(self.frame, '_closing', False)
                or self.frame.library is not self.library):
            raise ValueError('The library folder changed. Reopen Import Center.')
        with self.library.read(self.workspace):
            pass

    def _native_alive(self):
        return not self.closed and bool(self) and not self.IsBeingDeleted()

    def _withdraw(self):
        self.closed = True
        cancellation = getattr(self, '_historical_cancel', None)
        if cancellation is not None:
            cancellation.set()

    def report(self, text, *, focus=True):
        if not self._native_alive():
            return
        self.status.SetValue(text)
        if focus:
            self.status.SetFocus()

    def refresh(self, event=None, *, selected=None):
        if self.busy:
            return
        try:
            self._bound()
            selected = selected or (self.batch or {}).get('batch_id')
            self.summaries = self.library.import_batches(self.workspace)
            self.batches.SetItems([f'{i}. {readable(row["created"])} — {batch_summary(row)}'
                                   for i, row in enumerate(self.summaries, 1)])
            index = next((i for i, row in enumerate(self.summaries)
                          if row['batch_id'] == selected), 0 if self.summaries else -1)
            self.batches.SetSelection(index)
            self.select_batch()
        except Exception as exc:
            self.batch = None
            self.rows.SetItems([])
            self.details.SetValue('')
            self.report(str(exc))
        self._scan_controls()

    def select_batch(self, event=None):
        if self.busy:
            return
        try:
            self._bound()
            index = self.batches.GetSelection()
            if not 0 <= index < len(self.summaries):
                self.batch = None
                self.rows.SetItems([])
                self.details.SetValue('')
                self.report('No saved import batches. Choose Add files or Add folder.', focus=False)
                self._scan_controls()
                return
            self._display(self.library.import_batch(self.workspace,
                                                    self.summaries[index]['batch_id']))
        except Exception as exc:
            self.batch = None
            self.rows.SetItems([])
            self.details.SetValue('')
            self.report(str(exc))
        self._scan_controls()

    def _display(self, batch):
        selected = self.rows.GetSelection()
        old = self.batch or {}
        old_rows = old.get('rows', ())
        selected_id = (old_rows[selected]['row_id'] if old.get('batch_id') == batch.get('batch_id')
                       and 0 <= selected < len(old_rows) else None)
        self.batch = batch
        self.rows.SetItems([f'{i}. {readable(row["file"])} — {row["state"].replace("_", " ")}'
                           for i, row in enumerate(batch['rows'], 1)])
        position = next((index for index, row in enumerate(batch['rows'])
                         if row['row_id'] == selected_id), 0 if batch['rows'] else -1)
        self.rows.SetSelection(position)
        self.select_row()
        self.report(batch_summary(batch), focus=False)
        self._scan_controls()

    def _scan_controls(self):
        control = getattr(self, 'continue_folder', None)
        if control is not None:
            scan = (self.batch or {}).get('scan') or {}
            if not self.busy and scan.get('next_cursor') is not None:
                control.Enable()
            else:
                control.Disable()

    def select_row(self, event=None):
        index = self.rows.GetSelection()
        rows = (self.batch or {}).get('rows', ())
        self.details.SetValue(row_details(rows[index]) if 0 <= index < len(rows) else '')

    def _job(self, title, operation, done, *, token=None, planning=False):
        if self.busy or self.frame.working:
            self.report('An operation is already running. Wait or choose Cancel operation.')
            return
        library, workspace, root = self.library, self.workspace, self.library.root
        self.busy = True
        token = token if token is not None else object()
        self._job_token = token
        self.planning = planning
        for control in self.mutable:
            control.Disable()
        self.cancel.Enable()
        self.report(title + '…')

        def finish(value=None, error=None):
            if self._job_token is not token or not self.busy or not self._native_alive():
                return
            self.busy = False
            self.cancel.Disable()
            if (getattr(self.frame, '_closing', False) or self.frame.library is not library
                    or self.library is not library or self.workspace != workspace
                    or library.root != root):
                self.report('The library folder changed. Reopen Import Center.')
                return
            for control in self.mutable:
                control.Enable()
            if error is not None:
                self.report(f'{title}: {error}')
            else:
                try:
                    self._bound()
                    done(value)
                except Exception as exc:
                    self.report(str(exc))
            if (self._native_alive() and not getattr(self.frame, '_closing', False)
                    and self.frame.library is self.library):
                self._scan_controls()

        try:
            self.frame.run_job(title, operation, lambda value: finish(value),
                               failed=lambda exc: finish(error=exc))
        except Exception as exc:
            finish(error=exc)

    def _atomic_choice(self, batch=None):
        """Freeze an explicit choice without changing any saved batch profile."""
        selected = self.atomic_txt.GetValue()
        if type(selected) is not bool:
            raise ValueError('Choose whether to use atomic original-TXT groups.')
        if not selected:
            return None
        from pathlib import Path
        from ..ingest.group_policy import AtomicImportGroup
        from ..ingest.source_profiles import OriginalTextProfile, profile_from_value
        policy = AtomicImportGroup()
        if batch is not None:
            profile = (profile_from_value(batch['source_profile'])
                       if batch.get('version') == 3 else None)
            if type(profile) is not OriginalTextProfile:
                raise ValueError('Atomic groups require a saved original-TXT plan. '
                                 'Choose Add files or Add folder with this option checked, '
                                 'or uncheck it to use the existing plan normally.')
            for row in batch['rows']:
                if row['state'] in ('complete', 'duplicate', 'rejected', 'excluded'):
                    continue
                if (row['manifest']['mime'] != 'text/plain'
                        or Path(row['source']).suffix.casefold() != '.txt'):
                    raise ValueError('Every included atomic source must be planned TXT.')
                policy.check_usage(requests=1, source_bytes=row['manifest']['size'],
                                   fragments=profile.maximum_fragments)
        return policy

    def plan(self, paths, *, paged=False):
        from dataclasses import replace
        from ..extract.page_ocr import Config
        self._bound()
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids) or not isinstance(self.ocr_config, Config):
            raise ValueError('Choose a destination collection and text recognition languages.')
        collections = () if self.collection_ids[index] is None else (self.collection_ids[index],)
        # Capture a complete immutable choice. Later model-dialog changes affect
        # new plans only; durable existing plans keep their original settings.
        config = replace(self.ocr_config)
        recursive = self.recursive.GetValue()
        atomic_group = self._atomic_choice()
        profile_options = {}
        if atomic_group is not None:
            from ..ingest.source_profiles import OriginalTextProfile
            profile_options['source_profile'] = OriginalTextProfile(
                maximum_bytes=64 * 1024**2, maximum_segment_bytes=8 * 1024**2,
                maximum_segments=256)
            paths, paged = tuple(paths), True
        library, workspace, root = self.library, self.workspace, self.library.root
        def stopped():
            return (self.closed or getattr(self.frame, '_closing', False)
                    or self.frame.library is not library or self.library is not library
                    or self.workspace != workspace or library.root != root
                    or self.frame.cancel_event.is_set())

        def done(batch):
            self.refresh(selected=batch['batch_id'])
            self.report('Plan saved. ' + batch_summary(batch) +
                        ' Review the files, exclude any you do not want, then choose Start queued files.')

        self._paged_planning = bool(paged)
        if paged:
            file_budget = self.scan_files.GetValue()
            timeout = self.scan_timeout.GetValue()
            if type(file_budget) is not int or not 1 <= file_budget <= 5000:
                raise ValueError('Choose between 1 and 5000 supported files per scan page.')
            if type(timeout) is not int or not 1 <= timeout <= 3600:
                raise ValueError('Choose between 1 and 3600 seconds per scan page.')
            def page_operation():
                if atomic_group is not None and stopped():
                    raise InterruptedError('Atomic TXT planning cancelled before admission.')
                return library.plan_import_batch_page(workspace, paths,
                    collections=collections, recursive=recursive, config=config,
                    file_budget=file_budget, timeout=timeout,
                    cancelled=stopped if atomic_group is not None else self.frame.cancel_event.is_set,
                    **profile_options)
            self._job('Checking the first folder scan page', page_operation, done, planning=True)
        else:
            self._job('Checking files and duplicates', lambda: self.library.plan_import_batch(
                self.workspace, paths, collections=collections, recursive=recursive, config=config,
                cancelled=self.frame.cancel_event.is_set), done, planning=True)

    def choose_languages(self, event=None):
        from .ocr_options import choose_model_config, config_summary
        from ..extract.page_ocr import Config
        try:
            self._bound()
            if self.busy or self.frame.working:
                raise ValueError('Wait for the current operation before changing recognition models.')
            config = choose_model_config(self, self.ocr_config, preset_root=self.library.root)
            if config is None:
                return
            if not isinstance(config, Config):
                raise ValueError('The OCR model selection did not return valid import settings.')
            self._bound()
            if self.busy or self.frame.working:
                raise ValueError('An import operation started. Change recognition settings when it finishes.')
            self.ocr_config = config
            self.languages.SetValue(config_summary(config))
            self.report('New plans will use ' + config_summary(config) +
                        '. Existing saved plans keep their previous settings.')
        except Exception as exc:
            self.report(str(exc))

    def add_files(self, event=None):
        import wx
        dialog = wx.FileDialog(self, 'Select books for an import plan',
            wildcard=file_dialog_wildcard(),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
        try:
            paths = tuple(dialog.GetPaths()) if dialog.ShowModal() == wx.ID_OK else ()
        finally:
            dialog.Destroy()
        if paths:
            try:
                self.plan(paths)
            except Exception as exc:
                self.report(str(exc))

    def import_streamed_text(self, path):
        """Explicit single-source action; the ordinary batch defaults stay put."""
        from dataclasses import replace
        from ..ingest.streamed_text import TextProfile
        self._bound()
        maximum = self.stream_mib.GetValue()
        if type(maximum) is not int or not 1 <= maximum <= 128:
            raise ValueError('Choose a streamed source allowance from 1 through 128 MiB.')
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            raise ValueError('Choose the destination for this source.')
        collections = () if self.collection_ids[index] is None else (self.collection_ids[index],)
        profile, config = TextProfile(maximum * 1024**2), replace(self.ocr_config)
        library, workspace = self.library, self.workspace
        def operation():
            self._bound()
            return library.import_file(workspace, path, source_profile=profile,
                collections=collections, config=config, timeout=180,
                cancelled=self.frame.cancel_event.is_set)
        def done(result):
            if result.get('state') == 'complete':
                if self.frame.book is not None:
                    self.frame.book.GetPage(1).refresh()
                self.report(f'Streamed text imported: {result["completed"]} exact logical fragments. '
                            'Original bytes are retained; these locations are unpaginated.')
            else:
                self.report('Streamed text request: ' + readable(result.get('state', 'failed')) + '. '
                    + readable(result.get('message', '')) +
                    ' Close Import Center and choose Library, Resume interrupted import. '
                    'The saved request keeps its original byte allowance.')
        self._job('Importing selected streamed UTF-8 text', operation, done)

    def choose_streamed_text(self, event=None):
        import wx
        try:
            self._bound()
            if self.busy or self.frame.working:
                raise ValueError('Wait or cancel the current operation before selecting another source.')
            dialog = wx.FileDialog(self, 'Import a selected large UTF-8 text',
                wildcard='UTF-8 text (*.txt)|*.txt', style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                path = dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()
            if path:
                self.import_streamed_text(path)
        except Exception as exc:
            self.report(str(exc))

    def import_large_source(self, path):
        """Freeze one explicit large TXT/PDF profile before queueing its worker."""
        from dataclasses import replace
        from ..ingest.source_profiles import LargeTextProfile, PdfProfile
        self._bound()
        kind, maximum, timeout = (self.large_kind.GetSelection(), self.large_mib.GetValue(),
                                  self.large_timeout.GetValue())
        if (type(kind) is not int or kind not in (0, 1) or type(maximum) is not int
                or not 1 <= maximum <= 4096 or type(timeout) is not int or not 30 <= timeout <= 7200):
            raise ValueError('Choose a TXT/PDF profile, 1–4096 MiB original allowance and 30–7200 seconds.')
        profile = (LargeTextProfile if kind == 0 else PdfProfile)(maximum * 1024**2)
        from pathlib import Path
        if Path(path).suffix.casefold() != profile.suffix:
            raise ValueError('The selected original must match the displayed TXT/PDF profile.')
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            raise ValueError('Choose the destination for this source.')
        collections = () if self.collection_ids[index] is None else (self.collection_ids[index],)
        library, workspace, config = self.library, self.workspace, replace(self.ocr_config)
        def operation():
            self._bound()
            return library.import_file(workspace, path, source_profile=profile,
                collections=collections, config=config, timeout=timeout,
                cancelled=self.frame.cancel_event.is_set)
        def done(result):
            if result.get('state') == 'complete':
                if self.frame.book is not None:
                    self.frame.book.GetPage(1).refresh()
                unit = 'exact unpaginated logical fragments' if kind == 0 else 'original physical PDF pages'
                self.report(f'Imported {result["completed"]} {unit}. Original bytes are retained. '
                    'PDF/OCR quotation approval remains separate. Use the large-library backup profile '
                    'for this explicitly selected large-source request and its saved checkpoints.')
            else:
                self.report('Large original request: ' + readable(result.get('state', 'failed')) + '. '
                    + readable(result.get('message', '')) +
                    ' Close Import Center and choose Library, Resume interrupted import. '
                    'The request retains its selected format, byte allowance and existing checkpoints.')
        self._job('Importing the selected large original', operation, done)

    def choose_large_source(self, event=None):
        import wx
        try:
            self._bound()
            if self.busy or self.frame.working:
                raise ValueError('Wait or cancel the current operation before choosing another original.')
            kind = self.large_kind.GetSelection()
            if kind not in (0, 1):
                raise ValueError('Choose the TXT or PDF large-source profile.')
            wildcard = 'UTF-8 text (*.txt)|*.txt' if kind == 0 else 'PDF originals (*.pdf)|*.pdf'
            dialog = wx.FileDialog(self, 'Import with the explicit large-original profile',
                                   wildcard=wildcard, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
            try:
                path = dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()
            if path:
                self.import_large_source(path)
        except Exception as exc:
            self.report(str(exc))

    def add_folder(self, event=None):
        import wx
        dialog = wx.DirDialog(self, 'Select a folder of books', style=wx.DD_DIR_MUST_EXIST)
        try:
            path = dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if path:
            try:
                self.plan((path,))
            except Exception as exc:
                self.report(str(exc))

    def add_folder_page(self, event=None):
        import wx
        dialog = wx.DirDialog(self, 'Select roots for a first bounded folder scan page',
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            path = dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()
        if path:
            try:
                self.plan((path,), paged=True)
            except Exception as exc:
                self.report(str(exc))

    def continue_scan(self, event=None):
        try:
            self._bound()
            if self.batch is None or self.batch.get('version') not in (2, 3):
                raise ValueError('Choose a saved bounded folder scan page first.')
            scan = self.batch['scan']
            if scan['next_cursor'] is None:
                raise ValueError('The selected folder scan is complete.')
            batch_id = self.batch['batch_id']
            file_budget = self.scan_files.GetValue()
            timeout = self.scan_timeout.GetValue()
            if type(file_budget) is not int or not 1 <= file_budget <= 5000:
                raise ValueError('Choose between 1 and 5000 supported files per scan page.')
            if type(timeout) is not int or not 1 <= timeout <= 3600:
                raise ValueError('Choose between 1 and 3600 seconds per scan page.')
            self._paged_planning = True
            def done(batch):
                self.refresh(selected=batch['batch_id'])
                self.report('Scan page saved or reopened. ' + batch_summary(batch) +
                            ' Review this page, then start its queued files when ready.')
            self._job('Opening or checking the next folder scan page',
                lambda: self.library.continue_import_scan(self.workspace, batch_id,
                    file_budget=file_budget, timeout=timeout, cancelled=self.frame.cancel_event.is_set),
                done, planning=True)
        except Exception as exc:
            self.report(str(exc))

    def run(self, event=None, *, retry=False):
        try:
            self._bound()
            if self.batch is None:
                raise ValueError('Select a saved import batch first.')
            batch_id = self.batch['batch_id']
            atomic_group = self._atomic_choice(self.batch)
            options = {} if atomic_group is None else {'atomic_group': atomic_group}
            library, workspace, root = self.library, self.workspace, self.library.root
            token = object()

            def stopped():
                return (self.closed or getattr(self.frame, '_closing', False)
                        or self.frame.library is not library or self.library is not library
                        or self.workspace != workspace or library.root != root
                        or self.frame.cancel_event.is_set())

            def progress(batch):
                from ..progress import batch_progress, current_progress
                reporter = current_progress()
                if reporter is not None:
                    batch_progress(reporter, batch)
                import wx
                def apply():
                    if (self._native_alive() and self.busy
                            and not getattr(self.frame, '_closing', False)
                            and self.frame.library is library and self.library is library
                            and self.workspace == workspace and library.root == root
                            and getattr(self, '_job_token', None) is token
                            and batch.get('batch_id') == batch_id):
                        self._display(batch)
                wx.CallAfter(apply)

            def done(batch):
                self.refresh(selected=batch_id)
                if self.frame.book is not None:
                    self.frame.book.GetPage(1).refresh()
                self.report(batch_summary(self.batch or batch) +
                            (' Continue with Start queued files when ready.'
                             if (self.batch or batch).get('counts', {}).get('queued') else ''))

            def operation():
                if atomic_group is not None and stopped():
                    raise InterruptedError('Atomic TXT import cancelled before admission.')
                return library.run_import_batch(workspace, batch_id,
                    cancelled=stopped if atomic_group is not None else self.frame.cancel_event.is_set,
                    retry_failed=retry, progress=progress, **options)
            self._job('Importing atomic TXT groups' if atomic_group is not None else 'Importing saved batch',
                      operation, done, token=token)
        except Exception as exc:
            self.report(str(exc))

    def toggle_row(self, event=None):
        try:
            self._bound()
            index = self.rows.GetSelection()
            rows = (self.batch or {}).get('rows', ())
            if not 0 <= index < len(rows):
                raise ValueError('Select a file first.')
            row = rows[index]
            batch = self.library.set_import_batch_row(self.workspace, self.batch['batch_id'],
                row['row_id'], included=row['state'] in ('excluded', 'duplicate'))
            self._display(batch)
            self.report(row_details(batch['rows'][index]))
        except Exception as exc:
            self.report(str(exc))

    def save_report(self, event=None):
        import wx
        from ..research.export_file import write_export, export_completion
        from .export_destination import approve_export_destination
        try:
            self._bound()
            if self.batch is None:
                raise ValueError('Select a saved import batch first.')
            batch = self.library.import_batch(self.workspace, self.batch['batch_id'])
            dialog = wx.FileDialog(self, 'Save import report', defaultFile='Import-report.txt',
                wildcard='Text report (*.txt)|*.txt', style=wx.FD_SAVE)
            try:
                path = dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
            finally:
                dialog.Destroy()
            if path:
                self._bound()
                approval = approve_export_destination(self, path, private_root=self.library.root)
                if approval is None:
                    return
                self._bound()
                self._bound()
                receipt = write_export(path, batch_report(batch), private_root=self.library.root,
                                       approval=approval)
                self.report(export_completion('Import report saved.', receipt))
        except Exception as exc:
            self.report(str(exc))

    def cancel_operation(self, event=None):
        if self.busy:
            cancellation = getattr(self, '_historical_cancel', None)
            if cancellation is not None:
                cancellation.set()
            self.frame.cancel_event.set()
            if getattr(self, 'planning', False) and getattr(self, '_paged_planning', False):
                self.report('Stopping the folder check. Durably saved pages and queued files remain. '
                            'Retry the unchanged page continuation after the operation settles.')
            else:
                self.report('Stopping the file check. An unfinished scan has not saved a new plan.'
                            if getattr(self, 'planning', False) else
                            'Stopping the current operation. Queued files will remain saved.')

    def close(self, event=None):
        if self.busy:
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            self.report('Choose Cancel operation or wait before closing. '
                        'Existing saved plans and completed imports are kept.')
            return
        self._withdraw()
        import wx
        self.EndModal(wx.ID_CANCEL)


def show_import_center(frame, workspace):
    import wx
    from wx.lib.scrolledpanel import ScrolledPanel
    from ..extract.page_ocr import Config
    from .ocr_options import config_summary

    class ImportCenter(wx.Dialog, ImportCenterActions):
        def __init__(self):
            super().__init__(frame, title='Import Center', size=(920, 760),
                             style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            self._native_id = self.GetId()
            self._destroy_requested = self._destroy_observed = False
            self.frame, self.library, self.workspace = frame, frame.library, workspace
            self.busy = self.closed = False
            self.batch, self.summaries = None, ()
            self.mutable = []
            self.body = ScrolledPanel(self, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
            self.body.SetName('Import plan settings and saved batches')
            self.body.SetMinSize((0, 200))
            layout = wx.BoxSizer(wx.VERTICAL)
            introduction = wx.StaticText(self.body, label='Prepare a file or folder import, review the plan, then start. '
                       'Saved queues can be continued after restarting the program.')
            introduction.Wrap(750)
            layout.Add(introduction, 0, wx.ALL, 8)
            options = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
            options.AddGrowableCol(1)
            self.collection_ids = [None]
            collection_labels = ['Whole library; no collection assignment']
            for number, (identity, name) in enumerate(self.library.collections(workspace), 1):
                self.collection_ids.append(identity)
                collection_labels.append(f'{number}. Collection: {readable(name)}')
            self.collection = wx.Choice(self.body, choices=collection_labels)
            self.collection.SetSelection(0)
            self.ocr_config = Config()
            self.languages = wx.TextCtrl(self.body, value=config_summary(self.ocr_config),
                                         style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 40))
            for label, control in [('Destination for new plans', self.collection),
                                   ('Text recognition languages for new plans', self.languages)]:
                control.SetName(label)
                options.Add(wx.StaticText(self.body, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
                options.Add(control, 1, wx.EXPAND)
            self.mutable.append(self.collection)
            layout.Add(options, 0, wx.EXPAND | wx.ALL, 8)
            models = wx.Button(self.body, label='Recognition &models...')
            models.Bind(wx.EVT_BUTTON, self.choose_languages)
            self.mutable.append(models)
            layout.Add(models, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.recursive = wx.CheckBox(self.body, label='Include subfol&ders in new plans')
            self.recursive.SetValue(True)
            self.mutable.append(self.recursive)
            layout.Add(self.recursive, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            self.atomic_txt = wx.CheckBox(self.body, label='Atomic groups for original TXT sources')
            self.atomic_txt.SetName('Atomic groups for original TXT sources')
            self.atomic_txt.SetValue(False)
            self.mutable.append(self.atomic_txt)
            layout.Add(self.atomic_txt, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            group_help = wx.StaticText(self.body, label=
                'Optional: each bounded group commits together, with at most 64 MiB of original bytes. '
                'New plans use original TXT form-feed segments: at most 256 per source and 8 MiB per segment. '
                'The scan page limits below still apply. Failure retains checkpoints for resume. '
                'Existing saved profiles stay unchanged; uncheck this option for ordinary imports.')
            group_help.Wrap(750)
            layout.Add(group_help, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            add = wx.BoxSizer(wx.HORIZONTAL)
            for label, handler in [('&Add files...', self.add_files), ('Add &folder...', self.add_folder),
                                   ('Refresh saved &queues', self.refresh)]:
                control = wx.Button(self.body, label=label)
                control.Bind(wx.EVT_BUTTON, handler)
                self.mutable.append(control)
                add.Add(control, 0, wx.RIGHT, 8)
            layout.Add(add, 0, wx.ALL, 8)
            scan_options = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
            scan_options.AddGrowableCol(1)
            self.scan_files = wx.SpinCtrl(self.body, min=1, max=5000, initial=500)
            self.scan_timeout = wx.SpinCtrl(self.body, min=1, max=3600, initial=60)
            for label, control in [('Supported files per folder scan page', self.scan_files),
                                   ('Seconds allowed per folder scan page', self.scan_timeout)]:
                control.SetName(label)
                scan_options.Add(wx.StaticText(self.body, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
                scan_options.Add(control, 1, wx.EXPAND)
                self.mutable.append(control)
            layout.Add(scan_options, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            pages = wx.BoxSizer(wx.HORIZONTAL)
            first_page = wx.Button(self.body, label='Plan &first folder page...')
            first_page.SetName('Plan first bounded folder scan page')
            first_page.Bind(wx.EVT_BUTTON, self.add_folder_page)
            self.continue_folder = wx.Button(self.body, label='&Continue folder scan')
            self.continue_folder.SetName('Open or continue the next saved folder scan page')
            self.continue_folder.Bind(wx.EVT_BUTTON, self.continue_scan)
            self.continue_folder.Disable()
            for control in (first_page, self.continue_folder):
                self.mutable.append(control)
                pages.Add(control, 0, wx.RIGHT, 8)
            layout.Add(pages, 0, wx.ALL, 8)
            streamed = wx.BoxSizer(wx.HORIZONTAL)
            self.stream_mib = wx.SpinCtrl(self.body, min=1, max=128, initial=128)
            self.stream_mib.SetName('Maximum bytes for one streamed UTF-8 text, in MiB')
            streamed.Add(wx.StaticText(self.body, label='Streamed UTF-8 source limit (MiB)'),
                         0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
            streamed.Add(self.stream_mib, 0, wx.RIGHT, 8)
            large_text = wx.Button(self.body, label='Import large UTF-8 te&xt...')
            large_text.SetName('Import selected UTF-8 text in bounded logical fragments')
            large_text.Bind(wx.EVT_BUTTON, self.choose_streamed_text)
            streamed.Add(large_text, 0)
            self.mutable.extend((self.stream_mib, large_text))
            layout.Add(streamed, 0, wx.ALL, 8)
            large = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
            large.AddGrowableCol(1)
            self.large_kind = wx.Choice(self.body, choices=('UTF-8 TXT', 'PDF with current OCR settings'))
            self.large_kind.SetSelection(0)
            self.large_kind.SetName('Explicit large-original format profile')
            self.large_mib = wx.SpinCtrl(self.body, min=1, max=4096, initial=512)
            self.large_mib.SetName('Maximum large-original size in MiB')
            self.large_timeout = wx.SpinCtrl(self.body, min=30, max=7200, initial=600)
            self.large_timeout.SetName('Large-original worker deadline in seconds')
            for label, control in (('Explicit large-original format', self.large_kind),
                                   ('Maximum original size (MiB)', self.large_mib),
                                   ('Worker deadline (seconds)', self.large_timeout)):
                large.Add(wx.StaticText(self.body, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
                large.Add(control, 1, wx.EXPAND)
                self.mutable.append(control)
            import_large = wx.Button(self.body, label='Import selected large &original...')
            import_large.SetName('Import one explicitly selected large TXT or PDF original')
            import_large.Bind(wx.EVT_BUTTON, self.choose_large_source)
            self.mutable.append(import_large)
            layout.Add(large, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(import_large, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
            from .historical_imports import review_archived_imports, run_prepared_request
            historical = wx.BoxSizer(wx.HORIZONTAL)
            for label, handler in (('Review archived &imports...', review_archived_imports),
                                   ('Run prepared re&quest', run_prepared_request)):
                control = wx.Button(self.body, label=label)
                control.SetName(label.replace('&', ''))
                control.Bind(wx.EVT_BUTTON, lambda event, action=handler: action(self, event))
                self.mutable.append(control)
                historical.Add(control, 0, wx.RIGHT, 8)
            layout.Add(historical, 0, wx.ALL, 8)
            layout.Add(wx.StaticText(self.body, label='Saved import batches'), 0, wx.LEFT | wx.RIGHT, 8)
            self.batches = wx.ListBox(self.body, size=(-1, 65))
            self.batches.SetName('Saved import batches')
            self.batches.Bind(wx.EVT_LISTBOX, self.select_batch)
            self.mutable.append(self.batches)
            layout.Add(self.batches, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(self.body, label='Files in the selected batch'), 0, wx.LEFT | wx.RIGHT, 8)
            self.rows = wx.ListBox(self.body, size=(-1, 100))
            self.rows.SetName('Files and import status')
            self.rows.Bind(wx.EVT_LISTBOX, self.select_row)
            layout.Add(self.rows, 2, wx.EXPAND | wx.ALL, 8)
            self.details = wx.TextCtrl(self.body, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 70))
            self.details.SetName('Selected file details')
            layout.Add(self.details, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            actions = wx.FlexGridSizer(cols=2, hgap=8, vgap=6)
            actions.AddGrowableCol(0)
            actions.AddGrowableCol(1)
            for label, handler in [('&Start queued files', self.run),
                    ('&Retry failed or reviewed files', lambda event: self.run(event, retry=True)),
                    ('&Exclude or include selected file', self.toggle_row), ('Save re&port...', self.save_report)]:
                control = wx.Button(self.body, label=label)
                control.Bind(wx.EVT_BUTTON, handler)
                self.mutable.append(control)
                actions.Add(control, 0, wx.EXPAND)
            layout.Add(actions, 0, wx.EXPAND | wx.ALL, 8)
            self.body.SetSizer(layout)
            outer = wx.BoxSizer(wx.VERTICAL)
            outer.Add(self.body, 1, wx.EXPAND)
            self.status = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 45))
            self.status.SetName('Import Center status')
            outer.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
            bottom = wx.BoxSizer(wx.HORIZONTAL)
            self.cancel = wx.Button(self, label='&Cancel operation')
            self.cancel.Disable()
            self.cancel.Bind(wx.EVT_BUTTON, self.cancel_operation)
            bottom.Add(self.cancel, 0, wx.RIGHT, 8)
            close = wx.Button(self, wx.ID_CANCEL, 'Cl&ose')
            close.Bind(wx.EVT_BUTTON, self.close)
            bottom.Add(close)
            outer.Add(bottom, 0, wx.ALL, 8)
            self.SetSizer(outer)
            self.SetMinSize((800, 650))
            self.Layout()
            self.body.SetupScrolling(scroll_x=False, rate_y=12, scrollToTop=False)
            self.Bind(wx.EVT_CLOSE, self.close)
            self.Bind(wx.EVT_WINDOW_DESTROY, self._native_destroyed)
            self.refresh()
            self.batches.SetFocus() if self.summaries else self.collection.SetFocus()

        def _native_destroyed(self, event):
            if event.GetId() == self._native_id:
                self._destroy_observed = True
                self._withdraw()
            event.Skip()

        def Destroy(self):
            self._withdraw()
            if self._destroy_requested or self._destroy_observed:
                return False
            self._destroy_requested = True
            if self and not self.IsBeingDeleted():
                return super().Destroy()
            return False

    dialog = ImportCenter()
    try:
        dialog.ShowModal()
    finally:
        dialog.closed = True
        dialog.Destroy()
