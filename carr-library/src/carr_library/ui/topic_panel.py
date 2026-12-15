"""Native Topics UI candidate. Caller supplies authorized TopicTree transactions."""
from uuid import uuid4

import wx

from .studio_dialog_language import dialog_translator


_TOPIC_UK = {
    'Research topics and sections': 'Теми та розділи досліджень',
    'Topic name': 'Назва теми',
    'Move to parent topic': 'Перемістити до батьківської теми',
    'Topic operation status': 'Стан операцій із темами',
    'Create root topic': 'Створити кореневу тему',
    'Create child topic': 'Створити дочірню тему',
    'Rename selected topic': 'Перейменувати вибрану тему',
    'Move selected topic': 'Перемістити вибрану тему',
    'Move selected topic up': 'Перемістити вибрану тему вгору',
    'Move selected topic down': 'Перемістити вибрану тему вниз',
    'Archive selected topic': 'Архівувати вибрану тему',
    'Restore archived topic': 'Відновити архівовану тему',
    'Refresh topics': 'Оновити теми',
    'Topics and sections': 'Теми та розділи',
    'Root (no parent)': 'Корінь (без батьківської теми)',
    '{count} active topics.': 'Активних тем: {count}.',
    'Topics unavailable. Refresh after checking the active library.':
        'Теми недоступні. Перевірте активну бібліотеку та оновіть список.',
    'Topic change rejected. Review the selection and try again.':
        'Зміну теми відхилено. Перевірте вибір і повторіть спробу.',
    'Choose a destination topic first.': 'Спочатку виберіть тему призначення.',
    'This topic is already first in its section.': 'Ця тема вже перша у своєму розділі.',
    'This topic is already last in its section.': 'Ця тема вже остання у своєму розділі.',
    'Topic moved up.': 'Тему переміщено вгору.',
    'Topic moved down.': 'Тему переміщено вниз.',
    'Select a topic first.': 'Спочатку виберіть тему.',
    'Archive the selected topic and hide its sections?':
        'Архівувати вибрану тему та приховати її розділи?',
    'Confirm archive': 'Підтвердження архівування',
    '&Yes': 'Так (&Y)',
    '&No': 'Ні (&N)',
    'Selection changed. Archive cancelled.': 'Вибір змінився. Архівування скасовано.',
    'Choose a topic to restore. Topics beneath an archived parent become available after their parent is restored.':
        'Виберіть тему для відновлення. Теми всередині архівованої батьківської теми стануть доступними після її відновлення.',
    'There are no archived topics available to restore.':
        'Немає архівованих тем, доступних для відновлення.',
    'Topics unavailable. Open the library without a research topic, then try restoring again.':
        'Теми недоступні. Відкрийте бібліотеку без вибору дослідницької теми й повторіть відновлення.',
    'Topic or library changed. Refresh topics before restoring.':
        'Тема або бібліотека змінилася. Оновіть список тем перед відновленням.',
    'Topic restored. Previously active sections are available again.':
        'Тему відновлено. Раніше активні розділи знову доступні.',
}


