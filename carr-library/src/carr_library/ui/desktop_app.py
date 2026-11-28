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
from ..research.export_file import write_export, write_binary_export, export_completion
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
from .language_matrix import install_language_actions
from .translation_dialog import install_translation_actions
from .document_conversion import install_conversion_actions
from .media_conversion import install_media_actions
from .transcription_dialog import install_transcription_actions
from .engine_settings import install_engine_settings_actions
from .operations_dialog import install_operations_actions
from .reading_import import install_reading_import_actions
from .trust_status import install_trust_actions


def text_dialog(parent, title, label, value='', *, multiline=False):
    dialog = wx.TextEntryDialog(parent, label, title, value,
        style=wx.OK | wx.CANCEL | (wx.TE_MULTILINE if multiline else 0))
    try:
        return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def show_text(parent, title, text):
    dialog = wx.Dialog(parent, title=title, size=(800, 600))
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        reader = wx.TextCtrl(dialog, value=text, style=wx.TE_READONLY | wx.TE_MULTILINE)
        reader.SetName(title)
        layout.Add(reader, 1, wx.EXPAND | wx.ALL, 8)
        back = wx.Button(dialog, wx.ID_CANCEL, '&Close')
        layout.Add(back, 0, wx.ALL, 8)
        dialog.SetSizer(layout)
        reader.SetInsertionPoint(0)
        reader.SetFocus()
        dialog.ShowModal()
    finally:
        dialog.Destroy()


def format_topic_results(rows):
    """Readable source slices and notes, without dataclass/debug representations."""
    sections = []
    for number, hit in enumerate(rows,1):
        evidence = hit.evidence
        parts = [f'Result {number}. Match in ' + ('research note.' if hit.matched_field == 'note' else 'quotation.')]
        for anchor in evidence.anchors:
            parts.extend(['Source: ' + format_citation(anchor), 'Exact quotation:', anchor.quote])
        parts.extend(['Research note:', evidence.note or '(No note)'])
        sections.append('\n\n'.join(parts))
    return '\n\n'.join(sections) if sections else 'No matching saved evidence.'


