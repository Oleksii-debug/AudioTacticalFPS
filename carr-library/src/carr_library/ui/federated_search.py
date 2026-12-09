"""Explicit, keyboard-first search across selected local research libraries.

The dialog owns its result handles. It never changes the desktop's library,
topic, selection cache, or notebook, including an unsaved evidence note.
Native wx controls are imported only when the desktop command is opened.
"""
from dataclasses import dataclass

from ..search.federated import FEDERATED_MODES, FederatedSearch
from ..search.ranking import RANKINGS, RANKED_MODES, validate_ranking
from .research_actions import NativeDialogs
from .scope_bindings import scope_labels
from .search_labels import search_caption, search_accessible_name


MODES = FEDERATED_MODES
PRESENTATIONS = ('short', 'thematic')
LIMITS = (10, 25, 50, 100)


@dataclass(frozen=True)
class SearchOptions:
    workspaces: tuple[str, ...]
    query: str
    mode: str = 'phrase'
    result_mode: str = 'short'
    title: str | None = None
    author: str | None = None
    language: str | None = None
    edition: str | None = None
    limit_per_library: int = 50
    ranking: str = 'diverse'

    def validate(self, *, paged=False):
        maximum = 10000 if paged else 20
        if (not isinstance(self.workspaces, tuple) or not self.workspaces
                or len(self.workspaces) > maximum or len(set(self.workspaces)) != len(self.workspaces)):
            raise ValueError(f'Explicitly check between 1 and {maximum} libraries to search.')
        if not isinstance(self.query, str) or not self.query.strip():
            raise ValueError('Enter a search query.')
        if self.mode not in MODES or self.result_mode not in PRESENTATIONS:
            raise ValueError('Choose a retrieval method and result presentation.')
        validate_ranking(self.ranking, mode=self.mode)
        if type(self.limit_per_library) is not int or not 1 <= self.limit_per_library <= 100:
            raise ValueError('Choose between 1 and 100 results per library.')
        return self


def default_libraries(libraries, active):
    """An empty/currently unavailable scope never silently means all libraries."""
    current = active[0] if active is not None else None
    return tuple(row.id for row in libraries if row.id == current)


def result_label(hit, library_label=None, language='en'):
    from .search_result_notices import edition_display
    row = hit.result
    status = search_caption('Verified source' if row.verified is True else 'Unverified extraction', language)
    # Native list rows stay one line; the details preserve the complete values.
    return ' | '.join(' '.join(str(value).split()) for value in
                      (hit.library_name if library_label is None else library_label,
                       row.title, row.author, edition_display(row.edition, language), row.page, status))


def result_details(hit, language='en'):
    from .search_result_notices import (edition_display, factual_support_notice,
                                        retrieval_reason_notice, source_verification_notice)

    def caption(text):
        return search_caption(text, language)

    row = hit.result
    status = source_verification_notice(row.verified is True, language)
    return '\n\n'.join((f'{caption("Library")}: {hit.library_name}\n{caption("Library identifier")}: {row.workspace}',
        status, factual_support_notice(language),
        f'{caption("Title")}: {row.title}\n{caption("Author")}: {row.author}\n{caption("Edition")}: {edition_display(row.edition, language)}'
        f'\n{caption("Source location")}: {row.page}', caption('Source excerpt') + ':\n' + row.quote,
        caption('Citation') + ':\n' + row.citation,
        caption('Retrieval information') + ':\n' + (retrieval_reason_notice(row.reason, language) or caption('Source match'))))


def result_summary(session, names, limit, page, notices, language='en', *, mode=None,
                   ranking='diverse'):
    """Localize only presentation templates, never source names or service notices."""
    def label(text):
        return search_caption(text, language)
    counts = '; '.join(f'{names[group.workspace]}: {len(group.hits)}' for group in session.groups)
    text = label('{total} results. {counts}. Up to {limit} results per library. '
                 'Results are grouped by selected library, not ranked across libraries.').format(
                     total=len(session.hits), counts=counts, limit=limit)
    if page is not None:
        text += label(' This request inspected {segments} segments in {scanned} of {selected} selected libraries. '
                      'Relevance is local to each bounded source window. ').format(
                          segments=page.scanned_segments, scanned=page.scanned_libraries,
                          selected=page.selected_libraries)
        text += label('Choose Next source page to continue; an empty page is not exhaustion.'
                      if page.next_cursor else 'All selected source windows have been searched.')
    if any(hit.result.verified is not True for hit in session.hits):
        text += label(' Unverified extraction is labelled and cannot be saved as a quotation.')
    if mode in RANKED_MODES:
        text += label(' Ranking: work diversity first; other works appear before additional editions.'
                      if ranking == 'diverse' else
                      ' Ranking: relevance first; editions of the same work may appear together.')
    # Empty intermediate pages have a continuation; do not suggest abandoning
    # the current query until its bounded source windows are exhausted.
    if not session.hits and (page is None or not page.next_cursor):
        if mode == 'thematic':
            text += '\n' + label('No thematic excerpts matched the search concepts. Try fewer keywords or semantic search; a keyword match does not establish an answer.')
        elif mode == 'semantic':
            text += '\n' + label('No semantic excerpts were returned on this search page. This does not prove that the answer is absent. Try another wording or exact keywords.')
    if notices:
        text += '\n' + '\n'.join(dict.fromkeys(notices))
    return text


