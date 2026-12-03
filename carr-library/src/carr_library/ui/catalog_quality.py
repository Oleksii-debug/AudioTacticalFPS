"""Native, keyboard-readable catalog review using the existing desktop job runner."""
import wx

from carr_library.catalog.quality import ISSUE_LABELS, catalog_quality
from carr_library.ui.studio_dialog_language import dialog_translator, accessible_caption


_UK = {
    "Catalog quality": "Якість каталогу",
    "Catalog quality summary and limitations": "Підсумок якості каталогу та обмеження",
    "All books in this library": "Усі книжки в цій бібліотеці",
    "Collection: {name}; ID {identity}": "Колекція: {name}; ID {identity}",
    "Collection: {name}": "Колекція: {name}",
    "Collection to check": "Колекція для перевірки",
    "All issues": "Усі проблеми",
    "Catalog issue filter": "Фільтр проблем каталогу",
    "Editions requiring catalog review": "Видання, що потребують перевірки каталогу",
    "&Previous editions": "Попередні видання (&P)",
    "&Next editions": "Наступні видання (&N)",
    "Previous catalog quality page": "Попередня сторінка перевірки каталогу",
    "Next catalog quality page": "Наступна сторінка перевірки каталогу",
    "Selected edition issues and related edition identities": "Проблеми вибраного видання та ідентифікатори пов’язаних видань",
    "Catalog quality status": "Стан перевірки каталогу",
    "&Check selected collection": "Перевірити вибрану колекцію (&C)",
    "Check selected collection again": "Повторно перевірити вибрану колекцію",
    "&Edit selected edition metadata": "Редагувати метадані вибраного видання (&E)",
    "Edit metadata for the selected edition": "Редагувати метадані вибраного видання",
    "&Close": "Закрити (&L)",
    "Missing title": "Відсутня назва",
    "Missing authors": "Відсутні автори",
    "Missing language": "Відсутня мова",
    "No active collection": "Немає активної колекції",
    "Same registered source asset": "Однаковий зареєстрований файл джерела",
    "Possible duplicate metadata": "Можливе дублювання метаданих",
    "Untitled": "Без назви",
    "unknown": "невідомо",
    "{title}; author {authors}; language {language}; edition {edition}; volume {volume}; edition ID {identity}": "{title}; автор: {authors}; мова: {language}; видання: {edition}; том: {volume}; ID видання {identity}",
    "Work ID: {identity}": "ID твору: {identity}",
    "Registered source asset SHA-256: {asset}": "SHA-256 зареєстрованого файла джерела: {asset}",
    "Related edition records in this checked scope:": "Пов’язані записи видань у перевіреній області:",
    "Showing the first {limit} of {total} related editions here. Use the issue filter and Next editions to inspect every record.": "Показано перші {limit} із {total} пов’язаних видань. Використовуйте фільтр проблем і кнопку «Наступні видання», щоб переглянути всі записи.",
    "{label}: {count} editions": "{label}: {count} видань",
    "{scope}. {sources} source editions; {works} works; {assets} registered source assets; {authors} distinct author names; {languages} known languages; {collections} active collections.\n{affected} editions need review. ": "{scope}. Видань джерел: {sources}; творів: {works}; зареєстрованих файлів джерел: {assets}; різних імен авторів: {authors}; відомих мов: {languages}; активних колекцій: {collections}.\nВидань, що потребують перевірки: {affected}. ",
    "This is a read-only catalog snapshot. Possible duplicates are tentative; editions remain separate. No sources are merged or deleted. Author names are not verified people.": "Це знімок каталогу лише для читання. Можливі дублікати є припущенням; видання залишаються окремими. Джерела не об’єднуються й не видаляються. Імена авторів не є підтвердженими особами.",
    "; issues: ": "; проблеми: ",
    "Page {page}. Editions {first} to {last} of {total} in this issue filter.": "Сторінка {page}. Видання з {first} до {last} із {total} за цим фільтром проблем.",
    "No editions match this issue filter.": "Немає видань за цим фільтром проблем.",
    "Choose a collection to check.": "Виберіть колекцію для перевірки.",
    "Wait for the current operation before checking catalog quality.": "Дочекайтеся завершення поточної операції перед перевіркою якості каталогу.",
    "No title is recorded for this work.": "Для цього твору не записано назву.",
    "Author metadata is missing or incomplete. Unknown authors should remain unknown.": "Метадані авторів відсутні або неповні. Невідомі автори мають залишатися невідомими.",
    "No language is recorded for this edition.": "Для цього видання не записано мову.",
    "This edition is not assigned to any active collection.": "Це видання не належить до жодної активної колекції.",
    "These edition records refer to the same registered source asset (SHA-256 {digest}). The retained files were not re-verified by this catalog check. Keep the editions separate unless you have reviewed their provenance.": "Ці записи видань посилаються на той самий зареєстрований файл джерела (SHA-256 {digest}). Ця перевірка каталогу не перевіряла збережені файли повторно. Залишайте видання окремими, доки не перевірите їхнє походження.",
    "Possible duplicate metadata: title, authors in the same order, and language match after Unicode, letter-case and whitespace normalization. This is a tentative review hint. Different editions, volumes and source files remain separate; matching metadata does not establish that they are the same work.": "Можливе дублювання метаданих: назва, автори в тому самому порядку та мова збігаються після нормалізації Unicode, регістру та пробілів. Це лише попередня підказка для перевірки. Різні видання, томи й файли джерел залишаються окремими; збіг метаданих не доводить, що це той самий твір.",
    "Close (&X)": "Закрити (&X)",
}


