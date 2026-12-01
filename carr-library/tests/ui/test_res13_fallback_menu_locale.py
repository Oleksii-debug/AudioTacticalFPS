"""Verify the fallback menu titles against the actual installer literals."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.ui.menu_localization import apply_menu_language, capture_menu_labels


def _source(name):
    local = Path(__file__).with_name(name)
    return local if local.exists() else Path(__file__).resolve().parents[2] / 'src/carr_library/ui' / name


def _fallback_title(filename, installer):
    tree = ast.parse(_source(filename).read_text(encoding='utf-8'))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == installer)
    titles = [node.args[1].value for node in ast.walk(function)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == 'Append' and isinstance(node.func.value, ast.Name)
              and node.func.value.id == 'bar' and len(node.args) == 2
              and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)]
    assert len(titles) == 1
    return titles[0]


class Item:
    def __init__(self, caption):
        self.caption = caption

    def IsSeparator(self): return False
    def GetSubMenu(self): return None
    def GetId(self): return 42
    def GetItemLabel(self): return self.caption
    def SetItemLabel(self, caption): self.caption = caption


class Bar:
    def __init__(self, title, item):
        self.title = title
        self.menu = SimpleNamespace(GetMenuItems=lambda: [item])

    def GetMenuCount(self): return 1
    def GetMenu(self, index): return self.menu
    def GetMenuLabel(self, index): return self.title
    def SetMenuLabel(self, index, title): self.title = title


@pytest.mark.parametrize('filename,installer,en,uk,command,translated', [
    ('language_matrix.py', 'install_language_actions', 'Lan&guages', 'Мови (&G)',
     'Languages and capability evidence...', 'Мови й підтверджені можливості...'),
    ('document_conversion.py', 'install_conversion_actions', 'Do&cuments', 'Документи (&C)',
     'Convert documents to reading text...', 'Перетворити документи на текст для читання...'),
])
def test_fallback_header_and_action_round_trip(filename, installer, en, uk, command, translated):
    assert _fallback_title(filename, installer) == en
    item = Item(command + '\tCtrl+Alt+9')
    bar = Bar(en, item)
    binding = SimpleNamespace(item=item, caption=command)
    keyboard = SimpleNamespace(bindings={'test.command': binding})
    labels = capture_menu_labels(bar)
    for language, header, caption in [('uk', uk, translated), ('en', en, command), ('uk', uk, translated)]:
        apply_menu_language(bar, keyboard, labels, language)
        assert bar.title == header
        assert item.GetItemLabel() == caption + '\tCtrl+Alt+9'
        assert binding.caption == caption
        assert item.GetId() == 42
