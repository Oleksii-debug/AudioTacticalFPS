"""Topic language contracts over real SQLite topics; native NVDA runs separately."""
import ast
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from carr_library.ui.studio_dialog_language import dialog_translator
from test_topic_reordering import topics


SOURCE = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/topic_panel.py'


class Control:
    focused = None

    def __init__(self, parent=None, **kwargs):
        self.parent, self.children = parent, []
        self.label, self.name = kwargs.get('label', ''), ''
        self.value, self.options, self.selection = '', [], -1
        self.focuses = 0
        if isinstance(parent, Control):
            parent.children.append(self)

    def __getattr__(self, name):
        if name in ('Add', 'Bind', 'SetSizer', 'SetMinSize', 'Layout'):
            return lambda *args, **kwargs: None
        raise AttributeError(name)

    def GetParent(self): return self.parent
    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def Clear(self): self.options.clear(); self.selection = -1
    def Append(self, value): self.options.append(value)
    def GetCount(self): return len(self.options)
    def GetString(self, index): return self.options[index]
    def SetString(self, index, value):
        self.options[index] = value
        self.selection = -1  # Exercise the live-choice selection restoration.
    def SetSelection(self, index): self.selection = index
    def GetSelection(self): return self.selection
    def SetFocus(self):
        self.focuses += 1
        Control.focused = self


class Node:
    def __init__(self, label='', value=None, valid=True):
        self.label, self.value, self.valid = label, value, valid

    def IsOk(self): return self.valid


class Tree(Control):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.root = self.selection = Node(valid=False)
        self.nodes = []

    def GetItemData(self, item): return item.value
    def GetRootItem(self): return self.root
    def GetItemText(self, item): return item.label
    def SetItemText(self, item, value): item.label = value
    def DeleteAllItems(self):
        self.root = self.selection = Node(valid=False)
        self.nodes.clear()
    def AddRoot(self, label):
        self.root = Node(label)
        return self.root
    def AppendItem(self, parent, label, data=None):
        node = Node(label, data)
        self.nodes.append(node)
        return node
    def SelectItem(self, item): self.selection = item
    def EnsureVisible(self, item): pass
    def Expand(self, item): pass


@pytest.fixture
def ui(topics):
    with topics.transaction() as service:
        service.rename('root-a', 'Джерело {raw} & café')
        service.rename('child-b', 'Notes and First — не перекладати')
    source = ast.parse(SOURCE.read_text(encoding='utf-8'))
    definition = next(node for node in source.body if isinstance(node, ast.ClassDef)
                      and node.name == 'TopicPanel')
    translations = next(node for node in source.body if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == '_TOPIC_UK'
                                for target in node.targets))
    wx = NS(**{name: Control for name in ('Panel', 'TextCtrl', 'Choice', 'BoxSizer',
                                         'StaticText', 'Button')}, TreeCtrl=Tree)
    for name in ('TR_DEFAULT_STYLE', 'TR_SINGLE', 'TE_READONLY', 'TE_MULTILINE',
                 'VERTICAL', 'EXPAND', 'EVT_BUTTON'):
        setattr(wx, name, 1)
    namespace = {'wx': wx, 'uuid4': uuid4, 'dialog_translator': dialog_translator}
    exec(compile(ast.Module(body=[translations, definition], type_ignores=[]),
                 str(SOURCE), 'exec'), namespace)
    reads = []
    @contextmanager
    def transaction():
        reads.append('read')
        with topics.transaction() as service:
            yield service

    def create(language):
        owner = Control()
        owner.ui_language = language
        panel = namespace['TopicPanel'](owner, 'a', transaction)
        assert panel.rows  # Constructor errors may not silently replace this fixture.
        panel.tree.SelectItem(panel.items['child-b'])
        panel.destination.SetSelection(panel.parents.index('root-a'))
        panel.name.SetValue('Незбережена назва {raw} & text')
        panel.name.SetFocus()
        return owner, panel

    return create, reads, topics


def retained(panel, reads, topics):
    return (topics.rows(), tuple(reads), tuple(panel.parents),
            tuple((key, id(value)) for key, value in panel.items.items()),
            panel.tree.GetSelection(), panel._selected(),
            tuple((node.value, node.label) for node in panel.tree.nodes),
            tuple(panel.destination.options[1:]), panel.destination.GetSelection(),
            panel.name.GetValue(), Control.focused,
            tuple((id(child), child.focuses) for child in panel.children))


