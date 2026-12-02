"""Exercise the real dialog constructor and locale table with synthetic controls."""
import ast
import os
from pathlib import Path
import runpy
import string
from types import SimpleNamespace

import pytest


class Control:
    def __init__(self, *args, **kwargs):
        self.label = kwargs.get('label', args[2] if len(args) > 2 else '')
        self.title = kwargs.get('title', '')
        self.value = kwargs.get('value', '')
        self.items = kwargs.get('choices', [])
        self.focused = False
        self.bindings = {}
    def SetName(self, value): self.name = value
    def SetSelection(self, value): self.selection = value
    def SetFocus(self): self.focused = True
    def SetMaxLength(self, value): self.max_length = value
    def SetMinSize(self, value): pass
    def SetSizer(self, value): pass
    def SetEscapeId(self, value): self.escape = value
    def Add(self, *args): pass
    def Bind(self, event, handler): self.bindings[event] = handler


@pytest.fixture
def contract():
    path = Path(os.environ.get('RES13_CATALOG_LOCALE_SOURCE') or
                Path(__file__).resolve().parents[2] / 'src/carr_library/ui/catalog_tools_dialog.py')
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = [node for node in tree.body if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id in
                     ('CATALOG_TOOLS_UK', 'REPORT_MAX_CHARACTERS', 'BIBLIOGRAPHY_FORMATS')
                     for target in node.targets)]
    nodes.append(next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                      and node.name == '_collection_choices'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == 'LibraryToolsDialog')
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                and node.name == '__init__']
    nodes.append(cls)
    wx = SimpleNamespace(**{key: Control for key in
                         ('Dialog', 'BoxSizer', 'StaticText', 'TextCtrl', 'Choice', 'Button')})
    for i, key in enumerate(('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT', 'RIGHT',
                             'TOP', 'ALIGN_RIGHT', 'TE_READONLY', 'TE_MULTILINE', 'ID_CANCEL',
                             'EVT_BUTTON', 'EVT_CLOSE', 'EVT_CHOICE')):
        setattr(wx, key, 1 << i)
    namespace = runpy.run_path(str(path.with_name('studio_dialog_language.py')))
    namespace.update(Path=Path, wx=wx)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
    cls = namespace['LibraryToolsDialog']
    for name in ('on_scope_changed', 'refresh_report', 'export_bibliography', 'export_inventory',
                 'export_matrix', 'cancel_operation', 'close', 'on_close', '_enabled'):
        setattr(cls, name, lambda *args: None)
    return namespace


@pytest.mark.parametrize('lang,title,scope,first', [
    ('en', 'Library tools', 'Report and export scope', 'Entire current library'),
    ('uk', 'Інструменти бібліотеки', 'Область звіту й експорту', 'Уся поточна бібліотека'),
])
def test_actual_constructor_titles_names_and_unchanged_data(contract, lang, title, scope, first):
    frame = SimpleNamespace(ui_language=lang, library=SimpleNamespace(root='synthetic'))
    form = contract['LibraryToolsDialog'](frame, 'workspace', [('id', 'Книга & Étude {raw}')], collection='id')
    assert form.title == title and form.scope.name == scope
    assert form.scope.items[0] == first
    assert form.scope.items[1].endswith('Книга & Étude {raw}')
    assert form.scope_ids == [None, 'id'] and form.scope.selection == 1 and form.scope.focused
    assert form.format.items == ['RIS (.ris)', 'BibTeX (.bib)', 'CSL JSON (.json)']
    assert form.format.selection == 2 and form.report.max_length == 500_000
    assert form.escape == contract['wx'].ID_CANCEL
    assert frame.ui_language == lang
    assert '&' not in form.close_button.name
    if lang == 'uk':
        assert form.status.name == 'Стан інструментів бібліотеки'
        assert form.report.name == 'Огляд бібліотеки та звіт про якість'


@pytest.mark.parametrize('attr,letter', [('refresh_button', 'R'), ('bibliography_button', 'B'),
    ('inventory_button', 'I'), ('matrix_button', 'M'), ('cancel_button', 'O'), ('close_button', 'C')])
def test_button_mnemonic_and_accessible_name_preserved(contract, attr, letter):
    for lang in ('en', 'uk'):
        frame = SimpleNamespace(ui_language=lang, library=SimpleNamespace(root='synthetic'))
        form = contract['LibraryToolsDialog'](frame, 'workspace', [])
        button = getattr(form, attr)
        assert ('&' + letter) in button.label.upper()
        assert button.name and '&' not in button.name
        assert contract['wx'].EVT_BUTTON in button.bindings


def test_every_translation_preserves_template_fields(contract):
    translations = contract['CATALOG_TOOLS_UK']
    assert len(translations) >= 52
    fields = lambda value: sorted(name for _, name, _, _ in string.Formatter().parse(value) if name is not None)
    for source, target in translations.items():
        assert target and fields(source) == fields(target)
        values = {name: 'Книга {raw} & Étude' for name in fields(source)}
        if values:
            assert all(value in target.format(**values) for value in values.values())


def test_owner_language_snapshot_and_unknown_diagnostic(contract):
    owner = SimpleNamespace(ui_language='uk')
    child = SimpleNamespace(GetParent=lambda: owner)
    tr = contract['dialog_translator'](child, contract['CATALOG_TOOLS_UK'])
    owner.ui_language = 'en'
    assert tr('Library tools') == 'Інструменти бібліотеки'
    diagnostic = 'External engine: {literal} / Étude'
    assert tr(diagnostic) == diagnostic
    assert tr('{title} was not completed: {error}', title='Звіт', error=diagnostic).endswith(diagnostic)


@pytest.mark.parametrize('lang', ['en', 'uk'])
@pytest.mark.parametrize('key', ['scope', 'report', 'format', 'status'])
def test_native_name_has_preceding_static_sibling(contract, monkeypatch, lang, key):
    # Windows standard HWND providers use preceding sibling captions; SetName alone
    # is insufficient, as demonstrated by the separate catalog quality provider probe.
    created = []
    original = Control.__init__

    def record(self, *args, **kwargs):
        original(self, *args, **kwargs)
        created.append((self, args, kwargs))

    monkeypatch.setattr(Control, '__init__', record)
    frame = SimpleNamespace(ui_language=lang, library=SimpleNamespace(root='synthetic'))
    form = contract['LibraryToolsDialog'](frame, 'workspace', [('id', 'Книга & Étude {raw}')])
    children = [(control, kwargs) for control, args, kwargs in created if args and args[0] is form]
    target = getattr(form, key)
    index = next(i for i, (control, _) in enumerate(children) if control is target)
    assert index > 0
    assert children[index - 1][1].get('label') == target.name
