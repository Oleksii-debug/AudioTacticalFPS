"""Candidate native shell composing existing panels; host owns authorization.

list_scopes() yields (workspace, topic_or_None, label) for authorized scopes.
bind_scope(workspace, topic) returns ScopeServices after fresh authorization.
Every bound service must independently enforce authorization on each operation.
No global search, database access, or new persistence contract here.
"""
import wx
from carr_library.citations.csl import ATTRIBUTION
from .paged_search_panel import PagedSearchPanel
from .catalog_panel import CatalogPanel
from .topic_panel import TopicPanel
from .evidence_panel import EvidencePanel
from .scope_bindings import ScopeServices, bind_scope_services, scope_labels
from .studio_dialog_language import dialog_translator


_SHELL_UK = {
    'Citation processor attribution. ': 'Відомості про процесор цитування. ',
    'Library and research topic': 'Бібліотека й тема дослідження',
    'Open selected scope': 'Відкрити вибрану бібліотеку або тему',
    'Refresh libraries and topics': 'Оновити бібліотеки й теми',
    'Library operation status': 'Стан операцій бібліотеки',
    'Discard the unsaved research note?': 'Відкинути незбережену дослідницьку нотатку?',
    'Unsaved note': 'Незбережена нотатка',
    'Note retained. Open Evidence and Notes to resume editing.': 'Нотатка залишилася в редакторі. Відкрийте «Джерельні свідчення й нотатки», щоб продовжити редагування.',
    'Access changed. Previous view closed; unsaved edits not saved.': 'Доступ змінився. Попереднє подання закрито; незбережені зміни не записано.',
    'Select a library or topic and choose Open.': 'Виберіть бібліотеку або тему й натисніть кнопку відкриття.',
    'No libraries available.': 'Немає доступних бібліотек.',
    'Authorization unavailable. View closed; unsaved edits not saved.': 'Не вдалося перевірити доступ. Подання закрито; незбережені зміни не записано.',
    'Choose a library or topic first.': 'Спочатку виберіть бібліотеку або тему.',
    'Research library sections': 'Розділи дослідницької бібліотеки',
    'library only': 'лише бібліотека',
    'topic {topic}': 'тема {topic}',
    '{label} (library {workspace}; {kind})': '{label} (бібліотека {workspace}; {kind})',
    '{original} (choice {number})': '{original} (варіант {number})',
    'Choose the research topic for this quotation.': 'Виберіть тему дослідження для цієї цитати.',
    'Save quotation': 'Зберегти цитату',
    'Create a research topic in Topics and Sections first.': 'Спочатку створіть тему дослідження у вкладці «Теми й розділи».',
    'Search': 'Пошук',
    'Books and Collections': 'Книжки й колекції',
    'Topics and Sections': 'Теми й розділи',
    'Evidence and Notes': 'Джерельні свідчення й нотатки',
    'Research library opened.': 'Дослідницьку бібліотеку відкрито.',
    'Scope unavailable. View closed; unsaved edits not saved.': 'Бібліотека або тема недоступна. Подання закрито; незбережені зміни не записано.',
    'New library': 'Нова бібліотека',
    'Library name': 'Назва бібліотеки',
    'Library description (optional)': 'Опис бібліотеки (необов’язково)',
    'Rename library': 'Перейменувати бібліотеку',
    'Describe library': 'Описати бібліотеку',
    'Archive library': 'Архівувати бібліотеку',
    'Archive library "{name}"? Its sources and notes will be preserved.': 'Архівувати бібліотеку «{name}»? Її джерела й нотатки буде збережено.',
    'Archive': 'Архівувати',
    'Keep library': 'Залишити бібліотеку',
    'There are no archived libraries.': 'Немає архівованих бібліотек.',
    'Choose a library to restore.': 'Виберіть бібліотеку для відновлення.',
    'Archived libraries': 'Архівовані бібліотеки',
    'The library view changed. Open the command again.': 'Подання бібліотеки змінилося. Відкрийте команду повторно.',
    'An operation is already running. Wait or choose Cancel current operation.': 'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».',
    'Open a library first.': 'Спочатку відкрийте бібліотеку.',
}


