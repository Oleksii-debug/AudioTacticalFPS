"""Exercise the actual menu installers without a native wx or database runtime."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'


def load_function(module, name, **scope):
    tree = ast.parse((UI / (module + '.py')).read_text(encoding='utf-8'))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(UI / (module + '.py')), 'exec'), scope)
    return scope[name]


class Item:
    def __init__(self, identity, label, separator=False):
        self.identity, self.label, self.separator = identity, label, separator

    def GetId(self): return self.identity
    def GetItemLabel(self): return self.label
    def IsSeparator(self): return self.separator
    def SetItemLabel(self, label): self.label = label


class Menu:
    def __init__(self):
        self.items = []
        self.next_id = 100

    def Append(self, identity, label):
        item = Item(self.next_id, label)
        self.next_id += 1
        self.items.append(item)
        return item

    def AppendSeparator(self): self.items.append(Item(-1, '', True))
    def GetMenuItems(self): return list(self.items)
    def Delete(self, identity): self.items = [i for i in self.items if i.GetId() != identity]


class Frame:
    def __init__(self):
        self.menu = Menu()
        self.menu_bar = SimpleNamespace(FindMenu=lambda title: 0 if title == 'Research' else -1,
                                        GetMenu=lambda index: self.menu)
        self.handlers = {}

    def Bind(self, event, callback, item): self.handlers[item.GetId()] = callback
    def Unbind(self, event, *, id): self.handlers.pop(id, None)


@pytest.fixture
def installers(monkeypatch):
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=1))
    def catalog(frame):
        return SimpleNamespace(overview=lambda event: 'overview', checklist=lambda event: 'checklist',
                               export_matrix=lambda event: 'matrix')
    def search(frame):
        return SimpleNamespace(open=lambda event: 'search')
    return (load_function('catalog_insights_actions', 'install_catalog_insights_actions',
                          CatalogInsightsActions=catalog),
            load_function('federated_search', 'install_federated_search_actions',
                          FederatedSearchActions=search))


def items(frame):
    return [i for i in frame.menu.GetMenuItems() if not i.IsSeparator()]


def access_key(label):
    return label.split('\t', 1)[0].split('&', 1)[1][0].upper()


@pytest.mark.parametrize('reverse', [False, True])
def test_research_access_keys_unique_in_both_install_orders(installers, reverse):
    frame = Frame()
    for install in (installers[::-1] if reverse else installers):
        install(frame)
    keys = [access_key(i.GetItemLabel()) for i in items(frame)]
    assert len(keys) == len(set(keys)) == 4
    assert set(keys) == {'O', 'X', 'M', 'C'}


def test_command_identity_and_search_accelerator_unchanged(installers):
    frame = Frame()
    for install in installers:
        install(frame)
    plain = load_function('productivity', '_plain')
    captions = [plain(i.GetItemLabel()) for i in items(frame)]
    assert captions == ['Library overview', 'Source metadata and indexing checklist',
                        'Export source comparison matrix', 'Research Search Center']
    assert items(frame)[-1].GetItemLabel() == 'Research Search &Center...\tCtrl+Alt+F'
    assert plain('Source metadata and indexing &checklist...') == captions[1]


def test_reuses_old_checklist_id_and_rebinds_callback(installers):
    frame = Frame()
    old = frame.menu.Append(-1, 'Source metadata and indexing &checklist...')
    duplicate = frame.menu.Append(-1, 'Source metadata and indexing checklist...')
    frame.Bind(1, lambda event: 'old', old)
    frame.Bind(1, lambda event: 'duplicate', duplicate)
    installers[0](frame)
    assert old in items(frame) and duplicate not in items(frame)
    assert frame.handlers[old.GetId()](None) == 'checklist'
    assert duplicate.GetId() not in frame.handlers
    assert access_key(old.GetItemLabel()) == 'X'


def test_repeat_install_preserves_items_and_handlers(installers):
    frame = Frame()
    for install in installers:
        install(frame)
    before = list(frame.menu.items), dict(frame.handlers)
    for install in installers:
        install(frame)
    assert (frame.menu.items, frame.handlers) == before
    assert {fn(None) for fn in frame.handlers.values()} == {'overview', 'checklist', 'matrix', 'search'}


def test_missing_research_menu_does_not_add_commands(installers):
    frame = Frame()
    frame.menu_bar.FindMenu = lambda title: -1
    for install in installers:
        with pytest.raises(ValueError, match='Research'):
            install(frame)
    assert not frame.menu.items and not frame.handlers
