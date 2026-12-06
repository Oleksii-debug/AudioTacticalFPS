"""Explicit DOI/ISBN lookup, metadata review and lawful source acquisition.

The application owns network policy, immutable preview tokens, authorization,
download validation and the existing import quarantine. This native dialog
only captures an explicit request and presents its complete result. Opening it
never makes a network request or sends private source text.
"""
from pathlib import Path
from uuid import uuid4

import wx

from .catalog_tools_dialog import _collection_choices, _workspace
from .acquisition_labels import UK
from .studio_dialog_language import dialog_translator


MAX_PREVIEW_CHARACTERS = 2_000_000
PROVIDERS = (('crossref', 'Crossref'), ('europe_pmc', 'Europe PMC'),
             ('unpaywall', 'Unpaywall'), ('openalex', 'OpenAlex'))


def _value(value, translate=None):
    t = translate or dialog_translator(None, UK)
    return str(value) if value not in (None, '') else t('Not supplied')


def _downloadable(source):
    return source is not None and source.format == 'pdf' and source.reported_open_access is True


def metadata_text(preview, *, translate=None):
    """Render provider claims separately from local source verification."""
    t = translate or dialog_translator(None, UK)
    metadata = preview.metadata
    lines = [
        t('DOI metadata proposal'),
        t('DOI: {value}', value=preview.doi),
        t('Retrieved at UTC: {value}', value=_value(preview.fetched_utc, t)),
        t('Result: {value}', value=t('cached response' if preview.cached else 'fresh lookup')),
        t('Provider metadata does not verify quotations or grant download rights.'),
        '',
    ]
    labels = (('title', 'Title'), ('year', 'Year'), ('item_type', 'Item type'),
              ('container_title', 'Journal or collection'), ('publisher', 'Publisher'),
              ('volume', 'Volume'), ('issue', 'Issue'), ('pages', 'Publication page extent'),
              ('language', 'Language'), ('source_url', 'Metadata source URL'))
    for name, label in labels:
        lines.append(f'{t(label)}: {_value(getattr(metadata, name), t)}')
    lines.append(t('Authors in provider order:'))
    lines.extend(f'{index}. {name}' for index, name in enumerate(metadata.authors, 1))
    if not metadata.authors:
        lines.append(t('Not supplied'))
    lines.extend((t('ISBN: {value}', value=', '.join(metadata.isbn) or t('Not supplied')),
                  t('Abstract: {value}', value=_value(metadata.abstract, t)), '', t('Provider provenance:')))
    for record in preview.provider_records:
        lines.extend((t('Provider: {value}', value=record.provider),
                      t('DOI: {value}', value=record.doi),
                      t('Record title: {value}', value=_value(record.title, t)),
                      t('Source URL: {value}', value=_value(record.source_url, t)),
                      t('Response SHA-256: {value}', value=_value(record.raw_sha256, t))))
        lines.extend(t('Provider warning: {value}', value=warning) for warning in record.warnings)
        lines.append('')
    lines.append(t('Source locations reported: {count}. Review the Download source tab.',
                   count=len(preview.sources)))
    lines.extend(t('Warning: {value}', value=warning) for warning in preview.warnings)
    result = '\n'.join(lines)
    if len(result) > MAX_PREVIEW_CHARACTERS:
        raise ValueError(t('The complete metadata preview is too large to display. '
                           'Look up this DOI using fewer providers.'))
    return result


