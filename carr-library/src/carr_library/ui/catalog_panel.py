"""Native catalog UI; reuse Catalog, with caller-authorized collection enumeration.

The transaction factory yields a workspace-bound Catalog. collections(service)
returns active (id, name) pairs from that same authorized snapshot. No migration,
source deletion, raw SQL or implicit global search is performed by this panel.
"""
from uuid import uuid4

import wx
from carr_library.catalog.read_views import browse_editions
from carr_library.ui.studio_dialog_language import dialog_translator


_CATALOG_UK = {
    'Previous books': 'Попередні книжки',
    'Next books': 'Наступні книжки',
    'Browse collection': 'Перегляд колекції',
    'Books and editions': 'Книжки й видання',
    'Membership destination': 'Колекція призначення',
    'New collection name': 'Назва нової колекції',
    'Create collection': 'Створити колекцію',
    'Add selected edition to collection': 'Додати вибране видання до колекції',
    'Remove selected edition from collection': 'Вилучити вибране видання з колекції',
    'Archive selected collection': 'Архівувати вибрану колекцію',
    'Refresh catalog': 'Оновити каталог',
    'Catalog operation status': 'Стан операції каталогу',
    'All books in this library': 'Усі книжки в цій бібліотеці',
    'Collection: {name}': 'Колекція: {name}',
    'Untitled': 'Без назви',
    'unknown': 'невідомо',
    '{number}. {title}; author {authors}; language {language}; edition {edition}; volume {volume}':
        '{number}. {title}; автори {authors}; мова {language}; видання {edition}; том {volume}',
    'Catalog unavailable. Refresh after checking the active library.':
        'Каталог недоступний. Перевірте активну бібліотеку й оновіть каталог.',
    'This collection is empty. Add an existing book or import one.':
        'Ця колекція порожня. Додайте наявну книжку або імпортуйте нову.',
    'This library has no books. Import a file or add original text.':
        'У цій бібліотеці немає книжок. Імпортуйте файл або додайте оригінальний текст.',
    'Page {page}. Showing {count} editions. More books are available. Choose Next books.':
        'Сторінка {page}. Показано видань: {count}. Є ще книжки. Виберіть «Наступні книжки».',
    'Page {page}. Showing {count} editions. Last page.':
        'Сторінка {page}. Показано видань: {count}. Остання сторінка.',
    'Selection changed. Refresh and try again.': 'Вибір змінився. Оновіть каталог і повторіть спробу.',
    'Catalog change rejected. Review the selection and try again.':
        'Зміну каталогу відхилено. Перевірте вибір і повторіть спробу.',
    'Catalog updated. {detail}': 'Каталог оновлено. {detail}',
    'This collection is now empty.': 'Тепер ця колекція порожня.',
    'Catalog change committed; refresh failed. Refresh before another change.':
        'Зміну каталогу збережено, але оновлення не вдалося. Оновіть каталог перед наступною зміною.',
    'Choose a collection to archive.': 'Виберіть колекцію для архівування.',
    'Archive collection "{name}"? Books will remain in the library.':
        'Архівувати колекцію «{name}»? Книжки залишаться в бібліотеці.',
    'Confirm collection archive': 'Підтвердити архівування колекції',
}


