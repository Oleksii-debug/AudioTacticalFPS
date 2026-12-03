"""Candidate wx panel; host binds approved scoped search and reader services."""
import wx
from .search_model import SearchModel
from ._vendor.wx_grid.grid import AccessibleGrid


class SearchPanel(wx.Panel):
    """search(workspace, query, retrieval_mode, result_mode, limit) -> Hit iterable.
    more(workspace, ref, revision) -> verified context string (or raises).
    verified_copy(workspace, ref, revision, field) -> re-resolved exact string (or raises).
    No indexing, citation formatting, or workspace data access in this widget.
    """
    def __init__(self, parent, search, more, *, verified_copy):
        from carr_library.ui.search_labels import search_accessible_name

        super().__init__(parent)
        self.search_service, self.more_service = search, more
        if not callable(verified_copy):
            raise TypeError("verified_copy service required")
        self.verified_copy_service = verified_copy
        self.model = SearchModel(language=getattr(getattr(self, 'frame', None), 'ui_language', 'en'))
        layout = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(layout)
        self.field_labels = {}
        caption = self._caption

        def add(label, make_control):
            # English keys remain stable for host layout and workspace handlers.
            # MSAA obtains a native field's name from its preceding static label.
            # Constructing the control as a call argument would reverse that order.
            self.field_labels[label] = wx.StaticText(self,label=caption(label))
            layout.Add(self.field_labels[label], 0, wx.ALL, 3)
            ctrl = make_control()
            ctrl.SetName(caption(label))
            layout.Add(ctrl, 0, wx.EXPAND | wx.ALL, 3)
            return ctrl

        self.query = add('Search words or phrase', lambda: wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER))
        self.retrieval = add('Search mode', lambda: wx.Choice(self, choices=[caption('Literal'), caption('Thematic')]))
        self.retrieval.SetSelection(0)
        self.result_mode = add('Result mode', lambda: wx.Choice(self, choices=[caption('Short quotations'), caption('Thematic excerpts')]))
        self.result_mode.SetSelection(0)
        self.go = wx.Button(self, label=caption('S&earch'))
        self.go.SetName(search_accessible_name(caption('S&earch')))
        layout.Add(self.go, 0, wx.ALL, 3)
        self.grid = AccessibleGrid(self, self.model, label=caption('Search results'))
        layout.Add(self.grid.control, 1, wx.EXPAND | wx.ALL, 3)
        self.details = add('Selected result details', lambda: wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY))
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in [('&More', self.on_more), ('Copy &quote', self.on_quote),
                               ('Copy &citation', self.on_citation)]:
            button = wx.Button(self, label=caption(label))
            button.SetName(search_accessible_name(caption(label)))
            button.Bind(wx.EVT_BUTTON, handler)
            buttons.Add(button, 0, wx.ALL, 3)
        layout.Add(buttons, 0, wx.EXPAND)
        # MSW excludes single-line read-only text controls from Tab navigation.
        self.status = add('Search status', lambda: wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE))
        self.status.SetMinSize((-1, 56))
        self.go.Bind(wx.EVT_BUTTON, self.on_search)
        self.query.Bind(wx.EVT_TEXT_ENTER, self.on_search)
        import wx.dataview as dv
        self.grid.control.Bind(dv.EVT_DATAVIEW_SELECTION_CHANGED, self.on_selection)
        self.grid.control.Bind(dv.EVT_DATAVIEW_ITEM_ACTIVATED, self.on_more)
        self.set_workspace(None)

    def _caption(self, text, **values):
        from carr_library.ui.search_labels import search_caption

        label = search_caption(text, getattr(getattr(self, 'frame', None), 'ui_language', 'en'))
        return label.format(**values) if values else label

    def set_workspace(self, workspace):
        self.model.set_workspace(workspace)
        self.grid.refresh()
        self.details.ChangeValue('')
        self.status.ChangeValue(self._caption('Ready to search' if workspace else 'Select a library first'))
        self.go.Enable(bool(workspace))

    def selected(self):
        rows = self.grid.selected_rows()
        if len(rows) != 1:
            raise ValueError('Select exactly one result')
        return self.model.hit(rows[0])

    def _refresh_details(self):
        """Keep the readable details in sync even without a native selection event."""
        try:
            hit = self.selected()
            from carr_library.ui.search_result_notices import (
                edition_display, factual_support_notice, source_verification_notice)
            from carr_library.ui.search_labels import search_caption
            language = getattr(getattr(self, 'frame', None), 'ui_language', 'en')

            def caption(text):
                return search_caption(text, language)

            reason = getattr(hit, 'reason', '')
            self.details.ChangeValue(
                source_verification_notice(getattr(hit, 'verified', None), language) + '\n' +
                factual_support_notice(language) + '\n\n' +
                f'{caption("Title")}: {hit.title}\n{caption("Author")}: {hit.author}'
                f'\n{caption("Edition")}: {edition_display(hit.edition, language)}\n{caption("Page")}: {hit.page}'
                f'\n{caption("Citation")}: {hit.citation}\n\n{caption("Quotation")}:\n{hit.quote}' +
                ('\n\n' + caption('Retrieval information') + ':\n' + reason if reason else ''))
            self.details.SetInsertionPoint(0)
        except ValueError:
            self.details.ChangeValue('')

    def on_selection(self, event):
        self._refresh_details()
        event.Skip()

    def on_search(self, event):
        scope = self.model.workspace
        self.model.clear()
        self.grid.refresh()
        self.details.ChangeValue('')
        query = self.query.GetValue().strip()
        if not scope or not query:
            self.status.ChangeValue(self._caption('Select a library and enter a query'))
            self.query.SetFocus()
            return
        try:
            hits = self.search_service(scope, query,
                ('literal', 'thematic')[self.retrieval.GetSelection()],
                ('short', 'thematic')[self.result_mode.GetSelection()], 100)
            self.model.replace(scope, hits)
            self.grid.refresh()
        except Exception:
            self.model.clear()
            self.grid.refresh()
            self.status.ChangeValue(self._caption('Search failed. No results retained.'))
            self.status.SetFocus()
            return
        count = self.model.row_count()
        self.status.ChangeValue(self._caption('{count} results', count=count) if count else
                                self._caption('No results. Import books or change the query.'))
        if count:
            self.grid.select_rows([0])
            self.grid.focus_row(0)
            self._refresh_details()
        else:
            self.status.SetFocus()

    def on_more(self, event):
        try:
            hit = self.selected()
            row = self.grid.selected_rows()[0]
            context = self.more_service(hit.workspace, hit.ref, hit.revision)
            if not isinstance(context, str) or not context:
                raise ValueError('Missing source context')
        except Exception:
            self.status.ChangeValue(self._caption('Context unavailable or selection invalid'))
            self.status.SetFocus()
            return
        caption = self._caption('Original source context')
        dialog = wx.Dialog(self, title=caption, size=(760, 550))
        try:
            layout = wx.BoxSizer(wx.VERTICAL)
            layout.Add(wx.StaticText(dialog, label=caption), 0, wx.EXPAND | wx.ALL, 8)
            reader = wx.TextCtrl(dialog, value=hit.citation + '\n\n' + context,
                                 style=wx.TE_READONLY | wx.TE_MULTILINE)
            reader.SetName(caption)
            layout.Add(reader, 1, wx.EXPAND | wx.ALL, 8)
            from carr_library.ui.search_labels import search_accessible_name
            back = wx.Button(dialog, wx.ID_CANCEL, self._caption('&Back'))
            back.SetName(search_accessible_name(self._caption('&Back')))
            layout.Add(back, 0, wx.ALL, 8)
            dialog.SetSizer(layout)
            reader.SetInsertionPoint(0)
            reader.SetFocus()
            dialog.ShowModal()
        finally:
            dialog.Destroy()
            self.grid.select_rows([row])
            self.grid.focus_row(row)
            self._refresh_details()

    def copy(self, field):
        try:
            hit = self.selected()
            if field not in ('quote', 'citation') or not hit.workspace or hit.workspace != self.model.workspace:
                raise ValueError('Invalid copy scope or field')
            value = self.verified_copy_service(hit.workspace, hit.ref, hit.revision, field)
            if (not isinstance(value, str) or not value or value != getattr(hit, field) or
                    hit.workspace != self.model.workspace or self.selected() != hit):
                raise ValueError('Verified source or selection changed')
        except Exception:
            self.status.ChangeValue(self._caption('Source verification failed. Search again or reopen the source. Nothing copied.'))
            self.status.SetFocus()
            return
        try:
            if not wx.TheClipboard.Open():
                raise RuntimeError('Clipboard busy')
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                    raise RuntimeError('Clipboard rejected data')
                persisted = wx.TheClipboard.Flush()
            finally:
                wx.TheClipboard.Close()
            message = 'Copied ' + field if persisted else (
                'Copied ' + field + '; availability after exit not confirmed. Paste before closing.')
            self.status.ChangeValue(self._caption(message))
        except Exception:
            self.status.ChangeValue(self._caption('Copy failed. Select one result and retry.'))
        self.status.SetFocus()

    def on_quote(self, event):
        self.copy('quote')

    def on_citation(self, event):
        self.copy('citation')