def _english(message, **values):
    return message.format(**values) if values else message


_ASSET_REASON = ('These edition records refer to the same registered source asset (SHA-256 {digest}). '
                 'The retained files were not re-verified by this catalog check. '
                 'Keep the editions separate unless you have reviewed their provenance.')


def _issue_reason(issue, row, tr):
    if issue.category == 'same_asset' and issue.reason == _ASSET_REASON.format(digest=row.asset):
        return tr(_ASSET_REASON, digest=row.asset)
    return tr(issue.reason)



MAX_RELATED_EDITION_DETAILS = 200


def issue_rows(snapshot, category=None):
    """Return each affected edition once, retaining every applicable reason."""
    if category is not None and category not in dict(ISSUE_LABELS):
        raise ValueError('Unknown catalog issue filter.')
    selected = {}
    for issue in snapshot.issues:
        if category is None or issue.category == category:
            for identity in issue.edition_ids:
                selected.setdefault(identity, []).append(issue)
    return tuple((row, tuple(selected[row.edition_id])) for row in snapshot.editions
                 if row.edition_id in selected)


def edition_label(row, tr=_english):
    return tr('{title}; author {authors}; language {language}; edition {edition}; '
              'volume {volume}; edition ID {identity}',
              title=row.title or tr('Untitled'), authors='; '.join(row.authors) or tr('unknown'),
              language=row.language or tr('unknown'), edition=row.edition or tr('unknown'),
              volume=row.volume or tr('unknown'), identity=row.edition_id)


def issue_details(snapshot, row, issues, tr=_english):
    by_id = {edition.edition_id: edition for edition in snapshot.editions}
    parts = [edition_label(row, tr), tr('Work ID: {identity}', identity=row.work_id),
             tr('Registered source asset SHA-256: {asset}', asset=row.asset)]
    for issue in issues:
        parts.extend(('', tr(dict(ISSUE_LABELS)[issue.category]) + ':', _issue_reason(issue, row, tr)))
        if len(issue.edition_ids) > 1:
            parts.append(tr('Related edition records in this checked scope:'))
            parts.extend(edition_label(by_id[identity], tr)
                         for identity in issue.edition_ids[:MAX_RELATED_EDITION_DETAILS])
            if len(issue.edition_ids) > MAX_RELATED_EDITION_DETAILS:
                parts.append(tr('Showing the first {limit} of {total} related editions here. '
                                'Use the issue filter and Next editions to inspect every record.',
                                limit=MAX_RELATED_EDITION_DETAILS, total=len(issue.edition_ids)))
    return '\n'.join(parts)


