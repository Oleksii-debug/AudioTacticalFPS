"""Exercise the actual installers with fake native controls; not a Windows test."""
import ast
import os
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(os.environ.get('RES13_SOURCE_ROOT', Path(__file__).resolve().parents[2] / 'src/carr_library/ui'))


class Item:
    def __init__(self, number, label):
        self.number, self.label = number, label

    def GetId(self): return self.number
    def GetItemLabel(self): return self.label
    def SetItemLabel(self, label): self.label = label
    def IsSeparator(self): return False
    def GetSubMenu(self): return None


class Menu:
    next_id = 100

    def __init__(self): self.items = []
    def GetMenuItems(self): return self.items
    def AppendSeparator(self): pass

    def Append(self, unused, label):
        Menu.next_id += 1
        item = Item(Menu.next_id, label)
        self.items.append(item)
        return item


class Bar:
    def __init__(self, titles=()):
        self.entries = [(title, Menu()) for title in titles]

    def GetMenuCount(self): return len(self.entries)
    def GetMenuLabel(self, i): return self.entries[i][0]
    def GetMenu(self, i): return self.entries[i][1]
    def Append(self, menu, title): self.entries.append((title, menu))

    def SetMenuLabel(self, i, title):
        self.entries[i] = (title, self.entries[i][1])


class Frame:
    def __init__(self, titles=()):
        self.bar = Bar(titles)
        self.handlers = {}
        self.keyboard = SimpleNamespace(bindings={})

    def GetMenuBar(self): return self.bar

    def Bind(self, event, callback, item):
        assert event == 'menu'
        self.handlers[item.GetId()] = callback


def _module(monkeypatch, name, **attrs):
    module = ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)


def _source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def _function(filename, function, ns):
    tree = ast.parse(_source(filename))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function)
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, 'exec'), ns)
    return ns[function]


@pytest.fixture
def harness(monkeypatch):
    called = []

    def register(frame, spec, item):
        assert spec.command_id not in frame.keyboard.bindings
        frame.keyboard.bindings[spec.command_id] = SimpleNamespace(item=item, caption=item.label, spec=spec)

    _module(monkeypatch, 'wx', ID_ANY=-1, EVT_MENU='menu', Menu=Menu)
    _module(monkeypatch, 'carr_library.ui.command_registry', CommandSpec=lambda command_id, label, scope:
            SimpleNamespace(command_id=command_id, label=label, scope=scope))
    _module(monkeypatch, 'carr_library.ui.keyboard_settings', register_menu_command=register)
    ns = {'__package__': 'carr_library.ui'}
    for name in ('show_language_matrix', 'convert_documents', 'show_formats', 'export_braille'):
        ns[name] = lambda frame, name=name: called.append(name)
    language = _function('language_matrix.py', 'install_language_actions', ns)
    conversion = _function('document_conversion.py', 'install_conversion_actions', ns)
    locale = {}
    exec(compile(_source('menu_localization.py'), 'menu_localization.py', 'exec'), locale)
    return language, conversion, locale, called


def _keys(titles):
    return [match.group(1).upper() for title in titles if (match := re.search(r'(?<!&)&([A-Za-z])', title))]


@pytest.mark.parametrize('reverse', [False, True])
def test_fallback_titles_roundtrip_and_command_identity(harness, reverse):
    language, conversion, locale, called = harness
    frame = Frame(['&File', '&Library', '&Research', '&Options'])
    installers = [language, conversion]
    if reverse:
        installers.reverse()
    for install in installers * 2:
        install(frame)
    expected = {'Lan&guages': 'Мови (&G)', 'Do&cuments': 'Документи (&C)'}
    en = [frame.bar.GetMenuLabel(i) for i in range(4, frame.bar.GetMenuCount())]
    assert set(en) == set(expected)
    assert set(frame.keyboard.bindings) == {'audio.language_evidence', 'conversion.documents',
                                          'conversion.formats', 'conversion.braille'}
    items = {k: b.item for k, b in frame.keyboard.bindings.items()}
    ids = {k: item.GetId() for k, item in items.items()}
    shortcuts = {k: f'Ctrl+Alt+{i}' for i, k in enumerate(items, 1)}
    originals = {k: item.GetItemLabel() for k, item in items.items()}
    for k, item in items.items():
        item.SetItemLabel(item.GetItemLabel() + '\t' + shortcuts[k])
    labels = locale['capture_menu_labels'](frame.bar)
    for lang in ('uk', 'en', 'uk', 'en'):
        locale['apply_menu_language'](frame.bar, frame.keyboard, labels, lang)
        titles = [frame.bar.GetMenuLabel(i) for i in range(4, frame.bar.GetMenuCount())]
        assert titles == ([expected[x] for x in en] if lang == 'uk' else en)
        assert set(_keys(titles)) == {'G', 'C'}
        for k, binding in frame.keyboard.bindings.items():
            assert binding.item is items[k] and binding.item.GetId() == ids[k]
            caption = locale['_ACTION_UK'][originals[k]] if lang == 'uk' else originals[k]
            assert binding.item.GetItemLabel() == caption + '\t' + shortcuts[k]
            assert binding.caption == binding.item.GetItemLabel().split('\t')[0]
    for item in items.values():
        frame.handlers[item.GetId()](None)
    assert set(called) == {'show_language_matrix', 'convert_documents', 'show_formats', 'export_braille'}
    assert len(called) == 4


@pytest.mark.parametrize('title', ['Languages', 'Lan&guages'])
def test_reuse_language_menu(harness, title):
    language, _, _, _ = harness
    frame = Frame([title])
    language(frame)
    assert frame.bar.GetMenuCount() == 1
    assert len(frame.bar.GetMenu(0).items) == 1
    assert frame.bar.GetMenuLabel(0) == 'Lan&guages'


@pytest.mark.parametrize('title', ['&Tools', 'Documents', 'Do&cuments'])
def test_reuse_conversion_menu(harness, title):
    _, conversion, _, _ = harness
    frame = Frame([title])
    conversion(frame)
    assert frame.bar.GetMenuCount() == 1
    assert len(frame.bar.GetMenu(0).items) == 3
    assert frame.bar.GetMenuLabel(0) == ('&Tools' if title == '&Tools' else 'Do&cuments')


def test_preferred_audio_and_tools_unchanged(harness):
    language, conversion, _, _ = harness
    frame = Frame(['&Help', 'A&udio', '&Tools'])
    language(frame)
    conversion(frame)
    assert [len(frame.bar.GetMenu(i).items) for i in range(3)] == [0, 1, 3]
    assert [frame.bar.GetMenuLabel(i) for i in range(3)] == ['&Help', 'A&udio', '&Tools']


def test_new_header_keys_do_not_collide_with_canonical_uk_headers(harness):
    _, _, locale, _ = harness
    titles = locale['_MENU_UK']
    assert _keys([titles['Languages'], titles['Documents']]) == ['G', 'C']
    keys = _keys(titles.values())
    assert len(keys) == len(set(keys))
