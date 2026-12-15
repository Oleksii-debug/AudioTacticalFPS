"""Headless shell probe. Fake wx and child panels; not native accessibility proof."""
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


class Control:
    def __init__(self, *args, **kw):
        self.parent = args[0] if args else None
        self.children = []
        if isinstance(self.parent, Control):
            self.parent.children.append(self)
        self.items, self.pages = [], []
        self.selection, self.value = -1, ''
        self.destroyed = self.focused = self.hidden = False
        self.name, self.label = '', kw.get('label', '')
    def SetSizer(self, x): pass
    def SetName(self, x): self.name = x
    def SetLabel(self, x): self.label = x
    def Bind(self, *args): pass
    def Layout(self): pass
    def Add(self, *args): pass
    def Detach(self, *args): pass
    def Clear(self): self.items, self.selection = [], -1
    def Append(self, x): self.items.append(x)
    def GetCount(self): return len(self.items)
    def GetString(self, index): return self.items[index]
    def SetString(self, index, label): self.items[index] = label; self.selection = -1
    def SetSelection(self, x): self.selection = x
    def GetSelection(self): return self.selection
    def SetValue(self, x): self.value = x
    def GetValue(self): return self.value
    def SetFocus(self): self.focused = True
    def Hide(self): self.hidden = True
    def Destroy(self): self.destroyed = True
    def GetPageCount(self): return len(self.pages)
    def GetPage(self, index): return self.pages[index][0]
    def SetPageText(self, index, label): self.pages[index] = (self.pages[index][0], label); return True
    def ChangeSelection(self, index): self.selection = index
    def AddPage(self, page, label):
        self.pages.append((page, label))
        if self.selection == -1: self.selection = 0
        return True


class Child:
    def __init__(self, *args, **kw):
        self.args = args
        self.query = self.note = Control()
        self.displayed = SimpleNamespace(note='saved')
        self.note.SetValue('saved')
    def set_workspace(self, workspace): self.workspace = workspace