class TopicPanel(wx.Panel):
    def __init__(self, parent, workspace, transaction):
        super().__init__(parent)
        self.workspace = workspace
        self.transaction = transaction
        self.rows = {}
        self.items = {}
        self.parents = []
        self._topic_status = None
        tr = self._topic_text
        self.tree = wx.TreeCtrl(self, style=wx.TR_DEFAULT_STYLE | wx.TR_SINGLE)
        self.name_caption = wx.StaticText(self, label=tr('Topic name'))
        self.name = wx.TextCtrl(self)
        self.destination_caption = wx.StaticText(self, label=tr('Move to parent topic'))
        self.destination = wx.Choice(self)
        self._topic_labels = (
            (None, self.tree, 'Research topics and sections'),
            (self.name_caption, self.name, 'Topic name'),
            (self.destination_caption, self.destination, 'Move to parent topic'),
        )
        for _, control, label in self._topic_labels:
            control.SetName(tr(label))
        self._topic_buttons = []
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(self.tree, 1, wx.EXPAND)
        layout.Add(self.name_caption)
        layout.Add(self.name, 0, wx.EXPAND)
        layout.Add(self.destination_caption)
        layout.Add(self.destination, 0, wx.EXPAND)
        for label, handler in [('Create root topic', self.create_root),
                               ('Create child topic', self.create_child),
                               ('Rename selected topic', self.rename),
                               ('Move selected topic', self.move),
                               ('Move selected topic up', self.move_up),
                               ('Move selected topic down', self.move_down),
                               ('Archive selected topic', self.archive),
                               ('Restore archived topic', self.restore),
                               ('Refresh topics', self.refresh)]:
            button = wx.Button(self, label=tr(label))
            button.SetName(tr(label))
            button.Bind(wx.EVT_BUTTON, handler)
            self._topic_buttons.append((button, label))
            layout.Add(button)
        # Create status last to match the visible order. wxMSW can still
        # bypass a read-only control; explicitly bridge this one Tab edge.
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY | wx.TE_MULTILINE)
        self.status.SetMinSize((-1, 56))
        self.status.SetName(tr('Topic operation status'))
        self._topic_labels += ((None, self.status, 'Topic operation status'),)
        layout.Add(self.status, 0, wx.EXPAND)
        self.SetSizer(layout)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_topic_status_tab)
        self.refresh()

    def _on_topic_status_tab(self, event):
        """Keep the read-only status reachable without replacing general traversal."""
        if event.GetKeyCode() == wx.WXK_TAB:
            focused = wx.Window.FindFocus()
            modifiers = event.GetModifiers()
            refresh = self._topic_buttons[-1][0]
            target = None
            if focused is refresh and modifiers == wx.MOD_NONE:
                target = self.status
            elif focused is self.status and modifiers == wx.MOD_SHIFT:
                target = refresh
            if target is not None and target.IsEnabled() and target.IsShownOnScreen():
                target.SetFocus()
                return
        event.Skip()

    def _topic_text(self, message, **values):
        return dialog_translator(self, _TOPIC_UK)(message, **values)

    def _set_topic_status(self, message, **values):
        rendered = self._topic_text(message, **values)
        self.status.SetValue(rendered)
        self._topic_status = (message, values, rendered)

    def apply_topic_language(self):
        """Relabel the existing authorized tree without a refresh or focus change."""
        tr = self._topic_text
        for caption, control, label in self._topic_labels:
            rendered = tr(label)
            if caption is not None:
                caption.SetLabel(rendered)
            control.SetName(rendered)
        for button, label in self._topic_buttons:
            rendered = tr(label)
            button.SetLabel(rendered)
            button.SetName(rendered)
        root = self.tree.GetRootItem()
        if root.IsOk():
            rendered = tr('Topics and sections')
            if self.tree.GetItemText(root) != rendered:
                self.tree.SetItemText(root, rendered)
        if self.parents and self.parents[0] is None and self.destination.GetCount() == len(self.parents):
            selected = self.destination.GetSelection()
            rendered = tr('Root (no parent)')
            if self.destination.GetString(0) != rendered:
                self.destination.SetString(0, rendered)
                if self.destination.GetSelection() != selected:
                    self.destination.SetSelection(selected)
        # Never translate user topic names, draft text or unrelated status.
        if self._topic_status is not None:
            message, values, rendered = self._topic_status
            if self.status.GetValue() == rendered:
                self._set_topic_status(message, **values)
            else:
                self._topic_status = None
        self.Layout()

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
        root = self.tree.AddRoot(self._topic_text('Topics and sections'))
        self.parents = [None]
        self.destination.Append(self._topic_text('Root (no parent)'))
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
            self._set_topic_status('{count} active topics.', count=len(rows))
        except Exception:
            self._clear()
            self._set_topic_status('Topics unavailable. Refresh after checking the active library.')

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
            self._set_topic_status('Topic change rejected. Review the selection and try again.')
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
            self._set_topic_status('Choose a destination topic first.')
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
                message = ('This topic is already first in its section.' if direction < 0
                           else 'This topic is already last in its section.')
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
            self._set_topic_status(message)
        else:
            self.tree.SetFocus()

    def move_up(self, event=None):
        self._reorder(-1)

    def move_down(self, event=None):
        self._reorder(1)

    def archive(self, event=None):
        selected = self._selected()
        if selected not in self.rows:
            self._set_topic_status('Select a topic first.')
            return
        confirmed_row = self.rows[selected]
        tr = self._topic_text
        dialog = wx.MessageDialog(self, tr('Archive the selected topic and hide its sections?'),
                                  tr('Confirm archive'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            dialog.SetYesNoLabels(tr('&Yes'), tr('&No'))
            confirmed = dialog.ShowModal() == wx.ID_YES
        finally:
            dialog.Destroy()
        if not confirmed:
            return
        if selected != self._selected() or self.rows.get(selected) != confirmed_row:
            self._set_topic_status('Selection changed. Archive cancelled.')
            return
        def operation(service, selected, rows):
            if rows[selected] != confirmed_row:
                raise ValueError('topic changed after confirmation')
            service.archive(selected)
            return None
        self._change(operation)

    def _restore_context(self):
        """Bind the modal result to its owning library as well as this panel."""
        context = (self.workspace, self.transaction)
        owner, seen = self, set()
        while owner is not None and id(owner) not in seen:
            seen.add(id(owner))
            library = getattr(owner, 'library', None)
            if library is not None:
                return context + (library, getattr(library, 'root', None),
                                  getattr(owner, 'active', None))
            getter = getattr(owner, 'GetParent', None)
            owner = getter() if callable(getter) else None
        return context

    @staticmethod
    def _restore_choices(service):
        rows = {row.id: row for row in service.list_topics(include_archived=True)}
        visible = {row.id for row in service.list_topics()}
        result = []
        for row in rows.values():
            if not row.archived or (row.parent is not None and row.parent not in visible):
                continue
            path = [row]
            while path[-1].parent is not None:
                path.append(rows[path[-1].parent])
            result.append(tuple(reversed(path)))
        return tuple(result)

    def restore(self, event=None):
        context = self._restore_context()
        tr = self._topic_text
        choices = None
        try:
            with self.transaction() as service:
                self._check(service)
                choices = self._restore_choices(service)
            if not choices:
                self._set_topic_status('There are no archived topics available to restore.')
                self.tree.SetFocus()
                return
            dialog = wx.SingleChoiceDialog(self, tr(
                'Choose a topic to restore. Topics beneath an archived parent become available after their parent is restored.'),
                tr('Restore archived topic'),
                [f'{number}. ' + ' / '.join(row.name for row in path)
                 for number, path in enumerate(choices, 1)])
            try:
                if dialog.ShowModal() != wx.ID_OK:
                    return
                index = dialog.GetSelection()
            finally:
                dialog.Destroy()
            if not 0 <= index < len(choices) or self._restore_context() != context:
                raise ValueError('Topic restore context changed.')
            selected = choices[index]
            with self.transaction() as service:
                self._check(service)
                # Revalidate the exact ID and every displayed ancestor after
                # the modal dialog. Names and row order never select a topic.
                live = self._restore_choices(service)
                if self._restore_context() != context or selected not in live:
                    raise ValueError('Topic restore selection changed.')
                service.restore(selected[-1].id, expected=selected[-1])
        except Exception:
            self.refresh()
            self._set_topic_status(
                'Topics unavailable. Open the library without a research topic, then try restoring again.'
                if choices is None else 'Topic or library changed. Refresh topics before restoring.')
            self.tree.SetFocus()
            return
        self.refresh(selected=selected[-1].id)
        self._set_topic_status('Topic restored. Previously active sections are available again.')
        self.tree.SetFocus()