def context_presentation(hit, value, verified, language='en'):
    """Keep every original page and unverified preview intact, with localized labels."""
    from .search_result_notices import source_verification_notice
    def label(text):
        return search_caption(text, language)
    header = f"{label('Library')}: {hit.library_name}\n{label('Library identifier')}: {hit.result.workspace}\n\n"
    if verified:
        # Each original page stays a distinct labelled section;
        # source text is never stitched into a synthetic quotation.
        sections = [label('Original context page {number}').format(number=number) +
                    f'\n{page.citation}\n\n{page.raw_text}' for number, page in enumerate(value.pages, 1)]
        return label('Verified original source context'), header + '\n\n'.join(sections)
    return (label('Unverified extracted source text'),
            header + source_verification_notice(False, language) + '\n\n' + value)


def _topic_labels(topics, workspace):
    by_id = {topic.id: topic for topic in topics}
    labels = []
    for topic in topics:
        names, seen, current = [], set(), topic
        while current is not None:
            if current.id in seen:
                raise ValueError('The topic hierarchy changed. Load the topic list again.')
            seen.add(current.id)
            names.append(current.name)
            current = by_id.get(current.parent)
        labels.append(' / '.join(reversed(names)))
    return tuple(scope_labels((workspace, topic.id, label)
                              for topic, label in zip(topics, labels)))