class DesktopSearchPanel(PagedSearchPanel):
    MODES = ('phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced',
             'indexed_thematic', 'indexed_semantic')

    def __init__(self, parent, frame, services):
        self.frame = frame
        self.bound_library = frame.library
        self.bound_workspace,self.bound_topic = services.workspace,services.topic
        self.results = {}
        super().__init__(parent, services.search, services.load_context,
                         verified_copy=services.verified_copy)
        self.retrieval.SetItems(['Exact phrase', 'Whole word', 'All words on one page',
                                 'Thematic (local keywords)', 'Semantic (local model)',
                                 'Advanced (AND, OR, NOT, NEAR)',
                                 'Indexed keywords (whole selected scope)',
                                 'Indexed semantic (bounded candidate fusion)'])
        self.retrieval.SetSelection(0)
        # Source presentation is independent from retrieval. These offsets also
        # identify the quotation used by copying, saved evidence and More.
        self.filters = {}
        form = wx.FlexGridSizer(cols=2, hgap=8, vgap=4)
        form.AddGrowableCol(1)
        self.collection_ids = [None]
        self.collection = wx.Choice(self, choices=['All books in this library'])
        for identity, name in frame.library.collections(services.workspace):
            self.collection_ids.append(identity)
            self.collection.Append(f'Collection: {name}')
        self.collection.SetSelection(0)
        self.collection.SetName('Search collection')
        form.Add(wx.StaticText(self, label='Search collection'))
        form.Add(self.collection, 0, wx.EXPAND)
        for key, label in [('author', 'Author contains'), ('title', 'Title contains'),
                           ('language', 'Language code'), ('edition', 'Edition')]:
            control = wx.TextCtrl(self)
            control.SetName(label)
            self.filters[key] = control
            form.Add(wx.StaticText(self, label=label))
            form.Add(control, 0, wx.EXPAND)
        self.GetSizer().Insert(0, form, 0, wx.EXPAND | wx.ALL, 4)
        self.collection.MoveBeforeInTabOrder(self.query)
        previous = self.collection
        for control in self.filters.values():
            control.MoveAfterInTabOrder(previous)
            previous = control
        self.query.MoveAfterInTabOrder(previous)
        self.advanced_builder = wx.Button(self, label='Build &advanced query')
        self.advanced_builder.Bind(wx.EVT_BUTTON, self.on_build_query)
        self.GetSizer().Insert(3, self.advanced_builder, 0, wx.ALL, 4)
        self.advanced_builder.MoveAfterInTabOrder(self.query)
        self.retrieval.MoveAfterInTabOrder(self.advanced_builder)
        self.prepare_index = wx.Button(self, label='Prepare or resume selected-scope index')
        self.prepare_index.SetName('Prepare or resume selected-scope index')
        self.prepare_index.Bind(wx.EVT_BUTTON, self.on_prepare_index)
        self.GetSizer().Insert(4, self.prepare_index, 0, wx.ALL, 4)
        self.prepare_index.MoveAfterInTabOrder(self.retrieval)
        self.reset_index = wx.Button(self, label='Clear derived search indexes...')
        self.reset_index.SetName('Clear derived search indexes')
        self.reset_index.Bind(wx.EVT_BUTTON, self.on_reset_index)
        self.GetSizer().Insert(5, self.reset_index, 0, wx.ALL, 4)
        self.reset_index.MoveAfterInTabOrder(self.prepare_index)
        save = wx.Button(self, label='Save selected quotation to &topic')
        save.Bind(wx.EVT_BUTTON, self.save_selected)
        self.GetSizer().Add(save, 0, wx.ALL, 4)
        review = wx.Button(self,label='Record independent review of selected PDF page')
        review.Bind(wx.EVT_BUTTON, self.review_selected)
        self.GetSizer().Add(review,0,wx.ALL,4)
        original = wx.Button(self, label='Open &original source file')
        original.Bind(wx.EVT_BUTTON, self.open_original)
        self.GetSizer().Add(original, 0, wx.ALL, 4)
        pages = wx.BoxSizer(wx.HORIZONTAL)
        self.previous_search_page = wx.Button(self, label='Previous search page')
        self.next_search_page = wx.Button(self, label='Next search page')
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

    def on_build_query(self, event=None):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        workspace = self.model.workspace
        if not workspace or workspace != self.bound_workspace:
            self.status.ChangeValue('Open a library before building a search query.')
            self.query.SetFocus()
            return
        from carr_library.ui.advanced_search import show_query_builder
        query = show_query_builder(self, current_query=self.query.GetValue())
        if query is None:
            self.query.SetFocus()
            return
        if self.model.workspace != workspace or self.frame.library is not self.bound_library:
            self.frame.report('The library changed. Open its Search section again.')
            return
        self.retrieval.SetSelection(self.MODES.index('advanced'))
        self.query.ChangeValue(query)
        self.on_options_changed()
        self.status.ChangeValue('Advanced query ready. Press Enter in the query field to search the selected library.')
        self.query.SetFocus()

    def on_prepare_index(self, event=None):
        """Run committed bounded checkpoints on the current shared worker."""
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        workspace = self.model.workspace
        if (not workspace or workspace != self.bound_workspace
                or self.frame.library is not self.bound_library):
            self.status.ChangeValue('Open the current library before preparing its search index.')
            self.status.SetFocus()
            return
        selected = self.retrieval.GetSelection()
        if not 0 <= selected < len(self.MODES) or self.MODES[selected] not in (
                'indexed_thematic', 'indexed_semantic'):
            self.status.ChangeValue('Choose Indexed keywords or Indexed semantic, then prepare that selected scope.')
            self.retrieval.SetFocus()
            return
        semantic = self.MODES[selected] == 'indexed_semantic'
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            self.status.ChangeValue('Choose a search collection first.')
            self.collection.SetFocus()
            return
        options = {key: control.GetValue().strip() or None for key, control in self.filters.items()}
        options['collection'] = self.collection_ids[index]
        self.on_options_changed()
        epoch, library, frame = self._context_epoch, self.bound_library, self.frame
        committed = []

        def current():
            # These are captured Python owner fields, never native control reads.
            return (not getattr(frame, '_closing', False) and frame.library is library
                    and self._context_epoch == epoch and self.model.workspace == workspace)

        def stopped():
            return frame.cancel_event.is_set() or not current()

        def progress(status):
            committed[:] = [status]
            from carr_library.progress import report_progress
            try:
                report_progress(phase='Preparing selected-scope search index',
                    message=f'{status.indexed_pages} of {status.total_pages} sources durably indexed.',
                    completed=status.indexed_pages, total=status.total_pages,
                    total_changed_reason='The exact selected catalog scope.')
            except Exception:
                # Progress presentation cannot revoke a durable checkpoint.
                pass

        def run():
            from time import monotonic
            deadline, generation = monotonic() + 600.0, None
            while True:
                if stopped():
                    raise InterruptedError('Selected-scope index preparation was cancelled.')
                remaining = deadline - monotonic()
                if remaining <= 0:
                    if committed:
                        return committed[-1]
                    raise TimeoutError('The index preparation action reached its deadline.')
                status = library.index_search_scope(workspace, semantic=semantic, **options,
                    timeout=min(60.0, remaining), cancelled=stopped, on_progress=progress,
                    expected_generation=generation)
                generation = status.generation
                if status.complete:
                    return status

        def done(status):
            if not current():
                return
            message = (f'{status.indexed_pages} of {status.total_pages} sources and '
                       f'{status.indexed_windows} semantic windows durably indexed. ')
            message += ('The selected generation is complete; choose Search.'
                        if status.complete else
                        'Preparation is partial; choose Prepare or resume to continue the same scope.')
            if semantic:
                message += ' Semantic search ranks a bounded candidate union, not every possible semantic match.'
            self.status.ChangeValue(message)
            self.status.SetInsertionPoint(0)
            self.status.SetFocus()

        def failed(error):
            if not current():
                return
            message = f'Index preparation stopped: {error}'
            if committed:
                status = committed[-1]
                message += (f' The last committed checkpoint retains {status.indexed_pages} of '
                            f'{status.total_pages} sources. Choose Prepare or resume for the current scope.')
            self.status.ChangeValue(message)
            self.status.SetInsertionPoint(0)
            self.status.SetFocus()

        frame.run_job('Preparing the selected search scope', run, done, failed=failed)

    def on_reset_index(self, event=None):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        frame, library, workspace = self.frame, self.bound_library, self.model.workspace
        if (not workspace or workspace != self.bound_workspace
                or frame.library is not library or getattr(frame, '_closing', False)):
            return
        from carr_library.audio.jobs import checked_directory
        try:
            root = checked_directory(library.root)
            info = root.stat()
            binding = str(root), info.st_dev, info.st_ino
        except (OSError, ValueError) as error:
            frame.report(str(error))
            return
        before_epoch = self._context_epoch

        def current():
            return (not getattr(frame, '_closing', False) and frame.library is library
                    and library.root == root and self.model.workspace == workspace)

        answer = wx.MessageBox(
            'Clear every derived search-index generation for all libraries in this data folder?\n\n'
            + str(root) + '\n\nOriginals, catalog, research evidence and the embedding cache are preserved. '
            'Indexes must be prepared again. Unknown or linked content will be preserved and reported.',
            'Clear derived search indexes', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if answer != wx.YES:
            return
        try:
            after = checked_directory(library.root).stat()
            same = ((str(library.root), after.st_dev, after.st_ino) == binding)
        except (OSError, ValueError):
            same = False
        if not current() or self._context_epoch != before_epoch or not same:
            if not getattr(frame, '_closing', False):
                frame.report('The reviewed data folder or search selection changed. Review reset again.')
            return
        self.on_options_changed()
        epoch = self._context_epoch

        def stopped():
            return frame.cancel_event.is_set() or not current() or self._context_epoch != epoch

        def done(result):
            if not current() or self._context_epoch != epoch:
                return
            self.status.ChangeValue(f'Cleared {result.deleted_generations} derived index generations '
                f'({result.deleted_files} files). Original sources and research data were preserved. '
                'Choose an indexed mode and Prepare or resume to rebuild the selected scope.')
            self.status.SetFocus()

        def failed(error):
            if not current() or self._context_epoch != epoch:
                return
            self.status.ChangeValue(f'Index reset stopped: {error} '
                'Some known index files may already have been removed; remaining content was not declared cleared. '
                'After resolving the reported condition, review Clear derived search indexes again.')
            self.status.SetFocus()

        frame.run_job('Clearing explicitly reviewed derived search indexes',
            lambda: library.reset_search_indexes(timeout=60.0, cancelled=stopped,
                                                  expected_root=binding),
            done, failed=failed)

    def on_options_changed(self, event=None):
        """Discard old results when query, filters or presentation change."""
        self._navigation().reset()
        self._paging_controls()
        self._context_epoch += 1
        self.model.clear()
        self.results.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        self.status.ChangeValue('Search options changed. Choose Search to load matching source excerpts.')
        if event is not None:
            event.Skip()

    def refresh_collections(self):
        self._navigation().reset()
        self._paging_controls()
        index = self.collection.GetSelection()
        selected = self.collection_ids[index] if 0 <= index < len(self.collection_ids) else None
        pairs = tuple(self.frame.library.collections(self.model.workspace))
        self.collection_ids = [None] + [identity for identity, name in pairs]
        self.collection.SetItems(['All books in this library'] +
                                 [f'Collection: {name}' for identity, name in pairs])
        self.collection.SetSelection(self.collection_ids.index(selected) if selected in self.collection_ids else 0)
        self._context_epoch += 1
        self.model.clear()
        self.results.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        self.status.ChangeValue('Collections refreshed. Search again using the current selection.' if selected in self.collection_ids else
                                'The selected collection is no longer available. Choose a collection and search again.')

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
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        workspace = self.model.workspace
        query = self.query.GetValue().strip()
        if not workspace or workspace != self.bound_workspace or not query:
            self.status.ChangeValue('Select a library and enter a query.')
            self.query.SetFocus()
            return
        retrieval = self.retrieval.GetSelection()
        if not 0 <= retrieval < len(self.MODES):
            self.status.ChangeValue('Choose a search mode first.')
            self.retrieval.SetFocus()
            return
        mode = self.MODES[retrieval]
        if mode == 'advanced':
            from carr_library.search.advanced import compile_query
            try:
                compile_query(query)
            except ValueError as exc:
                self.status.ChangeValue(f'Invalid advanced query: {exc}')
                self.status.SetInsertionPoint(0)
                self.status.SetFocus()
                return
        presentation = self.result_mode.GetSelection()
        if not 0 <= presentation < 2:
            self.status.ChangeValue('Choose Short quotations or Thematic excerpts first.')
            self.result_mode.SetFocus()
            return
        result_mode = ('short', 'thematic')[presentation]
        options = {key: control.GetValue().strip() or None for key, control in self.filters.items()}
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            self.status.ChangeValue('Choose a search collection first.')
            self.collection.SetFocus()
            return
        options['collection'] = self.collection_ids[index]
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
                r.author, r.edition, r.page, r.quote, r.citation) for r in rows))
            self.grid.refresh()
            info = (f'Search page {navigation.number}: {len(rows)} results. '
                    f'Inspected {page.scanned_segments} source segments; '
                    f'the catalog scope contains {page.scope_editions} editions. ')
            if mode.startswith('indexed_'):
                if page.next_cursor is not None:
                    info += 'More ranked candidates remain; choose Next search page.'
                elif page.exhaustion == 'candidate_pool':
                    info += 'This bounded semantic candidate union is exhausted; this is not every possible semantic match.'
                else:
                    info += 'All matching sources in this selected index have been visited.'
                info += ' ' + page.ordering
            else:
                info += ('More sources may remain; choose Next search page.' if page.next_cursor is not None
                         else 'The selected source search is complete.')
            if rows:
                info += (' Short source quotations.' if result_mode == 'short' else
                         ' Expanded source excerpts from the matching page or text segment.')
                if not mode.startswith('indexed_'):
                    info += ' ' + page.ordering
            if notes:
                info += ' ' + ' '.join(dict.fromkeys(notes))
            if mode == 'advanced':
                info += (' Conditions are checked on one page or text segment at a time. '
                         'A short excerpt may show only part of the matching text; More opens that source page.')
            if any(not r.verified for r in rows):
                info += ' Some extracted texts need independent review before quotation or export.'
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
                self.status.ChangeValue(f'Search page failed: {exc}')
                self.status.SetFocus()

        search = (self.bound_library.search_indexed_page if mode.startswith('indexed_')
                  else self.bound_library.search_page)
        retrieval_mode = mode.removeprefix('indexed_')
        self.frame.run_job('Searching the selected library', lambda: search(
            workspace, query, mode=retrieval_mode, result_mode=result_mode, cancelled=self.frame.cancel_event.is_set,
            authorized_topic=self.bound_topic, on_status=notes.append, cursor=continuation, **options), done,
            failed=failed)

    def on_more(self, event):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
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
                    show_text(self,'Extracted source text — review required',value)
                else:
                    show_page_context(self,identity,current_selection,self._load_context,
                                      initial_context=value,run_job=self.frame.run_job)
                if current_selection() == identity:
                    self.grid.control.SetFocus()
                    self._refresh_details()

            self.frame.run_job('Loading original source context',load,done)
        except Exception as exc:
            self.status.ChangeValue(str(exc))
            self.status.SetFocus()

    def copy(self,field):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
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
                    self.status.ChangeValue('Copy cancelled. Nothing copied.')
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
                    self.status.ChangeValue('Copied ' + field if persisted else
                        'Copied ' + field + '; paste before closing because availability after exit is not confirmed.')
                except Exception as exc:
                    self.status.ChangeValue(f'Copy failed: {exc}')
                self.status.SetFocus()

            self.frame.run_job('Verifying quotation for copy',verify,done)
        except Exception as exc:
            self.status.ChangeValue(f'Nothing copied: {exc}')
            self.status.SetFocus()

    def open_original(self, event):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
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
            self.status.ChangeValue(f'Original not opened: {exc}')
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
            self.status.ChangeValue(f'Opened a viewing copy of {source.title}. '
                f'Source location: {source.locator.display()}. '
                'Use the external viewer to navigate to this location. '
                'The retained original is unchanged.')
            self.status.SetFocus()

        def failed(error):
            if getattr(self.frame, '_closing', False):
                return
            self.status.ChangeValue(f'Original not opened: {error}')
            self.status.SetFocus()

        self.frame.run_job('Preparing and verifying original source file', prepare, ready, failed=failed)

    def save_selected(self, event):
        if self.frame.working:
            self.frame.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        try:
            hit = self.selected()
            if hit.workspace != self.bound_workspace or hit.workspace != self.model.workspace:
                raise ValueError('Select one result in the active library.')
            topics = tuple(self.frame.library.topics(hit.workspace))
            if not topics:
                self.status.ChangeValue('Create a research topic in Topics and Sections first.')
                self.status.SetFocus()
                return
            selected_topic = self.frame.active[1] if self.frame.active else None
            if selected_topic is None:
                labels = scope_labels((hit.workspace, t.id, t.name) for t in topics)
                dialog = wx.SingleChoiceDialog(self, 'Choose the research topic for this quotation.',
                                              'Save quotation', labels)
                try:
                    if dialog.ShowModal() != wx.ID_OK:
                        return
                    index = dialog.GetSelection()
                    if type(index) is not int or not 0 <= index < len(topics):
                        raise ValueError('Choose a research topic for this quotation.')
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
                self.status.ChangeValue('Quotation saved. Open its topic to add research notes.')
                self.status.SetFocus()

            self.frame.run_job('Saving verified quotation',save,done)
        except Exception as exc:
            self.status.ChangeValue(f'Quotation not saved: {exc}')
            self.status.SetFocus()

    def review_selected(self,event):
        self.frame.source_review_actions.review(event)


