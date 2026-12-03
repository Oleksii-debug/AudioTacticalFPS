"""Source contract only: native system names and speech require separate Windows acceptance."""
import ast
from pathlib import Path

import carr_library
import pytest

UI = Path(carr_library.__file__).resolve().parent / 'ui'


def _tree(name):
    return ast.parse((UI / name).read_text(encoding='utf-8'))


def _bodies(tree):
    for node in ast.walk(tree):
        for name in ('body', 'orelse', 'finalbody'):
            value = getattr(node, name, None)
            if isinstance(value, list):
                yield value


def _caption(value):
    if (isinstance(value, ast.Call) and ast.unparse(value.func) == 'tr'
            and len(value.args) == 1):
        value = value.args[0]
    return ast.unparse(value)


def _static_label(stmt, caption):
    return any(isinstance(n, ast.Call) and ast.unparse(n.func) == 'wx.StaticText'
               and any(k.arg == 'label' and _caption(k.value) == caption
                       for k in n.keywords) for n in ast.walk(stmt))


@pytest.mark.parametrize('path,target,caption', [["word_citations_dialog.py","dialog.details","Current source scope and references for every changed pinpoint"],["word_citations_dialog.py","dialog.pinpoints","Pinpoints individually rechecked against their current sources"],["word_citations_dialog.py","self.output","Read-only Word inspection and change preview"],["word_citations_dialog.py","self.references_output","Read-only managed Word document references"],["word_citations_dialog.py","self.status","Word citation operation status"],["bibliography_import.py","self.details","Current edition metadata and unverified RIS identifiers"],["bibliography_import.py","self.status","RIS review status"]])
def test_static_label_precedes_native_control(path, target, caption):
    for body in _bodies(_tree(path)):
        for label, control in zip(body, body[1:]):
            if isinstance(control, ast.Assign) and ast.unparse(control.targets[0]) == target:
                if _static_label(label, repr(caption)):
                    return
    pytest.fail(f'{path}: native caption missing before {target}')


@pytest.mark.parametrize('target,caption', [
    ('action', 'Word operation'), ('targets', 'Existing managed citation'),
    ('references', 'References to cite'), ('locator', 'Verified pinpoint; one reference only'),
    ('locator_label', 'Pinpoint kind'), ('verified', 'Pinpoint evidence'),
    ('prefix', 'Citation prefix; one reference only'), ('suffix', 'Citation suffix; one reference only'),
    ('suppress_author', 'Citation author presentation'),
])
def test_word_grid_uses_ordered_factory(target, caption):
    tree = _tree('word_citations_dialog.py')
    helper = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'add_field')
    assert _static_label(helper.body[0], 'caption')
    assert isinstance(helper.body[1], ast.Assign)
    assert ast.unparse(helper.body[1].value.func) == 'factory'
    field = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign)
                 and ast.unparse(n.targets[0]) == 'self.' + target)
    assert ast.unparse(field.value.func) == 'add_field'
    assert field.value.args[0].value == caption


def test_ris_value_has_its_own_caption_before_control():
    tree = _tree('bibliography_import.py')
    for body in _bodies(tree):
        for label, control in zip(body, body[1:]):
            if isinstance(control, ast.Assign) and ast.unparse(control.targets[0]) == 'control':
                if isinstance(control.value, ast.IfExp) and _static_label(label, 'caption'):
                    return
    pytest.fail('Each RIS candidate must have its own native caption')