class SearchCenter:
    """Headless workflow controller; all source work uses the frame's worker."""

    def __init__(self, frame, view, *, service=None, dialogs=None):
        self.frame, self.view = frame, view
        self.library, self.active = frame.library, frame.active
        self.data_identity = self._data_identity()
        self.service = service or FederatedSearch(self.library)
        self.dialogs = dialogs or NativeDialogs()
        self.rows = ()
        self.epoch = 0
        self.running = False
        self.alive = True
        self._clear_when_idle = False
        self.next_cursor = None
        self.search_options = None

    def _data_identity(self):
        app = self.frame.library
        return app.root, app.database, app.assets_dir, app.assets.root

    def _scope_current(self):
        return (self.alive and self.frame.library is self.library
                and self.frame.active == self.active and self._data_identity() == self.data_identity
                and not getattr(self.frame, '_closing', False))

    def _ready(self):
        if not self._scope_current():
            raise ValueError('The active library, topic, or data folder changed. Reopen Research Search Center.')
        if self.running or self.frame.working or getattr(self.frame, 'busy', False):
            raise ValueError('An operation is running. Wait or choose Cancel operation.')

    def _cancelled(self):
        # Only ordinary Python scope attributes are read from the worker.
        # A programmatic scope change must withdraw the pending operation just
        # as an explicit Cancel does, even though native selectors are disabled.
        return self.frame.cancel_event.is_set() or not self._scope_current()

    def _clear_rows(self):
        self.epoch += 1
        self.rows = ()
        if self.alive:
            self.view.clear_results()

    def options_changed(self):
        self.next_cursor = self.search_options = None
        if hasattr(self.view, 'set_continuation'):
            self.view.set_continuation(False)
        self._clear_rows()
        if self.running:
            # clear() also takes the service action lock. Do not block the UI
            # behind a source verifier that is responding to cancellation.
            self.frame.cancel_event.set()
            self._clear_when_idle = True
        else:
            self.service.clear()
        if self.alive:
            self.view.report('Search options changed. Choose Search to load new results.')

    def selected(self, *, verified=False):
        self._ready()
        index = self.view.selection()
        if type(index) is not int or not 0 <= index < len(self.rows):
            raise ValueError('Select one result first.')
        hit = self.rows[index]
        if verified and hit.result.verified is not True:
            raise ValueError('This extraction needs independent review before copying or saving a quotation.')
        return hit

    def selection_changed(self):
        if not self.alive:
            return
        if self.running:
            self.options_changed()
            return
        try:
            hit = self.selected()
            self.view.show_details(result_details(hit, getattr(self.frame, 'ui_language', 'en')),
                                   verified=hit.result.verified is True)
        except Exception:
            self.view.show_details('', verified=False, selected=False)

    def _same_result(self, hit, epoch):
        if not self._scope_current() or self.epoch != epoch:
            return False
        index = self.view.selection()
        return type(index) is int and 0 <= index < len(self.rows) and self.rows[index] is hit

    def _report_error(self, error):
        if self.alive:
            if not self._scope_current():
                self.options_changed()
            self.view.report(str(error), focus=True)

    def _job(self, title, operation, done, *, epoch, hit=None, saved=False):
        self._ready()
        self.running = True
        self.view.set_busy(True)
        self.view.report(title + '…', focus=True)

        def finish():
            self.running = False
            if self._clear_when_idle:
                self.service.clear()
                self._clear_when_idle = False
            if self.alive:
                self.view.set_busy(False)
            elif hasattr(self.view, 'finish_disposal'):
                self.view.finish_disposal()

        def complete(value):
            finish()
            if not self.alive:
                return
            if not self._scope_current() or self.epoch != epoch or (
                    hit is not None and not self._same_result(hit, epoch)):
                self._clear_rows()
                self.view.report('The search selection or library changed. Search again.', focus=True)
                return
            if self.frame.cancel_event.is_set() and not saved:
                self._clear_rows()
                self.view.report('Operation cancelled. Search again to load results.', focus=True)
                return
            try:
                done(value)
            except Exception as exc:
                failed(exc)

        def failed(error):
            finish()
            if self.alive:
                self._clear_rows()
                message = ('Operation cancelled. Search again to load results.'
                           if self.frame.cancel_event.is_set() else
                           f'Operation not completed: {error}. Search again when ready.')
                self.view.report(message, focus=True)

        def guarded_operation():
            if self._cancelled() or self.epoch != epoch:
                raise InterruptedError('The search selection or library changed before the operation started.')
            return operation()

        try:
            self.frame.run_job(title, guarded_operation, complete, failed)
        except Exception as exc:
            failed(exc)

    def build_query(self, builder=None):
        """Apply a reviewed expression only to the still-current search form."""
        try:
            self._ready()
            if builder is None:
                from .advanced_search import show_query_builder
                builder = show_query_builder
            epoch, current = self.epoch, self.view.query_value()
            query = builder(self.view.parent, current_query=current)
            if query is None:
                if self._scope_current():
                    self.view.focus_query()
                return
            self._ready()
            if self.epoch != epoch or self.view.query_value() != current:
                raise ValueError('Search options changed while the query builder was open. Open it again.')
            from ..search.advanced import compile_query
            compile_query(query)
            # ChangeValue and SetSelection do not emit editing events. Withdraw
            # old source handles and continuation before the query becomes visible.
            self.options_changed()
            self.view.set_advanced_query(query)
            self.view.report('Advanced query ready. Press Enter in the query field to search the checked libraries.')
            self.view.focus_query()
        except Exception as exc:
            self._report_error(exc)

    def search_page(self, options, *, cursor=None):
        return self.search(options, cursor=cursor, paged=True)

    def next_page(self):
        if self.next_cursor is None or self.search_options is None:
            self._report_error(ValueError('Start a search before choosing its next page.'))
            return
        return self.search_page(self.search_options, cursor=self.next_cursor)

    def search(self, options, *, cursor=None, paged=False):
        try:
            self._ready()
            if cursor is None:
                self.next_cursor = self.search_options = None
                if hasattr(self.view, 'set_continuation'):
                    self.view.set_continuation(False)
            self._clear_rows()
            options.validate(paged=paged)
            epoch = self.epoch
            notices = []

            def done(value):
                page = value if paged else None
                session = page.session if paged else value
                if ((not paged and session.workspaces != options.workspaces) or
                        any(w not in options.workspaces for w in session.workspaces)):
                    raise ValueError('The completed search differs from the selected libraries')
                self.next_cursor = page.next_cursor if page is not None else None
                self.search_options = options if page is not None else None
                if hasattr(self.view, 'set_continuation'):
                    self.view.set_continuation(self.next_cursor is not None)
                self.rows = session.hits
                labels = scope_labels((group.workspace, None, group.library_name)
                                      for group in session.groups)
                names = dict(zip(session.workspaces, labels))
                language = getattr(getattr(self, 'frame', None), 'ui_language', 'en')
                self.view.show_results(tuple(
                    f'{number}. {result_label(hit, names[hit.workspace], language)}'
                    for number, hit in enumerate(self.rows, 1)))
                text = result_summary(session, names, options.limit_per_library, page, notices, language,
                                      mode=options.mode, ranking=options.ranking)
                self.view.report(text, focus=not self.rows)
                if self.rows:
                    self.view.select(0)
                    self.selection_changed()
                    self.view.focus_results()

            method = self.service.search_page if paged else self.service.search
            continuation = {'cursor': cursor} if paged else {}
            self._job('Searching selected libraries', lambda: method(
                options.workspaces, options.query.strip(), mode=options.mode,
                result_mode=options.result_mode, title=options.title, author=options.author,
                language=options.language, edition=options.edition,
                limit_per_library=options.limit_per_library,
                cancelled=self._cancelled, on_status=notices.append,
                ranking=options.ranking, **continuation), done, epoch=epoch)
        except Exception as exc:
            self._report_error(exc)

    def context(self):
        try:
            hit = self.selected()
            epoch = self.epoch
            verified = hit.result.verified is True

            def load():
                method = self.service.context if verified else self.service.preview
                return method(hit, cancelled=self._cancelled)

            def done(value):
                language = getattr(getattr(self, 'frame', None), 'ui_language', 'en')
                title, text = context_presentation(hit, value, verified, language)
                self.dialogs.show(self.view.parent, title, text)
                if self._same_result(hit, epoch):
                    self.view.focus_results()
                else:
                    self.options_changed()

            self._job('Loading fresh source context', load, done, epoch=epoch, hit=hit)
        except Exception as exc:
            self._report_error(exc)

    def _action_caption(self, text, **values):
        return search_caption(text, getattr(self.frame, 'ui_language', 'en')).format(**values)

    def copy(self, field):
        try:
            if field not in ('quote', 'citation'):
                raise ValueError('Choose quotation or citation.')
            hit = self.selected(verified=True)
            epoch = self.epoch

            def done(text):
                persisted = self.view.copy_text(text)
                suffix = '' if persisted else self._action_caption(' Keep the application open while pasting.')
                template = 'Quote copied from {library}.' if field == 'quote' else 'Citation copied from {library}.'
                self.view.report(self._action_caption(template, library=hit.library_name) + suffix)
                self.view.focus_results()

            self._job('Verifying selected ' + field, lambda: self.service.copy(
                hit, field, cancelled=self._cancelled), done, epoch=epoch, hit=hit)
        except Exception as exc:
            self._report_error(exc)

    def save(self):
        try:
            hit = self.selected(verified=True)
            epoch = self.epoch

            def choose(topics):
                if not topics:
                    self.view.report(self._action_caption('No active topics in {library}. '
                                     'Create a topic in that library before saving.', library=hit.library_name), focus=True)
                    return
                index = self.dialogs.choose(self.view.parent, self._action_caption('Save quotation to a topic'),
                    self._action_caption('Choose a topic in the source library: {library}', library=hit.library_name),
                    _topic_labels(topics, hit.workspace))
                if index is None:
                    self.view.report(self._action_caption('Saving the quotation was cancelled.'))
                    self.view.focus_results()
                    return
                if not self._same_result(hit, epoch):
                    raise ValueError('The selected result or library changed')
                if type(index) is not int or not 0 <= index < len(topics):
                    raise ValueError('Choose a topic from the source library')
                topic = topics[index]
                note = self.dialogs.text(self.view.parent, self._action_caption('Quotation note'),
                    self._action_caption('Optional research note for {library} / {topic}',
                                         library=hit.library_name, topic=topic.name), multiline=True)
                if note is None:
                    self.view.report(self._action_caption('Saving the quotation was cancelled.'))
                    self.view.focus_results()
                    return
                if not self._same_result(hit, epoch):
                    raise ValueError('The selected result or library changed')

                def write():
                    fresh = self.service.topics(hit, cancelled=self._cancelled)
                    if not any(current == topic for current in fresh):
                        raise ValueError('The selected topic changed or is no longer available')
                    return self.service.save_hit(hit, topic.id, note,
                                                 cancelled=self._cancelled)

                def saved(_):
                    text = self._action_caption('Quotation saved to {library} / {topic}.',
                                                library=hit.library_name, topic=topic.name)
                    if self.frame.cancel_event.is_set():
                        text += self._action_caption(' Cancellation arrived after saving finished.')
                    self.view.report(text + self._action_caption(' Open or refresh that topic to view it.'))
                    self.view.focus_results()

                self._job('Saving verified quotation', write, saved, epoch=epoch, hit=hit, saved=True)

            self._job('Loading topics from the source library', lambda: self.service.topics(
                hit, cancelled=self._cancelled), choose, epoch=epoch, hit=hit)
        except Exception as exc:
            self._report_error(exc)

    def cancel(self):
        if self.running:
            self.frame.cancel_event.set()
            if self.alive:
                self.view.report('Cancellation requested. Wait for the operation to finish.', focus=True)

    def request_close(self):
        if self.running:
            self.cancel()
            return False
        self.dispose()
        return True

    def dispose(self):
        self.alive = False
        self.epoch += 1
        self.rows = ()
        if self.running:
            self.frame.cancel_event.set()
            self._clear_when_idle = True
        else:
            self.service.clear()


