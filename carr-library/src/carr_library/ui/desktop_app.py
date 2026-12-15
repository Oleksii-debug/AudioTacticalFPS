"""Native desktop host for the persistent application services.

The existing scoped panels and wx data-view grid supply the main workflows.
Long operations run outside the UI thread; focus returns to readable status.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import threading

import wx

from ..application import LibraryApp
from ..extract.document_formats import file_dialog_wildcard, supported_formats_text
from ..catalog.read_views import active_collections
from ..citations.anchors import format_citation
from ..research.export_file import (write_export, write_binary_export, export_completion,
                                    validate_export_path_syntax)
from .export_destination import approve_export_destination
from ..reader.source_file import prepare_source_file, launch_source_file
from .source_launch import call_on_ui
from ..research.saved_topic_query import SavedTopicQueries
from ..research.topic_tree import TopicTree
from ..reader.context import open_context
from .workspace_shell import WorkspaceFrame
from .scope_bindings import ScopeServices, scope_labels
from .paged_search_panel import PagedSearchPanel
from .page_context_dialog import show_page_context
from .search_model import Hit
from .catalog_metadata_dialog import edit_selected_book
from .catalog_tools_dialog import show_catalog_tools
from .desktop_evidence_panel import DesktopEvidencePanel
from .research_actions import install_research_actions
from .source_review import install_source_review_actions
from .academic_actions import install_academic_actions
from .notebook_search import search_saved_research
from .academic_tools import install_academic_actions as install_academic_comparison_actions
from .reading_desk import install_reading_desk_actions
from .catalog_insights_actions import install_catalog_insights_actions
from .ebook_actions import install_ebook_actions
from .media_overlay_dialog import install_media_overlay_actions
from .federated_search import install_federated_search_actions
from .query_manager import install_query_manager_actions
from .audio_studio import install_audio_studio_actions
from .book_batch_dialog import install_book_batch_actions
from .recording_dialog import install_recording_actions
from .api_connections import install_api_connection_actions
from .acquisition_dialog import show_acquisition_dialog
from .assistant_dialog import install_assistant_actions
from .portable_sync import install_portable_sync_actions
from .incremental_backup_dialog import install_incremental_backup
from .backup_merge_dialog import install_backup_merge
from .language_matrix import install_language_actions
from .translation_dialog import install_translation_actions
from .document_conversion import install_conversion_actions
from .media_conversion import install_media_actions
from .media_metadata import install_media_metadata_actions
from .transcription_dialog import install_transcription_actions
from .engine_settings import install_engine_settings_actions
from .operations_dialog import install_operations_actions
from .reading_import import install_reading_import_actions
from .trust_status import install_trust_actions


def text_dialog(parent, title, label, value='', *, multiline=False):
    dialog = wx.TextEntryDialog(parent, label, title, value,
        style=wx.OK | wx.CANCEL | (wx.TE_MULTILINE if multiline else 0))
    try:
        from .research_actions import localize_dialog_buttons
        localize_dialog_buttons(dialog, parent, wx)
        return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def show_text(parent, title, text):
    dialog = wx.Dialog(parent, title=title, size=(800, 600))
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        # A visible preceding label supplies the native Windows EDIT Name.
        # SetName alone is not exposed by every UIA/MSAA text provider.
        layout.Add(wx.StaticText(dialog, label=title), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        # Standard Windows EDIT accessibility values stop at 4096 UTF-16 units.
        # A long report must remain a single readable document, not a truncated preview.
        style = wx.TE_READONLY | wx.TE_MULTILINE
        if wx.Platform == '__WXMSW__' and len(text.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le', errors='surrogatepass')) // 2 > 4096:
            style |= wx.TE_RICH2
        reader = wx.TextCtrl(dialog, value=text, style=style)
        reader.SetName(title)
        layout.Add(reader, 1, wx.EXPAND | wx.ALL, 8)
        from .research_actions import close_dialog_button
        back = close_dialog_button(parent, dialog, wx)
        layout.Add(back, 0, wx.ALL, 8)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        reader.SetInsertionPoint(0)
        reader.SetFocus()
        dialog.ShowModal()
    finally:
        dialog.Destroy()


def format_topic_results(rows, *, tr=None):
    """Readable source slices and notes, without changing source text."""
    if tr is None:
        tr = lambda message, **values: message.format(**values) if values else message
    sections = []
    for number, hit in enumerate(rows,1):
        evidence = hit.evidence
        parts = [tr('Result {number}. Match in research note.' if hit.matched_field == 'note'
                    else 'Result {number}. Match in quotation.', number=number)]
        for anchor in evidence.anchors:
            parts.extend([tr('Source: {citation}', citation=format_citation(anchor)),
                          tr('Exact quotation:'), anchor.quote])
        parts.extend([tr('Research note:'), evidence.note or tr('(No note)')])
        sections.append('\n\n'.join(parts))
    return '\n\n'.join(sections) if sections else tr('No matching saved evidence.')


class DesktopSearchPanel(PagedSearchPanel):
    MODES = ('phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced')

    def __init__(self, parent, frame, services):
        from carr_library.ui.search_labels import search_accessible_name

        self.frame = frame
        self.bound_library = frame.library
        self.bound_workspace,self.bound_topic = services.workspace,services.topic
        self.results = {}
        self._selected_edition = None
        super().__init__(parent, services.search, services.load_context,
                         verified_copy=services.verified_copy)
        caption = self._caption
        self.retrieval.SetItems([caption(label) for label in ['Exact phrase', 'Whole word', 'All words on one page',
                                 'Thematic (local keywords)', 'Semantic (local model)',
                                 'Advanced (AND, OR, NOT, NEAR)']])
        self.retrieval.SetSelection(0)
        # Source presentation is independent from retrieval. These offsets also
        # identify the quotation used by copying, saved evidence and More.
        self.filters = {}
        form = wx.FlexGridSizer(cols=2, hgap=8, vgap=4)
        form.AddGrowableCol(1)
        scope_labels = []
        self.collection_ids = [None]
        collection_label = wx.StaticText(self, label=caption('Search collection'))
        form.Add(collection_label)
        self.collection = wx.Choice(self, choices=[caption('All books in this library')])
        for identity, name in frame.library.collections(services.workspace):
            self.collection_ids.append(identity)
            self.collection.Append(caption('Collection: {name}', name=name))
        self.collection.SetSelection(0)
        self.collection.SetName(caption('Search collection'))
        form.Add(self.collection, 0, wx.EXPAND)
        scope_labels.append((collection_label, self.collection))
        for key, label in [('author', 'Author contains'), ('title', 'Title contains'),
                           ('language', 'Language code'), ('edition', 'Edition')]:
            static_label = wx.StaticText(self, label=caption(label))
            form.Add(static_label)
            control = wx.TextCtrl(self)
            control.SetName(caption(label))
            self.filters[key] = control
            form.Add(control, 0, wx.EXPAND)
            scope_labels.append((static_label, control))
        edition_label = wx.StaticText(self, label=caption('Selected edition for search'))
        form.Add(edition_label)
        self.edition_scope = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.edition_scope.SetName(caption('Selected edition for search'))
        self.edition_scope.SetMinSize((-1, 62))
        form.Add(self.edition_scope, 0, wx.EXPAND)
        scope_labels.append((edition_label, self.edition_scope))
        edition_filter_label = wx.StaticText(self, label=caption('Edition search filter'))
        form.Add(edition_filter_label)
        self.clear_edition = wx.Button(self, label=caption('Clear selected edition'))
        self.clear_edition.SetName(caption('Clear selected edition'))
        self.clear_edition.Bind(wx.EVT_BUTTON, self.clear_selected_edition)
        form.Add(self.clear_edition, 0, wx.EXPAND)
        scope_labels.append((edition_filter_label, self.clear_edition))
        self._update_edition_scope()
        self.GetSizer().Insert(0, form, 0, wx.EXPAND | wx.ALL, 4)
        self.collection.MoveBeforeInTabOrder(self.query)
        previous = self.collection
        for control in self.filters.values():
            control.MoveAfterInTabOrder(previous)
            previous = control
        self.edition_scope.MoveAfterInTabOrder(previous)
        self.clear_edition.MoveAfterInTabOrder(self.edition_scope)
        self.query.MoveAfterInTabOrder(self.clear_edition)
        # Alt+A belongs to the top-level Academic menu. The query builder
        # remains in Tab order and has the existing Ctrl+Alt+Q menu shortcut.
        self.advanced_builder = wx.Button(self, label=caption('Build advanced query'))
        self.advanced_builder.SetName(search_accessible_name(caption('Build advanced query')))
        self.advanced_builder.Bind(wx.EVT_BUTTON, self.on_build_query)
        self.GetSizer().Insert(3, self.advanced_builder, 0, wx.ALL, 4)
        self.advanced_builder.MoveAfterInTabOrder(self.query)
        self.retrieval.MoveAfterInTabOrder(self.advanced_builder)
        # MSAA follows native sibling order. Keep the associated labels next
        # to fields after the deliberate keyboard-order moves above. Labels
        # are not focusable, so this preserves the existing control sequence.
        for static_label, control in (*scope_labels,
                (self.field_labels['Search words or phrase'], self.query),
                (self.field_labels['Search mode'], self.retrieval),
                (self.field_labels['Result mode'], self.result_mode),
                (self.field_labels['Selected result details'], self.details),
                (self.field_labels['Search status'], self.status)):
            static_label.MoveBeforeInTabOrder(control)
        # Alt+T belongs to the top-level Tools menu, not a child button.
        # Saving remains available through the same named, focusable action.
        save = wx.Button(self, label=caption('Save selected quotation to topic'))
        save.SetName(search_accessible_name(caption('Save selected quotation to topic')))
        save.Bind(wx.EVT_BUTTON, self.save_selected)
        self.GetSizer().Add(save, 0, wx.ALL, 4)
        review = wx.Button(self,label=caption('Record independent review of selected PDF page'))
        review.SetName(caption('Record independent review of selected PDF page'))
        review.Bind(wx.EVT_BUTTON, self.review_selected)
        self.GetSizer().Add(review,0,wx.ALL,4)
        original = wx.Button(self, label=caption('Open &original source file'))
        original.SetName(search_accessible_name(caption('Open &original source file')))
        original.Bind(wx.EVT_BUTTON, self.open_original)
        self.GetSizer().Add(original, 0, wx.ALL, 4)
        pages = wx.BoxSizer(wx.HORIZONTAL)
        self.previous_search_page = wx.Button(self, label=caption('Previous search page'))
        self.next_search_page = wx.Button(self, label=caption('Next search page'))
        for control, direction in ((self.previous_search_page, 'previous'), (self.next_search_page, 'next')):
            control.SetName(control.GetLabel())
            control.Disable()
            control.Bind(wx.EVT_BUTTON, lambda event, direction=direction: self.on_search(event, direction=direction))
            pages.Add(control, 0, wx.ALL, 4)
        self.GetSizer().Add(pages, 0, wx.ALL, 4)
        for control in (self.retrieval, self.result_mode, self.collection):
            control.Bind(wx.EVT_CHOICE, self.on_options_changed)
        for control in (self.query, *self.filters.values()):
            control.Bind(wx.EVT_TEXT, self.on_options_changed)

    def set_workspace(self, workspace):
        if self.model.workspace != workspace:
            self._selected_edition = None
            self.results.clear()
            self._navigation().reset()
            self._paging_controls()
        super().set_workspace(workspace)
        if hasattr(self, 'edition_scope'):
            self._update_edition_scope()

    def _update_edition_scope(self):
        from carr_library.ui.edition_search import edition_search_summary
        from carr_library.ui.literal_static_text import set_literal_static_text
        from carr_library.ui.accessible_edit_name import set_accessible_edit_name

        selected = self._selected_edition
        self.edition_scope.ChangeValue(edition_search_summary(selected, self._caption))
        self.edition_scope.SetInsertionPoint(0)
        self.clear_edition.Enable(selected is not None)
        caption = (self._caption('Search words or phrase in selected edition: {title}',
                                 title=selected.title or self._caption('Not specified'))
                   if selected is not None else self._caption('Search words or phrase'))
        set_literal_static_text(self.field_labels['Search words or phrase'], caption)
        set_accessible_edit_name(self.query, caption)

    def set_selected_edition(self, edition):
        if (self.model.workspace != self.bound_workspace or
                self.frame.library is not self.bound_library):
            raise ValueError(self._caption('The library changed. Open its Search section again.'))
        self._selected_edition = edition
        self.on_options_changed()
        self._update_edition_scope()
        self.status.ChangeValue(self._caption(
            'Search is limited to the selected edition. Other filters still apply. Enter a query and press Enter.'))
        self.query.SetFocus()

    def clear_selected_edition(self, event=None):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        self._selected_edition = None
        self.on_options_changed()
        self._update_edition_scope()
        self.status.ChangeValue(self._caption('Selected edition cleared. Other search filters are unchanged.'))
        self.query.SetFocus()

    def on_build_query(self, event=None):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        workspace = self.model.workspace
        if not workspace or workspace != self.bound_workspace:
            self.status.ChangeValue(self._caption('Open a library before building a search query.'))
            self.query.SetFocus()
            return
        from carr_library.ui.advanced_search import show_query_builder
        query = show_query_builder(self, current_query=self.query.GetValue())
        if query is None:
            self.query.SetFocus()
            return
        if self.model.workspace != workspace or self.frame.library is not self.bound_library:
            self.frame.report(self._caption('The library changed. Open its Search section again.'))
            return
        self.retrieval.SetSelection(self.MODES.index('advanced'))
        self.query.ChangeValue(query)
        self.on_options_changed()
        self.status.ChangeValue(self._caption('Advanced query ready. Press Enter in the query field to search the selected library.'))
        self.query.SetFocus()

    def on_options_changed(self, event=None):
        """Discard old results when query, filters or presentation change."""
        self._navigation().reset()
        self._paging_controls()
        self._context_epoch += 1
        self.model.clear()
        self.results.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        self.status.ChangeValue(self._caption('Search options changed. Choose Search to load matching source excerpts.'))
        if event is not None:
            event.Skip()

    def refresh_collections(self):
        self._navigation().reset()
        self._paging_controls()
        index = self.collection.GetSelection()
        selected = self.collection_ids[index] if 0 <= index < len(self.collection_ids) else None
        pairs = tuple(self.frame.library.collections(self.model.workspace))
        self.collection_ids = [None] + [identity for identity, name in pairs]
        self.collection.SetItems([self._caption('All books in this library')] +
                                 [self._caption('Collection: {name}', name=name) for identity, name in pairs])
        self.collection.SetSelection(self.collection_ids.index(selected) if selected in self.collection_ids else 0)
        self._context_epoch += 1
        self.model.clear()
        self.results.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        self.status.ChangeValue(self._caption('Collections refreshed. Search again using the current selection.' if selected in self.collection_ids else
                                'The selected collection is no longer available. Choose a collection and search again.'))

    def _navigation(self):
        from carr_library.ui.search_paging import SearchNavigation
        if not hasattr(self, '_search_navigation'):
            self._search_navigation = SearchNavigation()
        return self._search_navigation

    def _paging_controls(self, *, busy=False):
        nav = self._navigation()
        for name, enabled in (('previous_search_page', bool(nav.history)),
                              ('next_search_page', nav.next_cursor is not None)):
            control = getattr(self, name, None)
            if control is not None:
                control.Enable(enabled and not busy)

    def on_search(self, event, *, direction='first'):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        workspace = self.model.workspace
        query = self.query.GetValue().strip()
        if not workspace or workspace != self.bound_workspace or not query:
            self.status.ChangeValue(self._caption('Select a library and enter a query.'))
            self.query.SetFocus()
            return
        retrieval = self.retrieval.GetSelection()
        if not 0 <= retrieval < len(self.MODES):
            self.status.ChangeValue(self._caption('Choose a search mode first.'))
            self.retrieval.SetFocus()
            return
        mode = self.MODES[retrieval]
        if mode == 'advanced':
            from carr_library.search.advanced import compile_query
            try:
                compile_query(query)
            except ValueError as exc:
                self.status.ChangeValue(self._caption('Invalid advanced query: {error}', error=exc))
                self.status.SetInsertionPoint(0)
                self.status.SetFocus()
                return
        presentation = self.result_mode.GetSelection()
        if not 0 <= presentation < 2:
            self.status.ChangeValue(self._caption('Choose Short quotations or Thematic excerpts first.'))
            self.result_mode.SetFocus()
            return
        result_mode = ('short', 'thematic')[presentation]
        options = {key: control.GetValue().strip() or None for key, control in self.filters.items()}
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            self.status.ChangeValue(self._caption('Choose a search collection first.'))
            self.collection.SetFocus()
            return
        options['collection'] = self.collection_ids[index]
        selected_edition = getattr(self, '_selected_edition', None)
        if selected_edition is not None:
            options['edition_id'] = selected_edition.edition_id
        navigation = self._navigation()
        try:
            continuation = navigation.target(direction)
        except ValueError as exc:
            self.status.ChangeValue(str(exc))
            self.status.SetFocus()
            return
        self._context_epoch += 1
        epoch = self._context_epoch
        self.model.clear()
        self.results.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        notes = []
        self._paging_controls(busy=True)

        def done(page):
            if (self._context_epoch != epoch or self.model.workspace != workspace
                    or self.frame.library is not self.bound_library):
                return
            navigation.accept(direction, continuation, page.next_cursor)
            self._paging_controls()
            rows = page.results
            self.results = {r.ref: r for r in rows}
            self.model.replace(workspace, (Hit(r.workspace, r.ref, r.revision, r.title,
                r.author, r.edition, r.page, r.quote, r.citation, r.verified, r.reason) for r in rows))
            self.grid.refresh()
            info = self._caption('Search page {number}: {count} results. '
                    'Inspected {segments} source segments; '
                    'the catalog scope contains {editions} editions. ', number=navigation.number,
                    count=len(rows), segments=page.scanned_segments, editions=page.scope_editions)
            info += self._caption('More sources may remain; choose Next search page.' if page.next_cursor is not None
                     else 'The selected source search is complete.')
            if rows:
                info += self._caption(' Short source quotations.' if result_mode == 'short' else
                         ' Expanded source excerpts from the matching page or text segment.')
                info += ' ' + page.ordering
            if notes:
                info += ' ' + ' '.join(dict.fromkeys(notes))
            if mode == 'advanced':
                info += self._caption(' Conditions are checked on one page or text segment at a time. '
                         'A short excerpt may show only part of the matching text; More opens that source page.')
            if any(not r.verified for r in rows):
                info += self._caption(' Some extracted texts need independent review before quotation or export.')
            self.status.ChangeValue(info)
            if rows:
                self.grid.select_rows([0])
                self.grid.focus_row(0)
                self._refresh_details()
            else:
                self.status.SetFocus()

        def failed(exc):
            if (self._context_epoch == epoch and self.model.workspace == workspace
                    and self.frame.library is self.bound_library):
                self._paging_controls()
                self.status.ChangeValue(self._caption('Search page failed: {error}', error=exc))
                self.status.SetFocus()

        self.frame.run_job(self._caption('Searching the selected library'), lambda: self.bound_library.search_page(
            workspace, query, mode=mode, result_mode=result_mode, cancelled=self.frame.cancel_event.is_set,
            authorized_topic=self.bound_topic, on_status=notes.append, cursor=continuation, **options), done,
            failed=failed)

    def on_more(self, event):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        try:
            selected = self.selected()
            if selected.workspace != self.bound_workspace or selected.workspace != self.model.workspace:
                raise ValueError('Select one result in the active library.')
            result = self.results.get(selected.ref)
            unverified = result is not None and not result.verified
            epoch = self._context_epoch
            identity = selected.workspace,selected.ref,selected.revision

            def current_selection():
                try:
                    if (self._context_epoch == epoch and self.model.workspace == selected.workspace and
                            self.selected() == selected):
                        return identity
                except Exception:
                    pass
                return None

            def load():
                if self.frame.cancel_event.is_set():
                    raise TimeoutError('Context cancelled.')
                value = (self.frame.library.preview(*identity,authorized_topic=self.bound_topic)
                         if unverified else self._load_context(*identity))
                if self.frame.cancel_event.is_set():
                    raise TimeoutError('Context cancelled.')
                return value

            def done(value):
                if current_selection() != identity or self.frame.cancel_event.is_set():
                    return
                if unverified:
                    show_text(self,self._caption('Extracted source text — review required'),value)
                else:
                    show_page_context(self,identity,current_selection,self._load_context,
                                      initial_context=value,run_job=self.frame.run_job)
                if current_selection() == identity:
                    self.grid.control.SetFocus()
                    self._refresh_details()

            self.frame.run_job(self._caption('Loading original source context'),load,done)
        except Exception as exc:
            self.status.ChangeValue(str(exc))
            self.status.SetFocus()

    def copy(self,field):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        try:
            hit = self.selected()
            if field not in ('quote','citation') or hit.workspace != self.bound_workspace or hit.workspace != self.model.workspace:
                raise ValueError('Select one result in the active library.')
            epoch = self._context_epoch

            def verify():
                if self.frame.cancel_event.is_set():
                    raise TimeoutError('Copy cancelled. Nothing copied.')
                value = self.verified_copy_service(hit.workspace,hit.ref,hit.revision,field)
                if self.frame.cancel_event.is_set():
                    raise TimeoutError('Copy cancelled. Nothing copied.')
                return value

            def done(value):
                if self._context_epoch != epoch or self.model.workspace != hit.workspace:
                    return
                if self.frame.cancel_event.is_set():
                    self.status.ChangeValue(self._caption('Copy cancelled. Nothing copied.'))
                    self.status.SetFocus()
                    return
                try:
                    if self.selected() != hit or not isinstance(value,str) or not value or value != getattr(hit,field):
                        raise ValueError('Verified source or selection changed. Nothing copied.')
                    if not wx.TheClipboard.Open():
                        raise RuntimeError('Clipboard is busy. Nothing copied.')
                    try:
                        if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                            raise RuntimeError('Clipboard rejected data. Nothing copied.')
                        persisted = wx.TheClipboard.Flush()
                    finally:
                        wx.TheClipboard.Close()
                    self.status.ChangeValue(self._caption('Copied ' + field if persisted else
                        'Copied ' + field + '; paste before closing because availability after exit is not confirmed.'))
                except Exception as exc:
                    self.status.ChangeValue(self._caption('Copy failed: {error}', error=exc))
                self.status.SetFocus()

            self.frame.run_job(self._caption('Verifying quotation for copy'),verify,done)
        except Exception as exc:
            self.status.ChangeValue(self._caption('Nothing copied: {error}', error=exc))
            self.status.SetFocus()

    def open_original(self, event):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        try:
            hit = self.selected()
            library = self.bound_library
            topic = self.bound_topic
            active = (self.bound_workspace, topic)
            if (self.frame.library is not library or self.frame.active != active or
                    hit.workspace != self.bound_workspace or hit.workspace != self.model.workspace):
                raise ValueError('Select one result in the active library and research topic.')
            selection = (hit.workspace, hit.ref, hit.revision)
            epoch = self._context_epoch
            cancelled = self.frame.cancel_event.is_set
        except Exception as exc:
            self.status.ChangeValue(self._caption('Original not opened: {error}', error=exc))
            self.status.SetFocus()
            return

        def check_context():
            if cancelled():
                raise InterruptedError('Opening the original was cancelled.')
            if self.frame.library is not library or self.bound_library is not library:
                raise ValueError('The library folder changed. Select the source again.')
            if (self.frame.active != active or self.bound_workspace != selection[0] or
                    self.bound_topic != topic):
                raise ValueError('The library or research topic changed. Select the source again.')
            if self._context_epoch != epoch or self.model.workspace != selection[0]:
                raise ValueError('The selection changed. Select the source again.')

        def check_selection():
            check_context()
            current = self.selected()
            if (current.workspace, current.ref, current.revision) != selection:
                raise ValueError('The selection changed. Select the source again.')

        def prepare():
            # File copying and complete original/view verification stay on the
            # existing worker. Only the final checked native opener is queued
            # onto wx; its worker keeps both exact readers alive until it returns.
            check_context()
            source = prepare_source_file(library, *selection, authorized_topic=topic,
                                         cancelled=cancelled)
            if (source.identity.workspace, source.ref, source.identity.revision) != selection:
                raise ValueError('The prepared source changed. Select the source again.')
            launch_source_file(library, source, launch, authorized_topic=topic,
                cancelled=cancelled, native_dispatch=lambda action: call_on_ui(
                    wx.CallAfter, action, cancelled=cancelled))
            return source

        def launch(path):
            # Source validation may take time. Check scope again immediately
            # before handing any path to the user's external viewer.
            check_selection()
            return wx.LaunchDefaultApplication(path)

        def ready(source):
            # The native action already returned successfully. A later Stop
            # cannot turn that acknowledgement into "not opened".
            if (getattr(self.frame, '_closing', False)
                    or self.frame.library is not library or self.bound_library is not library
                    or self.frame.active != active or self._context_epoch != epoch):
                return
            self.status.ChangeValue(self._caption('Opened a viewing copy of {title}. '
                'Source location: {location}. '
                'Use the external viewer to navigate to this location. '
                'The retained original is unchanged.', title=source.title, location=source.locator.display()))
            self.status.SetFocus()

        def failed(error):
            if getattr(self.frame, '_closing', False):
                return
            self.status.ChangeValue(self._caption('Original not opened: {error}', error=error))
            self.status.SetFocus()

        self.frame.run_job(self._caption('Preparing and verifying original source file'), prepare, ready, failed=failed)

    def save_selected(self, event):
        if self.frame.working:
            self.frame.report(self._caption('An operation is already running. Wait or choose Cancel current operation.'))
            return
        try:
            hit = self.selected()
            if hit.workspace != self.bound_workspace or hit.workspace != self.model.workspace:
                raise ValueError('Select one result in the active library.')
            topics = tuple(self.frame.library.topics(hit.workspace))
            if not topics:
                self.status.ChangeValue(self._caption('Create a research topic in Topics and Sections first.'))
                self.status.SetFocus()
                return
            selected_topic = self.frame.active[1] if self.frame.active else None
            if selected_topic is None:
                labels = scope_labels(((hit.workspace, t.id, t.name) for t in topics), translate=self._caption)
                dialog = wx.SingleChoiceDialog(self, self._caption('Choose the research topic for this quotation.'),
                                              self._caption('Save quotation'), labels)
                try:
                    dialog.SetName(self._caption('Save quotation'))
                    if dialog.ShowModal() != wx.ID_OK:
                        return
                    index = dialog.GetSelection()
                    if type(index) is not int or not 0 <= index < len(topics):
                        raise ValueError(self._caption('Choose the research topic for this quotation.'))
                    selected_topic = topics[index].id
                finally:
                    dialog.Destroy()
            epoch = self._context_epoch

            def save():
                if self.frame.cancel_event.is_set():
                    raise TimeoutError('Saving quotation cancelled.')
                return self.frame.library.save_hit(hit.workspace,selected_topic,hit.ref,hit.revision,
                    authorized_topic=self.bound_topic,cancelled=self.frame.cancel_event.is_set)

            def done(evidence_id):
                if self._context_epoch != epoch or self.model.workspace != hit.workspace:
                    return
                if self.frame.evidence is not None and not self.frame._dirty():
                    self.frame.evidence.refresh(evidence_id=evidence_id)
                self.status.ChangeValue(self._caption('Quotation saved. Open its topic to add research notes.'))
                self.status.SetFocus()

            self.frame.run_job(self._caption('Saving verified quotation'),save,done)
        except Exception as exc:
            self.status.ChangeValue(self._caption('Quotation not saved: {error}', error=exc))
            self.status.SetFocus()

    def review_selected(self,event):
        self.frame.source_review_actions.review(event)


class DesktopFrame(WorkspaceFrame):
    def __init__(self, library, remember_data_dir=None, *, trust_controller=None,
                 ui_language='en', remember_ui_language=None):
        if trust_controller is not None:
            from ..security.controller import TrustController
            if not isinstance(trust_controller, TrustController):
                raise TypeError('Use the explicit trusted-client controller for this installation.')
        self.trust_controller = trust_controller
        self.library = library
        self.remember_data_dir = remember_data_dir
        self.remember_ui_language = remember_ui_language
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='library')
        self.cancel_event = threading.Event()
        self.working = False
        self._closing = False
        super().__init__(None, library.list_scopes, self._bind)
        self.SetMinSize((760, 650))
        self._menus()
        from .operation_progress import install_operation_progress
        install_operation_progress(self)
        from .productivity import install_productivity_actions
        keyboard = install_productivity_actions(self)
        from .menu_localization import capture_menu_labels
        self._canonical_menu_labels = capture_menu_labels(self.menu_bar)
        self.set_interface_language(ui_language)
        if self.scopes:
            self.choice.SetSelection(0)
            self.open_selected()
        else:
            self.status.SetValue('Вітаємо! Щоб почати, виберіть «Бібліотека», потім «Нова бібліотека». '
                                 'Ваші книжки залишаються на цьому комп’ютері.' if ui_language == 'uk' else
                                 'Welcome. Choose Library, New library to begin. All books stay on this computer.')
        startup_notices = tuple(filter(None, (getattr(library, 'semantic_notice', None),
                                              keyboard.load_notice)))
        if startup_notices:
            self.report('\n'.join(startup_notices))

    def set_interface_language(self, language):
        from .menu_localization import UI_LANGUAGES, apply_menu_language, refresh_menu_labels
        if language not in UI_LANGUAGES:
            raise ValueError('Choose English or Ukrainian for the desktop interface.')
        labels = refresh_menu_labels(self.menu_bar, self._canonical_menu_labels)
        apply_menu_language(self.menu_bar, self.keyboard_commands, labels, language)
        self._canonical_menu_labels = labels
        self.ui_language = language
        self.apply_workspace_language()
        self.SetTitle('Резонанс' if language == 'uk' else 'Resonance')
        label = 'Скасувати поточну операцію' if language == 'uk' else 'Cancel current operation'
        self.cancel_button.SetLabel(label)
        self.cancel_button.SetName(label)

    def choose_interface_language(self, event=None):
        from .menu_localization import UI_LANGUAGES
        from .research_actions import localize_dialog_buttons
        from .studio_dialog_language import dialog_translator
        tr = dialog_translator(self, {
            'Choose English or Ukrainian.': 'Виберіть англійську або українську мову.',
            'Interface language': 'Мова інтерфейсу',
            'Choose one item from the list.': 'Виберіть один елемент зі списку.',
            'Could not save the interface language.': 'Не вдалося зберегти мову інтерфейсу.',
        })
        dialog = wx.SingleChoiceDialog(self, tr('Choose English or Ukrainian.'),
                                       tr('Interface language'), ('English', 'Українська'))
        try:
            dialog.SetName(tr('Interface language'))
            localize_dialog_buttons(dialog, self, wx)
            dialog.SetSelection(UI_LANGUAGES.index(self.ui_language))
            if dialog.ShowModal() != wx.ID_OK:
                return
            selection = dialog.GetSelection()
        finally:
            dialog.Destroy()
        if type(selection) is not int or not 0 <= selection < len(UI_LANGUAGES):
            self.report(tr('Choose one item from the list.'))
            return
        language = UI_LANGUAGES[selection]
        remember = getattr(self, 'remember_ui_language', None)
        observed_write_error = False
        if remember is not None:
            try:
                observed_write_error = remember(language) is True
            except (OSError, ValueError, RuntimeError) as exc:
                self.report(tr('Could not save the interface language.') + ' ' + str(exc))
                return
        self.set_interface_language(language)
        if observed_write_error:
            self.report('Вибрану мову підтверджено у налаштуваннях, але під час запису сталася помилка. '
                        'Перевірте її після перезапуску.' if self.ui_language == 'uk' else
                        'The selected language is present in settings, but saving reported an error. '
                        'Verify it after restarting.')
        elif remember is not None:
            self.report('Українську мову інтерфейсу збережено для наступних запусків.'
                        if self.ui_language == 'uk' else
                        'English interface language is saved for future launches.')
        else:
            self.report('Українські меню активні для цього сеансу.' if self.ui_language == 'uk' else
                        'English menus are active for this session.')

    def ocr_language_models(self, event):
        if self.working:
            from .progress_labels import caption
            self.report(caption(getattr(self, 'ui_language', 'en'), 'Wait for the current operation or cancel it before changing OCR models.'))
            return
        from .ocr_model_manager import show_ocr_model_manager
        show_ocr_model_manager(self)

    def _menus(self):
        self.menu_bar = wx.MenuBar()
        menus = [('&Library', [('New library\tCtrl+N', self.new_library),
            ('Open existing library folder',self.open_library_folder),
            ('Rename or describe library', self.rename_library), ('Archive library', self.archive_library),
            ('Restore archived library', self.unarchive_library),
            ('Import books\tCtrl+I', self.import_books),
            ('Import Center: files, folders and queues', self.import_center),
            ('OCR language models: Fast and Best...', self.ocr_language_models),
            ('Resume interrupted import',self.resume_import),
            ('Review pending imported page',self.review_pending_import),
            ('Add original text\tCtrl+Shift+N', self.add_text),
            ('Edit selected book metadata\tCtrl+Shift+M',self.edit_metadata),
            ('Library tools\tCtrl+Shift+L', lambda e: show_catalog_tools(self)),
            ('Back up all libraries', self.backup), ('Restore backup to a new folder', self.restore_backup),
            ('Exit\tAlt+F4', lambda e: self.Close())]),
            ('&Research', [('Export active topic\tCtrl+E', self.export_topic),
                ('Search saved research\tCtrl+Shift+F', lambda event: search_saved_research(self, event)),
                ('Search selected edition', self.search_selected_edition),
                ('Build advanced query\tCtrl+Alt+Q', self.build_advanced_query),
                ('Edit selected evidence tags',self.edit_tags),
                ('Save a topic search', self.save_query), ('Run a saved topic search', self.run_saved_query),
                ('Refresh libraries and topics\tF5', self.refresh_scopes)]),
            ('&Academic', [('Academic library...\tCtrl+Shift+B', self.open_academic_library),
                ('DOI or ISBN lookup and open-access sources...', lambda event: show_acquisition_dialog(self)),
                ('Add selected book to academic library', self.add_selected_book_reference)]),
            ('&Help', [('Keyboard guide\tF1', self.help),
                ('Document formats', self.document_formats_help),
                ('Check this installation', self.check_installation)])]
        for label, actions in menus:
            menu = wx.Menu()
            for title, handler in actions:
                item = menu.Append(wx.ID_ANY, title)
                self.Bind(wx.EVT_MENU, handler, item)
            self.menu_bar.Append(menu, label)
        self.SetMenuBar(self.menu_bar)
        cancel = wx.Button(self.host, label='Cancel current operation')
        cancel.Bind(wx.EVT_BUTTON, self.cancel_current_operation)
        self.layout.Insert(0, cancel, 0, wx.ALL, 3)
        self.cancel_button = cancel
        cancel.Disable()
        install_research_actions(self)
        install_source_review_actions(self)
        install_academic_actions(self)
        install_academic_comparison_actions(self)
        install_reading_desk_actions(self)
        from .ebook_reader import install_ebook_reader
        install_ebook_reader(self)
        install_ebook_actions(self)
        install_media_overlay_actions(self)
        install_catalog_insights_actions(self)
        install_federated_search_actions(self)
        install_query_manager_actions(self)
        install_audio_studio_actions(self)
        install_book_batch_actions(self)
        install_recording_actions(self)
        install_language_actions(self)
        install_api_connection_actions(self)
        install_assistant_actions(self)
        install_translation_actions(self)
        install_conversion_actions(self)
        install_media_actions(self)
        install_media_metadata_actions(self)
        install_transcription_actions(self)
        install_engine_settings_actions(self)
        install_operations_actions(self)
        install_reading_import_actions(self)
        install_trust_actions(self)
        install_portable_sync_actions(self)
        install_incremental_backup(self)
        install_backup_merge(self)

    def search_selected_edition(self, event=None):
        from .edition_search import search_selected_edition
        search_selected_edition(self)

    def build_advanced_query(self, event=None):
        if self.working:
            from .progress_labels import caption
            self.report(caption(getattr(self, 'ui_language', 'en'), 'An operation is already running. Wait or choose Cancel current operation.'))
            return
        if self.book is not None and self.active is not None:
            for index in range(self.book.GetPageCount()):
                panel = self.book.GetPage(index)
                if isinstance(panel, DesktopSearchPanel):
                    # Showing Search keeps any unsaved research note intact.
                    self.book.ChangeSelection(index)
                    panel.on_build_query(event)
                    return
        from .progress_labels import caption
        self.report(caption(getattr(self, 'ui_language', 'en'), 'Open a library or research topic before building a query.'))

    def make_evidence_panel(self,parent,services):
        return DesktopEvidencePanel(parent,self,services.workspace,services.topic,services.evidence_tx)

    def _workspace(self):
        if self.active is None:
            raise ValueError('Open a library first.')
        return self.active[0]

    def _topic(self):
        if self.active is None or self.active[1] is None:
            raise ValueError('Open a research topic using Library and research topic first.')
        return self.active

    def _bind(self, workspace, topic):
        library = self.library

        def visible(db):
            if topic is not None:
                TopicTree(db,workspace)._visible(topic)

        with library.read(workspace) as db:
            visible(db)

        @contextmanager
        def catalog_tx():
            with library.catalog_transaction(workspace) as service:
                visible(service.db)
                yield service

        @contextmanager
        def topics_tx():
            with library.topic_transaction(workspace) as service:
                visible(service.db)
                yield service

        @contextmanager
        def evidence_tx():
            with library.evidence_transaction(workspace,cancelled=self.cancel_event.is_set) as service:
                service.tree._visible(topic)
                yield service

        def search(requested, query, retrieval, result_mode, limit):
            if requested != workspace:
                raise ValueError('Library changed.')
            rows = library.search(workspace, query,mode='thematic' if retrieval == 'thematic' else 'phrase',
                                  limit=limit,authorized_topic=topic,result_mode=result_mode)
            return tuple(Hit(r.workspace, r.ref, r.revision, r.title, r.author,
                             r.edition, r.page, r.quote, r.citation, r.verified, r.reason) for r in rows)

        @contextmanager
        def reader(requested):
            if requested != workspace:
                raise ValueError('Library changed.')
            with library.read(workspace) as db:
                visible(db)
                yield db

        def context(requested,ref,revision):
            with reader(requested) as db:
                anchor,load,_ = library._anchor(db,workspace,ref,revision,cancelled=self.cancel_event.is_set)
                return open_context(workspace,(anchor,),load)

        def copy(requested,ref,revision,field):
            if field not in ('quote','citation'):
                raise ValueError('Choose quotation or citation.')
            with reader(requested) as db:
                anchor,load,_ = library._anchor(db,workspace,ref,revision,cancelled=self.cancel_event.is_set)
                return open_context(workspace,(anchor,),load).clipboard(workspace,0,field,load)

        return ScopeServices(workspace, topic, search, context, copy,
                             catalog_tx, active_collections, topics_tx,
                             evidence_tx if topic is not None else None)

    def make_search_panel(self, parent, services):
        return DesktopSearchPanel(parent, self, services)

    def refresh_scopes(self, event=None):
        if getattr(self,'busy',False):
            return
        super().refresh_scopes(event)
        if self.book is not None:
            try:
                self.book.GetPage(0).refresh_collections()
            except Exception as exc:
                self.report(self._library_text('Search collections unavailable: {error}', error=exc))

    def report(self, text):
        self.status.SetValue(text)
        self.status.SetFocus()

    def cancel_current_operation(self, event=None):
        from .progress_labels import caption
        if self._closing:
            return
        language = getattr(self, 'ui_language', 'en')
        if not self.working:
            self.report(caption(language, 'No operation is running.'))
            return
        self.cancel_event.set()
        message = caption(language,
            'Cancellation requested. Waiting for the operation to stop or save its result.')
        progress = getattr(self, 'operation_progress', None)
        if progress is not None:
            try:
                progress.request_cancel()
            except Exception:
                # The progress presenter is an observer. Its failure must not
                # hide the cancellation request already sent to the worker.
                message += ' ' + caption(language, 'Progress reporting is unavailable.')
        self.report(message)

    def run_job(self, title, operation, done=None, failed=None, *, progress_total=None, progress_unit='items'):
        from .progress_labels import caption, progress_text

        def language():
            return getattr(self, 'ui_language', 'en')

        def message(template, **values):
            return caption(language(), template).format(**values)

        def display_title():
            return caption(language(), title)

        if self._closing:
            return
        if self.working:
            self.report(message('An operation is already running. Wait or choose Cancel current operation.'))
            return
        library = getattr(self, 'library', None)
        progress = getattr(self, 'operation_progress', None)
        token = None
        progress_error = None

        def observe(callback):
            nonlocal progress_error
            try:
                return callback()
            except Exception as exc:
                # Progress is an observer. Its device, presentation or receipt
                # classifier cannot cancel work or hide a committed result.
                progress_error = exc

        from .job_control_state import JobControlState
        snapshot = None
        try:
            snapshot = JobControlState(self)
            self._job_control_state = snapshot
            self.working = self.busy = True
            self.cancel_event.clear()
            snapshot.lock(self, keep_help=progress is not None)
            self.report(display_title() + '…')
            if progress is not None:
                token = observe(lambda: progress.start(
                    title, total=progress_total, unit=progress_unit).token)
            def observed_operation():
                binding = None
                if progress is not None and token is not None and progress_error is None:
                    candidate = observe(lambda: progress.bind(token))
                    if candidate is not None and observe(lambda: (candidate.__enter__(), True)[1]):
                        binding = candidate
                try:
                    return operation()
                finally:
                    if binding is not None:
                        import sys
                        error = sys.exc_info()
                        # A failed context reset must not replace an operation's
                        # exception or turn its successful publication into retry.
                        observe(lambda: binding.__exit__(*error))
            future = self.executor.submit(observed_operation)
        except Exception as exc:
            if snapshot is not None:
                self._finish_job_controls()
            if progress is not None and token is not None:
                observe(lambda: progress.fail(exc, token=token))
            observe(lambda: self.report(message('{title}: could not start: {error}',
                                                title=display_title(), error=exc)))
            if failed is not None:
                failed(exc)
            return

        def finish(future):
            if self._closing:
                return
            def apply():
                if (self._closing or getattr(self, 'library', None) is not library
                        or getattr(self, '_job_control_state', None) is not snapshot):
                    return
                self._finish_job_controls()
                try:
                    result = future.result()
                except Exception as exc:
                    if progress is not None and token is not None:
                        if isinstance(exc, InterruptedError):
                            observe(lambda: progress.cancel(str(exc), token=token))
                        else:
                            observe(lambda: progress.fail(exc, token=token))
                    observe(lambda: self.report(f'{display_title()}: {exc}'))
                    if failed is not None:
                        failed(exc)
                    return
                summary = message('{title}: result returned.' if progress is not None else '{title}: complete.',
                                  title=display_title())
                if progress is not None and token is not None and progress_error is None:
                    outcome = observe(lambda: progress.finish_result(result,
                        cancelled=self.cancel_event.is_set(), token=token))
                    if outcome is not None:
                        description = observe(lambda: progress_text(outcome, language()))
                        if isinstance(description, str):
                            summary = description
                    if progress_error is None:
                        observe(progress.tick)
                if progress_error is not None:
                    summary += ' ' + message('Progress reporting is unavailable.')
                if done is not None and getattr(self, 'status', None) is not None:
                    # The result callback owns its panel/reader focus. Native
                    # presentation must not prevent delivery of its receipt.
                    observe(lambda: self.status.SetValue(summary))
                else:
                    observe(lambda: self.report(summary))
                try:
                    if done is not None:
                        done(result)
                except Exception as exc:
                    # The callback may fail to accept the result. Preserve that
                    # semantic error even when its native notification fails.
                    observe(lambda: self.report(message(
                        '{title}: result returned, but its display failed: {error}',
                        title=display_title(), error=exc)))
                    if failed is not None:
                        failed(exc)
            wx.CallAfter(apply)
        future.add_done_callback(finish)
        return future

    def _finish_job_controls(self):
        snapshot = getattr(self, '_job_control_state', None)
        # Retire the terminal callback before native restoration can reenter,
        # but keep admission closed until the old controls have settled.
        self._job_control_state = None
        try:
            if snapshot is not None:
                snapshot.restore(self)
        finally:
            self.working = self.busy = False

    def _open_workspace(self, workspace, topic=None):
        self.refresh_scopes()
        if (workspace, topic) in self.scopes:
            self.choice.SetSelection(self.scopes.index((workspace, topic)))
            self.open_selected()
        return self.active == (workspace, topic)

    def _library_text(self, message, **values):
        from .library_lifecycle_labels import library_text
        return library_text(self, message, **values)

    def _library_context(self):
        if getattr(self, '_closing', False):
            raise ValueError(self._library_text('The library is closing.'))
        if getattr(self, 'working', False) or getattr(self, 'busy', False):
            raise ValueError(self._library_text(
                'An operation is already running. Wait or choose Cancel current operation.'))
        return self.library, self.library.root, getattr(self, 'active', None)

    def _require_library_context(self, context):
        library, root, active = self._library_context()
        if library is not context[0] or root != context[1] or active != context[2]:
            raise ValueError(self._library_text(
                'The selected library or topic changed. Open the command again.'))

    def _return_library_focus(self, context):
        # A modal can dispatch another scope, a job or window teardown. Never
        # focus its old notebook; retain a dirty note on its exact existing page.
        if context is None:
            return
        try:
            self._require_library_context(context)
            if self._dirty():
                self._restore_note_focus()
            else:
                self.choice.SetFocus()
        except (AttributeError, RuntimeError, ValueError):
            pass

    def _open_data_root(self, path):
        if self._closing:
            return False
        if self.working:
            from .progress_labels import caption
            self.report(caption(getattr(self, 'ui_language', 'en'), 'An operation is already running. Wait or choose Cancel current operation.'))
            return False
        from ..ingest.writer_guard import _private_root, _regular_if_present

        path = Path(path).absolute()
        if not (path / 'library.sqlite').is_file():
            raise ValueError(self._library_text('Choose an existing research-library data folder containing library.sqlite.'))

        def selected_identity():
            # Retain the selected objects through validation and the UI handoff.
            root = _private_root(path)
            catalog = root / 'library.sqlite'
            _regular_if_present(catalog)
            folder_info, catalog_info = root.lstat(), catalog.lstat()
            return root, folder_info.st_dev, folder_info.st_ino, catalog_info.st_dev, catalog_info.st_ino

        selected = selected_identity()
        library = self.library
        library_root, ranker = library.root, library.semantic_ranker
        active = getattr(self, 'active', None)
        if not self._confirm():
            self._return_library_focus((library, library_root, active))
            return False
        if self._closing or self.working:
            return False
        if self.library is not library or library.root != library_root:
            raise ValueError(self._library_text('The current library folder changed. Choose the folder again.'))
        if getattr(self, 'active', None) != active:
            raise ValueError(self._library_text('The selected library or topic changed. Open the command again.'))

        def require_selected():
            if selected_identity() != selected:
                raise ValueError(self._library_text('The selected library folder or catalog changed. Choose the folder again.'))

        require_selected()
        cancel_event = self.cancel_event

        def stopped():
            return (cancel_event.is_set() or self._closing or self.library is not library
                    or library.root != library_root or getattr(self, 'active', None) != active)

        cancelled_after_validation = self._library_text(
            'Library validation finished; opening was cancelled. Any completed schema upgrade was retained.')

        def prepare():
            # SQLite validation and any schema upgrade belong to the worker.
            if stopped():
                raise InterruptedError(self._library_text('Opening the library folder was cancelled before validation.'))
            require_selected()
            candidate = LibraryApp(path, semantic_ranker=ranker)
            if stopped():
                raise InterruptedError(cancelled_after_validation)
            require_selected()
            return candidate

        def opened(candidate):
            if stopped():
                if not self._closing:
                    self.report(cancelled_after_validation)
                return
            require_selected()
            if self.remember_data_dir is not None:
                self.remember_data_dir(candidate.root)
            self._drop()
            self.library = candidate
            progress = getattr(self, 'operation_progress', None)
            if progress is not None:
                progress.change_root()
            keyboard = getattr(self, 'keyboard_commands', None)
            if keyboard is not None:
                keyboard.change_root(candidate.root)
            self.list_scopes = candidate.list_scopes
            keyboard_notice = keyboard.load_notice if keyboard is not None else ''
            self.refresh_scopes()
            if self.scopes:
                self.choice.SetSelection(0)
                self.open_selected()
            self.report(self._library_text('Opened library folder: {path}', path=candidate.root)
                        + ('\n' + keyboard_notice if keyboard_notice else ''))

        return self.run_job('Checking library folder before opening', prepare, opened) is not None

    def open_library_folder(self,event):
        context = None
        try:
            context = self._library_context()
            dialog = wx.DirDialog(self, self._library_text('Choose an existing research-library data folder'),
                                  style=wx.DD_DIR_MUST_EXIST)
            try:
                dialog.SetName(self._library_text('Open library folder'))
                if dialog.ShowModal() != wx.ID_OK:
                    return
                self._require_library_context(context)
                path = Path(dialog.GetPath())
            finally:
                dialog.Destroy()
            self._require_library_context(context)
            self._open_data_root(path)
        except Exception as exc:
            if not getattr(self, '_closing', False):
                self.report(self._library_text('Library folder was not opened: {error}',
                                              error=self._library_text(str(exc))))
        finally:
            self._return_library_focus(context)

    def new_library(self, event):
        context, created = None, False
        tr = self._library_text
        try:
            context = self._library_context()
            name = text_dialog(self, tr('New library'), tr('Library name'))
            if name is None:
                return
            self._require_library_context(context)
            description = text_dialog(self, tr('New library'), tr('Library description (optional)'),
                                      multiline=True)
            if description is None:
                return
            self._require_library_context(context)
            workspace = context[0].create_workspace(name, description)
            created = True
            self._require_library_context(context)
            if self._open_workspace(workspace) is False:
                self.report(tr('Library "{name}" was created. Select it in Library and research topic when ready.', name=name))
        except Exception as exc:
            if not getattr(self, '_closing', False):
                self.report(tr('Library "{name}" was created, but its view could not be opened: {error}',
                               name=name, error=tr(str(exc))) if created else
                            tr('Library was not created: {error}', error=tr(str(exc))))
        finally:
            self._return_library_focus(context)

    def rename_library(self, event):
        context, renamed = None, False
        tr = self._library_text
        try:
            context = self._library_context()
            library = context[0]
            workspace = self._workspace()
            current = next((row for row in library.workspaces() if row.id == workspace), None)
            if current is None:
                raise ValueError(tr('The library is no longer active.'))
            name = text_dialog(self, tr('Rename library'), tr('Library name'), current.name)
            if name is None:
                return
            self._require_library_context(context)
            if next((row for row in library.workspaces() if row.id == workspace), None) != current:
                raise ValueError(tr('The library changed while the dialog was open. Review it and try again.'))
            description = text_dialog(self, tr('Describe library'), tr('Library description (optional)'),
                                      current.description, multiline=True)
            if description is None:
                return
            self._require_library_context(context)
            if next((row for row in library.workspaces() if row.id == workspace), None) != current:
                raise ValueError(tr('The library changed while the dialog was open. Review it and try again.'))
            library.rename_workspace(workspace, name, description)
            renamed = True
            self._require_library_context(context)
            self.refresh_scopes()
        except Exception as exc:
            if not getattr(self, '_closing', False):
                self.report(tr('Library "{name}" was renamed, but its view could not be refreshed: {error}',
                               name=name, error=tr(str(exc))) if renamed else
                            tr('Library was not renamed: {error}', error=tr(str(exc))))
        finally:
            self._return_library_focus(context)

    def archive_library(self, event):
        context, archived = None, False
        tr = self._library_text
        try:
            context = self._library_context()
            library = context[0]
            workspace = self._workspace()
            rows = library.workspaces()
            current = next((row for row in rows if row.id == workspace), None)
            if current is None:
                raise ValueError(tr('The library is no longer active.'))
            labels = scope_labels(((row.id, None, row.name) for row in rows), translate=tr)
            name = labels[rows.index(current)]
            dialog = wx.MessageDialog(self, tr('Archive library "{name}"? Its sources and notes will be preserved.', name=name),
                tr('Archive library'), wx.YES_NO | wx.CANCEL | wx.NO_DEFAULT | wx.ICON_QUESTION)
            try:
                dialog.SetName(tr('Archive library'))
                dialog.SetYesNoCancelLabels(tr('Archive'), tr('Keep library'), tr('Cancel'))
                if dialog.ShowModal() != wx.ID_YES:
                    return
            finally:
                dialog.Destroy()
            self._require_library_context(context)
            if next((row for row in library.workspaces() if row.id == workspace), None) != current:
                raise ValueError(tr('The library changed while the dialog was open. Review it and try again.'))
            if not self._confirm():
                return
            self._require_library_context(context)
            if next((row for row in library.workspaces() if row.id == workspace), None) != current:
                raise ValueError(tr('The library changed while the dialog was open. Review it and try again.'))
            library.archive_workspace(workspace)
            archived = True
            self._require_library_context(context)
            self.refresh_scopes()
            self.report(tr('Library "{name}" archived. Its sources and notes are preserved.', name=name))
            self._return_library_focus(self._library_context())
        except Exception as exc:
            if not getattr(self, '_closing', False):
                self.report(tr('Library "{name}" was archived, but its view could not be refreshed: {error}',
                               name=name, error=tr(str(exc))) if archived else
                            tr('Library was not archived: {error}', error=tr(str(exc))))
        finally:
            self._return_library_focus(context)

    def unarchive_library(self, event):
        context, restored = None, False
        tr = self._library_text
        try:
            context = self._library_context()
            library = context[0]
            rows = [row for row in library.workspaces(include_archived=True) if row.archived]
            if not rows:
                self.report(tr('There are no archived libraries.'))
                return
            labels = scope_labels(((row.id, None, row.name) for row in rows), translate=tr)
            dialog = wx.SingleChoiceDialog(self, tr('Choose a library to restore.'), tr('Archived libraries'), labels)
            try:
                from .research_actions import localize_dialog_buttons
                dialog.SetName(tr('Archived libraries'))
                localize_dialog_buttons(dialog, self, wx)
                if dialog.ShowModal() != wx.ID_OK:
                    return
                self._require_library_context(context)
                index = dialog.GetSelection()
                if type(index) is not int or not 0 <= index < len(rows):
                    raise ValueError(tr('Choose one archived library.'))
                current, name = rows[index], labels[index]
            finally:
                dialog.Destroy()
            self._require_library_context(context)
            fresh = next((row for row in library.workspaces(include_archived=True) if row.id == current.id), None)
            if fresh != current or not fresh.archived:
                raise ValueError(tr('The archived library changed. Open the archived library list again.'))
            library.restore_workspace(current.id)
            restored = True
            self._require_library_context(context)
            if self._open_workspace(current.id) is False:
                self.report(tr('Library "{name}" was restored. Select it in Library and research topic when ready.', name=name))
        except Exception as exc:
            if not getattr(self, '_closing', False):
                self.report(tr('Library "{name}" was restored, but its view could not be opened: {error}',
                               name=name, error=tr(str(exc))) if restored else
                            tr('Library was not restored: {error}', error=tr(str(exc))))
        finally:
            self._return_library_focus(context)

    def import_center(self, event=None):
        try:
            from .import_center import show_import_center
            show_import_center(self, self._workspace())
        except Exception as exc:
            self.report(str(exc))

    def import_books(self, event):
        from .desktop_dialog_labels import desktop_dialog_translator, import_result_summary, document_wildcard
        tr = desktop_dialog_translator(self)
        try:
            workspace = self._workspace()
        except ValueError as exc:
            self.report(tr(str(exc)))
            return
        dialog = wx.FileDialog(self, tr('Import locally owned books'),
            wildcard=document_wildcard(file_dialog_wildcard(), tr),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            paths = dialog.GetPaths()
        finally:
            dialog.Destroy()
        from .ocr_options import choose_ocr_config
        try:
            config = choose_ocr_config(self,paths)
        except Exception as exc:
            self.report(tr('Import not started: {error}', error=tr(str(exc))))
            return
        if config is None:
            self.report(tr('Import cancelled.'))
            return
        def done(rows):
            self.report(import_result_summary(rows, tr))
            if self.book is not None:
                self.book.GetPage(1).refresh()
            if any(row.get('warnings') for row in rows):
                from .import_center import row_details
                report = '\n\n'.join(row_details(dict(file=row['file'], state=row['state'],
                    message=row.get('message', ''), result=row), tr=tr) for row in rows)
                show_text(self, tr('Import details'), report)
        library = self.library
        def import_selected():
            from ..progress import report_progress
            return library.import_files(workspace, paths, cancelled=self.cancel_event.is_set, config=config,
                progress=lambda completed, total, phase: report_progress(
                    completed=completed, total=total, phase=phase))
        self.run_job('Importing books', import_selected, done, progress_unit='files')

    def add_text(self, event):
        from .desktop_dialog_labels import desktop_dialog_translator
        tr = desktop_dialog_translator(self)
        try:
            workspace = self._workspace()
            title = text_dialog(self, tr('Add original text'), tr('Source title'))
            if title is None:
                return
            text = text_dialog(self, tr('Original source text'), tr('Enter the original text exactly. Notes belong in Evidence and Notes.'), multiline=True)
            if text is None:
                return
            self.run_job('Saving original text', lambda: self.library.add_text(workspace, title, text),
                         lambda r: self.book.GetPage(1).refresh() if self.book else None)
        except Exception as exc:
            self.report(tr(str(exc)))

    def resume_import(self,event):
        try:
            workspace = self._workspace()
            rows = tuple(row for row in self.library.import_requests(workspace)
                         if row['state'] not in ('complete','superseded'))
            if not rows:
                from .progress_labels import caption
                self.report(caption(getattr(self, 'ui_language', 'en'), 'There are no interrupted imports in this library.'))
                return
            from .research_actions import localize_dialog_buttons
            from .library_lifecycle_labels import import_state_caption
            tr = self._library_text
            dialog = wx.SingleChoiceDialog(self, tr('Choose an import to resume from its retained original.'),
                tr('Resume import'), [f'{i}. {row["file"]}: {import_state_caption(self, row["state"])}'
                              for i,row in enumerate(rows,1)])
            try:
                dialog.SetName(tr('Resume import'))
                localize_dialog_buttons(dialog, self, wx)
                if dialog.ShowModal() != wx.ID_OK:
                    return
                index = dialog.GetSelection()
                if type(index) is not int or not 0 <= index < len(rows):
                    self.report(tr('Choose one import from the list.'))
                    return
                selected = rows[index]
            finally:
                dialog.Destroy()
            def done(result):
                state = import_state_caption(self, result['state'])
                self.report(tr('Import {state}. ', state=state) + (result.get('message') or result.get('error') or '') +
                    (tr(' Choose Library, Review pending imported page to check this page.')
                     if result['state'] == 'quarantined' else ''))
                if self.book is not None:
                    self.book.GetPage(1).refresh()
            self.run_job('Resuming import',lambda: self.library.resume_import(workspace,
                selected['request_id'],cancelled=self.cancel_event.is_set),done)
        except Exception as exc:
            self.report(str(exc))

    def review_pending_import(self,event):
        try:
            workspace = self._workspace()
            rows = tuple(row for row in self.library.import_requests(workspace)
                         if row['state'] not in ('complete','superseded'))
            if not rows:
                from .progress_labels import caption
                self.report(caption(getattr(self, 'ui_language', 'en'), 'There are no pending imported pages in this library.'))
                return
            from .research_actions import localize_dialog_buttons
            from .library_lifecycle_labels import import_state_caption
            tr = self._library_text
            dialog = wx.SingleChoiceDialog(self, tr('Choose the import whose current page you want to review.'),
                tr('Review imported page'), [f'{i}. {row["file"]}: {import_state_caption(self, row["state"])}'
                              for i,row in enumerate(rows,1)])
            try:
                dialog.SetName(tr('Review imported page'))
                localize_dialog_buttons(dialog, self, wx)
                if dialog.ShowModal() != wx.ID_OK:
                    return
                index = dialog.GetSelection()
                if type(index) is not int or not 0 <= index < len(rows):
                    self.report(tr('Choose one import from the list.'))
                    return
                selected = rows[index]
            finally:
                dialog.Destroy()
            request_id = selected['request_id']

            def prepared(page):
                if page is None:
                    from .progress_labels import caption
                    self.report(caption(getattr(self, 'ui_language', 'en'), 'This import has no page awaiting review. Choose Resume interrupted import to continue it.'))
                    return
                show_text(self, tr('Imported page to compare with the original'),
                    selected['file'] + '\n' + tr('Physical PDF page {page}', page=page['physical']) + '\n\n' +
                    tr('Compare the entire extracted text below with the same physical page of the original PDF.') +
                    '\n\n' + page['raw_text'])
                if wx.MessageBox(tr('Have you independently compared all the extracted text with this original PDF page? '
                        'Confirm only after that comparison. Printed page numbers remain unverified.'),
                        tr('Confirm independent imported-page review'),
                        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,self) != wx.YES:
                    return
                reviewer = text_dialog(self, tr('Independent page review'), tr('Reviewer name'))
                if reviewer is None:
                    return

                def approve_and_resume():
                    self.library.confirm_import_review(workspace,request_id,reviewer,
                        confirmed=True,expected_checksum=page['checksum'], cancelled=self.cancel_event.is_set)
                    return self.library.resume_import(workspace,request_id,
                        cancelled=self.cancel_event.is_set)

                def resumed(result):
                    if result['state'] == 'complete':
                        message = tr('Page review saved. The imported book is ready to search.')
                    elif result['state'] == 'quarantined':
                        message = tr('Page review saved. Another page needs independent review. '
                                     'Choose Library, Review pending imported page again.')
                    else:
                        message = (tr('Page review saved. Import {state}. ',
                                      state=import_state_caption(self, result['state'])) +
                                   (result.get('message') or result.get('error') or '') +
                                   tr(' Choose Resume interrupted import when ready.'))
                    self.report(message)
                    if self.book is not None:
                        self.book.GetPage(1).refresh()

                self.run_job('Saving page review and resuming import',approve_and_resume,resumed)

            self.run_job('Preparing imported page for review',
                lambda: self.library.pending_review(workspace,request_id,
                    cancelled=self.cancel_event.is_set),prepared)
        except Exception as exc:
            self.report(self._library_text('Imported page review was not started: {error}', error=exc))

    def edit_metadata(self, event):
        edit_selected_book(self)

    def edit_tags(self,event):
        from .progress_labels import caption
        try:
            workspace,topic = self._topic()
            if self.evidence is None or self.book.GetCurrentPage() is not self.evidence:
                raise ValueError('Open Evidence and Notes and select the evidence to tag.')
            row = self.evidence._selected()
            if row is None or row != self.evidence.displayed:
                raise ValueError('Select a saved evidence item first.')
            current = self.library.evidence_tags(workspace,topic,row.evidence_id)
            value = text_dialog(self,'Evidence tags','One tag per line. Leave empty to remove tags.',
                                '\n'.join(current),multiline=True)
            if value is None:
                return
            names = tuple(line.strip() for line in value.splitlines() if line.strip())
            self.run_job('Saving evidence tags',lambda: self.library.set_evidence_tags(
                workspace,topic,row.evidence_id,names),lambda result: self.report(caption(getattr(self, 'ui_language', 'en'), 'Evidence tags saved. Your research note is unchanged.')))
        except Exception as exc:
            self.report(str(exc))

    def export_topic(self, event):
        from .desktop_dialog_labels import desktop_dialog_translator
        tr = desktop_dialog_translator(self)
        try:
            workspace, topic = self._topic()
            library = self.library
            formats = ('markdown', 'text', 'ris', 'bibtex', 'csv', 'docx', 'html')
            extensions = ('.md', '.txt', '.ris', '.bib', '.csv', '.docx', '.html')
            dialog = wx.FileDialog(self, tr('Export topic'), defaultFile='research-topic',
                wildcard=tr('Markdown (*.md)|*.md|Plain text (*.txt)|*.txt|RIS (*.ris)|*.ris|BibTeX (*.bib)|*.bib|CSV (*.csv)|*.csv|Word document (*.docx)|*.docx|HTML document (*.html)|*.html'),
                style=wx.FD_SAVE)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                path = validate_export_path_syntax(dialog.GetPath())
                selected = dialog.GetFilterIndex()
                if not 0 <= selected < len(formats):
                    raise ValueError(tr('Choose an export format.'))
                format, extension = formats[selected], extensions[selected]
            finally:
                dialog.Destroy()
            if not path.suffix:
                # Some native save dialogs append the filter's extension and
                # others do not. Capture and confirm the actual target below.
                path = path.with_suffix(extension)
            elif format in ('docx', 'html') and path.suffix.lower() != extension:
                raise ValueError(tr('The selected format needs a {extension} filename. '
                                   'Export again with the matching filename or file type.', extension=extension))

            def selected_scope():
                if self.library is not library or self.active != (workspace, topic):
                    raise ValueError(tr('The selected library or topic changed. Export again from the intended topic.'))

            selected_scope()
            approval = approve_export_destination(self, path, private_root=library.root)
            if approval is None:
                return
            selected_scope()

            def export():
                selected_scope()
                content = library.export_topic(workspace,topic,format=format,
                                               cancelled=self.cancel_event.is_set)
                selected_scope()
                if self.cancel_event.is_set():
                    raise TimeoutError(tr('Export cancelled; the destination was not changed.'))
                writer = write_binary_export if format == 'docx' else write_export
                return writer(path,content,private_root=library.root,
                              cancelled=self.cancel_event.is_set, approval=approval)

            def done(result):
                if format in ('ris','bibtex'):
                    message = 'Bibliography exported. Quotations and research notes are not included.'
                elif format in ('docx', 'html'):
                    message = ('Research document exported with navigable headings, source citations, '
                               'and quotations kept separate from research notes.')
                else:
                    message = 'Topic exported with quotations and research notes kept separate.'
                self.report(export_completion(tr(message), result))

            self.run_job('Exporting verified topic',export,done,
                         lambda error: self.report(tr('Export not completed: {error}', error=tr(str(error)))))
        except Exception as exc:
            self.report(tr('Export not completed: {error}', error=tr(str(exc))))

    def save_query(self, event):
        from .query_manager import QueryActions
        from .saved_search_labels import saved_search_translator
        tr = saved_search_translator(self)
        actions = QueryActions(self)
        try:
            scope = actions._scope()
            library, (workspace, topic) = scope
            name = text_dialog(self, tr('Save topic search'), tr('Name for this saved search'))
            if name is None:
                return
            actions._same(scope)
            query = text_dialog(self, tr('Save topic search'), tr('Words to search in saved quotations'))
            if query is not None:
                actions._same(scope)
                library.save_query(workspace, topic, name, query)
                self.report(tr('Topic search saved.'))
        except Exception as exc:
            self.report(tr('Saved search command not completed: {error}', error=exc))

    def run_saved_query(self, event):
        from .query_manager import QueryActions
        from .research_actions import localize_dialog_buttons
        from .saved_search_labels import saved_search_translator
        tr = saved_search_translator(self)
        actions = QueryActions(self)
        try:
            scope = actions._scope()
            library, (workspace, topic) = scope
            with library.evidence_transaction(workspace) as store:
                rows = tuple(SavedTopicQueries(store).list_queries(topic))
            if not rows:
                self.report(tr('No saved searches in this topic.'))
                return
            dialog = wx.SingleChoiceDialog(self, tr('Choose a saved search.'), tr('Topic searches'), [r.name for r in rows])
            try:
                localize_dialog_buttons(dialog, self, wx)
                if dialog.ShowModal() != wx.ID_OK:
                    return
                index = dialog.GetSelection()
                if type(index) is not int or not 0 <= index < len(rows):
                    raise ValueError(tr('Choose a saved search.'))
                query = rows[index]
            finally:
                dialog.Destroy()
            actions._same(scope)
            cancelled = self.cancel_event.is_set
            settled = False

            def current():
                return (self.library is library and self.active == (workspace, topic)
                        and not self.working and not getattr(self, 'busy', False)
                        and not getattr(self, '_closing', False))

            def done(result):
                nonlocal settled
                if settled:
                    return
                settled = True
                if not current():
                    return
                if cancelled():
                    self.report(tr('Saved search cancelled. No results were displayed.'))
                    return
                show_text(self, query.name, format_topic_results(result, tr=tr))
                if current():
                    self.status.SetFocus()
            self.run_job(tr('Searching saved quotations'), lambda: library.run_query(
                workspace, topic, query.id, cancelled=cancelled), done)
        except Exception as exc:
            self.report(tr('Saved search command not completed: {error}', error=exc))

    def _backup_directory(self, message):
        from .backup_capacity import backup_dialog_lifetime
        from .backup_dialog_labels import backup_translator
        tr = backup_translator(self)
        title = tr(message)
        dialog = wx.DirDialog(self, title)
        with backup_dialog_lifetime(dialog, tr):
            dialog.SetName(title)
            return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None

    def backup(self, event):
        from .backup_capacity import choose_backup_capacity, backup_dialog_error
        from .backup_dialog_labels import backup_translator
        tr = backup_translator(self)
        library = self.library
        try:
            accepted, capacity_profile = choose_backup_capacity(self)
        except Exception as error:
            self.report(tr('Backup selection not completed: {error}', error=backup_dialog_error(error)))
            return
        if not accepted:
            return
        if self.library is not library:
            raise ValueError(tr('The library folder changed. Choose the backup again.'))
        try:
            parent = self._backup_directory('Choose a parent folder for a backup of libraries and retained import jobs')
        except Exception as error:
            self.report(tr('Backup selection not completed: {error}', error=backup_dialog_error(error)))
            return
        if parent is None:
            return
        if self.library is not library:
            raise ValueError(tr('The library folder changed. Choose the backup again.'))
        from datetime import datetime
        destination = parent / ('ResearchLibrary-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        def done(checksum):
            current = backup_translator(self)
            show_text(self, current('Backup complete'), current('Backup folder: {path}', path=destination) + '\n\n' +
                current('All completed libraries, original files, saved evidence, notes, tags, searches, '
                'reading positions, bookmarks and saved reading-copy projects are included. '
                'Retained import jobs, required source snapshots and pending reviews are included. '
                'External model packs and credentials require separate recovery; inspect the manifest.') + '\n\n' +
                current('Keep this checksum separately; it is needed to verify a restore:') + '\n' + checksum)
        def operation():
            if self.library is not library:
                raise ValueError(tr('The library folder changed before backup started.'))
            return library.backup(destination, capacity_profile=capacity_profile,
                                  cancelled=self.cancel_event.is_set)
        self.run_job('Backing up all libraries', operation, done)

    def restore_backup(self, event):
        from .backup_capacity import backup_dialog_lifetime, backup_dialog_error
        from .backup_dialog_labels import backup_translator
        from .research_actions import localize_dialog_buttons
        tr = backup_translator(self)
        try:
            source = self._backup_directory('Select the backup folder')
            if source is None:
                return
            title = tr('Verify backup')
            dialog = wx.TextEntryDialog(self, tr('Paste the manifest checksum saved when this backup was created.'), title)
            with backup_dialog_lifetime(dialog, tr):
                dialog.SetName(title)
                localize_dialog_buttons(dialog, self, wx)
                if dialog.ShowModal() != wx.ID_OK:
                    return
                checksum = dialog.GetValue()
            parent = self._backup_directory('Choose a parent folder for the restored libraries')
            if parent is None:
                return
        except Exception as error:
            self.report(tr('Restore selection not completed: {error}', error=backup_dialog_error(error)))
            return
        from datetime import datetime
        from ..library_backup import restore_backup
        destination = parent / ('ResearchLibrary-restored-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        def done(path):
            current = backup_translator(self)
            try:
                confirmation = wx.MessageDialog(self,
                    current('Backup restored successfully. Open the restored libraries now?'),
                    current('Restore complete'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
                with backup_dialog_lifetime(confirmation, current):
                    confirmation.SetName(current('Restore complete'))
                    confirmation.SetYesNoLabels(current('Open restored libraries'), current('Open later'))
                    open_now = confirmation.ShowModal() == wx.ID_YES
            except Exception as error:
                self.report(current('Backup restored to {path}; opening confirmation did not complete: {error}',
                                    path=path, error=backup_dialog_error(error)))
                return
            if open_now:
                self._open_data_root(path)
            else:
                show_text(self, current('Restore complete'),
                    current('Restored library folder: {path}', path=path) + '\n\n' +
                    current('You can open it later through Library, Open existing library folder.'))
        self.run_job('Restoring backup', lambda: restore_backup(source, destination, expected_manifest_sha256=checksum.strip(),
                cancelled=self.cancel_event.is_set),
            done)

    def check_installation(self, event):
        from ..__main__ import self_test
        from .desktop_dialog_labels import desktop_dialog_translator
        tr = desktop_dialog_translator(self)
        self.run_job('Checking this installation', self_test,
            lambda result: show_text(self, tr('Installation check'), '\n'.join(tr(check) for check in result['checks']) + '\n\n' + tr('All checks passed.')))

    def open_academic_library(self, event):
        from .academic_library_dialog import open_academic_library
        open_academic_library(self)

    def add_selected_book_reference(self, event):
        from .academic_library_dialog import add_selected_book_reference
        add_selected_book_reference(self)

    def document_formats_help(self, event):
        keyboard = getattr(self, 'keyboard_commands', None)
        shortcut = keyboard.shortcut('reading.open') if keyboard is not None else 'Ctrl+R'
        text = supported_formats_text(getattr(self, 'ui_language', 'en'), reader_shortcut=shortcut)
        show_text(self, text.split('\n', 1)[0], text)

    def help(self, event):
        from .keyboard_labels import dialog_text
        language = getattr(self, 'ui_language', 'en')
        title = dialog_text(language, 'Keyboard guide')
        if getattr(self, 'keyboard_commands', None) is not None:
            show_text(self, title, self.keyboard_commands.help_text())
            return
        if language == 'uk':
            show_text(self, title, dialog_text(language,
                'Keyboard command registry is not ready. Use Alt for the menus and Tab or Shift+Tab to move between controls. Reopen the guide after the registry is available.'))
            return
        show_text(self, title,
            'Use Alt+F for File, Alt+O for Options, Alt+L for Library, Alt+R for Research, Alt+A for Academic, Alt+U for Audio, Alt+B for Bibliography, '
            'Alt+S for Source, Alt+D for Reading, and Alt+H for Help.\n'
            'Ctrl+Alt+M compares saved sources in the active topic. Academic also exports filtered outlines, reviews RIS metadata and checks the catalog.\n'

            'Ctrl+S saves the current research note; Ctrl+Shift+S saves all main-window changes. '
            'Modal editors have their own Save and Save As commands.\n'
            'Options, Keyboard shortcuts changes main-window keys and checks conflicts. '
            'Options, List current keyboard shortcuts shows the active assignments; the keys below are defaults.\n'
            'File, New reading copy opens an editable text project. File, Open saved reading copy reopens saved work. '
            'Inside the book reader, Create editable reading copy makes a separate copy of the current page or segment. '
            'Original source text and quotations stay unchanged.\n'
            'Ctrl+N creates a library. Ctrl+I imports books. Ctrl+Shift+N adds original text.\n'
            'Library, Import Center opens folder scans, duplicate checks and saved import queues.\n'
            'Help, Document formats explains supported text, ebook, email, presentation and spreadsheet formats and their limits.\n'
            'Ctrl+R opens the selected book with page or segment resume, bookmarks and reading history.\n'
            'Ctrl+Shift+R opens EPUB section navigation with chapter titles and separate image descriptions.\n'
            'Ctrl+Shift+O opens contents, headings, chapter search and an extraction report for the selected EPUB.\n'
            'Ctrl+Shift+I resumes an interrupted import in the selected library.\n'
            'Ctrl+Alt+Q opens the advanced query builder with All, Any, Exclude and Nearby conditions.\n'
            'Ctrl+Shift+M edits the book selected in Books and Collections. Saved citations keep their original metadata.\n'
            'Ctrl+Shift+B opens the academic bibliography and reading list for the current library.\n'
            'Inside the Reading Desk dialog, Ctrl+Shift+B manages page bookmarks instead.\n'
            'Academic, Add selected book links an imported book to an editable bibliographic reference.\n'
            'Academic references have reading status, priority, rating, progress, tags and personal notes.\n'
            'Use Apply filters, Next page and Previous page to browse every matching reference.\n'
            'Academic library imports are reviewed before saving. Its exports ask for all active references or selected only; notes are excluded by default.\n'
            'Ctrl+Shift+L opens Library tools: catalog reports, collection bibliography, source inventory and literature-review matrix.\n'
            'Ctrl+Alt+F opens Research Search Center for explicitly selected libraries and source metadata filters.\n'
            'Research, Manage saved topic searches creates, edits, archives or restores searches of quotations and notes in the active topic.\n'
            'Ctrl+Shift+T edits tags for selected evidence. Ctrl+Alt+T finds evidence by a tag in the active topic.\n'
            'Ctrl+Shift+F searches saved quotations and notes across topics in the current library.\n'
            'F1 inside the reader explains page navigation and bookmarks.\n'
            'Tab and Shift+Tab move between controls. Arrow keys choose list items.\n'
            'Ctrl+Tab switches sections. Enter searches from the query field.\n'
            'F5 refreshes library and topic choices. Ctrl+E exports the active topic.\n\n'
            'Ctrl+Shift+E exports the active topic together with its nonarchived subtopics.\n'
            'Bibliography exports a library or collection as CSL-JSON, RIS or BibTeX.\n'
            'Select a book, then Bibliography, Review reference metadata to review a local RIS or CSL-JSON file.\n'
            'Use the named reference buttons to replace chosen fields, then Save metadata.\n\n'
            'In Export topic, choose Word or HTML for a readable research document with heading navigation.\n'
            'The Research menu also opens Library overview, Source metadata and indexing checklist, '
            'and Export source comparison matrix for this library or one of its collections.\n'
            'Choose a library or topic, then Open selected scope. The Search tab stays inside that library.\n'
            'Research Search Center searches only the libraries explicitly checked in its dialog.\n'
            'Search mode chooses how matches are found. Result mode chooses Short quotations or Thematic excerpts.\n'
            'Advanced mode supports uppercase AND, OR, NOT, parentheses, quoted phrases and NEAR/5.\n'
            'NEAR/5 means at most five intervening words, in either order, within one page or text segment.\n'
            'Use the builder for operator words or phrases containing quotation marks. Other search modes keep their own meaning.\n'
            'Both modes show exact source text. Thematic excerpts includes more context on the same page or segment.\n'
            'Original quotations cannot be edited. Put your commentary in Evidence and Notes.\n'
            'TXT quotations are checked against original bytes. PDF pages may require independent review.\n'
            'DOCX and EPUB extraction remains unverified. Reading or bookmarking does not approve quotations.\n'
            'The Source menu records or withdraws an independent review of the selected PDF page.\n'
            'For quarantined OCR imports, use Library, Review pending imported page; each page needs explicit independent comparison.\n'
            'Backups include completed libraries, retained pending imports and their required inputs. Review restored jobs before resuming.\n'
            'Reading positions, bookmarks and reading-copy projects are included in complete library backups. '
            'The Reading menu also provides separate bookmark export and import.\n'
            'Printed pages are shown only when verified; otherwise physical PDF pages or unpaginated segments are identified.')

    def on_close(self, event):
        from .save_all import defer_close
        if defer_close(self, getattr(self, '_save_coordinator', None), close=lambda: self.Close(),
                       report=self.report, alive=lambda: not self._closing, post=wx.CallAfter, event=event):
            return
        if self.working:
            if event.CanVeto():
                event.Veto()
                from .progress_labels import caption
                self.report(caption(getattr(self, 'ui_language', 'en'), 'An operation is running. Cancel it or wait before closing.'))
                return
        super().on_close(event)
        if not event.GetVeto():
            self._closing = True
            self.cancel_event.set()
            progress = getattr(self, 'operation_progress', None)
            if progress is not None:
                progress.close()
            self.executor.shutdown(wait=False, cancel_futures=True)

