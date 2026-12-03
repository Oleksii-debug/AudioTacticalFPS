"""Catalog component contracts; synthetic controls/transactions, not native NVDA."""
import ast
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest


class Control:
    def __init__(self, parent=None, *args, **kw):
        self.parent = parent
        self.label = kw.get('label', '')
        self.name = self.value = ''
        self.items = []
        self.selection = -1
        self.enabled = True
        self.focuses = 0
        self.handlers = {}
        self.children = []
        if isinstance(parent, Control):
            parent.children.append(self)

    def GetParent(self): return self.parent
    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def Bind(self, event, handler): self.handlers[event] = handler
    def Add(self, *args): pass
    def SetSizer(self, layout): pass
    def SetMinSize(self, size): pass
    def Layout(self): pass
    def Clear(self): self.items.clear(); self.selection = -1
    def Append(self, text): self.items.append(text)
    def GetCount(self): return len(self.items)
    def GetString(self, index): return self.items[index]
    def SetString(self, index, text): self.items[index] = text; self.selection = -1
    def GetSelection(self): return self.selection
    def SetSelection(self, index): self.selection = index
    def GetValue(self): return self.value
    def SetValue(self, value): self.value = value
    def SetFocus(self): self.focuses += 1
    def Enable(self, value): self.enabled = value


class Service:
    def __init__(self):
        self.workspace = 'w'
        self.groups = {'c1': 'Колекція {raw} & café', 'c2': 'unknown'}
        self.rows = [
            NS(edition_id='e1', title='Книга {raw} &', authors=('Åsa', 'Іван'),
               language='uk', edition='unknown', volume=None),
            NS(edition_id='e2', title=None, authors=(), language=None, edition=None, volume=None),
            NS(edition_id='e3', title='Untitled', authors=('unknown',),
               language='en', edition='2', volume='3'),
        ]
        self.members = {'c1': {'e1'}, 'c2': set()}
        self.reads = 0
        self.writes = []
        self.fail_read = False
        self.fail_after_write = False

    @contextmanager
    def transaction(self):
        self.reads += 1
        if self.fail_read:
            raise RuntimeError('read error')
        yield self

    def browse(self, collection, after, limit):
        rows = [r for r in self.rows if collection is None or r.edition_id in self.members[collection]]
        return [r for r in rows if after is None or r.edition_id > after][:limit]

    def create_collection(self, key, name):
        self.groups[key] = name
        self.members[key] = set()
        self.writes.append(('create', key, name))
        self.fail_read = self.fail_after_write

    def assign(self, target, edition):
        self.members[target].add(edition)
        self.writes.append(('assign', target, edition))
        self.fail_read = self.fail_after_write

    def remove(self, target, edition):
        if edition not in self.members[target]:
            return False
        self.members[target].remove(edition)
        self.writes.append(('remove', target, edition))
        self.fail_read = self.fail_after_write
        return True

    def archive(self, target):
        del self.groups[target]
        self.writes.append(('archive', target))
        self.fail_read = self.fail_after_write