def source_text(source, *, translate=None):
    t = translate or dialog_translator(None, UK)
    claim = t({True: 'Yes, according to the provider', False: 'No',
               None: 'Unknown'}[source.reported_open_access])
    result = '\n'.join((
        t('Provider: {value}', value=source.provider),
        t('Download URL: {value}', value=_value(source.url, t)),
        t('Landing page: {value}', value=_value(source.landing_url, t)),
        t('Format: {value}', value=source.format),
        t('Version or edition: {value}', value=_value(source.version, t)),
        t('License reported by the provider: {value}', value=_value(source.license, t)),
        t('Reported open access: {value}', value=claim),
        t('Host type: {value}', value=_value(source.host_type, t)),
        '', t('A URL or an open-access claim does not by itself establish permission.'),
        t('Check the source, version and license before confirming your right to download.'),
        t('Only provider-reported open-access PDFs can be downloaded here. The file and provenance receipt'),
        t('are saved in your chosen new folder, then processed by the normal import workflow.'),
        t('Imported text remains subject to the existing extraction and quotation review rules.'),
    ))
    if len(result) > MAX_PREVIEW_CHARACTERS:
        raise ValueError(t('The complete source information is too large to display.'))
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
        t = self._t = dialog_translator(frame, UK)
        super().__init__(frame, title=t('Find a source by DOI or ISBN'), size=(820, 800))
        self.frame, self.library, self.workspace = frame, frame.library, workspace
        self.host_scope = getattr(frame, 'active', None)
        self.selected_metadata, self.selected_panel = selected_metadata, selected_panel
        self.selected_selection = selected_selection
        self.preview = None
        self.isbn_previews = ()
        self._presenting = False
        self.pending = self._closed = self._close_when_idle = False
        self.changed = False
        self._request = self._generation = 0
        self._online_allowed = False
        self._network_job = False
        self._applied_token = None
        rows = _collection_choices(collections)
        self.collection_ids = [None, *(row[0] for row in rows)]
        if collection not in self.collection_ids:
            raise ValueError('The selected collection changed. Open DOI lookup again.')

        layout = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(self, label=t(
            'Look up a DOI or search deposited ISBN records in Crossref, then review a DOI proposal.\n'
            'Choose whether to save a reference, update the selected book, or download a permitted source.'))
        layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=t('DOI or DOI resolver link')), 0,
                   wx.LEFT | wx.RIGHT, 8)
        self.doi = wx.TextCtrl(self)
        self.doi.SetName(t('DOI or DOI resolver link'))
        self.doi.SetMaxLength(2100)
        self.doi.Bind(wx.EVT_TEXT, self.on_request_changed)
        layout.Add(self.doi, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.online = wx.CheckBox(self, label=t('Allow online DOI/ISBN lookup and source download for this dialog'))
        self.online.SetName(t('Allow online DOI/ISBN lookup and source download for this dialog'))
        self.online.SetValue(False)
        self.online.Bind(wx.EVT_CHECKBOX, self.on_online_changed)
        layout.Add(self.online, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=t(
            'DOI lookup sends the DOI and, for Unpaywall, your email to selected providers. ISBN search sends only the ISBN to Crossref.\n'
            'Private documents, notes and saved quotations are never uploaded.')), 0,
            wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        provider_row = wx.BoxSizer(wx.HORIZONTAL)
        self.providers = {}
        for identity, label in PROVIDERS:
            control = wx.CheckBox(self, label=label)
            control.SetName(t('Query {provider}', provider=label))
            control.SetValue(identity == 'crossref')
            control.Bind(wx.EVT_CHECKBOX, self.on_request_changed)
            self.providers[identity] = control
            provider_row.Add(control, 0, wx.ALL, 4)
        layout.Add(provider_row, 0, wx.LEFT | wx.RIGHT, 4)
        layout.Add(wx.StaticText(self, label=t('Email is used only when Unpaywall is selected.')), 0,
                   wx.LEFT | wx.RIGHT, 8)
        layout.Add(wx.StaticText(self, label=t('Your email for Unpaywall')), 0,
                   wx.LEFT | wx.RIGHT, 8)
        self.email = wx.TextCtrl(self)
        self.email.SetName(t('Your email for Unpaywall'))
        self.email.SetMaxLength(320)
        self.email.Bind(wx.EVT_TEXT, self.on_request_changed)
        layout.Add(self.email, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.lookup_button = wx.Button(self, label=t('&Look up DOI'))
        self.lookup_button.Bind(wx.EVT_BUTTON, self.lookup)
        layout.Add(self.lookup_button, 0, wx.EXPAND | wx.ALL, 8)

        layout.Add(wx.StaticText(self, label=t(
            'Crossref ISBN search returns deposited DOI records, including chapters; not every book.')),
            0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.isbn_label = wx.StaticText(self, label=t('ISBN-10 or ISBN-13 for exact Crossref lookup'))
        layout.Add(self.isbn_label, 0, wx.LEFT | wx.RIGHT, 8)
        self.isbn = wx.TextCtrl(self)
        self.isbn.SetName(t('ISBN-10 or ISBN-13 for exact Crossref lookup'))
        self.isbn.SetMaxLength(64)
        self.isbn.Bind(wx.EVT_TEXT, self.on_request_changed)
        layout.Add(self.isbn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.isbn_lookup_button = wx.Button(self, label=t('Search &ISBN in Crossref'))
        self.isbn_lookup_button.Bind(wx.EVT_BUTTON, self.lookup_isbn)
        layout.Add(self.isbn_lookup_button, 0, wx.EXPAND | wx.ALL, 8)
        self.isbn_matches_label = wx.StaticText(self, label=t(
            'Crossref ISBN matches; choose a deposited DOI to review'))
        layout.Add(self.isbn_matches_label, 0, wx.LEFT | wx.RIGHT, 8)
        self.isbn_matches = wx.Choice(self, choices=[])
        self.isbn_matches.SetName(t('Crossref ISBN matches; choose a deposited DOI to review'))
        self.isbn_matches.Bind(wx.EVT_CHOICE, self.on_isbn_selected)
        layout.Add(self.isbn_matches, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.tabs = wx.Notebook(self)
        metadata_page, source_page = wx.Panel(self.tabs), wx.Panel(self.tabs)
        self.tabs.AddPage(metadata_page, t('Metadata preview'))
        self.tabs.AddPage(source_page, t('Download source'))
        metadata_layout = wx.BoxSizer(wx.VERTICAL)
        metadata_layout.Add(wx.StaticText(metadata_page, label=t('Complete DOI metadata and provider provenance preview')), 0, wx.LEFT | wx.RIGHT, 6)
        self.metadata_preview = wx.TextCtrl(metadata_page, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.metadata_preview.SetName(t('Complete DOI metadata and provider provenance preview'))
        self.metadata_preview.SetMaxLength(MAX_PREVIEW_CHARACTERS)
        metadata_layout.Add(self.metadata_preview, 1, wx.EXPAND | wx.ALL, 6)
        self.save_button = wx.Button(metadata_page, label=t('&Save bibliographic reference'))
        self.save_button.Bind(wx.EVT_BUTTON, self.save_reference)
        metadata_layout.Add(self.save_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        selected_label = (selected_metadata.title or t('Untitled book')) if selected_metadata else t('No book selected')
        metadata_layout.Add(wx.StaticText(metadata_page, label=t('Metadata update target')), 0, wx.LEFT | wx.RIGHT, 6)
        selected = wx.TextCtrl(metadata_page, value=t('Metadata update target: ') + selected_label,
                               style=wx.TE_READONLY)
        selected.SetName(t('Metadata update target'))
        metadata_layout.Add(selected, 0, wx.EXPAND | wx.ALL, 6)
        self.apply_button = wx.Button(metadata_page, label=t('&Apply metadata to selected book…'))
        self.apply_button.Bind(wx.EVT_BUTTON, self.apply_metadata)
        metadata_layout.Add(self.apply_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        metadata_page.SetSizer(metadata_layout)

        source_layout = wx.BoxSizer(wx.VERTICAL)
        source_layout.Add(wx.StaticText(source_page, label=t('Provider-reported source location')), 0,
                          wx.LEFT | wx.RIGHT | wx.TOP, 6)
        self.sources = wx.Choice(source_page, choices=[])
        self.sources.SetName(t('Provider-reported source location'))
        self.sources.Bind(wx.EVT_CHOICE, self.on_source_changed)
        source_layout.Add(self.sources, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        source_layout.Add(wx.StaticText(source_page, label=t('Source URL, version, license and access claims')), 0, wx.LEFT | wx.RIGHT, 6)
        self.source_preview = wx.TextCtrl(source_page, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.source_preview.SetName(t('Source URL, version, license and access claims'))
        self.source_preview.SetMaxLength(MAX_PREVIEW_CHARACTERS)
        source_layout.Add(self.source_preview, 1, wx.EXPAND | wx.ALL, 6)
        source_layout.Add(wx.StaticText(source_page, label=t('Collection for the imported source')), 0,
                          wx.LEFT | wx.RIGHT, 6)
        self.collection = wx.Choice(source_page, choices=[
            t('Current library; no collection'), *(name for _, name in rows)])
        self.collection.SetName(t('Collection for the imported source'))
        self.collection.SetSelection(self.collection_ids.index(collection))
        self.collection.Bind(wx.EVT_CHOICE, self.on_destination_scope_changed)
        source_layout.Add(self.collection, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        self.rights = wx.CheckBox(source_page, label=t('I have permission to download this selected source'))
        self.rights.SetName(t('I have permission to download this selected source'))
        self.rights.SetValue(False)
        self.rights.Bind(wx.EVT_CHECKBOX, self.on_rights_changed)
        source_layout.Add(self.rights, 0, wx.EXPAND | wx.ALL, 6)
        self.download_button = wx.Button(source_page, label=t('&Download selected PDF and import…'))
        self.download_button.Bind(wx.EVT_BUTTON, self.download_source)
        source_layout.Add(self.download_button, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        source_page.SetSizer(source_layout)
        layout.Add(self.tabs, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        layout.Add(wx.StaticText(self, label=t('DOI/ISBN acquisition status')), 0, wx.LEFT | wx.RIGHT, 6)
        self.status = wx.TextCtrl(self, value=(
            t('Offline. Enter a DOI or ISBN and explicitly enable online access to look it up.')),
            style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetName(t('DOI/ISBN acquisition status'))
        self.status.SetMinSize((-1, 64))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        footer = wx.BoxSizer(wx.HORIZONTAL)
        self.cancel_button = wx.Button(self, label=t('Cancel &operation'))
        self.cancel_button.Bind(wx.EVT_BUTTON, self.cancel_operation)
        self.close_button = wx.Button(self, wx.ID_CANCEL, t('&Close'))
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
        for control in (self.doi, self.isbn, *self.providers.values(), self.collection, self.sources):
            control.Enable(idle)
        self.email.Enable(idle and self.providers['unpaywall'].GetValue())
        # Consent can be revoked even during a network request.
        self.online.Enable(not self._closed)
        self.lookup_button.Enable(idle)
        self.isbn_lookup_button.Enable(idle)
        self.isbn_matches.Enable(idle and bool(self.isbn_previews))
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
        self.status.SetValue(self._t(message))
        self.status.SetFocus()

    def _clear_preview(self, *, clear_isbn=True):
        # Revoke authority before touching controls, which can fail or dispatch events.
        self.preview = None
        if clear_isbn:
            self.isbn_previews = ()
            self.isbn_matches.Set([])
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
        allowed = bool(self.online.GetValue())
        if allowed != self._online_allowed:
            self._generation += 1
        self._online_allowed = allowed
        if not allowed:
            # Already reviewed metadata remains usable locally, but a result
            # list cannot grant a new preview after its online consent ends.
            self.isbn_previews = ()
            self.isbn_matches.Set([])
        if not self._online_allowed and self.pending and self._network_job:
            self.cancel_operation()
        elif not self._online_allowed:
            self.status.SetValue(self._t('Offline. Existing metadata may be saved locally; online lookup and downloads are disabled.'))
        self._enabled()

    def on_destination_scope_changed(self, event=None):
        self._generation += 1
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
            _set_complete(self.source_preview, source_text(source, translate=self._t))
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
        self._message(self._t(title) + '…')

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
                    self._message('The library, topic or identifier request changed. Open source lookup again before another action.')
                elif error is not None:
                    self._message(self._t('{title} was not completed: {error}', title=self._t(title), error=self._t(str(error))))
                else:
                    try:
                        complete(result)
                    except Exception as exc:
                        self._message(self._t('{title} could not be displayed: {error}', title=self._t(title), error=self._t(str(exc))))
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

    def _show_preview(self, preview, generation):
        try:
            if preview.workspace != self.workspace:
                raise ValueError('The lookup returned a preview for another library.')
            rendered = metadata_text(preview, translate=self._t)
            source = preview.sources[0] if preview.sources else None
            source_rendered = (source_text(source, translate=self._t) if source is not None else
                self._t('No source locations were reported by the selected providers.'))
            source_labels = [f'{index}. {item.provider} — {item.format.upper()} — {item.host}'
                             for index, item in enumerate(preview.sources, 1)]
            _set_complete(self.metadata_preview, rendered)
            self.sources.Set(source_labels)
            if list(self.sources.GetStrings()) != source_labels:
                raise ValueError('The complete preview could not be displayed; no action was enabled.')
            self.sources.SetSelection(0 if source is not None else -1)
            _set_complete(self.source_preview, source_rendered)
            self.rights.SetValue(False)
            self.tabs.SetSelection(0)
            self.status.SetValue(self._t('Complete DOI proposal loaded. Review it before saving metadata or downloading a source.'))
            self.metadata_preview.SetFocus()
            if self._closed or not self._same_host() or generation != self._generation:
                raise ValueError('The identifier request changed during display. Look it up again.')
            # Native setters and focus callbacks can change the projection after
            # the initial readback. Confirm the final source/consent association.
            if (list(self.sources.GetStrings()) != source_labels
                    or self.sources.GetSelection() != (0 if source is not None else -1)
                    or self.metadata_preview.GetValue().replace('\r\n', '\n') != rendered.replace('\r\n', '\n')
                    or self.source_preview.GetValue().replace('\r\n', '\n') != source_rendered.replace('\r\n', '\n')
                    or self.rights.GetValue()):
                raise ValueError('The complete preview could not be displayed; no action was enabled.')
            # Complete native presentation is required before any action receives
            # the immutable capability; reentrant actions remain blocked meanwhile.
            self.preview = preview
        except Exception:
            self.preview = None
            try:
                self._clear_preview()
            except Exception:
                pass  # A failing native control cannot restore preview authority.
            raise

    def lookup(self, event=None):
        if not self._available():
            return False
        self._online_allowed = bool(self.online.GetValue())
        try:
            if not self._online_allowed:
                raise ValueError('Enable online access explicitly before looking up a DOI.')
            doi = self.doi.GetValue().strip()
            if not doi or len(doi) > 2100:
                raise ValueError('Enter a DOI or DOI resolver link.')
            providers = tuple(identity for identity, _ in PROVIDERS if self.providers[identity].GetValue())
            if not providers:
                raise ValueError('Choose at least one metadata provider.')
            email = self.email.GetValue().strip() if 'unpaywall' in providers else ''
            if 'unpaywall' in providers and not email:
                raise ValueError('Enter your email to query Unpaywall, or deselect Unpaywall.')
        except ValueError as exc:
            self._message(str(exc))
            return False
        self._clear_preview()

        generation = self._generation

        def show(preview):
            self._show_preview(preview, generation)

        return self._start('Looking up DOI', lambda cancelled: self.library.lookup_doi(
            self.workspace, doi, online_allowed=True, providers=providers,
            unpaywall_email=email, cancelled=cancelled), show, network=True)

    def lookup_isbn(self, event=None):
        if not self._available():
            return False
        self._online_allowed = bool(self.online.GetValue())
        try:
            if not self._online_allowed:
                raise ValueError('Enable online access explicitly before looking up an ISBN.')
            from ..acquisition.models import normalize_lookup_isbn
            isbn = normalize_lookup_isbn(self.isbn.GetValue())
        except ValueError as exc:
            self._message(str(exc))
            return False
        self._clear_preview()
        generation = self._generation

        def show(result):
            try:
                if (result.isbn != isbn
                        or any(row.workspace != self.workspace for row in result.previews)):
                    raise ValueError('The ISBN lookup returned a result for another request or library.')
                rows = tuple(result.previews)
                labels = [self._t('{index}. {title} — DOI {doi}', index=index,
                    title=row.metadata.title or self._t('Title not supplied'), doi=row.doi)
                    for index, row in enumerate(rows, 1)]
                self.isbn_matches.Set(labels)
                self.isbn_matches.SetSelection(-1)
                if list(self.isbn_matches.GetStrings()) != labels or self.isbn_matches.GetSelection() != -1:
                    raise ValueError('The complete ISBN result list could not be displayed; no action was enabled.')
                message = (self._t('Returned {count} of {total} reported matches.', count=len(rows),
                                   total=result.total_results) + ' ' + self._t(result.coverage) + ' '
                           + self._t('Choose a DOI record explicitly to review; nothing has been saved.'))
                _set_complete(self.status, message)
                self.isbn_matches.Enable(bool(rows))
                (self.isbn_matches if rows else self.status).SetFocus()
                if self._closed or not self._same_host() or generation != self._generation:
                    raise ValueError('The identifier request changed during display. Look it up again.')
                self.isbn_previews = rows
            except Exception:
                self.isbn_previews = ()
                self.preview = None
                try:
                    self._clear_preview()
                except Exception:
                    pass
                raise

        return self._start('Looking up deposited Crossref ISBN',
            lambda cancelled: self.library.lookup_isbn(self.workspace, isbn,
                online_allowed=True, cancelled=cancelled), show, network=True)

    def on_isbn_selected(self, event=None):
        if not self._available():
            return False
        index = self.isbn_matches.GetSelection()
        if not 0 <= index < len(self.isbn_previews):
            return False
        selected = self.isbn_previews[index]
        self._generation += 1
        generation = self._generation
        self._presenting = True
        self._enabled()
        try:
            self._clear_preview(clear_isbn=False)
            self._show_preview(selected, generation)
        except Exception as exc:
            self._message(self._t('ISBN result could not be displayed: {error}', error=self._t(str(exc))))
            return False
        finally:
            self._presenting = False
            if not self._closed:
                self._enabled()
        return True

    def save_reference(self, event=None):
        if not self._available():
            return False
        try:
            preview = self._require_preview()
        except ValueError as exc:
            self._message(str(exc))
            return False

        def saved(reference):
            self._message(self._t('Bibliographic reference saved or reused for DOI {doi}.\n'
                                  'Reference ID: {identity}\nNo document was downloaded.',
                                  doi=preview.doi, identity=reference.id))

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
            t = self._t
            message = (t('Apply DOI {doi} metadata to this exact selected book?', doi=preview.doi) + '\n\n'
                       + t('Current title: {value}', value=_value(current.title, t)) + '\n'
                       + t('Proposed title: {value}', value=_value(proposed_title, t)) + '\n'
                       + (t('The provider supplied no title; the current title is preserved.') + '\n'
                          if not preview.metadata.title else '')
                       + t('Proposed authors in order: {value}', value=', '.join(preview.metadata.authors)
                           or t('Not supplied; current authors are preserved')) + '\n'
                       + t('Language: {value}', value=preview.metadata.language
                           or t('Current language is preserved')) + '\n'
                       + t('Volume: {value}', value=preview.metadata.volume
                           or t('Current volume is preserved')) + '\n'
                       + t('The current edition label is preserved.') + '\n\n'
                       + t('Title and authors are shared by editions of the same work.') + '\n'
                       + t('Original source bytes and previously saved quotations are preserved.'))
            dialog = wx.MessageDialog(self, message, self._t('Apply DOI metadata'),
                                      style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
            try:
                approved = dialog.ShowModal() == wx.ID_YES
            finally:
                dialog.Destroy()
            if not approved:
                self.status.SetValue(self._t('Metadata update cancelled. The book was not changed.'))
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
        folder = wx.DirDialog(self, self._t('Choose the parent folder for a new source download folder'),
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            if folder.ShowModal() != wx.ID_OK:
                return None
            parent = Path(folder.GetPath())
        finally:
            folder.Destroy()
        name_dialog = wx.TextEntryDialog(self,
            self._t('Name of a new folder inside the selected parent. Existing folders are never overwritten.'),
            self._t('New source download folder'), value='doi-source-' + uuid4().hex[:8])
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
                self.status.SetValue(self._t('Download cancelled. No source was requested or imported.'))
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
            t = self._t
            self._message('\n'.join((t('Import state: {value}', value=result.state),
                _value(result.message, t),
                t('Downloaded source: {value}', value=result.path),
                t('Provenance receipt: {value}', value=result.receipt_path),
                t('File SHA-256: {value}', value=result.sha256),
                t('Reference ID: {value}', value=_value(result.reference_id, t)),
                t('Edition ID: {value}', value=_value(result.edition_id, t)),
                t('Use Import Center to inspect pending or quarantined imports.'))))

        return self._start('Downloading and importing selected PDF', lambda cancelled:
            self.library.acquire_doi_source(self.workspace, preview, index, destination,
                online_allowed=True, rights_confirmed=True, collection=collection, cancelled=cancelled),
            acquired, network=True, mutation=True)

    def cancel_operation(self, event=None):
        if self.pending:
            self.frame.cancel_event.set()
            self._message('Cancellation requested. Waiting for the current operation to stop.')

    def close(self, event=None):
        self._generation += 1
        self.preview = None
        self.isbn_previews = ()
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
        self._generation += 1
        self.preview = None
        self.isbn_previews = ()
        self._closed = True
        if self.pending:
            self.frame.cancel_event.set()


def show_acquisition_dialog(frame):
    """Open DOI/ISBN lookup without networking and retain the existing Books scope."""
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
        t = dialog_translator(frame, UK)
        frame.report(t('DOI lookup could not be completed: {error}', error=t(str(exc))))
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
