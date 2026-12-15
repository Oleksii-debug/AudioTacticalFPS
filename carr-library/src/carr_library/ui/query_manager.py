"""Keyboard-first management of the existing saved topic search definitions."""
from ..research.query_manager import QueryManager
from .research_actions import NativeDialogs, localize_dialog_buttons
from .saved_search_labels import saved_search_translator


class QueryDialogs(NativeDialogs):
    def definition(self, parent, title, current=None):
        import wx
        tr = saved_search_translator(parent)
        dialog = wx.Dialog(parent, title=title, size=(660, 460))
        def destroy():
            if dialog.Destroy() is False:
                raise RuntimeError(tr('The saved search dialog did not confirm closure.'))

        try:
            layout = wx.BoxSizer(wx.VERTICAL)
            controls = {}
            for key, label, value, multiline in (
                ('name', tr('Saved search name'), current.name if current else '', False),
                ('query', tr('Words to find in this topic'), current.query if current else '', True),
            ):
                layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
                control = wx.TextCtrl(dialog, value=value,
                                      style=wx.TE_MULTILINE if multiline else 0)
                control.SetName(label)
                controls[key] = control
                layout.Add(control, 1 if multiline else 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Search within')), 0, wx.LEFT | wx.TOP, 8)
            field = wx.Choice(dialog, choices=[tr('Saved quotations'), tr('Research notes')])
            field.SetName(tr('Search within saved quotations or research notes'))
            field.SetSelection(1 if current and current.field == 'note' else 0)
            layout.Add(field, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(wx.StaticText(dialog, label=tr('Maximum results, 1 to 100')), 0, wx.LEFT | wx.TOP, 8)
            limit = wx.SpinCtrl(dialog, min=1, max=100, initial=current.limit if current else 50)
            limit.SetName(tr('Maximum results, 1 to 100'))
            layout.Add(limit, 0, wx.EXPAND | wx.ALL, 8)
            layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL),
                       0, wx.ALIGN_RIGHT | wx.ALL, 8)
            dialog.SetSizer(layout)
            localize_dialog_buttons(dialog, parent, wx)
            dialog.SetEscapeId(wx.ID_CANCEL)
            controls['name'].SetFocus()
            if dialog.ShowModal() != wx.ID_OK:
                result = None
            else:
                index = field.GetSelection()
                if type(index) is not int or index not in (0, 1):
                    raise ValueError(tr('Choose saved quotations or research notes.'))
                result = dict(name=controls['name'].GetValue().strip(),
                              query=controls['query'].GetValue().strip(),
                              field=('quote', 'note')[index], limit=limit.GetValue())
        except BaseException as error:
            try:
                destroy()
            except BaseException as cleanup:
                error.add_note(tr('Saved search dialog cleanup also failed: {error}', error=cleanup))
            raise
        else:
            destroy()
            return result