class CatalogPanel(wx.Panel):
    PAGE_SIZE = 200

    def __init__(self, parent, workspace, transaction, collections):
        super().__init__(parent)
        self.workspace = workspace
        self.transaction = transaction
        self.collections = collections
        self.ready = False
        self.groups = {}
        self.rows = {}
        self.filter_ids = []
        self.target_ids = []
        self.book_ids = []
        self._collection = None
        self._after = None
        self._history = []
        self._has_next = False
        self.filter = wx.Choice(self)
        self.books = wx.ListBox(self, style=wx.LB_SINGLE)
        self._catalog_labels = []
        self._catalog_buttons = []
        self._catalog_status = None
        self.previous_books = wx.Button(self, label=self._text('Previous books'))
        self.next_books = wx.Button(self, label=self._text('Next books'))
        for button, label in ((self.previous_books, 'Previous books'), (self.next_books, 'Next books')):
            button.SetName(self._text(label))
            self._catalog_buttons.append((button, label))
        self.previous_books.Bind(wx.EVT_BUTTON, self.previous_page)
        self.next_books.Bind(wx.EVT_BUTTON, self.next_page)
        self.target = wx.Choice(self)
        self.name = wx.TextCtrl(self)
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY)
        layout = wx.BoxSizer(wx.VERTICAL)
        for label, control in [('Browse collection', self.filter),
                               ('Books and editions', self.books),
                               ('Membership destination', self.target),
                               ('New collection name', self.name)]:
            caption = wx.StaticText(self, label=self._text(label))
            self._catalog_labels.append((caption, control, label))
            layout.Add(caption)
            control.SetName(self._text(label))
            layout.Add(control, 1 if control is self.books else 0, wx.EXPAND)
            if control is self.books:
                layout.Add(self.previous_books)
                layout.Add(self.next_books)
        for label, action in [('Create collection', self.create),
                              ('Add selected edition to collection', self.assign),
                              ('Remove selected edition from collection', self.remove),
                              ('Archive selected collection', self.archive),
                              ('Refresh catalog', self.refresh)]:
            button = wx.Button(self, label=self._text(label))
            button.SetName(self._text(label))
            self._catalog_buttons.append((button, label))
            button.Bind(wx.EVT_BUTTON, action)
            layout.Add(button)
        self.status.SetName(self._text('Catalog operation status'))
        layout.Add(self.status, 0, wx.EXPAND)
        self.SetSizer(layout)
        self.filter.Bind(wx.EVT_CHOICE, self.refresh)
        self.refresh()

    def _text(self, message, **values):
        return dialog_translator(self, _CATALOG_UK)(message, **values)

    def _edition_label(self, number, row):
        unknown = self._text('unknown')
        return self._text(
            '{number}. {title}; author {authors}; language {language}; edition {edition}; volume {volume}',
            number=number, title=row.title or self._text('Untitled'),
            authors='; '.join(row.authors) or unknown, language=row.language or unknown,
            edition=row.edition or unknown, volume=row.volume or unknown)

    def _set_catalog_status(self, message, *, updated=False, **values):
        detail = self._text(message, **values)
        rendered = self._text('Catalog updated. {detail}', detail=detail) if updated else detail
        self.status.SetValue(rendered)
        self._catalog_status = (message, updated, values, rendered)

    @staticmethod
    def _relabel_items(control, labels):
        if control.GetCount() != len(labels):
            return
        selected = control.GetSelection()
        for index, label in enumerate(labels):
            if control.GetString(index) != label:
                control.SetString(index, label)
        if control.GetSelection() != selected:
            control.SetSelection(selected)

    def apply_catalog_language(self):
        """Relabel the authorized snapshot without reopening it or moving focus."""
        for caption, control, label in self._catalog_labels:
            text = self._text(label)
            caption.SetLabel(text)
            control.SetName(text)
        for button, label in self._catalog_buttons:
            text = self._text(label)
            button.SetLabel(text)
            button.SetName(text)
        self.status.SetName(self._text('Catalog operation status'))
        if self.ready:
            self._relabel_items(self.filter, [self._text('All books in this library') if key is None else
                self._text('Collection: {name}', name=self.groups[key]) for key in self.filter_ids])
            self._relabel_items(self.books, [self._edition_label(number, self.rows[key])
                for number, key in enumerate(self.book_ids, 1)])
        if self._catalog_status is not None:
            message, updated, values, rendered = self._catalog_status
            if self.status.GetValue() == rendered:
                self._set_catalog_status(message, updated=updated, **values)
            else:
                self._catalog_status = None
        self.Layout()

    @staticmethod
    def _selected(control, ids):
        index = control.GetSelection()
        return ids[index] if 0 <= index < len(ids) else None

    def _selection(self):
        return (self._selected(self.filter, self.filter_ids),
                self._selected(self.target, self.target_ids),
                self._selected(self.books, self.book_ids))

    def _snapshot(self, service, collection, *, after=None):
        if service.workspace != self.workspace:
            raise ValueError('workspace changed')
        pairs = tuple(self.collections(service))
        groups = dict(pairs)
        if len(groups) != len(pairs) or None in groups:
            raise ValueError('invalid collection identities')
        if collection is not None and collection not in groups:
            raise ValueError('collection no longer active')
        # One extra row tells us whether Next is available without loading the
        # whole catalogue or inventing a total. Authors share this same snapshot.
        page = browse_editions(service, collection=collection, after=after,
                               limit=self.PAGE_SIZE + 1)
        editions = page[:self.PAGE_SIZE]
        rows = {r.edition_id: r for r in editions}
        if len(rows) != len(editions):
            raise ValueError('duplicate edition identity')
        return groups, rows, len(page) > self.PAGE_SIZE

    def _clear(self):
        self.ready = False
        self._has_next = False
        self.groups, self.rows = {}, {}
        self.filter_ids, self.target_ids, self.book_ids = [], [], []
        for control in (self.filter, self.target, self.books):
            control.Clear()
        self.previous_books.Enable(False)
        self.next_books.Enable(False)

    def _show_collections(self, groups, collection, target):
        self.groups = groups
        self.filter_ids = [None, *groups]
        self.target_ids = list(groups)
        self.filter.Append(self._text('All books in this library'))
        for name in groups.values():
            self.filter.Append(self._text('Collection: {name}', name=name))
            self.target.Append(name)
        self.filter.SetSelection(self.filter_ids.index(collection))
        if target in self.target_ids:
            self.target.SetSelection(self.target_ids.index(target))
        elif self.target_ids:
            self.target.SetSelection(self.target_ids.index(collection) if collection in self.target_ids else 0)

    def refresh(self, event=None, *, selection=None):
        collection, target, edition = self._selection() if selection is None else selection
        after, history = self._after, list(self._history)
        if collection != self._collection:
            after, history = None, []
        fell_back = False
        try:
            with self.transaction() as service:
                groups, rows, has_next = self._snapshot(service, collection, after=after)
                # A removed final member can empty the current page. Revisit a
                # previous cursor rather than strand the user on an empty page.
                # Every query remains bounded and uses this authorized snapshot.
                while not rows and history:
                    after, _ = history.pop()
                    fell_back = True
                    groups, rows, has_next = self._snapshot(service, collection, after=after)
            self._clear()
            self._collection, self._after, self._history = collection, after, history
            self._has_next = has_next
            self._show_collections(groups, collection, target)
            self.rows = rows
            self.book_ids = list(rows)
            for number, row in enumerate(rows.values(), 1):
                self.books.Append(self._edition_label(number, row))
            if edition in self.book_ids:
                self.books.SetSelection(self.book_ids.index(edition))
            elif self.book_ids:
                self.books.SetSelection(len(self.book_ids) - 1 if fell_back else 0)
            self.ready = True
            self.previous_books.Enable(bool(history))
            self.next_books.Enable(has_next)
            self._set_page_status()
            return True
        except Exception:
            self._clear()
            self._collection, self._after, self._history = None, None, []
            self._set_catalog_status('Catalog unavailable. Refresh after checking the active library.')
            return False

    def _page_status_spec(self):
        if not self.rows:
            return (('This collection is empty. Add an existing book or import one.'
                     if self._collection is not None else
                     'This library has no books. Import a file or add original text.'), {})
        return (('Page {page}. Showing {count} editions. More books are available. Choose Next books.'
                 if self._has_next else 'Page {page}. Showing {count} editions. Last page.'),
                {'page': len(self._history) + 1, 'count': len(self.rows)})

    def _page_status(self):
        message, values = self._page_status_spec()
        return self._text(message, **values)

    def _set_page_status(self, *, updated=False):
        message, values = self._page_status_spec()
        self._set_catalog_status(message, updated=updated, **values)

    def next_page(self, event=None):
        collection, target, edition = self._selection()
        if not self.ready:
            return False
        if collection != self._collection:
            return self.refresh()
        if not self._has_next or not self.book_ids:
            return False
        self._history.append((self._after, edition))
        self._after = self.book_ids[-1]
        if self.refresh(selection=(collection, target, None)):
            (self.books if self.book_ids else self.status).SetFocus()
            return True
        self.status.SetFocus()
        return False

    def previous_page(self, event=None):
        collection, target, _ = self._selection()
        if not self.ready:
            return False
        if collection != self._collection:
            return self.refresh()
        if not self._history:
            return False
        self._after, edition = self._history.pop()
        if self.refresh(selection=(collection, target, edition)):
            (self.books if self.book_ids else self.status).SetFocus()
            return True
        self.status.SetFocus()
        return False

    def _change(self, action, selection, *, needs_target=False, needs_book=False):
        if (not self.ready or selection != self._selection() or
                selection[0] != self._collection):
            self._set_catalog_status('Selection changed. Refresh and try again.')
            self.status.SetFocus()
            return
        collection, target, edition = selection
        try:
            with self.transaction() as service:
                groups, rows, _ = self._snapshot(service, collection, after=self._after)
                if needs_target and (target not in groups or groups[target] != self.groups.get(target)):
                    raise ValueError('stale collection')
                if needs_book and (edition not in rows or rows[edition] != self.rows.get(edition)):
                    raise ValueError('stale edition')
                next_selection = action(service, selection)
        except Exception:
            self.refresh()
            self._set_catalog_status('Catalog change rejected. Review the selection and try again.')
            self.status.SetFocus()
            return
        if self.refresh(selection=next_selection):
            if not self.rows and next_selection[0] is not None:
                self._set_catalog_status('This collection is now empty.', updated=True)
            else:
                self._set_page_status(updated=True)
            (self.books if self.book_ids else self.status).SetFocus()
        else:
            self._set_catalog_status('Catalog change committed; refresh failed. Refresh before another change.')
            self.status.SetFocus()

    def create(self, event=None):
        def action(service, selected):
            key = uuid4().hex
            service.create_collection(key, self.name.GetValue())
            return (selected[0], key, selected[2])
        self._change(action, self._selection())

    def assign(self, event=None):
        def action(service, selected):
            service.assign(selected[1], selected[2])
            return selected
        self._change(action, self._selection(), needs_target=True, needs_book=True)

    def remove(self, event=None):
        def action(service, selected):
            if not service.remove(selected[1], selected[2]):
                raise ValueError('membership absent')
            return selected
        self._change(action, self._selection(), needs_target=True, needs_book=True)

    def archive(self, event=None):
        selected = self._selection()
        if not self.ready or selected[1] not in self.groups:
            self._set_catalog_status('Choose a collection to archive.')
            self.status.SetFocus()
            return
        if wx.MessageBox(self._text('Archive collection "{name}"? Books will remain in the library.',
                                     name=self.groups[selected[1]]),
                         self._text('Confirm collection archive'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                         self) != wx.YES:
            return
        def action(service, selection):
            service.archive(selection[1])
            return (None if selection[0] == selection[1] else selection[0], None, selection[2])
        self._change(action, selected, needs_target=True)
