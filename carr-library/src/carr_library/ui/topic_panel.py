"""Native Topics UI candidate. Caller supplies authorized TopicTree transactions."""
from uuid import uuid4

import wx


class TopicPanel(wx.Panel):
    def __init__(self, parent, workspace, transaction):
        super().__init__(parent)
        self.workspace = workspace
        self.transaction = transaction
        self.rows = {}
        self.items = {}
        self.parents = []
        self.tree = wx.TreeCtrl(self, style=wx.TR_DEFAULT_STYLE | wx.TR_SINGLE)
        self.tree.SetName('Research topics and sections')
        # Native MSW fields use their preceding static sibling as the label.
        name_caption = wx.StaticText(self, label='Topic name')
        self.name = wx.TextCtrl(self)
        self.name.SetName('Topic name')
        destination_caption = wx.StaticText(self, label='Move to parent topic')
        self.destination = wx.Choice(self)
        self.destination.SetName('Move to parent topic')
        status_caption = wx.StaticText(self, label='Topic operation status')
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY)
        self.status.SetName('Topic operation status')
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(self.tree, 1, wx.EXPAND)
        layout.Add(name_caption)
        layout.Add(self.name, 0, wx.EXPAND)
        layout.Add(destination_caption)
        layout.Add(self.destination, 0, wx.EXPAND)
        for label, handler in [('Create root topic', self.create_root),
                               ('Create child topic', self.create_child),
                               ('Rename selected topic', self.rename),
                               ('Move selected topic', self.move),
                               ('Move selected topic up', self.move_up),
                               ('Move selected topic down', self.move_down),
                               ('Archive selected topic', self.archive),
                               ('Refresh topics', self.refresh)]:
            button = wx.Button(self, label=label)
            button.Bind(wx.EVT_BUTTON, handler)
            layout.Add(button)
        layout.Add(status_caption)
        layout.Add(self.status, 0, wx.EXPAND)
        self.SetSizer(layout)
        self.refresh()

    def _check(self, service):
        if service.workspace != self.workspace:
            raise ValueError('workspace changed')

    def _selected(self):
        item = self.tree.GetSelection()
        return self.tree.GetItemData(item) if item.IsOk() else None

    def _clear(self):
        self.rows.clear()
        self.items.clear()
        self.parents.clear()
        self.tree.DeleteAllItems()
        self.destination.Clear()

    def _populate(self, rows, selected):
        self._clear()
        self.rows = {row.id: row for row in rows}
        if len(self.rows) != len(rows):
            raise ValueError('duplicate topic identity')
        children = {}
        for row in rows:
            children.setdefault(row.parent, []).append(row)
        root = self.tree.AddRoot('Topics and sections')
        self.parents = [None]
        self.destination.Append('Root (no parent)')
        pending = [(root, row, 0) for row in reversed(children.get(None, []))]
        while pending:
            parent, row, depth = pending.pop()
            item = self.tree.AppendItem(parent, row.name, data=row.id)
            self.items[row.id] = item
            self.parents.append(row.id)
            self.destination.Append('  ' * min(depth, 20) + row.name)
            pending.extend((item, child, depth + 1)
                           for child in reversed(children.get(row.id, [])))
        if len(self.items) != len(rows):
            raise ValueError('unreachable topic')
        self.destination.SetSelection(0)
        target = self.items.get(selected, root)
        self.tree.SelectItem(target)
        self.tree.EnsureVisible(target)
        self.tree.Expand(root)

    def refresh(self, event=None, *, selected=None):
        try:
            if selected is None:
                selected = self._selected()
            with self.transaction() as service:
                self._check(service)
                rows = service.list_topics()
            self._populate(rows, selected)
            self.status.SetValue(f'{len(rows)} active topics.')
        except Exception:
            self._clear()
            self.status.SetValue('Topics unavailable. Refresh after checking the active library.')

    def _change(self, operation, *, require_selection=True, destination=None):
        selected = self._selected()
        try:
            with self.transaction() as service:
                self._check(service)
                live = {row.id: row for row in service.list_topics()}
                if require_selection and (selected not in live or live[selected] != self.rows.get(selected)):
                    raise ValueError('stale topic selection')
                if destination is not None and (destination not in live or live[destination] != self.rows.get(destination)):
                    raise ValueError('stale destination')
                target = operation(service, selected, live)
        except Exception:
            self.refresh()
            self.status.SetValue('Topic change rejected. Review the selection and try again.')
            return False
        self.refresh(selected=target)
        self.tree.SetFocus()
        return True

    @staticmethod
    def _next_position(rows, parent):
        return max((row.position for row in rows.values() if row.parent == parent), default=-1) + 1

    def _create(self, child):
        def operation(service, selected, rows):
            parent = selected if child else None
            topic = uuid4().hex
            service.create(topic, self.name.GetValue(), parent=parent,
                           position=self._next_position(rows, parent))
            return topic
        self._change(operation, require_selection=child)

    def create_root(self, event=None):
        self._create(False)

    def create_child(self, event=None):
        self._create(True)

    def rename(self, event=None):
        def operation(service, selected, rows):
            service.rename(selected, self.name.GetValue())
            return selected
        self._change(operation)

    def move(self, event=None):
        index = self.destination.GetSelection()
        if not 0 <= index < len(self.parents):
            self.status.SetValue('Choose a destination topic first.')
            return
        parent = self.parents[index]
        def operation(service, selected, rows):
            service.move(selected, parent, position=self._next_position(rows, parent))
            return selected
        self._change(operation, destination=parent)

    def _reorder(self, direction):
        message = ''

        def operation(service, selected, rows):
            nonlocal message
            parent = rows[selected].parent
            siblings = sorted((row for row in rows.values() if row.parent == parent),
                              key=lambda row: (row.position, row.id))
            index = next(i for i, row in enumerate(siblings) if row.id == selected)
            destination = index + direction
            if not 0 <= destination < len(siblings):
                edge = 'first' if direction < 0 else 'last'
                message = f'This topic is already {edge} in its section.'
                return selected
            siblings[index], siblings[destination] = siblings[destination], siblings[index]
            # Existing imports may have tied or sparse positions. Renumber only
            # visible siblings in this authorized transaction, without reparenting.
            for position, row in enumerate(siblings):
                if row.position != position:
                    service.move(row.id, parent, position=position)
            message = 'Topic moved up.' if direction < 0 else 'Topic moved down.'
            return selected

        if self._change(operation):
            self.status.SetValue(message)
        else:
            self.tree.SetFocus()

    def move_up(self, event=None):
        self._reorder(-1)

    def move_down(self, event=None):
        self._reorder(1)

    def archive(self, event=None):
        selected = self._selected()
        if selected not in self.rows:
            self.status.SetValue('Select a topic first.')
            return
        if wx.MessageBox('Archive the selected topic and hide its sections?',
                         'Confirm archive', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                         self) != wx.YES:
            return
        if selected != self._selected():
            self.status.SetValue('Selection changed. Archive cancelled.')
            return
        def operation(service, selected, rows):
            service.archive(selected)
            return None
        self._change(operation)