@pytest.fixture
def ui(monkeypatch):
    root = Path(os.environ.get('RES13_CATALOG_SOURCE_ROOT',
        Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'))
    wx = ModuleType('wx')
    for key in ('Panel', 'Choice', 'ListBox', 'TextCtrl', 'BoxSizer', 'StaticText', 'Button'):
        setattr(wx, key, Control)
    for key in ('LB_SINGLE', 'TE_READONLY', 'TE_MULTILINE', 'VERTICAL', 'EXPAND', 'EVT_BUTTON', 'EVT_CHOICE',
                'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES'):
        setattr(wx, key, 1 << len(vars(wx)))
    wx.MessageBox = lambda *args: 0
    monkeypatch.setitem(sys.modules, 'wx', wx)
    # Isolate the exact UI source and the actual shared translator from other modules.
    for name in ('carr_library', 'carr_library.ui', 'carr_library.catalog'):
        pkg = ModuleType(name)
        pkg.__path__ = [str(root)] if name.endswith('.ui') else []
        monkeypatch.setitem(sys.modules, name, pkg)
    helper_name = 'carr_library.ui.studio_dialog_language'
    spec = importlib.util.spec_from_file_location(helper_name, root / 'studio_dialog_language.py')
    helper = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, helper_name, helper)
    spec.loader.exec_module(helper)
    reads = ModuleType('carr_library.catalog.read_views')
    reads.browse_editions = lambda service, *, collection, after, limit: service.browse(collection, after, limit)
    monkeypatch.setitem(sys.modules, reads.__name__, reads)
    name = 'carr_library.ui.catalog_panel'
    spec = importlib.util.spec_from_file_location(name, root / 'catalog_panel.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module, wx


def make(ui, language):
    module, _ = ui
    owner = NS(ui_language=language)
    service = Service()
    module.CatalogPanel.PAGE_SIZE = 2
    panel = module.CatalogPanel(Control(owner), 'w', service.transaction,
                                lambda service: service.groups.items())
    return owner, service, panel


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_initial_accessible_names_and_rows(ui, language):
    _, service, p = make(ui, language)
    uk = language == 'uk'
    assert p.ready and p.book_ids == ['e1', 'e2']
    assert p.filter.name == ('Перегляд колекції' if uk else 'Browse collection')
    assert p.books.name == ('Книжки й видання' if uk else 'Books and editions')
    assert p.target.name == ('Колекція призначення' if uk else 'Membership destination')
    assert p.name.name == ('Назва нової колекції' if uk else 'New collection name')
    assert p.status.name == ('Стан операції каталогу' if uk else 'Catalog operation status')
    assert p.next_books.label == p.next_books.name == ('Наступні книжки' if uk else 'Next books')
    assert p.previous_books.label == p.previous_books.name == ('Попередні книжки' if uk else 'Previous books')
    assert p.filter.items[1] == ('Колекція: ' if uk else 'Collection: ') + service.groups['c1']
    assert p.target.items == list(service.groups.values())
    assert p.books.items[0] == ('1. Книга {raw} &; автори Åsa; Іван; мова uk; видання unknown; том невідомо' if uk else
                                '1. Книга {raw} &; author Åsa; Іван; language uk; edition unknown; volume unknown')
    assert p.books.items[1].startswith('2. Без назви;' if uk else '2. Untitled;')
    assert p.status.value == ('Сторінка 1. Показано видань: 2. Є ще книжки. Виберіть «Наступні книжки».' if uk else
                              'Page 1. Showing 2 editions. More books are available. Choose Next books.')
    assert p.next_books.enabled and not p.previous_books.enabled
    assert service.reads == 1 and not service.writes


@pytest.mark.parametrize('initial, final', [('en', 'uk'), ('uk', 'en')])
def test_live_switch_keeps_pagination_selection_draft_and_focus(ui, initial, final):
    owner, service, p = make(ui, initial)
    p.target.SetSelection(1)
    p.name.SetValue('Draft {raw} &')
    assert p.next_page()
    before = (p._selection(), p._after, tuple(p._history), service.reads, p.books.focuses,
              p.status.focuses, p.next_books.enabled, p.previous_books.enabled)
    owner.ui_language = final
    p.apply_catalog_language()
    assert before == (p._selection(), p._after, tuple(p._history), service.reads, p.books.focuses,
                      p.status.focuses, p.next_books.enabled, p.previous_books.enabled)
    assert p.name.value == 'Draft {raw} &' and not service.writes
    assert p.books.items[0].startswith('1. Untitled; автори unknown;' if final == 'uk' else '1. Untitled; author unknown;')
    assert p.status.value == ('Сторінка 2. Показано видань: 1. Остання сторінка.' if final == 'uk' else
                              'Page 2. Showing 1 editions. Last page.')
    assert p.filter.items[0] == ('Усі книжки в цій бібліотеці' if final == 'uk' else 'All books in this library')
    assert p.target.items == list(service.groups.values())
    assert p.previous_page() and p.book_ids == ['e1', 'e2']


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_all_action_buttons_use_spoken_labels(ui, language):
    _, _, p = make(ui, language)
    uk = language == 'uk'
    expected = ['Попередні книжки', 'Наступні книжки', 'Створити колекцію',
                'Додати вибране видання до колекції', 'Вилучити вибране видання з колекції',
                'Архівувати вибрану колекцію', 'Оновити каталог'] if uk else [
                'Previous books', 'Next books', 'Create collection', 'Add selected edition to collection',
                'Remove selected edition from collection', 'Archive selected collection', 'Refresh catalog']
    buttons = [control for control in p.children if ui[1].EVT_BUTTON in control.handlers]
    assert [button.label for button in buttons] == expected
    assert [button.name for button in buttons] == expected


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['empty-collection', 'empty-library', 'unavailable'])
def test_empty_and_failure_status(ui, language, mode):
    _, service, p = make(ui, language)
    if mode == 'empty-collection':
        p.filter.SetSelection(2)
    elif mode == 'empty-library':
        service.rows.clear()
    else:
        service.fail_read = True
    p.refresh()
    expected = {
        'empty-collection': ('This collection is empty. Add an existing book or import one.',
                             'Ця колекція порожня. Додайте наявну книжку або імпортуйте нову.'),
        'empty-library': ('This library has no books. Import a file or add original text.',
                          'У цій бібліотеці немає книжок. Імпортуйте файл або додайте оригінальний текст.'),
        'unavailable': ('Catalog unavailable. Refresh after checking the active library.',
                        'Каталог недоступний. Перевірте активну бібліотеку й оновіть каталог.'),
    }
    assert p.status.value == expected[mode][language == 'uk']
    assert not p.book_ids and not p.next_books.enabled and not p.previous_books.enabled
    assert p.ready == (mode != 'unavailable') and not service.writes


@pytest.mark.parametrize('initial,final', [('en', 'uk'), ('uk', 'en')])
def test_owned_status_translates_but_external_status_does_not(ui, initial, final):
    owner, service, p = make(ui, initial)
    p.target.SetSelection(1)
    p.assign()
    assert service.writes == [('assign', 'c2', 'e1')]
    owner.ui_language = final
    p.apply_catalog_language()
    assert p.status.value.startswith('Каталог оновлено. Сторінка 1.' if final == 'uk' else 'Catalog updated. Page 1.')
    p.status.SetValue('External source {raw} &')
    owner.ui_language = initial
    p.apply_catalog_language()
    assert p.status.value == 'External source {raw} &'
    assert p._catalog_status is None


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_archive_prompt_preserves_identity_and_cancel(ui, language, monkeypatch):
    _, service, p = make(ui, language)
    prompts = []
    monkeypatch.setattr(ui[1], 'MessageBox', lambda *args: prompts.append(args) or 0)
    before = p._selection()
    p.archive()
    assert prompts[0][0] == ('Архівувати колекцію «Колекція {raw} & café»? Книжки залишаться в бібліотеці.' if language == 'uk' else
                            'Archive collection "Колекція {raw} & café"? Books will remain in the library.')
    assert prompts[0][1] == ('Підтвердити архівування колекції' if language == 'uk' else 'Confirm collection archive')
    assert prompts[0][2] & ui[1].NO_DEFAULT and not service.writes and p._selection() == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_archive_stale_modal_is_rejected(ui, language, monkeypatch):
    _, service, p = make(ui, language)
    def switch(*args):
        p.target.SetSelection(1)
        return ui[1].YES
    monkeypatch.setattr(ui[1], 'MessageBox', switch)
    p.archive()
    assert not service.writes and p._selection()[1] == 'c2'
    assert p.status.value == ('Вибір змінився. Оновіть каталог і повторіть спробу.' if language == 'uk' else
                              'Selection changed. Refresh and try again.')
    assert p.status.focuses == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['rejected', 'committed-refresh-failed', 'removed-last'])