class QueryActions:
    """Small modal steps finish before background searching starts."""

    def __init__(self, frame, dialogs=None):
        self.frame = frame
        self.dialogs = dialogs or QueryDialogs()

    def _scope(self):
        frame = self.frame
        tr = saved_search_translator(frame)
        if frame.working or getattr(frame, 'busy', False) or getattr(frame, '_closing', False):
            raise ValueError(tr('Wait for the current operation or choose Cancel current operation.'))
        if frame.active is None or frame.active[1] is None:
            raise ValueError(tr('Open a research topic before managing its saved searches.'))
        return frame.library, tuple(frame.active)

    def _same(self, scope):
        tr = saved_search_translator(self.frame)
        current = self._scope()
        if current[0] is not scope[0] or current[1] != scope[1]:
            raise ValueError(tr('The library or topic changed. Open saved searches again.'))

    @staticmethod
    def _label(row, position, tr=None):
        tr = tr or saved_search_translator(None)
        field = tr('research notes') if row.field == 'note' else tr('saved quotations')
        return tr('{position}. {name} — {field}; limit {limit}; {state}',
                  position=position, name=row.name, field=field, limit=row.limit,
                  state=tr('archived') if row.archived else tr('active'))

    def manage(self, event=None):
        tr = saved_search_translator(self.frame)
        try:
            scope = self._scope()
            manager = QueryManager(scope[0], *scope[1])
            cursors, after = [], None
            while True:
                self._same(scope)
                page = manager.list(include_archived=True, limit=50, after=after)
                choices = [tr('Create a new saved search')]
                choices += [self._label(row, i + 1, tr) for i, row in enumerate(page.rows)]
                next_index = previous_index = None
                if page.next_cursor is not None:
                    next_index = len(choices)
                    choices.append(tr('Next page of saved searches'))
                if cursors:
                    previous_index = len(choices)
                    choices.append(tr('Previous page of saved searches'))
                picked = self.dialogs.choose(self.frame, tr('Manage saved topic searches'),
                    tr('{total} saved searches in this topic. Archived definitions are kept for restoration.', total=page.total), choices)
                if picked is None:
                    self.frame.report(tr('Saved search manager closed.'))
                    return
                self._same(scope)
                if type(picked) is not int or not 0 <= picked < len(choices):
                    raise ValueError(tr('Select a saved search from the current page.'))
                if picked == next_index:
                    cursors.append(after)
                    after = page.next_cursor
                    continue
                if picked == previous_index:
                    after = cursors.pop()
                    continue
                if picked == 0:
                    values = self.dialogs.definition(self.frame, tr('Create saved topic search'))
                    if values is None:
                        self.frame.report(tr('New saved search cancelled.'))
                        return
                    self._same(scope)
                    manager.create(**values)
                    self.frame.report(tr('Saved search created. It will search the current evidence each time it runs.'))
                    return
                expected = page.rows[picked - 1]
                self._act(scope, manager, expected)
                return
        except Exception as exc:
            self.frame.report(tr('Saved search command not completed: {error}', error=exc))

    def _act(self, scope, manager, expected):
        tr = saved_search_translator(self.frame)
        actions = ([tr('Restore this saved search'), tr('Duplicate as a new active search')] if expected.archived else
                   [tr('Run this saved search'), tr('Edit name and search criteria'),
                    tr('Duplicate as a new search'), tr('Archive this saved search')])
        picked = self.dialogs.choose(self.frame, expected.name,
            (tr('Searches research notes.') if expected.field == 'note' else tr('Searches saved quotations.')) +
            tr(' Maximum {limit} results.\nQuery: {query}', limit=expected.limit, query=expected.query), actions)
        if picked is None:
            self.frame.report(tr('Saved search action cancelled.'))
            return
        self._same(scope)
        if type(picked) is not int or not 0 <= picked < len(actions):
            raise ValueError(tr('Choose one of the saved search actions.'))
        if not expected.archived and picked == 0:
            self._run(scope, manager, expected)
        elif not expected.archived and picked == 1:
            values = self.dialogs.definition(self.frame, tr('Edit saved topic search'), expected)
            if values is None:
                self.frame.report(tr('Saved search edit cancelled.'))
                return
            self._same(scope)
            manager.update(expected, **values)
            self.frame.report(tr('Saved search updated. Its definition changed; source quotations and notes are preserved.'))
        elif (expected.archived and picked == 1) or (not expected.archived and picked == 2):
            name = self.dialogs.text(self.frame, tr('Duplicate saved search'), tr('Name for the new saved search'),
                                     tr('{name} (copy)', name=expected.name))
            if name is None:
                self.frame.report(tr('Saved search duplication cancelled.'))
                return
            self._same(scope)
            manager.duplicate(expected, name.strip())
            self.frame.report(tr('Saved search duplicated as a separate active definition.'))
        elif expected.archived:
            manager.restore(expected)
            self.frame.report(tr('Saved search restored. It can be run or edited again.'))
        else:
            manager.archive(expected)
            self.frame.report(tr('Saved search archived. Use Manage saved topic searches to restore it.'))

    def _run(self, scope, manager, expected):
        frame = self.frame
        tr = saved_search_translator(frame)
        settled = False
        # A host may be rebound in place without replacing its object identity.
        location = (scope[0].root, scope[0].database)

        def current():
            return (frame.library is scope[0] and frame.active == scope[1]
                    and (frame.library.root, frame.library.database) == location
                    and not frame.working and not getattr(frame, 'busy', False)
                    and not getattr(frame, '_closing', False))

        def deliverable():
            if not current():
                return False
            if frame.cancel_event.is_set():
                frame.report(tr('Saved search cancelled. No results were displayed.'))
                return False
            return True

        def reviewed_definition():
            if not deliverable():
                return False
            definition = manager.get(expected.id)
            if not deliverable():
                return False
            if definition != expected:
                frame.report(tr('The saved search changed. Run its current definition again.'))
                return False
            return True

        def complete(rows):
            nonlocal settled
            if settled:
                return
            settled = True
            if not reviewed_definition():
                return
            from .desktop_app import format_topic_results
            presentation = format_topic_results(rows, tr=tr)
            # Another editor may commit while the formatter is running. Recheck
            # the definition and delivery scope at the final presentation boundary.
            if not reviewed_definition():
                return
            self.dialogs.show(frame, expected.name, presentation)
            if current():
                frame.status.SetFocus()

        frame.run_job(tr('Running saved topic search'),
            lambda: manager.run(expected, cancelled=frame.cancel_event.is_set), complete)


def install_query_manager_actions(frame):
    import wx
    if getattr(frame, 'query_manager_actions', None) is not None:
        return frame.query_manager_actions
    actions = QueryActions(frame)
    for index in range(frame.menu_bar.GetMenuCount()):
        label = frame.menu_bar.GetMenuLabel(index).replace('&', '')
        if label == 'Research':
            menu = frame.menu_bar.GetMenu(index)
            item = menu.Append(wx.ID_ANY, 'Manage saved topic searches…')
            frame.Bind(wx.EVT_MENU, actions.manage, item)
            frame.query_manager_actions = actions
            return actions
    raise ValueError('Research menu is required for the saved search manager.')
