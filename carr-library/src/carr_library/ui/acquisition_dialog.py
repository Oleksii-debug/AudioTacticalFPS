"""Explicit DOI lookup, metadata review and lawful source acquisition.

The application owns network policy, immutable preview tokens, authorization,
download validation and the existing import quarantine. This native dialog
only captures an explicit request and presents its complete result. Opening it
never makes a network request or sends private source text.
"""
from pathlib import Path
from uuid import uuid4

import wx

from .catalog_tools_dialog import _collection_choices, _workspace
from .studio_dialog_language import dialog_translator, accessible_caption
from .acquisition_labels import ACQUISITION_UK


MAX_PREVIEW_CHARACTERS = 2_000_000
PROVIDERS = (('crossref', 'Crossref'), ('europe_pmc', 'Europe PMC'),
             ('unpaywall', 'Unpaywall'))


_EN = dialog_translator(None, ACQUISITION_UK)


def _value(value, tr=_EN):
    return str(value) if value not in (None, '') else tr('Not supplied')


def _downloadable(source):
    return source is not None and source.format == 'pdf' and source.reported_open_access is True


def metadata_text(preview, tr=_EN):
    """Render provider claims separately from local source verification."""
    metadata = preview.metadata
    lines = [
        tr('DOI metadata proposal'),
        f'DOI: {preview.doi}',
        f"{tr('Retrieved at UTC')}: {_value(preview.fetched_utc, tr)}",
        f"{tr('Result')}: " + tr('cached response' if preview.cached else 'fresh lookup'),
        tr('Provider metadata does not verify quotations or grant download rights.'),
        '',
    ]
    labels = (('title', 'Title'), ('year', 'Year'), ('item_type', 'Item type'),
              ('container_title', 'Journal or collection'), ('publisher', 'Publisher'),
              ('volume', 'Volume'), ('issue', 'Issue'), ('pages', 'Publication page extent'),
              ('language', 'Language'), ('source_url', 'Metadata source URL'))
    for name, label in labels:
        lines.append(f'{tr(label)}: {_value(getattr(metadata, name), tr)}')
    lines.append(tr('Authors in provider order:'))
    lines.extend(f'{index}. {name}' for index, name in enumerate(metadata.authors, 1))
    if not metadata.authors:
        lines.append(tr('Not supplied'))
    lines.extend(('ISBN: ' + (', '.join(metadata.isbn) or tr('Not supplied')),
                  f"{tr('Abstract')}: " + _value(metadata.abstract, tr), '', tr('Provider provenance:')))
    for record in preview.provider_records:
        lines.extend((f"{tr('Provider')}: {record.provider}", f'DOI: {record.doi}',
                      f"{tr('Record title')}: {_value(record.title, tr)}",
                      f"{tr('Source URL')}: {_value(record.source_url, tr)}",
                      f"{tr('Response SHA-256')}: {_value(record.raw_sha256, tr)}"))
        lines.extend(f"{tr('Provider warning')}: {warning}" for warning in record.warnings)
        lines.append('')
    lines.append(tr('Source locations reported: {count}. Review the Download source tab.', count=len(preview.sources)))
    lines.extend(f"{tr('Warning')}: {warning}" for warning in preview.warnings)
    result = '\n'.join(lines)
    if len(result) > MAX_PREVIEW_CHARACTERS:
        raise ValueError(tr('The complete metadata preview is too large to display. '
                            'Look up this DOI using fewer providers.'))
    return result


def source_text(source, tr=_EN):
    claim = tr({True: 'Yes, according to the provider', False: 'No',
                None: 'Unknown'}[source.reported_open_access])
    result = '\n'.join((
        f"{tr('Provider')}: {source.provider}", f"{tr('Download URL')}: {_value(source.url, tr)}",
        f"{tr('Landing page')}: {_value(source.landing_url, tr)}", f"{tr('Format')}: {source.format}",
        f"{tr('Version or edition')}: {_value(source.version, tr)}",
        f"{tr('License reported by the provider')}: {_value(source.license, tr)}",
        f"{tr('Reported open access')}: {claim}", f"{tr('Host type')}: {_value(source.host_type, tr)}",
        '', tr('A URL or an open-access claim does not by itself establish permission.'),
        tr('Check the source, version and license before confirming your right to download.'),
        tr('Only provider-reported open-access PDFs can be downloaded here. The file and provenance receipt'),
        tr('are saved in your chosen new folder, then processed by the normal import workflow.'),
        tr('Imported text remains subject to the existing extraction and quotation review rules.'),
    ))
    if len(result) > MAX_PREVIEW_CHARACTERS:
        raise ValueError(tr('The complete source information is too large to display.'))
    return result