class DesktopFrame(WorkspaceFrame):
    def __init__(self, library, remember_data_dir=None, *, trust_controller=None):
        if trust_controller is not None:
            from ..security.controller import TrustController
            if not isinstance(trust_controller, TrustController):
                raise TypeError('Use the explicit trusted-client controller for this installation.')
        self.trust_controller = trust_controller
        self.library = library
        self.remember_data_dir = remember_data_dir
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='library')
        self.cancel_event = threading.Event()
        self.working = False
        self._closing = False
        super().__init__(None, library.list_scopes, self._bind)
        self.SetTitle('Resonance')
        self.SetMinSize((760, 650))
        self._menus()
        from .operation_progress import install_operation_progress
        install_operation_progress(self)
        from .productivity import install_productivity_actions
        keyboard = install_productivity_actions(self)
        if self.scopes:
            self.choice.SetSelection(0)
            self.open_selected()
        else:
            self.status.SetValue('Welcome. Choose Library, New library to begin. All books stay on this computer.')
        if getattr(library,'semantic_notice',None):
            self.report(library.semantic_notice)
        if keyboard.load_notice:
            self.report(keyboard.load_notice)

    def ocr_language_models(self, event):
        if self.working:
            self.report('Wait for the current operation or cancel it before changing OCR models.')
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
                ('Build advanced query\tCtrl+Alt+Q', self.build_advanced_query),
                ('Prepare or resume selected-scope index', self.prepare_search_index),
                ('Clear derived search indexes...', self.reset_search_index),
                ('Edit selected evidence tags',self.edit_tags),
                ('Save a topic search', self.save_query), ('Run a saved topic search', self.run_saved_query),
                ('Refresh libraries and topics\tF5', self.refresh_scopes)]),
            ('&Academic', [('Academic library...\tCtrl+Shift+B', self.open_academic_library),
                ('DOI lookup and open-access sources...', lambda event: show_acquisition_dialog(self)),
                ('Add selected book to academic library', self.add_selected_book_reference)]),
            ('&Help', [('Keyboard guide\tF1', self.help),
                ('Document formats', lambda event: show_text(self, 'Document formats', supported_formats_text())),
                ('Check this installation', self.check_installation)])]
        for label, actions in menus:
            menu = wx.Menu()
            for title, handler in actions:
                item = menu.Append(wx.ID_ANY, title)
                self.Bind(wx.EVT_MENU, handler, item)
                if handler == self.prepare_search_index:
                    from .command_registry import CommandSpec
                    from .keyboard_settings import register_menu_command
                    register_menu_command(self, CommandSpec('research.prepare_index',
                        'Prepare or resume selected-scope index'), item)
                if handler == self.reset_search_index:
                    from .command_registry import CommandSpec
                    from .keyboard_settings import register_menu_command
                    register_menu_command(self, CommandSpec('research.reset_index',
                        'Clear derived search indexes'), item)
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
        install_transcription_actions(self)
        install_engine_settings_actions(self)
        install_operations_actions(self)
        install_reading_import_actions(self)
        install_trust_actions(self)
        install_portable_sync_actions(self)
        install_incremental_backup(self)

    def build_advanced_query(self, event=None):
        if self.working:
            self.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        if self.book is not None and self.active is not None:
            for index in range(self.book.GetPageCount()):
                panel = self.book.GetPage(index)
                if isinstance(panel, DesktopSearchPanel):
                    # Showing Search keeps any unsaved research note intact.
                    self.book.ChangeSelection(index)
                    panel.on_build_query(event)
                    return
        self.report('Open a library or research topic before building a query.')

    def prepare_search_index(self, event=None):
        if self.working:
            self.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        if self.book is not None and self.active is not None:
            for index in range(self.book.GetPageCount()):
                panel = self.book.GetPage(index)
                if isinstance(panel, DesktopSearchPanel):
                    self.book.ChangeSelection(index)
                    panel.on_prepare_index(event)
                    return
        self.report('Open a library before preparing its selected search scope.')

    def reset_search_index(self, event=None):
        if self.working:
            self.report('An operation is already running. Wait or choose Cancel current operation.')
            return
        if self.book is not None and self.active is not None:
            for index in range(self.book.GetPageCount()):
                panel = self.book.GetPage(index)
                if isinstance(panel, DesktopSearchPanel):
                    self.book.ChangeSelection(index)
                    panel.on_reset_index(event)
                    return
        self.report('Open a library before reviewing the derived-index reset.')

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
                             r.edition, r.page, r.quote, r.citation) for r in rows)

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
                self.report(f'Search collections unavailable: {exc}')

    def report(self, text):
        self.status.SetValue(text)
        self.status.SetFocus()

    def cancel_current_operation(self, event=None):
        self.cancel_event.set()
        progress = getattr(self, 'operation_progress', None)
        if progress is not None:
            progress.request_cancel()
        self.report('Cancellation requested. Waiting for the operation to stop or save its result.')

    def run_job(self, title, operation, done=None, failed=None, *, progress_total=None, progress_unit='items'):
        if self._closing:
            return
        if self.working:
            self.report('An operation is already running. Wait or choose Cancel current operation.')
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

        self.working = self.busy = True
        self.cancel_event.clear()
        self.cancel_button.Enable()
        self.choice.Disable()
        if self.book is not None:
            self.book.Disable()
        for i in range(self.menu_bar.GetMenuCount()):
            # Read-only help and the explicit progress query stay available
            # while write commands and scoped navigation are disabled.
            keep_help = progress is not None and i == self.menu_bar.FindMenu('Help')
            self.menu_bar.EnableTop(i, keep_help)
        self.report(title + '…')
        try:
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
            self._finish_job_controls()
            if progress is not None and token is not None:
                observe(lambda: progress.fail(exc, token=token))
            self.report(f'{title}: could not start: {exc}')
            if failed is not None:
                failed(exc)
            return

        def finish(future):
            if self._closing:
                return
            def apply():
                if self._closing or getattr(self, 'library', None) is not library:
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
                    self.report(f'{title}: {exc}')
                    if failed is not None:
                        failed(exc)
                    return
                summary = title + (': result returned.' if progress is not None else ': complete.')
                if progress is not None and token is not None and progress_error is None:
                    outcome = observe(lambda: progress.finish_result(result,
                        cancelled=self.cancel_event.is_set(), token=token))
                    if outcome is not None:
                        description = observe(lambda: outcome.text)
                        if isinstance(description, str):
                            summary = description
                    if progress_error is None:
                        observe(progress.tick)
                if progress_error is not None:
                    summary += ' Progress reporting is unavailable.'
                try:
                    if done is not None and getattr(self, 'status', None) is not None:
                        # The result callback owns its panel/reader focus.
                        self.status.SetValue(summary)
                    else:
                        self.report(summary)
                    if done is not None:
                        done(result)
                except Exception as exc:
                    # The service already returned; a display error cannot
                    # retroactively undo or misreport its durable result.
                    self.report(f'{title}: result returned, but its display failed: {exc}')
                    if failed is not None:
                        failed(exc)
            wx.CallAfter(apply)
        future.add_done_callback(finish)
        return future

    def _finish_job_controls(self):
        self.working = self.busy = False
        self.cancel_button.Disable()
        self.choice.Enable()
        if self.book is not None:
            self.book.Enable()
        for i in range(self.menu_bar.GetMenuCount()):
            self.menu_bar.EnableTop(i, True)

    def _open_workspace(self, workspace, topic=None):
        self.refresh_scopes()
        if (workspace, topic) in self.scopes:
            self.choice.SetSelection(self.scopes.index((workspace, topic)))
            self.open_selected()

    def _open_data_root(self,path):
        path = Path(path)
        if not (path / 'library.sqlite').is_file():
            raise ValueError('Choose an existing research-library data folder containing library.sqlite.')
        if not self._confirm():
            return False
        candidate = LibraryApp(path,semantic_ranker=self.library.semantic_ranker)
        if self.remember_data_dir is not None:
            self.remember_data_dir(candidate.root)
        self._drop()
        self.library = candidate
        progress = getattr(self, 'operation_progress', None)
        if progress is not None:
            progress.change_root()
        if getattr(self, 'keyboard_commands', None) is not None:
            self.keyboard_commands.change_root(candidate.root)
        self.list_scopes = candidate.list_scopes
        keyboard = getattr(self, 'keyboard_commands', None)
        keyboard_notice = keyboard.load_notice if keyboard is not None else ''
        self.refresh_scopes()
        if self.scopes:
            self.choice.SetSelection(0)
            self.open_selected()
        self.report(f'Opened library folder: {candidate.root}' + ('\n' + keyboard_notice if keyboard_notice else ''))
        return True

    def open_library_folder(self,event):
        dialog = wx.DirDialog(self,'Choose an existing research-library data folder')
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        try:
            self._open_data_root(path)
        except Exception as exc:
            self.report(f'Library folder was not opened: {exc}')

    def new_library(self, event):
        name = text_dialog(self, 'New library', 'Library name')
        if name is not None:
            description = text_dialog(self, 'New library', 'Library description (optional)',
                                      multiline=True)
            if description is None:
                return
            try:
                self._open_workspace(self.library.create_workspace(name, description))
            except Exception as exc:
                self.report(str(exc))

    def rename_library(self, event):
        try:
            workspace = self._workspace()
            current = next(w for w in self.library.workspaces() if w.id == workspace)
            name = text_dialog(self, 'Rename library', 'Library name', current.name)
            if name is not None:
                description = text_dialog(self, 'Describe library', 'Library description (optional)',
                                          current.description, multiline=True)
                if description is None:
                    return
                self.library.rename_workspace(workspace, name, description)
                self.refresh_scopes()
        except Exception as exc:
            self.report(str(exc))

    def archive_library(self, event):
        try:
            workspace = self._workspace()
            name = next(w.name for w in self.library.workspaces() if w.id == workspace)
            if wx.MessageBox(f'Archive library "{name}"? Its sources and notes will be preserved.',
                'Archive library', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
                return
            if not self._confirm():
                return
            self.library.archive_workspace(workspace)
            self.refresh_scopes()
        except Exception as exc:
            self.report(str(exc))

    def unarchive_library(self, event):
        rows = [w for w in self.library.workspaces(include_archived=True) if w.archived]
        if not rows:
            self.report('There are no archived libraries.')
            return
        dialog = wx.SingleChoiceDialog(self, 'Choose a library to restore.', 'Archived libraries', [w.name for w in rows])
        try:
            if dialog.ShowModal() == wx.ID_OK:
                workspace = rows[dialog.GetSelection()].id
                self.library.restore_workspace(workspace)
                self._open_workspace(workspace)
        finally:
            dialog.Destroy()

    def import_center(self, event=None):
        try:
            from .import_center import show_import_center
            show_import_center(self, self._workspace())
        except Exception as exc:
            self.report(str(exc))

    def import_books(self, event):
        try:
            workspace = self._workspace()
        except ValueError as exc:
            self.report(str(exc))
            return
        dialog = wx.FileDialog(self, 'Import locally owned books',
            wildcard=file_dialog_wildcard(),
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
            self.report(f'Import not started: {exc}')
            return
        if config is None:
            self.report('Import cancelled.')
            return
        def done(rows):
            completed = sum(r['state'] == 'complete' for r in rows)
            self.report(f'{completed} of {len(rows)} books imported. ' +
                ' '.join(f'{r["file"]}: {r["state"].replace("_", " ")}. ' +
                         (r.get('message') or r.get('error') or '')
                         for r in rows if r['state'] != 'complete') +
                (' Choose Library, Review pending imported page to check quarantined OCR text.'
                 if any(r['state'] == 'quarantined' for r in rows) else ''))
            if self.book is not None:
                self.book.GetPage(1).refresh()
            if any(row.get('warnings') for row in rows):
                from .import_center import row_details
                report = '\n\n'.join(row_details(dict(file=row['file'], state=row['state'],
                    message=row.get('message', ''), result=row)) for row in rows)
                show_text(self, 'Import details', report)
        library = self.library
        def import_selected():
            from ..progress import report_progress
            return library.import_files(workspace, paths, cancelled=self.cancel_event.is_set, config=config,
                progress=lambda completed, total, phase: report_progress(
                    completed=completed, total=total, phase=phase))
        self.run_job('Importing books', import_selected, done, progress_unit='files')

    def add_text(self, event):
        try:
            workspace = self._workspace()
            title = text_dialog(self, 'Add original text', 'Source title')
            if title is None:
                return
            text = text_dialog(self, 'Original source text', 'Enter the original text exactly. Notes belong in Evidence and Notes.', multiline=True)
            if text is None:
                return
            self.run_job('Saving original text', lambda: self.library.add_text(workspace, title, text),
                         lambda r: self.book.GetPage(1).refresh() if self.book else None)
        except Exception as exc:
            self.report(str(exc))

    def resume_import(self,event):
        try:
            workspace = self._workspace()
            rows = tuple(row for row in self.library.import_requests(workspace)
                         if row['state'] not in ('complete','superseded'))
            if not rows:
                self.report('There are no interrupted imports in this library.')
                return
            dialog = wx.SingleChoiceDialog(self,'Choose an import to resume from its retained original.',
                'Resume import',[f'{i}. {row["file"]}: {row["state"].replace("_"," ")}' for i,row in enumerate(rows,1)])
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                selected = rows[dialog.GetSelection()]
            finally:
                dialog.Destroy()
            def done(result):
                state = result['state'].replace('_',' ')
                self.report(f'Import {state}. ' + (result.get('message') or result.get('error') or '') +
                    (' Choose Library, Review pending imported page to check this page.'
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
                self.report('There are no pending imported pages in this library.')
                return
            dialog = wx.SingleChoiceDialog(self,'Choose the import whose current page you want to review.',
                'Review imported page',[f'{i}. {row["file"]}: {row["state"].replace("_"," ")}'
                                        for i,row in enumerate(rows,1)])
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                selected = rows[dialog.GetSelection()]
            finally:
                dialog.Destroy()
            request_id = selected['request_id']

            def prepared(page):
                if page is None:
                    self.report('This import has no page awaiting review. Choose Resume interrupted import to continue it.')
                    return
                show_text(self,'Imported page to compare with the original',
                    f'{selected["file"]}\nPhysical PDF page {page["physical"]}\n\n'
                    'Compare the entire extracted text below with the same physical page of the original PDF.\n\n' +
                    page['raw_text'])
                if wx.MessageBox('Have you independently compared all the extracted text with this original PDF page? '
                        'Confirm only after that comparison. Printed page numbers remain unverified.',
                        'Confirm independent imported-page review',
                        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,self) != wx.YES:
                    return
                reviewer = text_dialog(self,'Independent page review','Reviewer name')
                if reviewer is None:
                    return

                def approve_and_resume():
                    self.library.confirm_import_review(workspace,request_id,reviewer,
                        confirmed=True,expected_checksum=page['checksum'], cancelled=self.cancel_event.is_set)
                    return self.library.resume_import(workspace,request_id,
                        cancelled=self.cancel_event.is_set)

                def resumed(result):
                    if result['state'] == 'complete':
                        message = 'Page review saved. The imported book is ready to search.'
                    elif result['state'] == 'quarantined':
                        message = ('Page review saved. Another page needs independent review. '
                                   'Choose Library, Review pending imported page again.')
                    else:
                        message = ('Page review saved. Import ' + result['state'].replace('_',' ') + '. ' +
                                   (result.get('message') or result.get('error') or '') +
                                   ' Choose Resume interrupted import when ready.')
                    self.report(message)
                    if self.book is not None:
                        self.book.GetPage(1).refresh()

                self.run_job('Saving page review and resuming import',approve_and_resume,resumed)

            self.run_job('Preparing imported page for review',
                lambda: self.library.pending_review(workspace,request_id,
                    cancelled=self.cancel_event.is_set),prepared)
        except Exception as exc:
            self.report(f'Imported page review was not started: {exc}')

    def edit_metadata(self, event):
        edit_selected_book(self)

    def edit_tags(self,event):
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
                workspace,topic,row.evidence_id,names),lambda result: self.report('Evidence tags saved. Your research note is unchanged.'))
        except Exception as exc:
            self.report(str(exc))

    def export_topic(self, event):
        try:
            workspace, topic = self._topic()
            library = self.library
            formats = ('markdown', 'text', 'ris', 'bibtex', 'csv', 'docx', 'html')
            extensions = ('.md', '.txt', '.ris', '.bib', '.csv', '.docx', '.html')
            dialog = wx.FileDialog(self, 'Export topic', defaultFile='research-topic',
                wildcard='Markdown (*.md)|*.md|Plain text (*.txt)|*.txt|RIS (*.ris)|*.ris|BibTeX (*.bib)|*.bib|CSV (*.csv)|*.csv|Word document (*.docx)|*.docx|HTML document (*.html)|*.html',
                style=wx.FD_SAVE)
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                path = Path(dialog.GetPath())
                selected = dialog.GetFilterIndex()
                if not 0 <= selected < len(formats):
                    raise ValueError('Choose an export format.')
                format, extension = formats[selected], extensions[selected]
            finally:
                dialog.Destroy()
            if not path.suffix:
                # Some native save dialogs append the filter's extension and
                # others do not. Capture and confirm the actual target below.
                path = path.with_suffix(extension)
            elif format in ('docx', 'html') and path.suffix.lower() != extension:
                raise ValueError(f'The selected format needs a {extension} filename. '
                                 'Export again with the matching filename or file type.')

            def selected_scope():
                if self.library is not library or self.active != (workspace, topic):
                    raise ValueError('The selected library or topic changed. Export again from the intended topic.')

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
                    raise TimeoutError('Export cancelled; the destination was not changed.')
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
                self.report(export_completion(message, result))

            self.run_job('Exporting verified topic',export,done,
                         lambda error: self.report(f'Export not completed: {error}'))
        except Exception as exc:
            self.report(f'Export not completed: {exc}')

    def save_query(self, event):
        try:
            workspace, topic = self._topic()
            name = text_dialog(self, 'Save topic search', 'Name for this saved search')
            if name is None:
                return
            query = text_dialog(self, 'Save topic search', 'Words to search in saved quotations')
            if query is not None:
                self.library.save_query(workspace, topic, name, query)
                self.report('Topic search saved.')
        except Exception as exc:
            self.report(str(exc))

    def run_saved_query(self, event):
        try:
            workspace, topic = self._topic()
            with self.library.evidence_transaction(workspace) as store:
                rows = SavedTopicQueries(store).list_queries(topic)
            if not rows:
                self.report('No saved searches in this topic.')
                return
            dialog = wx.SingleChoiceDialog(self, 'Choose a saved search.', 'Topic searches', [r.name for r in rows])
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                query = rows[dialog.GetSelection()]
            finally:
                dialog.Destroy()
            def done(result):
                if self.active != (workspace, topic):
                    return
                show_text(self, query.name, format_topic_results(result))
                self.status.SetFocus()
            self.run_job('Searching saved quotations', lambda: self.library.run_query(
                workspace, topic, query.id, cancelled=self.cancel_event.is_set), done)
        except Exception as exc:
            self.report(str(exc))

    def backup(self, event):
        from .backup_capacity import choose_backup_capacity
        library = self.library
        accepted, capacity_profile = choose_backup_capacity(self)
        if not accepted:
            return
        if self.library is not library:
            raise ValueError('The library folder changed. Choose the backup again.')
        dialog = wx.DirDialog(self, 'Choose a parent folder for a backup of libraries and retained import jobs')
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            parent = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        if self.library is not library:
            raise ValueError('The library folder changed. Choose the backup again.')
        from datetime import datetime
        destination = parent / ('ResearchLibrary-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        def done(checksum):
            show_text(self, 'Backup complete', f'Backup folder: {destination}\n\n'
                'All completed libraries, original files, saved evidence, notes, tags, searches, '
                'reading positions, bookmarks and saved reading-copy projects are included. '
                'Retained import jobs, required source snapshots and pending reviews are included. '
                'External model packs and credentials require separate recovery; inspect the manifest.\n\n'
                f'Keep this checksum separately; it is needed to verify a restore:\n{checksum}')
        def operation():
            if self.library is not library:
                raise ValueError('The library folder changed before backup started.')
            return library.backup(destination, capacity_profile=capacity_profile,
                                  cancelled=self.cancel_event.is_set)
        self.run_job('Backing up all libraries', operation, done)

    def restore_backup(self, event):
        dialog = wx.DirDialog(self, 'Select the backup folder')
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            source = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        checksum = text_dialog(self, 'Verify backup', 'Paste the manifest checksum saved when this backup was created.')
        if checksum is None:
            return
        dialog = wx.DirDialog(self, 'Choose a parent folder for the restored libraries')
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            parent = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        from datetime import datetime
        from ..library_backup import restore_backup
        destination = parent / ('ResearchLibrary-restored-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        def done(path):
            if wx.MessageBox('Backup restored successfully. Open the restored libraries now?',
                'Restore complete',wx.YES_NO | wx.ICON_QUESTION,self) == wx.YES:
                self._open_data_root(path)
            else:
                show_text(self,'Restore complete',f'Restored library folder: {path}\n\n'
                    'You can open it later through Library, Open existing library folder.')
        self.run_job('Restoring backup', lambda: restore_backup(source, destination, expected_manifest_sha256=checksum.strip(),
                cancelled=self.cancel_event.is_set),
            done)

    def check_installation(self, event):
        from ..__main__ import self_test
        self.run_job('Checking this installation', self_test,
            lambda result: show_text(self, 'Installation check', '\n'.join(result['checks']) + '\n\nAll checks passed.'))

    def open_academic_library(self, event):
        from .academic_library_dialog import open_academic_library
        open_academic_library(self)

    def add_selected_book_reference(self, event):
        from .academic_library_dialog import add_selected_book_reference
        add_selected_book_reference(self)

    def help(self, event):
        if getattr(self, 'keyboard_commands', None) is not None:
            show_text(self, 'Keyboard guide',
            'In the Search tab, choose Indexed keywords or Indexed semantic and Prepare or resume selected-scope index. '
            'Keyword pages visit all matching sources; semantic completion exhausts only its bounded candidate union. '
            'Preparation uses the current collection and metadata filters, can be cancelled, and resumes committed work. '
            'The local semantic model and optional native vector runtime must already be installed. '
            'Clear derived search indexes requires confirmation and retires indexes for all libraries in this data folder; '
            'original sources and research data remain.\n\n'
                + self.keyboard_commands.help_text())
            return
        show_text(self, 'Keyboard guide',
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
            'In the Search tab, choose Indexed keywords or Indexed semantic and Prepare or resume selected-scope index. '
            'Keyword pages visit all matching sources; semantic completion exhausts only its bounded candidate union. '
            'Preparation uses the current collection and metadata filters, can be cancelled, and resumes committed work. '
            'The local semantic model and optional native vector runtime must already be installed. '
            'Clear derived search indexes requires confirmation and retires indexes for all libraries in this data folder; '
            'original sources and research data remain.\n\n'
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
                self.report('An operation is running. Cancel it or wait before closing.')
                return
        super().on_close(event)
        if not event.GetVeto():
            self._closing = True
            self.cancel_event.set()
            progress = getattr(self, 'operation_progress', None)
            if progress is not None:
                progress.close()
            self.executor.shutdown(wait=False, cancel_futures=True)