@pytest.mark.parametrize(('initial', 'final'), [('en', 'uk'), ('uk', 'en')])
def test_live_topic_language_preserves_source_names_scope_selection_and_draft(ui, initial, final):
    create, reads, topics = ui
    owner, panel = create(initial)
    before = retained(panel, reads, topics)
    owner.ui_language = final
    panel.apply_topic_language()
    uk = final == 'uk'
    assert panel.name.name == ('Назва теми' if uk else 'Topic name')
    assert panel.destination.name == ('Перемістити до батьківської теми' if uk else 'Move to parent topic')
    assert panel.status.name == ('Стан операцій із темами' if uk else 'Topic operation status')
    assert panel.tree.GetItemText(panel.tree.GetRootItem()) == ('Теми й розділи' if uk else 'Topics and sections')
    assert panel.destination.GetString(0) == ('Корінь (без батьківської теми)' if uk else 'Root (no parent)')
    assert panel.status.GetValue() == (f'Активних тем: {len(panel.rows)}.' if uk else f'{len(panel.rows)} active topics.')
    buttons = {canonical: button.label for button, canonical in panel._topic_buttons}
    assert buttons['Create root topic'] == ('Створити кореневу тему' if uk else 'Create root topic')
    assert buttons['Move selected topic up'] == ('Перемістити вибрану тему вгору' if uk else 'Move selected topic up')
    assert buttons['Archive selected topic'] == ('Архівувати вибрану тему' if uk else 'Archive selected topic')
    assert all(caption.label == control.name for caption, control, _ in panel._topic_labels)
    assert retained(panel, reads, topics) == before


def test_topic_language_preserves_unowned_status_text(ui):
    create, reads, topics = ui
    owner, panel = create('en')
    panel.status.SetValue('External detail {literal} & невідомий текст')
    before = retained(panel, reads, topics)
    owner.ui_language = 'uk'
    panel.apply_topic_language()
    assert panel.status.GetValue() == 'External detail {literal} & невідомий текст'
    assert panel._topic_status is None
    assert retained(panel, reads, topics) == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_boundary_operation_status_uses_current_language_without_changing_topics(ui, language):
    create, reads, topics = ui
    _, panel = create(language)
    panel.tree.SelectItem(panel.items['root-a'])
    before = topics.rows()
    panel.move_up()
    assert panel.status.GetValue() == (
        'Ця тема вже перша у своєму розділі.' if language == 'uk'
        else 'This topic is already first in its section.')
    assert panel._selected() == 'root-a'
    assert topics.rows() == before


@pytest.mark.parametrize('registered', [True, False])
def test_workspace_routes_topic_language_only_to_registered_live_page(ui, registered):
    create, reads, topics = ui
    owner, panel = create('en')
    source = ast.parse(SOURCE.with_name('workspace_shell.py').read_text(encoding='utf-8'))
    definition = next(node for node in source.body if isinstance(node, ast.ClassDef)
                      and node.name == 'WorkspaceFrame')
    method = next(node for node in definition.body if isinstance(node, ast.FunctionDef)
                  and node.name == 'apply_workspace_language')
    namespace = {'scope_labels': lambda rows, translate: [], 'ATTRIBUTION': 'synthetic'}
    exec(compile(ast.Module(body=[method], type_ignores=[]), 'workspace_shell.py', 'exec'), namespace)
    book = NS(SetName=lambda name: None, GetPageCount=lambda: 1,
              GetPage=lambda index: panel, SetPageText=lambda *args: None)
    shell = NS(_shell_text=lambda message: message, scope_caption=Control(), choice=Control(),
               _shell_rows=[], status=Control(), status_caption=Control(), citation_credit=Control(),
               _shell_buttons=[], book=book,
               _shell_pages=[(panel, 'Topics and Sections')] if registered else [],
               _shell_status=None, host=Control())
    before = retained(panel, reads, topics)
    owner.ui_language = 'uk'
    namespace['apply_workspace_language'](shell)
    assert panel.name.name == ('Назва теми' if registered else 'Topic name')
    assert retained(panel, reads, topics) == before