def _listbox_caret_reader(control):
    """Read the owned Windows list box caret independently of row selection."""
    import ctypes
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint,
                                   ctypes.c_size_t, ctypes.c_ssize_t)
    user32.SendMessageW.restype = ctypes.c_ssize_t

    def read():
        # LB_GETCARETINDEX; its two unused parameters must both be zero.
        index = user32.SendMessageW(control.GetHandle(), 0x019F, 0, 0)
        return index if 0 <= index < control.GetCount() else None

    return read


def _library_accessibility(wx, control):
    """Expose real checklist state to Windows MSAA without replacing native input."""
    if getattr(wx, 'Platform', None) != '__WXMSW__':
        return None

    caret_index = _listbox_caret_reader(control)

    class LibraryAccessible(wx.Accessible):
        # wxWidgets 3.2.8 draws checkmarks but exposes ordinary list-item
        # accessibility. Other methods retain the standard Windows fallback.
        def GetRole(self, child_id):
            if type(child_id) is not int or not 0 <= child_id <= control.GetCount():
                return wx.ACC_INVALID_ARG, wx.ROLE_NONE
            return wx.ACC_OK, (wx.ROLE_SYSTEM_LIST if child_id == 0
                               else wx.ROLE_SYSTEM_CHECKBUTTON)

        def GetState(self, child_id):
            if type(child_id) is not int or not 0 <= child_id <= control.GetCount():
                return wx.ACC_INVALID_ARG, 0
            if child_id == 0:
                return wx.ACC_NOT_IMPLEMENTED, 0
            index = child_id - 1
            state = wx.ACC_STATE_SYSTEM_SELECTABLE
            if not control.IsEnabled():
                state |= wx.ACC_STATE_SYSTEM_UNAVAILABLE
            if not control.IsShownOnScreen():
                state |= wx.ACC_STATE_SYSTEM_INVISIBLE
            if control.IsFocusable():
                state |= wx.ACC_STATE_SYSTEM_FOCUSABLE
            if control.IsSelected(index):
                state |= wx.ACC_STATE_SYSTEM_SELECTED
            if control.HasFocus() and caret_index() == index:
                state |= wx.ACC_STATE_SYSTEM_FOCUSED
            if control.IsChecked(index):
                state |= wx.ACC_STATE_SYSTEM_CHECKED
            return wx.ACC_OK, state

    provider = LibraryAccessible(control)
    control.SetAccessible(provider)
    return provider