class CatalogQualityDialog(wx.Dialog):
    PAGE_SIZE = 200

    def __init__(self, parent, snapshot, *, can_edit=False):
        self.tr = tr = dialog_translator(parent, _UK)
        super().__init__(parent, title=tr('Catalog quality'), size=(880, 760))
        self.snapshot = snapshot
        self.can_edit = can_edit
        self.requested_collection = snapshot.collection
        self.edit_edition_id = None
        self.page = 0
        self.rows = ()
        self.visible = ()
        layout = wx.BoxSizer(wx.VERTICAL)
        # Native MSAA/UIA associate standard controls with the preceding
        # sibling label in creation order; wx.SetName alone is not exported.
        layout.Add(wx.StaticText(self, label=tr('Catalog quality summary and limitations')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.summary = wx.TextCtrl(self, value=self._summary_text(),
                                   style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.summary.SetName(tr('Catalog quality summary and limitations'))
        self.summary.SetMinSize((-1, 120))
        layout.Add(self.summary, 0, wx.EXPAND | wx.ALL, 8)

        self.collection_ids = [None, *(identity for identity, _ in snapshot.collections)]
        layout.Add(wx.StaticText(self, label=tr('Collection to check')), 0, wx.LEFT | wx.RIGHT, 8)
        self.collection = wx.Choice(self, choices=[tr('All books in this library'),
            *(tr('Collection: {name}; ID {identity}', name=name, identity=identity) for identity, name in snapshot.collections)])
        self.collection.SetName(tr('Collection to check'))
        self.collection.SetSelection(self.collection_ids.index(snapshot.collection))
        layout.Add(self.collection, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        self.category_ids = [None, *(kind for kind, _ in ISSUE_LABELS)]
        layout.Add(wx.StaticText(self, label=tr('Catalog issue filter')), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.filter = wx.Choice(self, choices=[tr('All issues'), *(tr(label) for _, label in ISSUE_LABELS)])
        self.filter.SetName(tr('Catalog issue filter'))
        self.filter.SetSelection(0)
        self.filter.Bind(wx.EVT_CHOICE, self.on_filter)
        layout.Add(self.filter, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        layout.Add(wx.StaticText(self, label=tr('Editions requiring catalog review')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.results = wx.ListBox(self, style=wx.LB_SINGLE)
        self.results.SetName(tr('Editions requiring catalog review'))
        self.results.Bind(wx.EVT_LISTBOX, self.on_selection)
        layout.Add(self.results, 1, wx.EXPAND | wx.ALL, 8)
        pages = wx.BoxSizer(wx.HORIZONTAL)
        self.previous = wx.Button(self, label=tr('&Previous editions'))
        self.next = wx.Button(self, label=tr('&Next editions'))
        self.previous.SetName(tr('Previous catalog quality page'))
        self.next.SetName(tr('Next catalog quality page'))
        self.previous.Bind(wx.EVT_BUTTON, self.on_previous)
        self.next.Bind(wx.EVT_BUTTON, self.on_next)
        pages.Add(self.previous, 0, wx.RIGHT, 8)
        pages.Add(self.next)
        layout.Add(pages, 0, wx.LEFT | wx.RIGHT, 8)

        layout.Add(wx.StaticText(self, label=tr('Selected edition issues and related edition identities')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.details = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.details.SetName(tr('Selected edition issues and related edition identities'))
        layout.Add(self.details, 1, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self, label=tr('Catalog quality status')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self, style=wx.TE_READONLY)
        self.status.SetName(tr('Catalog quality status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.refresh = self.refresh_button = wx.Button(self, label=tr('&Check selected collection'))
        self.refresh.SetName(tr('Check selected collection again'))
        self.refresh.Bind(wx.EVT_BUTTON, self.on_refresh)
        self.edit = wx.Button(self, label=tr('&Edit selected edition metadata'))
        self.edit.SetName(tr('Edit metadata for the selected edition'))
        self.edit.Bind(wx.EVT_BUTTON, self.on_edit)
        self.close_button = wx.Button(self, wx.ID_CANCEL, tr('Close (&X)'))
        self.close_button.SetName(accessible_caption(tr('Close (&X)')))
        for control in (self.refresh, self.edit, self.close_button):
            buttons.Add(control, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        self.SetSizer(layout)
        self.SetMinSize((700, 620))
        self.on_filter()
        self.summary.SetInsertionPoint(0)
        self.summary.SetFocus()

    def _summary_text(self):
        tr = self.tr
        summary = self.snapshot.summary
        scope = (tr('All books in this library') if self.snapshot.collection is None else
                 tr('Collection: {name}', name=dict(self.snapshot.collections)[self.snapshot.collection]))
        counts = []
        for category, label in ISSUE_LABELS:
            affected = {identity for issue in self.snapshot.issues if issue.category == category
                        for identity in issue.edition_ids}
            counts.append(tr('{label}: {count} editions', label=tr(label), count=len(affected)))
        return (tr('{scope}. {sources} source editions; {works} works; '
                   '{assets} registered source assets; {authors} distinct author names; '
                   '{languages} known languages; {collections} active collections.\n'
                   '{affected} editions need review. ',
                   scope=scope, sources=summary.sources, works=summary.works,
                   assets=summary.unique_assets, authors=summary.authors, languages=summary.languages,
                   collections=summary.collections, affected=summary.affected_sources)
                + '; '.join(counts) + '.\n'
                + tr('This is a read-only catalog snapshot. Possible duplicates are tentative; editions '
                     'remain separate. No sources are merged or deleted. Author names are not verified people.'))

    def on_filter(self, event=None):
        index = self.filter.GetSelection()
        if not 0 <= index < len(self.category_ids):
            return
        self.rows = issue_rows(self.snapshot, self.category_ids[index])
        self.page = 0
        self._show_page()

    def _show_page(self):
        start = self.page * self.PAGE_SIZE
        self.visible = self.rows[start:start + self.PAGE_SIZE]
        labels = dict(ISSUE_LABELS)
        self.results.SetItems([edition_label(row, self.tr) + self.tr('; issues: ') +
                              ', '.join(self.tr(labels[issue.category]) for issue in issues)
                              for row, issues in self.visible])
        self.previous.Enable(self.page > 0)
        self.next.Enable(start + len(self.visible) < len(self.rows))
        self.status.SetValue(self.tr('Page {page}. Editions {first} to {last} of {total} in this issue filter.',
                                     page=self.page + 1, first=start + 1,
                                     last=start + len(self.visible), total=len(self.rows))
                             if self.visible else self.tr('No editions match this issue filter.'))
        if self.visible:
            self.results.SetSelection(0)
        self.on_selection()

    def on_selection(self, event=None):
        index = self.results.GetSelection()
        selected = self.visible[index] if 0 <= index < len(self.visible) else None
        self.edit.Enable(self.can_edit and selected is not None)
        self.details.SetValue(issue_details(self.snapshot, *selected, tr=self.tr) if selected else '')
        self.details.SetInsertionPoint(0)

    def on_previous(self, event=None):
        if self.page:
            self.page -= 1
            self._show_page()
            self.results.SetFocus()

    def on_next(self, event=None):
        if (self.page + 1) * self.PAGE_SIZE < len(self.rows):
            self.page += 1
            self._show_page()
            self.results.SetFocus()

    def on_refresh(self, event=None):
        index = self.collection.GetSelection()
        if not 0 <= index < len(self.collection_ids):
            self.status.SetValue(self.tr('Choose a collection to check.'))
            self.collection.SetFocus()
            return
        self.requested_collection = self.collection_ids[index]
        self.EndModal(wx.ID_APPLY)

    def on_edit(self, event=None):
        index = self.results.GetSelection()
        if self.can_edit and 0 <= index < len(self.visible):
            self.edit_edition_id = self.visible[index][0].edition_id
            self.EndModal(wx.ID_OK)


def open_catalog_quality(frame, *, collection=None, edit_edition=None):
    """Menu contract: asynchronous check; optional callback(workspace, edition_id).

The existing desktop cancel button cancels each read. A scope/data-folder change,
closed frame or late cancellation suppresses stale completion and edit actions.
Rescanning closes the modal dialog before starting the next cancellable job.
"""
    if getattr(frame, '_closing', False):
        return
    if frame.working or frame.busy:
        frame.report(dialog_translator(frame, _UK)('Wait for the current operation before checking catalog quality.'))
        return
    try:
        workspace = frame._workspace()
        scope, library = frame.active, frame.library
    except Exception as exc:
        frame.report(dialog_translator(frame, _UK)(str(exc)))
        return
    editor = edit_edition or getattr(frame, 'edit_catalog_edition', None)

    def current(*, completed=True):
        return (not getattr(frame, '_closing', False) and frame.library is library and
                frame.active == scope and (not completed or not frame.cancel_event.is_set()))

    def check(selected_collection):
        if not current(completed=False):
            return

        def read():
            return catalog_quality(library, workspace, collection=selected_collection,
                                   cancelled=frame.cancel_event.is_set)

        def done(snapshot):
            if not current():
                return
            dialog = CatalogQualityDialog(frame, snapshot, can_edit=callable(editor))
            try:
                result = dialog.ShowModal()
                requested, identity = dialog.requested_collection, dialog.edit_edition_id
            finally:
                dialog.Destroy()
            if not current():
                return
            if result == wx.ID_APPLY:
                check(requested)
            elif result == wx.ID_OK and identity is not None and callable(editor):
                editor(workspace, identity)

        frame.run_job('Checking catalog quality', read, done)

    # run_job clears the previous operation's cancellation event. Only current
    # completions should consult it; a cancelled earlier operation cannot prevent
    # the user from deliberately starting a fresh catalog check.
    check(collection)