def load():
    wx = ModuleType('wx')
    for name in ('Frame', 'Panel', 'Choice', 'Button', 'TextCtrl', 'StaticText', 'BoxSizer', 'Notebook'):
        setattr(wx, name, Control)
    for name in ('VERTICAL', 'EXPAND', 'TE_READONLY', 'EVT_BUTTON', 'EVT_CLOSE', 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES'):
        setattr(wx, name, 1)
    wx.MessageBox = lambda *args: 0
    pkg = ModuleType('shell_probe')
    pkg.__path__ = []
    mods = {'wx': wx, 'shell_probe': pkg}
    for path, name in [('paged_search_panel', 'PagedSearchPanel'), ('catalog_panel', 'CatalogPanel'),
                       ('topic_panel', 'TopicPanel'), ('evidence_panel', 'EvidencePanel')]:
        mod = ModuleType('shell_probe.' + path)
        setattr(mod, name, Child)
        mods[mod.__name__] = mod
    # Installed qualification preloads the verified application package.
    # Honor that selected package instead of reopening the checkout fallback.
    package = sys.modules.get('carr_library')
    if package is not None:
        source = Path(package.__file__).resolve().parent / 'ui/workspace_shell.py'
    else:
        source = Path(__file__).resolve().parent / 'workspace_shell.py'
        if not source.exists():
            source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/workspace_shell.py'
    pkg.__path__ = [str(source.parent)]
    spec = importlib.util.spec_from_file_location('shell_probe.workspace_shell', source)
    mod = importlib.util.module_from_spec(spec)
    mods[spec.name] = mod
    with patch.dict(sys.modules, mods):
        spec.loader.exec_module(mod)
    return mod


M = load()


class Tests(unittest.TestCase):
    def setUp(self):
        self.scopes = [('a', 't', 'Same title'), ('b', 't', 'Same title'), ('b', None, 'Library')]
        M.wx.MessageBox = lambda *args: 0
        self.f = M.WorkspaceFrame(None, lambda: self.scopes, self.bind)
    def bind(self, w, t):
        cb = lambda *args: None
        return M.ScopeServices(w, t, cb, cb, cb, cb, cb, cb, cb)
    def open(self, i):
        self.f.choice.SetSelection(i)
        self.f.open_selected()
    def test_tabs_and_identity(self):
        self.open(0)
        self.assertEqual(self.f.active, ('a', 't'))
        self.assertEqual([label for _, label in self.f.book.pages], ['Search', 'Books and Collections', 'Topics and Sections', 'Evidence and Notes'])
        self.assertEqual(self.f.book.pages[0][0].workspace, 'a')
        self.assertEqual(self.f.evidence.args[1:3], ('a', 't'))
    def test_dirty_cancel(self):
        self.open(0)
        book = self.f.book
        self.f.evidence.note.SetValue('draft')
        self.open(1)
        self.assertIs(self.f.book, book)
        self.assertFalse(book.destroyed)
        self.assertEqual(self.f.evidence.note.GetValue(), 'draft')
        self.assertTrue(self.f.evidence.note.focused)
    def test_dirty_confirm_switch(self):
        self.open(0)
        book = self.f.book
        self.f.evidence.note.SetValue('draft')
        M.wx.MessageBox = lambda *args: M.wx.YES
        self.open(1)
        self.assertTrue(book.destroyed and book.hidden)
        self.assertEqual(self.f.active, ('b', 't'))
        self.assertEqual(self.f.evidence.note.GetValue(), 'saved')
    def test_library_only(self):
        self.open(2)
        self.assertEqual(self.f.active, ('b', None))
        self.assertIsNone(self.f.evidence)
        self.assertEqual(len(self.f.book.pages), 3)
    def test_revoked(self):
        self.open(0)
        book = self.f.book
        self.scopes.pop(0)
        self.f.refresh_scopes()
        self.assertTrue(book.destroyed)
        self.assertIsNone(self.f.active)
        self.assertIn('Access changed', self.f.status.value)
    def test_mismatched_binding(self):
        self.f.bind_scope = lambda *args: self.bind('b', 't')
        self.open(0)
        self.assertIsNone(self.f.book)
        self.assertIn('unavailable', self.f.status.value)
    def test_constructor_failure(self):
        created = []
        def notebook(*args):
            b = Control()
            created.append(b)
            return b
        with patch.object(M.wx, 'Notebook', notebook), patch.object(M, 'TopicPanel', side_effect=ValueError):
            self.open(0)
        self.assertTrue(created[0].destroyed)
        self.assertIsNone(self.f.active)
    def test_dirty_close_veto(self):
        self.open(0)
        self.f.evidence.note.SetValue('draft')
        e = SimpleNamespace(CanVeto=lambda: True, veto=False, skipped=False)
        e.Veto = lambda: setattr(e, 'veto', True)
        e.Skip = lambda: setattr(e, 'skipped', True)
        self.f.on_close(e)
        self.assertTrue(e.veto)
        self.assertFalse(e.skipped)
    def test_hidden_note_cancel_switch(self):
        self.open(0)
        book, note = self.f.book, self.f.evidence.note
        note.SetValue("draft")
        book.SetSelection(0)
        with patch.object(note, "SetFocus", side_effect=lambda: self.assertIs(book.GetPage(book.GetSelection()), self.f.evidence)):
            self.open(1)
        self.assertIs(self.f.book, book)
        self.assertEqual(self.f.active, ("a", "t"))
        self.assertEqual(note.GetValue(), "draft")
        self.assertEqual(book.GetSelection(), 3)
    def test_hidden_note_cancel_close(self):
        self.open(0)
        book, note = self.f.book, self.f.evidence.note
        note.SetValue("draft")
        book.SetSelection(1)
        e = SimpleNamespace(CanVeto=lambda: True, veto=False, skipped=False)
        e.Veto = lambda: setattr(e, "veto", True)
        e.Skip = lambda: setattr(e, "skipped", True)
        with patch.object(note, "SetFocus", side_effect=lambda: self.assertIs(book.GetPage(book.GetSelection()), self.f.evidence)):
            self.f.on_close(e)
        self.assertTrue(e.veto)
        self.assertFalse(e.skipped)
        self.assertEqual(note.GetValue(), "draft")
        self.assertEqual(book.GetSelection(), 3)
    def test_focus_failure_preserves_draft(self):
        self.open(0)
        book, note = self.f.book, self.f.evidence.note
        note.SetValue("draft")
        with patch.object(book, "ChangeSelection", side_effect=RuntimeError("focus failure")):
            self.open(1)
        self.assertIs(self.f.book, book)
        self.assertEqual(self.f.active, ("a", "t"))
        self.assertEqual(note.GetValue(), "draft")
        self.assertIn("Note retained", self.f.status.value)
    def test_library_only_topic_none_label(self):
        self.scopes = [("a", None, "Same title"), ("a", "none", "Same title")]
        self.f.refresh_scopes()
        self.assertEqual(len(set(self.f.choice.items)), 2)
        self.open(1)
        self.assertEqual(self.f.active, ("a", "none"))
    def test_real_title_cannot_collide_with_generated_scope_label(self):
        self.scopes = [('a', None, 'Same title'), ('a', 'none', 'Same title')]
        self.f.refresh_scopes()
        original_labels = self.f.choice.items[:]
        self.scopes.append(('b', None, original_labels[0]))
        self.f.refresh_scopes()
        self.assertEqual(self.f.choice.items[:2], original_labels)
        self.assertEqual(len(set(self.f.choice.items)), 3)
        self.open(2)
        self.assertEqual(self.f.active, ('b', None))
    def test_duplicate_ids(self):
        self.open(0)
        book = self.f.book
        self.scopes.append(self.scopes[0])
        self.f.refresh_scopes()
        self.assertTrue(book.destroyed)
        self.assertEqual(self.f.scopes, [])

    def switch(self, language):
        self.f.ui_language = language
        self.f.apply_workspace_language()

    def test_native_scope_label_is_adjacent_without_changing_focusable_sibling_order(self):
        # This models native creation order, independently of layout.Add and
        # SetName. Actual Windows MSAA/NVDA admission remains a separate gate.
        children = self.f.host.children
        self.assertEqual(children[:3], [self.f.citation_credit, self.f.scope_caption, self.f.choice])
        self.assertEqual([child for child in children if child not in
                          (self.f.citation_credit, self.f.scope_caption, self.f.status_caption)],
                         [self.f.choice, *(button for button, _ in self.f._shell_buttons), self.f.status])
        self.f.choice.SetSelection(1)
        self.f.choice.SetFocus()
        for language, caption in (('uk', 'Бібліотека й тема дослідження'),
                                  ('en', 'Library and research topic')):
            with self.subTest(language=language):
                self.switch(language)
                previous = children[children.index(self.f.choice) - 1]
                self.assertIs(previous, self.f.scope_caption)
                self.assertEqual(previous.label, caption)
                self.assertEqual(self.f.choice.name, caption)
                self.assertEqual(self.f.choice.GetSelection(), 1)
                self.assertTrue(self.f.choice.focused)
                self.assertEqual(self.f.scopes, [('a', 't'), ('b', 't'), ('b', None)])

    def test_native_status_label_is_adjacent_and_language_switch_keeps_external_result_and_focus(self):
        children = self.f.host.children
        self.assertIs(children[children.index(self.f.status) - 1], self.f.status_caption)
        self.assertEqual(self.f.status_caption.label, self.f.status.name)
        value = 'Literal {result} & Україна — C:/exports/Copy.json'
        self.f.status.SetValue(value)
        self.f.status.SetFocus()
        self.f.choice.SetSelection(1)
        before = tuple(self.f.scopes)
        for language, caption in (('uk', 'Стан операцій бібліотеки'), ('en', 'Library operation status')):
            with self.subTest(language=language):
                self.switch(language)
                self.assertEqual(self.f.status_caption.label, caption)
                self.assertEqual(self.f.status.name, caption)
                self.assertEqual(self.f.status.GetValue(), value)
                self.assertTrue(self.f.status.focused)
                self.assertFalse(self.f.status_caption.focused)
                self.assertEqual(self.f.choice.GetSelection(), 1)
                self.assertEqual(tuple(self.f.scopes), before)

    def test_locale_round_trip_preserves_identity_and_focus(self):
        self.open(0)
        book, note = self.f.book, self.f.evidence.note
        pages = [page for page, _ in book.pages]
        locale_calls = []
        pages[1].apply_catalog_language = lambda: locale_calls.append(('catalog', self.f.ui_language))
        pages[2].apply_topic_language = lambda: locale_calls.append(('topics', self.f.ui_language))
        labels = self.f.choice.items[:]
        note.SetValue('Незбережений draft')
        book.ChangeSelection(3)
        note.SetFocus()
        with patch.object(self.f, 'list_scopes', side_effect=AssertionError('unexpected authorization refresh')), \
                patch.object(self.f, 'bind_scope', side_effect=AssertionError('unexpected rebinding')):
            self.switch('uk')
            self.assertEqual(self.f.choice.name, 'Бібліотека й тема дослідження')
            self.assertEqual(self.f.scope_caption.label, self.f.choice.name)
            self.assertEqual(self.f.status.name, 'Стан операцій бібліотеки')
            self.assertEqual(book.name, 'Розділи дослідницької бібліотеки')
            self.assertEqual([label for _, label in book.pages], ['Пошук', 'Книжки й колекції', 'Теми й розділи', 'Джерельні свідчення й нотатки'])
            self.assertEqual(self.f.status.value, 'Дослідницьку бібліотеку відкрито.')
            self.assertEqual(self.f.choice.items, ['Same title (бібліотека a; тема t)', 'Same title (бібліотека b; тема t)', 'Library'])
            self.assertEqual(self.f.choice.GetSelection(), 0)
            self.assertEqual(self.f.active, ('a', 't'))
            self.assertEqual(book.GetSelection(), 3)
            self.assertTrue(note.focused)
            self.assertEqual(note.GetValue(), 'Незбережений draft')
            self.assertEqual([page for page, _ in book.pages], pages)
            self.assertFalse(book.destroyed)
            self.assertEqual(locale_calls, [('catalog', 'uk'), ('topics', 'uk')])
            self.switch('en')
            self.assertEqual(locale_calls, [('catalog', 'uk'), ('topics', 'uk'),
                                            ('catalog', 'en'), ('topics', 'en')])
            self.assertEqual([label for _, label in book.pages], ['Search', 'Books and Collections', 'Topics and Sections', 'Evidence and Notes'])
            self.assertEqual(self.f.status.value, 'Research library opened.')
            self.assertEqual(self.f.choice.items, labels)
            self.assertEqual(self.f.choice.GetSelection(), 0)
            self.assertEqual(note.GetValue(), 'Незбережений draft')

    def test_new_library_only_pages_follow_language(self):
        self.switch('uk')
        self.open(2)
        self.assertEqual(self.f.active, ('b', None))
        self.assertEqual([label for _, label in self.f.book.pages], ['Пошук', 'Книжки й колекції', 'Теми й розділи'])
        self.assertIsNone(self.f.evidence)
        self.assertEqual(self.f.status.value, 'Дослідницьку бібліотеку відкрито.')

    def test_unsaved_confirmation_and_cancel_focus_uk(self):
        self.open(0)
        self.f.evidence.note.SetValue('draft')
        book, note = self.f.book, self.f.evidence.note
        self.switch('uk')
        book.ChangeSelection(0)
        calls = []
        M.wx.MessageBox = lambda *args: calls.append(args) or 0
        self.open(1)
        self.assertEqual(calls[0][:2], ('Відкинути незбережену дослідницьку нотатку?', 'Незбережена нотатка'))
        self.assertIs(self.f.book, book)
        self.assertEqual(book.GetSelection(), 3)
        self.assertEqual(note.GetValue(), 'draft')
        self.assertTrue(note.focused)

    def test_external_status_and_extra_page_unchanged(self):
        self.open(0)
        book = self.f.book
        extra = Control()
        book.AddPage(extra, 'User-supplied label')
        self.f.status.SetValue('External diagnostic: книга')
        self.switch('uk')
        self.switch('en')
        self.assertEqual(self.f.status.value, 'External diagnostic: книга')
        self.assertEqual(book.pages[-1], (extra, 'User-supplied label'))

    def test_revocation_remains_fail_closed_in_uk(self):
        self.open(0)
        old = self.f.book
        self.switch('uk')
        self.scopes.pop(0)
        self.f.refresh_scopes()
        self.assertTrue(old.destroyed)
        self.assertIsNone(self.f.active)
        self.assertEqual(self.f._shell_pages, [])
        self.assertEqual(self.f.status.value, 'Доступ змінився. Попереднє подання закрито; незбережені зміни не записано.')

    def test_no_scope_and_authorization_failure_uk(self):
        self.switch('uk')
        self.scopes.clear()
        self.f.refresh_scopes()
        self.assertEqual(self.f.status.value, 'Немає доступних бібліотек.')
        self.f.open_selected()
        self.assertEqual(self.f.status.value, 'Спочатку виберіть бібліотеку або тему.')
        with patch.object(self.f, 'list_scopes', side_effect=RuntimeError('denied')):
            self.f.refresh_scopes()
        self.assertEqual(self.f.status.value, 'Не вдалося перевірити доступ. Подання закрито; незбережені зміни не записано.')
        self.assertEqual(self.f._shell_rows, ())
        self.switch('en')
        self.assertEqual(self.f.choice.items, [])

    def test_uk_button_names_and_attribution_are_exact(self):
        self.switch('uk')
        self.assertEqual([b.label for b, _ in self.f._shell_buttons], ['Відкрити вибрану бібліотеку або тему', 'Оновити бібліотеки й теми'])
        self.assertTrue(all(b.name == b.label for b, _ in self.f._shell_buttons))
        self.assertTrue(self.f.citation_credit.name.endswith(M.ATTRIBUTION.replace('\n', ' ')))
        self.switch('en')
        self.assertEqual([b.label for b, _ in self.f._shell_buttons], ['Open selected scope', 'Refresh libraries and topics'])

    def test_localized_scope_collision_preserves_selection_and_source_title(self):
        self.scopes = [('a', None, 'Same'), ('a', 'none', 'Same'),
                       ('a', 'other', 'Same (бібліотека a; тема none)')]
        self.f.refresh_scopes()
        self.f.choice.SetSelection(1)
        self.switch('uk')
        self.assertEqual(self.f.choice.GetSelection(), 1)
        self.assertEqual(len(set(self.f.choice.items)), 3)
        self.assertEqual(self.f.choice.items[0], 'Same (бібліотека a; лише бібліотека)')
        self.assertEqual(self.f.choice.items[1], 'Same (бібліотека a; тема none)')
        self.assertTrue(self.f.choice.items[2].startswith(self.scopes[2][2]))
        self.f.open_selected()
        self.assertEqual(self.f.active, ('a', 'none'))


    def test_refresh_preserves_pending_scope_identity_across_reorder(self):
        for language in ('en', 'uk'):
            with self.subTest(language=language):
                self.setUp()
                self.switch(language)
                self.open(0)
                book = self.f.book
                note = self.f.evidence.note
                note.SetValue('Незбережений draft')
                self.f.choice.SetSelection(1)
                self.f.choice.SetFocus()
                self.scopes[:] = [self.scopes[2], self.scopes[0], self.scopes[1]]
                self.f.refresh_scopes()
                self.assertEqual(self.f.choice.GetSelection(), 2)
                self.assertEqual(self.f.scopes[2], ('b', 't'))
                self.assertEqual(self.f.active, ('a', 't'))
                self.assertIs(self.f.book, book)
                self.assertEqual(note.GetValue(), 'Незбережений draft')
                self.assertTrue(self.f.choice.focused)
                self.assertFalse(book.destroyed)

    def test_refresh_unchanged_does_not_replace_native_choices(self):
        for language in ('en', 'uk'):
            with self.subTest(language=language):
                self.setUp()
                self.switch(language)
                choice = self.f.choice
                choice.SetSelection(2)
                choice.SetFocus()
                with patch.object(choice, 'Clear', wraps=choice.Clear) as clear, \
                        patch.object(choice, 'Append', wraps=choice.Append) as append, \
                        patch.object(choice, 'SetSelection', wraps=choice.SetSelection) as select:
                    self.f.refresh_scopes()
                    clear.assert_not_called()
                    append.assert_not_called()
                    select.assert_not_called()
                self.assertEqual(choice.GetSelection(), 2)
                self.assertTrue(choice.focused)

    def test_refresh_revoked_pending_scope_never_selects_another(self):
        for language, status in (('en', 'Choose a library or topic first.'),
                                 ('uk', 'Спочатку виберіть бібліотеку або тему.')):
            with self.subTest(language=language):
                self.setUp()
                self.switch(language)
                self.open(0)
                book = self.f.book
                self.f.choice.SetSelection(1)
                self.scopes.pop(1)
                self.f.refresh_scopes()
                self.assertEqual(self.f.choice.GetSelection(), -1)
                with patch.object(self.f, 'bind_scope', side_effect=AssertionError('unexpected scope opening')) as bind:
                    self.f.open_selected()
                    bind.assert_not_called()
                self.assertEqual(self.f.status.value, status)
                self.assertEqual(self.f.active, ('a', 't'))
                self.assertIs(self.f.book, book)

    def test_refresh_revoked_active_scope_remains_fail_closed(self):
        for language in ('en', 'uk'):
            with self.subTest(language=language):
                self.setUp()
                self.switch(language)
                self.open(0)
                book = self.f.book
                self.scopes.pop(0)
                self.f.refresh_scopes()
                self.assertTrue(book.destroyed)
                self.assertIsNone(self.f.active)
                self.assertEqual(self.f.choice.GetSelection(), -1)
                self.f.refresh_scopes()
                self.assertEqual(self.f.choice.GetSelection(), -1)

    def test_refresh_first_admitted_scope_keeps_existing_startup_default(self):
        self.assertEqual(self.f.choice.GetSelection(), 0)
        self.scopes.clear()
        self.f.refresh_scopes()
        self.assertEqual(self.f.choice.GetSelection(), -1)
        self.scopes.append(('a', None, 'Library'))
        self.f.refresh_scopes()
        self.assertEqual(self.f.choice.GetSelection(), 0)


if __name__ == '__main__':
    unittest.main()