class NativeSearchCenter:
    """Standard native controls; no custom rendering or assumed NVDA result."""

    def __init__(self, frame, libraries):
        import wx
        self.wx = wx
        self._language = getattr(frame, 'ui_language', 'en')

        def caption(text):
            return search_caption(text, self._language)

        self.window = self.parent = wx.Dialog(frame, title=caption('Research Search Center'), size=(980, 850))
        self.window.SetName(caption('Research Search Center'))
        self._window_alive = True
        self._deferred_destroy = False
        self.window.SetMinSize((800, 700))
        self.libraries = tuple(libraries)
        layout = wx.BoxSizer(wx.VERTICAL)
        explanation = wx.StaticText(self.window, label=caption(
            'Check the libraries to search. Space checks or unchecks a focused library. '
            'Results retain their source library; quotations can be saved only to its topics.'))
        explanation.Wrap(920)
        layout.Add(explanation, 0, wx.EXPAND | wx.ALL, 8)
        form = wx.FlexGridSizer(cols=2, hgap=8, vgap=5)
        form.AddGrowableCol(1)

        def field(label, create_control):
            label = caption(label)
            # MSAA takes the native name from the preceding static label.
            form.Add(wx.StaticText(self.window, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            control = create_control()
            control.SetName(label)
            form.Add(control, 0, wx.EXPAND)
            return control

        choices = scope_labels((row.id, None, row.name) for row in self.libraries)
        self.libraries_control = field('Libraries to search (Space selects)',
            lambda: wx.CheckListBox(self.window, choices=choices, size=(-1, 95)))
        selected = default_libraries(self.libraries, frame.active)
        for index, row in enumerate(self.libraries):
            self.libraries_control.Check(index, row.id in selected)
        self._libraries_accessible = _library_accessibility(wx, self.libraries_control)
        self.query = field('Search query (Enter starts search)',
                           lambda: wx.TextCtrl(self.window, style=wx.TE_PROCESS_ENTER))
        self.retrieval = field('Retrieval method', lambda: wx.Choice(self.window, choices=[
            caption('Exact phrase'), caption('Whole word'), caption('All words on one page'),
            caption('Thematic (local keywords)'), caption('Semantic (local model)'),
            caption('Advanced (Boolean and proximity)')]))
        self.ranking = field('Ranking for thematic and semantic search',
            lambda: wx.Choice(self.window, choices=[caption('Work diversity first'),
                                                   caption('Relevance first')]))
        self.presentation = field('Result presentation', lambda: wx.Choice(self.window,
            choices=[caption('Short quotations'), caption('Thematic excerpts')]))
        self.limit = field('Maximum results per library', lambda: wx.Choice(self.window,
            choices=[str(value) for value in LIMITS]))
        self.retrieval.SetSelection(0)
        self.ranking.SetSelection(0)
        self._update_ranking()
        self.presentation.SetSelection(0)
        self.limit.SetSelection(2)
        self.filters = {key: field(label, lambda: wx.TextCtrl(self.window)) for key, label in (
            ('author', 'Author contains'), ('title', 'Title contains'),
            ('language', 'Language code (exact)'), ('edition', 'Edition (exact)'))}
        layout.Add(form, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        def make_button(text):
            label = caption(text)
            button = wx.Button(self.window, label=label)
            button.SetName(search_accessible_name(label))
            return button

        commands = wx.BoxSizer(wx.HORIZONTAL)
        self.search_button = make_button('&Search')
        self.next_button = make_button('Next source &page')
        self.next_button.SetName(caption('Next source search page'))
        self.next_button.Disable()
        self.builder_button = make_button('Build &advanced query')
        self.builder_button.SetName(caption('Build advanced query'))
        self.cancel_button = make_button('Cancel &operation')
        commands.Add(self.search_button, 0, wx.ALL, 5)
        commands.Add(self.builder_button, 0, wx.ALL, 5)
        commands.Add(self.next_button, 0, wx.ALL, 5)
        commands.Add(self.cancel_button, 0, wx.ALL, 5)
        layout.Add(commands, 0, wx.EXPAND)
        layout.Add(wx.StaticText(self.window, label=caption('Search results with library and verification status')),
                   0, wx.LEFT | wx.RIGHT, 8)
        self.results = wx.ListBox(self.window, style=wx.LB_SINGLE, size=(-1, 130))
        self.results.SetName(caption('Search results with library and verification status'))
        layout.Add(self.results, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self.window, label=caption('Selected source details, excerpt and verification status')), 0, wx.LEFT | wx.RIGHT, 8)
        self.details = wx.TextCtrl(self.window, style=wx.TE_READONLY | wx.TE_MULTILINE,
                                   size=(-1, 115))
        self.details.SetName(caption('Selected source details, excerpt and verification status'))
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 8)
        actions = wx.BoxSizer(wx.HORIZONTAL)
        self.context_button = make_button('View source conte&xt')
        self.quote_button = make_button('Copy &quotation')
        self.citation_button = make_button('Copy ci&tation')
        self.save_button = make_button('Sa&ve quotation to a topic')
        for button in (self.context_button, self.quote_button, self.citation_button, self.save_button):
            actions.Add(button, 0, wx.ALL, 5)
        layout.Add(actions, 0, wx.EXPAND)
        # Native MSAA/UIA name discovery follows the preceding static label.
        layout.Add(wx.StaticText(self.window, label=caption('Search Center status')),
                   0, wx.LEFT | wx.RIGHT, 8)
        self.status = wx.TextCtrl(self.window, style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 65))
        self.status.SetName(caption('Search Center status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        self.close_button = make_button('&Close')
        layout.Add(self.close_button, 0, wx.ALIGN_RIGHT | wx.ALL, 8)
        self.window.SetSizer(layout)
        self.window.SetEscapeId(self.close_button.GetId())
        self.controller = SearchCenter(frame, self)
        self._bind()
        self.clear_results()
        self.set_busy(False)
        self.report('Only the current library is checked initially. Choose libraries and enter a query.'
                    if selected else 'Check at least one library and enter a query.')
        (self.query if selected else self.libraries_control).SetFocus()

    def _bind(self):
        wx, controller = self.wx, self.controller
        self.search_button.Bind(wx.EVT_BUTTON, self._search)
        self.builder_button.Bind(wx.EVT_BUTTON, lambda event: controller.build_query())
        self.next_button.Bind(wx.EVT_BUTTON, lambda event: controller.next_page())
        self.query.Bind(wx.EVT_TEXT_ENTER, self._search)
        self.cancel_button.Bind(wx.EVT_BUTTON, lambda event: controller.cancel())
        self.context_button.Bind(wx.EVT_BUTTON, lambda event: controller.context())
        self.quote_button.Bind(wx.EVT_BUTTON, lambda event: controller.copy('quote'))
        self.citation_button.Bind(wx.EVT_BUTTON, lambda event: controller.copy('citation'))
        self.save_button.Bind(wx.EVT_BUTTON, lambda event: controller.save())
        self.results.Bind(wx.EVT_LISTBOX, lambda event: controller.selection_changed())
        self.results.Bind(wx.EVT_LISTBOX_DCLICK, lambda event: controller.context())
        self.libraries_control.Bind(wx.EVT_CHECKLISTBOX, self._libraries_changed)
        for control in (self.query, *self.filters.values()):
            control.Bind(wx.EVT_TEXT, lambda event: controller.options_changed())
        self.retrieval.Bind(wx.EVT_CHOICE, self._retrieval_changed)
        for control in (self.ranking, self.presentation, self.limit):
            control.Bind(wx.EVT_CHOICE, lambda event: controller.options_changed())
        self.close_button.Bind(wx.EVT_BUTTON, self._close)
        self.window.Bind(wx.EVT_CLOSE, self._close)
        self.window.Bind(wx.EVT_CHAR_HOOK, self._key)
        self.window.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)

    def _update_ranking(self, *, busy=False):
        self.ranking.Enable(not busy and self.retrieval.GetSelection() in
                            tuple(MODES.index(mode) for mode in RANKED_MODES))

    def _retrieval_changed(self, event):
        self._update_ranking()
        self.controller.options_changed()

    def _libraries_changed(self, event):
        self.controller.options_changed()
        if self._libraries_accessible is not None:
            index = event.GetInt()
            if type(index) is int and 0 <= index < self.libraries_control.GetCount():
                self.wx.Accessible.NotifyEvent(self.wx.ACC_EVENT_OBJECT_STATECHANGE,
                                              self.libraries_control,
                                              self.wx.OBJID_CLIENT, index + 1)

    def _destroyed(self, event):
        if event.GetEventObject() is self.window:
            self._window_alive = False
            self._deferred_destroy = False
            self.controller.dispose()
        event.Skip()

    def _search(self, event=None):
        if not self._window_alive:
            return
        try:
            indices = (self.retrieval.GetSelection(), self.presentation.GetSelection(),
                       self.limit.GetSelection(), self.ranking.GetSelection())
            if not all(0 <= index < len(values) for index, values in
                       zip(indices, (MODES, PRESENTATIONS, LIMITS, RANKINGS))):
                raise ValueError('Choose retrieval, ranking, presentation, and result limit before searching.')
            options = SearchOptions(
                tuple(row.id for index, row in enumerate(self.libraries)
                      if self.libraries_control.IsChecked(index)), self.query.GetValue(),
                mode=MODES[indices[0]], result_mode=PRESENTATIONS[indices[1]],
                limit_per_library=LIMITS[indices[2]],
                ranking=RANKINGS[indices[3]] if MODES[indices[0]] in RANKED_MODES else 'diverse',
                **{key: control.GetValue().strip() or None for key, control in self.filters.items()})
            self.controller.search_page(options)
        except Exception as exc:
            self.report(str(exc), focus=True)

    def _key(self, event):
        if event.GetKeyCode() == self.wx.WXK_ESCAPE:
            self._close()
        else:
            event.Skip()

    def _close(self, event=None):
        if not self._window_alive:
            return
        if self.controller.request_close():
            self.window.EndModal(self.wx.ID_CANCEL)
        elif event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
            event.Veto()

    def set_busy(self, busy):
        for control in (self.libraries_control, self.query, self.retrieval, self.presentation,
                        self.limit, *self.filters.values(), self.search_button, self.results,
                        self.builder_button, self.close_button):
            control.Enable(not busy)
        self._update_ranking(busy=busy)
        self.cancel_button.Enable(busy)
        self.next_button.Enable(not busy and self.controller.next_cursor is not None)
        if busy:
            for control in (self.context_button, self.quote_button, self.citation_button, self.save_button):
                control.Disable()
        else:
            self.controller.selection_changed()

    def query_value(self):
        return self.query.GetValue()

    def set_advanced_query(self, query):
        self.query.ChangeValue(query)
        self.retrieval.SetSelection(MODES.index('advanced'))
        self._update_ranking()

    def focus_query(self):
        self.query.SetFocus()

    def set_continuation(self, available):
        self.next_button.Enable(bool(available) and not self.controller.running)

    def report(self, text, *, focus=False):
        self.status.ChangeValue(search_caption(text, getattr(self, '_language', 'en')))
        self.status.SetInsertionPoint(0)
        if focus:
            self.status.SetFocus()

    def clear_results(self):
        self.results.Clear()
        self.show_details('', verified=False, selected=False)

    def show_results(self, labels):
        self.results.Set(list(labels))

    def selection(self):
        return self.results.GetSelection()

    def select(self, index):
        self.results.SetSelection(index)

    def focus_results(self):
        self.results.SetFocus()

    def show_details(self, text, *, verified, selected=True):
        self.details.ChangeValue(text)
        self.details.SetInsertionPoint(0)
        self.context_button.Enable(selected)
        for control in (self.quote_button, self.citation_button, self.save_button):
            control.Enable(selected and verified)

    def copy_text(self, text):
        wx = self.wx
        if not wx.TheClipboard.Open():
            raise ValueError('The clipboard is busy. Try again.')
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(text)):
                raise ValueError('The clipboard did not accept the verified text.')
            return wx.TheClipboard.Flush()
        finally:
            wx.TheClipboard.Close()

    def show(self):
        if not self._window_alive:
            return
        try:
            self.window.ShowModal()
        finally:
            # Normal close paths refuse dismissal while a job is running.
            # If the windowing system ends the modal loop unexpectedly, avoid
            # destroying controls that an active completion still owns.
            if not self._window_alive:
                self.controller.dispose()
            elif self.controller.running:
                self._deferred_destroy = True
                self.controller.dispose()
                self.window.Hide()
            else:
                self.controller.dispose()
                self.window.Destroy()

    def finish_disposal(self):
        """Destroy an unexpectedly dismissed modal only after its worker ends."""
        if self._deferred_destroy:
            self._deferred_destroy = False
            if self._window_alive:
                self.window.Destroy()


