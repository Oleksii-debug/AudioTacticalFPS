"""Preserve Academic Alt+A and the query button's accessible interaction contract.

The two production cases are carried from the accepted #3703 regression.
They execute the actual constructor statements; no native execution is implied.
"""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.ui.search_labels import search_accessible_name, search_caption


ROOT = Path(__file__).resolve().parents[2]


def parsed(path):
    return ast.parse((ROOT / path).read_text(encoding='utf-8'))


@pytest.mark.parametrize('language,expected', [
    ('en', 'Build advanced query'), ('uk', 'Створити розширений запит'),
])
def test_search_builder_keeps_name_tab_handler_and_shortcut_without_stealing_academic_alt_a(language, expected):
    tree = parsed('src/carr_library/ui/desktop_app.py')
    panel = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name == 'DesktopSearchPanel')
    constructor = next(node for node in panel.body if isinstance(node, ast.FunctionDef)
                       and node.name == '__init__')
    # Execute the real button construction, binding and Tab-order statements.
    # The rest of the window is irrelevant to the conflicting native mnemonic.
    statements = [node for node in constructor.body if any(
        isinstance(child, ast.Attribute) and child.attr == 'advanced_builder'
        for child in ast.walk(node))]
    button = Mock()
    owner = NS(query=object(), retrieval=Mock(), on_build_query=object(), GetSizer=Mock())
    native = NS(Button=Mock(return_value=button), EVT_BUTTON=object(), ALL=4)
    environment = dict(self=owner, wx=native,
        caption=lambda message: search_caption(message, language),
        search_accessible_name=search_accessible_name)
    exec(compile(ast.Module(body=statements, type_ignores=[]), '<actual builder initialization>', 'exec'), environment)
    label = native.Button.call_args.kwargs['label']
    # In both locales the old caption bound Alt+A, which belongs to Academic.
    assert '&a' not in label.casefold()
    assert label == expected
    button.SetName.assert_called_once_with(expected)
    button.Bind.assert_called_once_with(native.EVT_BUTTON, owner.on_build_query)
    button.MoveAfterInTabOrder.assert_called_once_with(owner.query)
    owner.retrieval.MoveAfterInTabOrder.assert_called_once_with(button)
    assert sum(isinstance(node, ast.Constant)
               and node.value == 'Build advanced query\tCtrl+Alt+Q'
               for node in ast.walk(tree)) == 1