def _set_complete(control, text):
    control.SetValue(text)
    if control.GetValue().replace('\r\n', '\n') != text.replace('\r\n', '\n'):
        control.SetValue('')
        raise ValueError('The complete preview could not be displayed; no action was enabled.')
    control.SetInsertionPoint(0)


class AcquisitionDialog(wx.Dialog):
    def __init__(self, frame, workspace, collections=(), *, collection=None,
                 selected_metadata=None, selected_panel=None, selected_selection=None):
        tr = dialog_translator(frame, ACQUISITION_UK)
        super().__init__(frame, title=tr('Find a source by DOI'), size=(820, 720))
        self._tr = tr
        self.frame, self.library, self.workspace = frame, frame.library, workspace
        self.host_scope = getattr(frame, 'active', None)
        self.selected_metadata, self.selected_panel = selected_metadata, selected_panel
        self.selected_selection = selected_selection
        self.preview = None
        self.pending = self._closed = self._close_when_idle = False
        self._presenting = False
        self.changed = False
        self._request = self._generation = 0
        self._online_allowed = False
        self._network_job = False
        self._applied_token = None
        rows = _collection_choices(collections)
        self.collection_ids = [None, *(row[0] for row in rows)]
        if collection not in self.collection_ids:
            raise ValueError(tr('The selected collection changed. Open DOI lookup again.'))

        layout = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(self, label=tr(
            'Look up a DOI, review provider metadata, then choose whether to save a reference,\n'
            'update the selected book, or download a source you have permission to use.'))
        layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=tr('DOI or https://doi.org/ link')), 0,
                   wx.LEFT | wx.RIGHT, 8)
        self.doi = wx.TextCtrl(self)
        self.doi.SetName(tr('DOI or DOI resolver link'))
        self.doi.SetMaxLength(2100)
        self.doi.Bind(wx.EVT_TEXT, self.on_request_changed)
        layout.Add(self.doi, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.online = wx.CheckBox(self, label=tr('Allow online DOI lookup and source download for this dialog'))
        self.online.SetName(tr('Allow online DOI lookup and source download for this dialog'))
        self.online.SetValue(False)
        self.online.Bind(wx.EVT_CHECKBOX, self.on_online_changed)
        layout.Add(self.online, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=tr(
            'Only the entered DOI and, for Unpaywall, your email are sent to the selected providers.\n'
            'Private documents, notes and saved quotations are never uploaded.')), 0,
            wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        provider_row = wx.BoxSizer(wx.HORIZONTAL)
        self.providers = {}
        for identity, label in PROVIDERS:
            control = wx.CheckBox(self, label=label)
            control.SetName(tr('Query {provider}', provider=label))
            control.SetValue(identity == 'crossref')
            control.Bind(wx.EVT_CHECKBOX, self.on_request_changed)
            self.providers[identity] = control
            provider_row.Add(control, 0, wx.ALL, 4)
        layout.Add(provider_row, 0, wx.LEFT | wx.RIGHT, 4)
        layout.Add(wx.StaticText(self, label=tr('Your email for Unpaywall; used only when selected')), 0,
                   wx.LEFT | wx.RIGHT, 8)
        self.email = wx.TextCtrl(self)
        self.email.SetName(tr('Your email for Unpaywall'))
        self.email.SetMaxLength(320)
        self.email.Bind(wx.EVT_TEXT, self.on_request_changed)
        layout.Add(self.email, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.lookup_button = wx.Button(self, label=tr('&Look up DOI'))
        self.lookup_button.SetName(accessible_caption(tr('&Look up DOI')))
        self.lookup_button.Bind(wx.EVT_BUTTON, self.lookup)
        layout.Add(self.lookup_button, 0, wx.EXPAND | wx.ALL, 8)

        self.tabs = wx.Notebook(self)
        metadata_page, source_page = wx.Panel(self.tabs), wx.Panel(self.tabs)
        self.tabs.AddPage(metadata_page, tr('Metadata preview'))
        self.tabs.AddPage(source_page, tr('Download source'))
        metadata_layout = wx.BoxSizer(wx.VERTICAL)
        self.metadata_preview = wx.TextCtrl(metadata_page, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.metadata_preview.SetName(tr('Complete DOI metadata and provider provenance preview'))
        self.metadata_preview.SetMaxLength(MAX_PREVIEW_CHARACTERS)
        metadata_layout.Add(self.metadata_preview, 1, wx.EXPAND | wx.ALL, 6)
        self.save_button = wx.Button(metadata_page, label=tr('&Save bibliographic reference'))
        self.save_button.SetName(accessible_caption(tr('&Save bibliographic reference')))
        self.save_button.Bind(wx.EVT_BUTTON, self.save_reference)
        metadata_layout.Add(self.save_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        selected_label = (selected_metadata.title or tr('Untitled book')) if selected_metadata else tr('No book selected')
        selected = wx.TextCtrl(metadata_page, value=tr('Metadata update target: {title}', title=selected_label),
                               style=wx.TE_READONLY)
        selected.SetName(tr('Metadata update target'))
        metadata_layout.Add(selected, 0, wx.EXPAND | wx.ALL, 6)
        self.apply_button = wx.Button(metadata_page, label=tr('&Apply metadata to selected book…'))
        self.apply_button.SetName(accessible_caption(tr('&Apply metadata to selected book…')))
        self.apply_button.Bind(wx.EVT_BUTTON, self.apply_metadata)
        metadata_layout.Add(self.apply_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        metadata_page.SetSizer(metadata_layout)

        source_layout = wx.BoxSizer(wx.VERTICAL)
        source_layout.Add(wx.StaticText(source_page, label=tr('Provider-reported source location')), 0,
                          wx.LEFT | wx.RIGHT | wx.TOP, 6)
        self.sources = wx.Choice(source_page, choices=[])
        self.sources.SetName(tr('Provider-reported source location'))
        self.sources.Bind(wx.EVT_CHOICE, self.on_source_changed)
        source_layout.Add(self.sources, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        self.source_preview = wx.TextCtrl(source_page, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.source_preview.SetName(tr('Source URL, version, license and access claims'))
        self.source_preview.SetMaxLength(MAX_PREVIEW_CHARACTERS)
        source_layout.Add(self.source_preview, 1, wx.EXPAND | wx.ALL, 6)
        source_layout.Add(wx.StaticText(source_page, label=tr('Collection for the imported source')), 0,
                          wx.LEFT | wx.RIGHT, 6)
        self.collection = wx.Choice(source_page, choices=[
            tr('Current library; no collection'), *(name for _, name in rows)])
        self.collection.SetName(tr('Collection for the imported source'))
        self.collection.SetSelection(self.collection_ids.index(collection))
        self.collection.Bind(wx.EVT_CHOICE, self.on_destination_scope_changed)
        source_layout.Add(self.collection, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        self.rights = wx.CheckBox(source_page, label=tr('I have permission to download this selected source'))
        self.rights.SetName(tr('I have permission to download this selected source'))
        self.rights.SetValue(False)
        self.rights.Bind(wx.EVT_CHECKBOX, self.on_rights_changed)
        source_layout.Add(self.rights, 0, wx.EXPAND | wx.ALL, 6)
        self.download_button = wx.Button(source_page, label=tr('&Download selected PDF and import…'))
        self.download_button.SetName(accessible_caption(tr('&Download selected PDF and import…')))
        self.download_button.Bind(wx.EVT_BUTTON, self.download_source)
        source_layout.Add(self.download_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        source_page.SetSizer(source_layout)
        layout.Add(self.tabs, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.status = wx.TextCtrl(self, value=(
            tr('Offline. Enter a DOI and explicitly enable online access to look it up.')),
            style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(tr('DOI acquisition status'))
        self.status.SetMinSize((-1, 64))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.cancel_button = wx.Button(self, label=tr('Cancel &operation'))
        self.cancel_button.SetName(accessible_caption(tr('Cancel &operation')))
        self.cancel_button.Bind(wx.EVT_BUTTON, self.cancel_operation)
        self.close_button = wx.Button(self, wx.ID_CANCEL, tr('&Close'))
        self.close_button.SetName(accessible_caption(tr('&Close')))
        self.close_button.Bind(wx.EVT_BUTTON, self.close)
        footer.Add(self.cancel_button, 0, wx.ALL, 6)
        footer.Add(self.close_button, 0, wx.ALL, 6)
        layout.Add(footer, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetMinSize((680, 600))
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._enabled()
        self.doi.SetFocus()

    def _same_host(self):
        try:
            return (self.frame.library is self.library and _workspace(self.frame) == self.workspace
                    and getattr(self.frame, 'active', None) == self.host_scope
                    and not getattr(self.frame, '_closing', False))
        except (AttributeError, ValueError, RuntimeError):
            return False

    def _same_selected_book(self):
        if self.selected_metadata is None:
            return False
        if self.selected_panel is None:
            return True
        try:
            return (self.selected_panel.workspace == self.workspace and self.selected_panel.ready
                    and self.frame.book.GetPage(1) is self.selected_panel
                    and self.selected_panel._selection() == self.selected_selection)
        except (AttributeError, IndexError, ValueError, RuntimeError):
            return False

    def _enabled(self):
        idle = not self.pending and not self._closed and not self._presenting
        for control in (self.doi, *self.providers.values(), self.collection, self.sources):
            control.Enable(idle)
        self.email.Enable(idle and self.providers['unpaywall'].GetValue())
        # Consent can be revoked even during a network request.
        self.online.Enable(not self._closed)
        self.lookup_button.Enable(idle)
        self.save_button.Enable(idle and self.preview is not None)
        self.apply_button.Enable(idle and self.preview is not None and self.selected_metadata is not None
                                 and self._applied_token is None)
        source = self._selected_source(required=False)
        self.rights.Enable(idle and _downloadable(source))
        self.download_button.Enable(idle and _downloadable(source)
                                    and bool(self.online.GetValue()) and bool(self.rights.GetValue()))
        self.cancel_button.Enable(self.pending)
        self.close_button.Enable(not self._closed)

    def _message(self, message):
        self.status.SetValue(message)
        self.status.SetFocus()

    def _clear_preview(self):
        self.preview = None
        self.metadata_preview.SetValue('')
        self.sources.Set([])
        self.source_preview.SetValue('')
        self.rights.SetValue(False)

    def on_request_changed(self, event=None):
        self._generation += 1
        self._clear_preview()
        if self.pending:
            self.frame.cancel_event.set()
        self._enabled()

    def on_online_changed(self, event=None):
        self._online_allowed = bool(self.online.GetValue())
        if not self._online_allowed and self.pending and self._network_job:
            self.cancel_operation()
        elif not self._online_allowed:
            self.status.SetValue('Offline. Existing metadata may be saved locally; online lookup and downloads are disabled.')
        self._enabled()

    def on_destination_scope_changed(self, event=None):
        if self.pending:
            self.frame.cancel_event.set()

    def on_rights_changed(self, event=None):
        if self.pending and not self.rights.GetValue():
            self.frame.cancel_event.set()
        self._enabled()

    def _selected_source(self, *, required=True):
        index = self.sources.GetSelection()
        if self.preview is not None and 0 <= index < len(self.preview.sources):
            return self.preview.sources[index]
        if required:
            raise ValueError('Choose a source location from the completed preview.')
        return None

    def on_source_changed(self, event=None):
        self.rights.SetValue(False)
        if self.pending:
            self.frame.cancel_event.set()
        try:
            source = self._selected_source()
            _set_complete(self.source_preview, source_text(source, self._tr))
        except Exception as exc:
            self.sources.SetSelection(-1)
            self.source_preview.SetValue('')
            self._message(str(exc))
        self._enabled()

    def _available(self):
        if self._closed:
            return False
        if self.pending or self._presenting or self.frame.working or getattr(self.frame, 'busy', False):
            self._message('An operation is running. Wait or choose Cancel operation.')
            return False
        if not self._same_host():
            self._clear_preview()
            self._enabled()
            self._message('The selected library or research topic changed. Close DOI lookup and open it again.')
            return False
        return True

    def _require_preview(self):
        if self.preview is None or self.preview.workspace != self.workspace:
            raise ValueError('Look up the DOI again before using its metadata or source locations.')
        return self.preview

    def _start(self, title, operation, complete, *, network=False, mutation=False):
        if not self._available():
            return False
        self._request += 1
        request, generation = self._request, self._generation
        self.pending, self._network_job = True, network
        settled = False
        self._enabled()
        self._message(title + '…')

        def cancelled():
            return (settled or self._closed or self.frame.cancel_event.is_set() or not self._same_host()
                    or request != self._request or generation != self._generation
                    or (network and not self._online_allowed))

        def work():
            if cancelled():
                raise InterruptedError('Operation cancelled before completion.')
            value = operation(cancelled)
            if not mutation and cancelled():
                raise InterruptedError('Operation cancelled; the result was not displayed.')
            return value

        def finish(result=None, error=None):
            nonlocal settled
            if settled or self._closed or request != self._request:
                return
            if error is None and not mutation and cancelled():
                error = InterruptedError('Operation cancelled; the result was not displayed.')
            settled = True
            self._presenting = True
            self.pending = self._network_job = False
            try:
                if mutation and error is None:
                    self.changed = True
                if not self._same_host() or generation != self._generation:
                    self._clear_preview()
                    self._message('The library, topic or DOI request changed. Open DOI lookup again before another action.')
                elif error is not None:
                    self._message(f'{title} was not completed: {error}')
                else:
                    try:
                        complete(result)
                    except Exception as exc:
                        self._message(f'{title} could not be displayed: {exc}')
            finally:
                self._presenting = False
            if self._closed or request != self._request:
                return
            self._enabled()
            if self._close_when_idle:
                self._closed = True
                self.EndModal(wx.ID_CANCEL)

        try:
            self.frame.run_job(title, work, lambda value: finish(result=value),
                               lambda error: finish(error=error))
            if not settled and self.pending and not self.frame.working:
                finish(error=RuntimeError('The operation could not be started. Try again.'))
        except Exception as exc:
            if settled:
                return True
            finish(error=exc)
            return False
        return True

    def lookup(self, event=None):
        if not self._available():
            return False
        self._online_allowed = bool(self.online.GetValue())
        try:
            if not self._online_allowed:
                raise ValueError(self._tr('Enable online access explicitly before looking up a DOI.'))
            doi = self.doi.GetValue().strip()
            if not doi or len(doi) > 2100:
                raise ValueError(self._tr('Enter a DOI or DOI resolver link.'))
            providers = tuple(identity for identity, _ in PROVIDERS if self.providers[identity].GetValue())
            if not providers:
                raise ValueError(self._tr('Choose at least one metadata provider.'))
            email = self.email.GetValue().strip() if 'unpaywall' in providers else ''
            if 'unpaywall' in providers and not email:
                raise ValueError(self._tr('Enter your email to query Unpaywall, or deselect Unpaywall.'))
        except ValueError as exc:
            self._message(str(exc))
            return False
        self._clear_preview()

        generation = self._generation

        def show(preview):
            try:
                if preview.workspace != self.workspace:
                    raise ValueError(self._tr('The lookup returned a preview for another library.'))
                rendered = metadata_text(preview, self._tr)
                _set_complete(self.metadata_preview, rendered)
                self.sources.Set([f'{index}. {source.provider} — {source.format.upper()} — {source.host}'
                                  for index, source in enumerate(preview.sources, 1)])
                self.preview = preview
                if preview.sources:
                    self.sources.SetSelection(0)
                    self.on_source_changed()
                else:
                    self.source_preview.SetValue(self._tr('No source locations were reported by the selected providers.'))
                self.tabs.SetSelection(0)
                self.status.SetValue(self._tr('Complete DOI proposal loaded. Review it before saving metadata or downloading a source.'))
                self.metadata_preview.SetFocus()
                if (self._closed or not self._same_host() or generation != self._generation
                        or self.preview is not preview):
                    raise ValueError(self._tr('The DOI request changed during display. Look it up again.'))
            except Exception:
                # No action may use a preview that was not fully presented.
                self.preview = None
                try:
                    self._clear_preview()
                except Exception:
                    # Even a failing native control cannot restore the authority.
                    pass
                raise

        return self._start('Looking up DOI', lambda cancelled: self.library.lookup_doi(
            self.workspace, doi, online_allowed=True, providers=providers,
            unpaywall_email=email, cancelled=cancelled), show, network=True)

    def save_reference(self, event=None):
        if not self._available():
            return False
        try:
            preview = self._require_preview()
        except ValueError as exc:
            self._message(str(exc))
            return False

        def saved(reference):
            self._message(f'Bibliographic reference saved or reused for DOI {preview.doi}.\n'
                          f'Reference ID: {reference.id}\nNo document was downloaded.')

        return self._start('Saving bibliographic reference', lambda cancelled:
            self.library.save_doi_reference(self.workspace, preview, cancelled=cancelled),
            saved, mutation=True)

    def apply_metadata(self, event=None):
        if not self._available():
            return False
        try:
            preview = self._require_preview()
            if not self._same_selected_book():
                raise ValueError('The selected book changed. Close DOI lookup, select a book and open it again.')
            if self._applied_token is not None:
                raise ValueError('Metadata was already applied in this dialog. Close it and reopen DOI lookup to review another update.')
            current = self.selected_metadata
            proposed_title = preview.metadata.title or current.title
            message = (f'Apply DOI {preview.doi} metadata to this exact selected book?\n\n'
                       f'Current title: {_value(current.title)}\n'
                       f'Proposed title: {_value(proposed_title)}\n'
                       + ('The provider supplied no title; the current title is preserved.\n' if not preview.metadata.title else '') +
                       'Proposed authors in order: ' + (', '.join(preview.metadata.authors) or 'Not supplied; current authors are preserved') + '\n'
                       f'Language: {preview.metadata.language or "Current language is preserved"}\n'
                       f'Volume: {preview.metadata.volume or "Current volume is preserved"}\n'
                       'The current edition label is preserved.\n\n'
                       'Title and authors are shared by editions of the same work.\n'
                       'Original source bytes and previously saved quotations are preserved.')
            dialog = wx.MessageDialog(self, message, 'Apply DOI metadata',
                                      style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            try:
                approved = dialog.ShowModal() == wx.ID_YES
            finally:
                dialog.Destroy()
            if not approved:
                self.status.SetValue('Metadata update cancelled. The book was not changed.')
                self.apply_button.SetFocus()
                return False
            if not self._same_host() or not self._same_selected_book() or self.preview is not preview:
                raise ValueError('The selected book or DOI proposal changed. Review it again.')
        except Exception as exc:
            self._message(str(exc))
            return False

        def applied(result):
            self._applied_token = preview.token
            self._message('DOI metadata applied to the selected book. Original source bytes and saved quotations were preserved. '
                          'Close this dialog to refresh the catalog.')

        return self._start('Applying DOI metadata', lambda cancelled:
            self.library.apply_doi_metadata(self.workspace, current.edition_id, preview,
                                           expected_metadata=current, cancelled=cancelled),
            applied, mutation=True)

    def _choose_destination(self):
        folder = wx.DirDialog(self, 'Choose the parent folder for a new source download folder',
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            if folder.ShowModal() != wx.ID_OK:
                return None
            parent = Path(folder.GetPath())
        finally:
            folder.Destroy()
        name_dialog = wx.TextEntryDialog(self,
            'Name of a new folder inside the selected parent. Existing folders are never overwritten.',
            'New source download folder', value='doi-source-' + uuid4().hex[:8])
        try:
            if name_dialog.ShowModal() != wx.ID_OK:
                return None
            name = name_dialog.GetValue()
        finally:
            name_dialog.Destroy()
        if (not name.strip() or name in ('.', '..') or len(name) > 120 or
                any(character in name for character in '<>:"/\\|?*\x00') or
                any(ord(character) < 32 for character in name) or name.endswith(('.', ' '))):
            raise ValueError('Use a new folder name of 1 to 120 characters without path separators or trailing dots.')
        return parent / name

    def download_source(self, event=None):
        if not self._available():
            return False
        self._online_allowed = bool(self.online.GetValue())
        try:
            preview = self._require_preview()
            source = self._selected_source()
            index = self.sources.GetSelection()
            if not self._online_allowed:
                raise ValueError('Enable online access explicitly before downloading a source.')
            if not _downloadable(source):
                raise ValueError('Automatic download requires a provider-reported open-access PDF. '
                                 'This location is available for metadata review only.')
            if not self.rights.GetValue():
                raise ValueError('Review the license and confirm your permission to download this selected source.')
            selection = self.collection.GetSelection()
            if not 0 <= selection < len(self.collection_ids):
                raise ValueError('Choose the current library or an active collection for the import.')
            collection = self.collection_ids[selection]
            destination = self._choose_destination()
            if destination is None:
                self.status.SetValue('Download cancelled. No source was requested or imported.')
                self.download_button.SetFocus()
                return False
            if (not self._same_host() or self.preview is not preview or
                    self.sources.GetSelection() != index or self.collection.GetSelection() != selection or
                    not self.online.GetValue() or not self.rights.GetValue()):
                raise ValueError('The source, destination scope or consent changed. Review the download again.')
        except Exception as exc:
            self._message(str(exc))
            return False

        def acquired(result):
            self._message('\n'.join((f'Import state: {result.state}', _value(result.message),
                f'Downloaded source: {result.path}', f'Provenance receipt: {result.receipt_path}',
                f'File SHA-256: {result.sha256}', f'Reference ID: {_value(result.reference_id)}',
                f'Edition ID: {_value(result.edition_id)}',
                'Use Import Center to inspect pending or quarantined imports.')))

        return self._start('Downloading and importing selected PDF', lambda cancelled:
            self.library.acquire_doi_source(self.workspace, preview, index, destination,
                online_allowed=True, rights_confirmed=True, collection=collection, cancelled=cancelled),
            acquired, network=True, mutation=True)

    def cancel_operation(self, event=None):
        if self.pending:
            self.frame.cancel_event.set()
            self._message('Cancellation requested. Waiting for the current operation to stop.')

    def close(self, event=None):
        if self.pending:
            self._close_when_idle = True
            self.cancel_operation()
            return
        self._closed = True
        self.EndModal(wx.ID_CANCEL)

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


def show_acquisition_dialog(frame):
    """Open DOI lookup without networking and retain the existing Books scope."""
    dialog = panel = library = workspace = selection = None
    try:
        if frame.working or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
            raise ValueError('Wait for the current operation before opening DOI lookup.')
        workspace, library = _workspace(frame), frame.library
        collections = _collection_choices(library.collections(workspace))
        collection = current = None
        if frame.book is not None:
            candidate = frame.book.GetPage(1)
            if candidate.workspace == workspace and candidate.ready:
                selection = candidate._selection()
                if selection[0] in {identity for identity, _ in collections}:
                    collection = selection[0]
                if selection[2] is not None:
                    current = library.edition_metadata(workspace, selection[2])
                    panel = candidate
        if frame.library is not library or _workspace(frame) != workspace:
            raise ValueError('The selected library changed. Open DOI lookup again.')
        dialog = AcquisitionDialog(frame, workspace, collections, collection=collection,
                                   selected_metadata=current, selected_panel=panel,
                                   selected_selection=selection)
        dialog.ShowModal()
        if dialog.changed and dialog._same_host() and not frame.working and frame.book is not None:
            catalog = frame.book.GetPage(1)
            if catalog.workspace == workspace:
                catalog.refresh(selection=selection)
    except Exception as exc:
        frame.report(f'DOI lookup could not be completed: {exc}')
    finally:
        if dialog is not None:
            dialog.dispose()
            dialog.Destroy()
        if library is not None and frame.library is library and not frame.working and not getattr(frame, '_closing', False):
            try:
                if _workspace(frame) == workspace:
                    frame.status.SetFocus()
            except (AttributeError, ValueError, RuntimeError):
                pass