class FederatedSearchActions:
    def __init__(self, frame):
        self.frame = frame

    def open(self, event=None):
        import wx
        frame = self.frame
        if frame.working or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
            frame.report('Wait for the current operation before opening Research Search Center.')
            return
        library, active = frame.library, frame.active
        focus = wx.Window.FindFocus()
        try:
            libraries = library.workspaces()
            if not libraries:
                frame.report('Create a library and import a source before using Research Search Center.')
                return
            NativeSearchCenter(frame, libraries).show()
        except Exception as exc:
            frame.report(f'Research Search Center could not open: {exc}')
        finally:
            if frame.library is library and frame.active == active and not frame.working:
                try:
                    (focus or frame.status).SetFocus()
                except (AttributeError, RuntimeError):
                    frame.status.SetFocus()


def install_federated_search_actions(frame):
    """Append one research command without replacing existing menu handlers."""
    existing = getattr(frame, 'federated_search_actions', None)
    if existing is not None:
        return existing
    import wx
    index = frame.menu_bar.FindMenu('Research')
    if index < 0:
        raise ValueError('The Research menu is required for Research Search Center.')
    menu = frame.menu_bar.GetMenu(index)
    actions = FederatedSearchActions(frame)
    menu.AppendSeparator()
    item = menu.Append(wx.ID_ANY, 'Research Search &Center...\tCtrl+Alt+F')
    frame.Bind(wx.EVT_MENU, actions.open, item)
    frame.federated_search_actions = actions
    return actions