def test_write_status_distinguishes_commit_and_rejection(ui, language, mode):
    _, service, p = make(ui, language)
    uk = language == 'uk'
    if mode == 'rejected':
        p.target.SetSelection(1)
        p.remove()
        expected = 'Зміну каталогу відхилено.' if uk else 'Catalog change rejected.'
        assert not service.writes
    elif mode == 'committed-refresh-failed':
        service.fail_after_write = True
        p.target.SetSelection(1)
        p.assign()
        expected = 'Зміну каталогу збережено, але оновлення не вдалося.' if uk else 'Catalog change committed; refresh failed.'
        assert service.writes == [('assign', 'c2', 'e1')] and not p.ready
    else:
        p.filter.SetSelection(1)
        p.refresh()
        p.target.SetSelection(0)
        p.remove()
        expected = 'Каталог оновлено. Тепер ця колекція порожня.' if uk else 'Catalog updated. This collection is now empty.'
        assert service.writes == [('remove', 'c1', 'e1')] and p.ready and not p.book_ids
    assert p.status.value.startswith(expected)
    assert p.status.focuses == 1


@pytest.mark.parametrize('registered', [True, False])
def test_workspace_language_routes_only_to_registered_live_catalog(ui, registered):
    owner, service, p = make(ui, 'en')
    owner.ui_language = 'uk'
    root = Path(os.environ.get('RES13_CATALOG_SOURCE_ROOT',
        Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'))
    tree = ast.parse((root / 'workspace_shell.py').read_text(encoding='utf-8'))
    frame_type = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                      and node.name == 'WorkspaceFrame')
    method = next(node for node in frame_type.body if isinstance(node, ast.FunctionDef)
                  and node.name == 'apply_workspace_language')
    ns = {'scope_labels': lambda rows, translate: [], 'ATTRIBUTION': 'synthetic'}
    exec(compile(ast.Module(body=[method], type_ignores=[]), 'workspace_shell.py', 'exec'), ns)
    pages = [p, object()]
    seen = []
    book = NS(SetName=lambda name: None, GetPageCount=lambda: len(pages),
              GetPage=lambda index: pages[index], SetPageText=lambda *args: seen.append(args))
    shell = NS(_shell_text=lambda message: message, scope_caption=Control(), choice=Control(),
               _shell_rows=[], status=Control(), status_caption=Control(), citation_credit=Control(), _shell_buttons=[],
               book=book, _shell_pages=[(p, 'Books and Collections')] if registered else [],
               _shell_status=None, host=Control())
    before = p._selection(), service.reads, p.books.focuses
    ns['apply_workspace_language'](shell)
    assert (p._selection(), service.reads, p.books.focuses) == before
    assert p.books.name == ('Книжки й видання' if registered else 'Books and editions')
    assert seen == ([(0, 'Books and Collections')] if registered else [])


@pytest.mark.parametrize('initial,final', [('en', 'uk'), ('uk', 'en')])
@pytest.mark.parametrize('key', ['filter', 'books', 'target', 'name', 'status'])
def test_catalog_native_label_precedes_control_and_relabels_in_place(ui, initial, final, key):
    owner, service, p = make(ui, initial)
    control = getattr(p, key)
    index = p.children.index(control)
    assert index > 0
    caption = p.children[index - 1]
    assert caption.label == control.name
    before = (p._selection(), service.reads, control.focuses, tuple(p.children))
    owner.ui_language = final
    p.apply_catalog_language()
    assert p.children[index - 1] is caption
    assert caption.label == control.name
    assert before == (p._selection(), service.reads, control.focuses, tuple(p.children))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_catalog_tab_creation_order_matches_visible_command_order(ui, language):
    _, _, p = make(ui, language)
    captions = [caption for caption, _, _ in p._catalog_labels]
    focusable = [child for child in p.children if child not in captions]
    assert focusable == [p.filter, p.books, p.previous_books, p.next_books,
                         p.target, p.name, *[button for button, _ in p._catalog_buttons[2:]], p.status]