class WorkspaceFrame(wx.Frame):
    def __init__(self, parent, list_scopes, bind_scope):
        super().__init__(parent, title='Resonance', size=(900, 700))
        self.list_scopes, self.bind_scope = list_scopes, bind_scope
        self.active = self.book = self.evidence = None
        self.scopes = []
        self.busy = False
        self._shell_pages = []
        self._shell_rows = ()
        self._shell_status = None
        self.host = wx.Panel(self)
        self.layout = wx.BoxSizer(wx.VERTICAL)
        self.host.SetSizer(self.layout)
        self.citation_credit = wx.StaticText(self.host, label=ATTRIBUTION)
        self.citation_credit.SetName('Citation processor attribution. ' + ATTRIBUTION.replace('\n', ' '))
        self.layout.Add(self.citation_credit, 0, wx.EXPAND)
        self.choice = wx.Choice(self.host)
        self.choice.SetName('Library and research topic')
        self.scope_caption = wx.StaticText(self.host, label='Library and research topic')
        self.layout.Add(self.scope_caption)
        self.layout.Add(self.choice, 0, wx.EXPAND)
        self._shell_buttons = []
        for label, handler in [('Open selected scope', self.open_selected),
                               ('Refresh libraries and topics', self.refresh_scopes)]:
            button = wx.Button(self.host, label=label)
            button.Bind(wx.EVT_BUTTON, handler)
            button.SetName(label)
            self._shell_buttons.append((button, label))
            self.layout.Add(button)
        self.status = wx.TextCtrl(self.host, style=wx.TE_READONLY)
        self.status.SetName('Library operation status')
        self.layout.Add(self.status, 0, wx.EXPAND)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.refresh_scopes()

    def _shell_text(self, message, **values):
        return dialog_translator(self, _SHELL_UK)(message, **values)

    def _set_shell_status(self, message):
        rendered = self._shell_text(message)
        self.status.SetValue(rendered)
        self._shell_status = (message, rendered)

    def apply_workspace_language(self):
        """Relabel existing controls without reopening an authorized scope or moving focus."""
        tr = self._shell_text
        scope_caption = tr('Library and research topic')
        self.scope_caption.SetLabel(scope_caption)
        self.choice.SetName(scope_caption)
        # Re-render only the already displayed, authorized rows; never refresh
        # scopes or replace their identities just to change presentation language.
        if self.choice.GetCount() == len(self._shell_rows):
            selected = self.choice.GetSelection()
            labels = scope_labels(self._shell_rows, translate=tr)
            for index, label in enumerate(labels):
                if self.choice.GetString(index) != label:
                    self.choice.SetString(index, label)
            if self.choice.GetSelection() != selected:
                self.choice.SetSelection(selected)
        self.status.SetName(tr('Library operation status'))
        self.citation_credit.SetName(tr('Citation processor attribution. ') + ATTRIBUTION.replace('\n', ' '))
        for button, label in self._shell_buttons:
            caption = tr(label)
            button.SetLabel(caption)
            button.SetName(caption)
        if self.book is not None:
            self.book.SetName(tr('Research library sections'))
            for index in range(self.book.GetPageCount()):
                current = self.book.GetPage(index)
                for page, canonical in self._shell_pages:
                    if current is page:
                        self.book.SetPageText(index, tr(canonical))
                        break
        # A service or the desktop controller may have replaced our status.
        # Do not translate or overwrite an unrelated message or source text.
        if self._shell_status is not None:
            message, rendered = self._shell_status
            if self.status.GetValue() == rendered:
                self._set_shell_status(message)
            else:
                self._shell_status = None
        self.host.Layout()

    def _dirty(self):
        p = self.evidence
        return p is not None and p.displayed is not None and p.note.GetValue() != p.displayed.note

    def _confirm(self):
        # Consent covers exactly this draft, not another note/view which a
        # nested native message loop may have installed in the meantime.
        evidence, scope = self.evidence, self.active
        library = getattr(self, 'library', None)
        if evidence is None:
            return True
        try:
            displayed = evidence.displayed
            if displayed is None:
                return True
            draft = evidence.note.GetValue()
        except RuntimeError:
            return False
        if draft == displayed.note:
            return True
        confirmed = wx.MessageBox(
            self._shell_text('Discard the unsaved research note?'), self._shell_text('Unsaved note'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) == wx.YES
        if not confirmed:
            return False
        try:
            if (self.evidence is not evidence or self.active != scope
                    or getattr(self, 'library', None) is not library
                    or evidence.displayed is not displayed or evidence.note.GetValue() != draft):
                return False
        except RuntimeError:
            # A destroyed native editor cannot confirm a later draft.
            return False
        discard = getattr(evidence, 'discard_recovery', None)
        return discard() if callable(discard) else True

    def _restore_note_focus(self):
        # A dirty note can belong to a hidden page. Reveal that exact page
        # without page-changing events before requesting keyboard focus.
        book, evidence = self.book, self.evidence
        try:
            if book is not None and evidence is not None:
                for index in range(book.GetPageCount()):
                    if book.GetPage(index) is evidence:
                        book.ChangeSelection(index)
                        evidence.note.SetFocus()
                        return
        except Exception:
            pass
        # Focus failure must not reach scope teardown and discard the draft.
        try:
            self._set_shell_status('Note retained. Open Evidence and Notes to resume editing.')
            self.status.SetFocus()
        except Exception:
            pass

    def _drop(self):
        old = self.book
        self.active = self.book = self.evidence = None
        self._shell_pages = []
        if old is not None:
            old.Hide()
            self.layout.Detach(old)
            old.Destroy()
        self.host.Layout()

    def _load_scopes(self):
        rows = tuple(self.list_scopes())
        ids = []
        for workspace, topic, label in rows:
            if (not isinstance(workspace, str) or not workspace or
                    (topic is not None and (not isinstance(topic, str) or not topic)) or
                    not isinstance(label, str) or not label.strip()):
                raise ValueError('invalid authorized scope')
            ids.append((workspace, topic))
        if len(set(ids)) != len(ids):
            raise ValueError('duplicate authorized scope')
        return rows, ids

    def refresh_scopes(self, event=None):
        if self.busy:
            return
        self.busy = True
        try:
            rows, ids = self._load_scopes()
            self.choice.Clear()
            self.scopes = ids
            self._shell_rows = rows
            for label in scope_labels(rows, translate=self._shell_text):
                self.choice.Append(label)
            if self.active is not None and self.active not in ids:
                self._drop()
                self._set_shell_status('Access changed. Previous view closed; unsaved edits not saved.')
            else:
                self._set_shell_status('Select a library or topic and choose Open.' if ids else 'No libraries available.')
            if ids:
                self.choice.SetSelection(ids.index(self.active) if self.active in ids else 0)
        except Exception:
            self.scopes = []
            self._shell_rows = ()
            self.choice.Clear()
            self._drop()
            self._set_shell_status('Authorization unavailable. View closed; unsaved edits not saved.')
        finally:
            self.busy = False

    def open_selected(self, event=None):
        if self.busy:
            return
        self.busy = True
        book = None
        try:
            i = self.choice.GetSelection()
            if not 0 <= i < len(self.scopes):
                self._set_shell_status('Choose a library or topic first.')
                return
            scope = self.scopes[i]
            _, live = self._load_scopes()
            if self.active is not None and self.active not in live:
                self._drop()
                self._set_shell_status('Access changed. Previous view closed; unsaved edits not saved.')
                return
            if scope not in live:
                raise ValueError('scope no longer authorized')
            if not self._confirm():
                # Cancelling a modal command must not destroy the live note
                # merely because selection restoration is no longer possible.
                try:
                    index = self.scopes.index(self.active) if self.active in self.scopes else -1
                    self.choice.SetSelection(index)
                except Exception:
                    pass
                self._restore_note_focus()
                return
            services = self.bind_scope(*scope)
            if not isinstance(services, ScopeServices) or (services.workspace, services.topic) != scope:
                raise ValueError('bound scope mismatch')
            self._drop()
            book = wx.Notebook(self.host)
            book.SetName(self._shell_text('Research library sections'))
            search = self.make_search_panel(book, services)
            search.set_workspace(scope[0])
            pages = [(search, 'Search'),
                     (CatalogPanel(book, scope[0], services.catalog_tx, services.collections), 'Books and Collections'),
                     (TopicPanel(book, scope[0], services.topic_tx), 'Topics and Sections')]
            evidence = None
            if scope[1] is not None:
                evidence = self.make_evidence_panel(book, services)
                pages.append((evidence, 'Evidence and Notes'))
            for page, label in pages:
                if not book.AddPage(page, self._shell_text(label)):
                    raise RuntimeError('could not add page')
            self.layout.Add(book, 1, wx.EXPAND)
            self.book, self.evidence, self.active = book, evidence, scope
            self._shell_pages = pages
            book = None
            self.host.Layout()
            self._set_shell_status('Research library opened.')
            search.query.SetFocus()
        except Exception:
            if book is not None:
                book.Hide()
                self.layout.Detach(book)
                book.Destroy()
            self._drop()
            self._set_shell_status('Scope unavailable. View closed; unsaved edits not saved.')
            self.choice.SetFocus()
        finally:
            self.busy = False

    def on_close(self, event):
        if event.CanVeto():
            if self.busy:
                event.Veto()
                return
            self.busy = True
            try:
                if not self._confirm():
                    event.Veto()
                    self._restore_note_focus()
                    return
            finally:
                self.busy = False
        event.Skip()

    def make_search_panel(self, parent, services):
        """Allow the desktop host to add filters without replacing service boundaries."""
        return PagedSearchPanel(parent, services.search, services.load_context,
                                verified_copy=services.verified_copy)

    def make_evidence_panel(self,parent,services):
        return EvidencePanel(parent,services.workspace,services.topic,services.evidence_tx)
