"""Real TopicTree transactions behind reorder handlers; native probe is separate."""
import ast
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from carr_library.research.topic_tree import TopicTree
from carr_library.ui.studio_dialog_language import dialog_translator


SOURCE = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/topic_panel.py'


class Item:
    def __init__(self, value=None, valid=True, label=''):
        self.value, self.valid, self.label = value, valid, label

    def IsOk(self):
        return self.valid


class Tree:
    """Only wx tree storage/focus is substituted; service mutations use SQLite."""
    def __init__(self):
        self.selected = Item()
        self.root = Item(valid=False)
        self.focused = False

    def GetSelection(self):
        return self.selected

    def GetItemData(self, item):
        return item.value

    def DeleteAllItems(self):
        self.selected = Item()
        self.root = Item(valid=False)

    def AddRoot(self, label):
        self.root = Item(label=label)
        return self.root

    def GetRootItem(self):
        return self.root

    def GetItemText(self, item):
        return item.label

    def SetItemText(self, item, label):
        item.label = label

    def AppendItem(self, parent, label, data=None):
        return Item(data, label=label)

    def SelectItem(self, item):
        self.selected = item

    def EnsureVisible(self, item):
        pass

    def Expand(self, item):
        pass

    def SetFocus(self):
        self.focused = True


class Topics:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(path)
        self.active = 'a'
        self.db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE workspace(id TEXT PRIMARY KEY, archived INTEGER NOT NULL DEFAULT 0);
            INSERT INTO workspace(id) VALUES('a'),('b');
        ''')
        self.db.executescript((SOURCE.parents[3] / 'tests/reader/topic_tree_candidate.sql').read_text())
        with self.transaction() as service:
            for ident, position in (('root-a', 0), ('root-b', 0), ('root-c', 2**31 - 1)):
                service.create(ident, ident, position=position)
            for ident, position in (('child-a', 9), ('child-b', 9), ('child-c', 2**31 - 1)):
                service.create(ident, ident, parent='root-a', position=position)
            service.create('grandchild', 'Grandchild', parent='child-b', position=27)
            service.create('archived', 'Archived section', parent='root-a', position=30)
            service.archive('archived')
        self.active = 'b'
        with self.transaction() as service:
            service.create('root-a', 'Private other workspace', position=42)
        self.active = 'a'

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        with self.db:
            if self.db.execute('SELECT archived FROM workspace WHERE id=?', (self.active,)).fetchone()[0]:
                raise ValueError('workspace archived')
            yield TopicTree(self.db, self.active)

    def rows(self):
        return tuple(self.db.execute('SELECT workspace,id,parent,name,position,archived '
                                     'FROM research_topic ORDER BY workspace,id'))

    def order(self, parent=None):
        with self.transaction() as service:
            return tuple(row.id for row in service.list_topics() if row.parent == parent)


@pytest.fixture
def topics(tmp_path):
    fixture = Topics(tmp_path / 'topics.sqlite')
    yield fixture
    fixture.db.close()


@pytest.fixture
def panel(topics):
    # Load the actual class without changing sys.modules['wx'] for other tests.
    module = ast.parse(SOURCE.read_text(encoding='utf-8'))
    cls = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == 'TopicPanel')
    labels = next(node for node in module.body if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == '_TOPIC_UK'
                          for target in node.targets))
    namespace = {'wx': SimpleNamespace(Panel=object), 'uuid4': uuid4,
                 'dialog_translator': dialog_translator}
    exec(compile(ast.Module(body=[labels, cls], type_ignores=[]), str(SOURCE), 'exec'), namespace)
    current = object.__new__(namespace['TopicPanel'])
    current.workspace, current.transaction = 'a', topics.transaction
    current.rows, current.items, current.parents = {}, {}, []
    current._topic_status = None
    current._topic_labels, current._topic_buttons = (), ()
    current.tree, current.destination, current.status = Tree(), Mock(), Mock()
    current.status.GetValue.side_effect = lambda: current.status.SetValue.call_args.args[0]
    current.Layout = Mock()
    current.refresh()
    return current


def select(panel, topic):
    panel.tree.SelectItem(panel.items[topic])
    panel.tree.focused = False


def test_root_reordering_handles_tied_sparse_positions_and_persists(panel, topics):
    select(panel, 'root-b')
    panel.move_up()
    assert topics.order() == ('root-b', 'root-a', 'root-c')
    assert panel._selected() == 'root-b' and panel.tree.focused
    assert panel.status.SetValue.call_args.args[0] == 'Topic moved up.'
    panel.move_down()
    assert topics.order() == ('root-a', 'root-b', 'root-c')
    assert panel._selected() == 'root-b'
    # A fresh connection sees the committed order, not an in-memory UI rearrangement.
    with sqlite3.connect(topics.path) as reopened:
        assert reopened.execute('SELECT id,position FROM research_topic '
                                'WHERE workspace=? AND parent IS NULL ORDER BY position,id', ('a',)).fetchall() == [
                                    ('root-a', 0), ('root-b', 1), ('root-c', 2)]


def test_nested_reordering_preserves_parent_descendants_archives_and_other_workspace(panel, topics):
    siblings = {'child-a', 'child-b', 'child-c'}
    untouched = tuple(row for row in topics.rows() if row[0] != 'a' or row[1] not in siblings)
    select(panel, 'child-b')
    panel.move_down()
    assert topics.order('root-a') == ('child-a', 'child-c', 'child-b')
    assert panel.rows['child-b'].parent == 'root-a'
    assert panel.rows['grandchild'].parent == 'child-b'
    assert panel._selected() == 'child-b' and panel.tree.focused
    assert tuple(row for row in topics.rows() if row[0] != 'a' or row[1] not in siblings) == untouched


@pytest.mark.parametrize('topic,action,edge', [
    ('root-a', 'move_up', 'first'),
    ('root-c', 'move_down', 'last'),
    ('grandchild', 'move_up', 'first'),
    ('grandchild', 'move_down', 'last'),
])
def test_first_last_and_only_sibling_are_noops_with_selection_and_focus(panel, topics, topic, action, edge):
    before, changes = topics.rows(), topics.db.total_changes
    select(panel, topic)
    getattr(panel, action)()
    assert topics.rows() == before and topics.db.total_changes == changes
    assert panel._selected() == topic and panel.tree.focused
    assert f'already {edge}' in panel.status.SetValue.call_args.args[0]


@pytest.mark.parametrize('changed', ['renamed', 'archived', 'parent_archived'])
def test_stale_or_archived_topic_cannot_be_reordered(panel, topics, changed):
    select(panel, 'child-b')
    with topics.transaction() as service:
        if changed == 'renamed':
            service.rename('child-b', 'Changed elsewhere')
        else:
            service.archive('root-a' if changed == 'parent_archived' else 'child-b')
    before, changes = topics.rows(), topics.db.total_changes
    panel.move_up()
    assert topics.rows() == before and topics.db.total_changes == changes
    assert 'rejected' in panel.status.SetValue.call_args.args[0]
    assert panel.tree.focused


@pytest.mark.parametrize('revocation', ['other_workspace', 'archived_workspace'])
def test_workspace_authorization_is_rechecked_before_reordering(panel, topics, revocation):
    select(panel, 'root-b')
    if revocation == 'other_workspace':
        topics.active = 'b'
    else:
        with topics.db:
            topics.db.execute("UPDATE workspace SET archived=1 WHERE id='a'")
    before, changes = topics.rows(), topics.db.total_changes
    panel.move_up()
    assert topics.rows() == before and topics.db.total_changes == changes
    assert panel.rows == {} and panel._selected() is None
    assert 'rejected' in panel.status.SetValue.call_args.args[0]


def test_partial_reorder_failure_rolls_back_the_existing_transaction(panel, topics, monkeypatch):
    select(panel, 'root-b')
    before = topics.rows()
    original = TopicTree.move
    calls = []

    def fail_second_move(service, *args, **kwargs):
        calls.append(args[0])
        if len(calls) == 2:
            raise sqlite3.OperationalError('synthetic write failure')
        return original(service, *args, **kwargs)

    monkeypatch.setattr(TopicTree, 'move', fail_second_move)
    panel.move_up()
    assert len(calls) == 2 and topics.rows() == before
    assert panel._selected() == 'root-b' and panel.tree.focused
    assert 'rejected' in panel.status.SetValue.call_args.args[0]


def test_no_selected_topic_does_not_write(panel, topics):
    before, changes = topics.rows(), topics.db.total_changes
    panel.move_down()
    assert topics.rows() == before and topics.db.total_changes == changes
    assert 'rejected' in panel.status.SetValue.call_args.args[0]
    assert panel.tree.focused




def test_locale_switch_preserves_authorized_tree_selection_and_user_names(panel, topics):
    with topics.transaction() as service:
        service.rename('root-b', 'Root (no parent) {name}')
    panel.refresh()
    select(panel, 'root-b')
    panel.tree.focused = True
    original_items, original_parents = dict(panel.items), list(panel.parents)
    original_rows = topics.rows()
    count = len(panel.rows)
    assert panel.status.GetValue() == f'{count} active topics.'
    panel.destination.GetCount.return_value = len(panel.parents)
    panel.destination.GetString.return_value = 'Root (no parent)'
    # Model a native Choice implementation that changes selection while relabeling.
    panel.destination.GetSelection.side_effect = [2, -1]
    caption, control, button = Mock(), Mock(), Mock()
    panel._topic_labels = ((caption, control, 'Topic name'),)
    panel._topic_buttons = ((button, 'Refresh topics'),)
    panel.transaction = Mock(side_effect=AssertionError('locale must not open a transaction'))
    panel.ui_language = 'uk'
    panel.apply_topic_language()
    assert panel.tree.GetItemText(panel.tree.GetRootItem()) == 'Теми та розділи'
    assert panel.tree.GetItemText(panel.items['root-b']) == 'Root (no parent) {name}'
    assert panel.items == original_items and panel.parents == original_parents
    assert panel._selected() == 'root-b' and panel.tree.focused
    assert topics.rows() == original_rows
    panel.transaction.assert_not_called()
    panel.destination.SetString.assert_called_once_with(0, 'Корінь (без батьківської теми)')
    assert panel.destination.SetSelection.call_args.args == (2,)
    caption.SetLabel.assert_called_once_with('Назва теми')
    control.SetName.assert_called_once_with('Назва теми')
    button.SetLabel.assert_called_once_with('Оновити теми')
    button.SetName.assert_called_once_with('Оновити теми')
    assert panel.status.GetValue() == f'Активних тем: {count}.'
    panel.destination.GetString.return_value = 'Корінь (без батьківської теми)'
    panel.destination.GetSelection.side_effect = [2, 2]
    panel.ui_language = 'en'
    panel.apply_topic_language()
    assert panel.status.GetValue() == f'{count} active topics.'
    assert panel.tree.GetItemText(panel.tree.GetRootItem()) == 'Topics and sections'


def test_locale_switch_preserves_unrelated_status_and_empty_tree(panel, topics):
    panel._clear()
    panel.status.SetValue('External diagnostic {raw}')
    panel.ui_language = 'uk'
    panel.apply_topic_language()
    assert not panel.tree.GetRootItem().IsOk()
    assert panel.status.GetValue() == 'External diagnostic {raw}'
    assert panel._topic_status is None
    panel.destination.SetString.assert_not_called()


@pytest.mark.parametrize('action,topic,expected', [
    ('move_up', 'root-a', 'Ця тема вже перша у своєму розділі.'),
    ('move_down', 'root-c', 'Ця тема вже остання у своєму розділі.'),
    ('move_up', 'root-b', 'Тему переміщено вгору.'),
    ('move_down', 'root-b', 'Тему переміщено вниз.'),
])
def test_localized_reorder_status(panel, topics, action, topic, expected):
    panel.ui_language = 'uk'
    select(panel, topic)
    getattr(panel, action)()
    assert panel.status.GetValue() == expected
    assert panel._selected() == topic and panel.tree.focused


@pytest.mark.parametrize('language,confirm', [('en', False), ('uk', False), ('uk', True)])
def test_archive_confirmation_localized_with_safe_default(panel, topics, monkeypatch, language, confirm):
    panel.ui_language = language
    select(panel, 'root-b')
    wx = panel.archive.__func__.__globals__['wx']
    dialog = Mock()
    dialog.ShowModal.return_value = 1 if confirm else 0
    factory = Mock(return_value=dialog)
    for name, value in (('MessageDialog', factory), ('YES_NO', 2), ('NO_DEFAULT', 4),
                        ('ICON_QUESTION', 8), ('ID_YES', 1)):
        monkeypatch.setattr(wx, name, value, raising=False)
    before = topics.rows()
    panel.archive()
    message = ('Архівувати вибрану тему та приховати її розділи?' if language == 'uk'
               else 'Archive the selected topic and hide its sections?')
    title = 'Підтвердження архівування' if language == 'uk' else 'Confirm archive'
    factory.assert_called_once_with(panel, message, title, 14)
    dialog.SetYesNoLabels.assert_called_once_with(
        *(('Так (&Y)', 'Ні (&N)') if language == 'uk' else ('&Yes', '&No')))
    dialog.Destroy.assert_called_once()
    if confirm:
        assert 'root-b' not in topics.order()
    else:
        assert topics.rows() == before and panel._selected() == 'root-b'


def test_archive_selection_change_is_rejected_after_modal(panel, topics, monkeypatch):
    panel.ui_language = 'uk'
    select(panel, 'root-b')
    wx = panel.archive.__func__.__globals__['wx']
    dialog = Mock()
    def change_selection():
        select(panel, 'root-c')
        return 1
    dialog.ShowModal.side_effect = change_selection
    for name, value in (('MessageDialog', Mock(return_value=dialog)), ('YES_NO', 2),
                        ('NO_DEFAULT', 4), ('ICON_QUESTION', 8), ('ID_YES', 1)):
        monkeypatch.setattr(wx, name, value, raising=False)
    before = topics.rows()
    panel.archive()
    assert topics.rows() == before
    assert panel.status.GetValue() == 'Вибір змінився. Архівування скасовано.'
    dialog.Destroy.assert_called_once()


@pytest.mark.parametrize('focus,key,modifiers,available,destination', [
    ('refresh', 9, 0, True, 'status'),
    ('status', 9, 4, True, 'refresh'),
    ('status', 9, 0, True, None),
    ('refresh', 9, 4, True, None),
    ('refresh', 9, 2, True, None),
    ('status', 9, 6, True, None),
    ('refresh', 32, 0, True, None),
    ('other', 9, 0, True, None),
    ('refresh', 9, 0, False, None),
    ('status', 9, 4, False, None),
])
def test_topic_status_tab_only_bridges_the_intended_edge(
        panel, monkeypatch, focus, key, modifiers, available, destination):
    wx = panel._on_topic_status_tab.__func__.__globals__['wx']
    refresh, status, other = Mock(), panel.status, Mock()
    controls = {'refresh': refresh, 'status': status, 'other': other}
    panel._topic_buttons = [(refresh, 'Refresh topics')]
    for control in (refresh, status):
        control.IsEnabled.return_value = available
        control.IsShownOnScreen.return_value = True
    for name, value in (('WXK_TAB', 9), ('MOD_NONE', 0), ('MOD_SHIFT', 4),
                        ('Window', SimpleNamespace(FindFocus=lambda: controls[focus]))):
        monkeypatch.setattr(wx, name, value, raising=False)
    event = Mock()
    event.GetKeyCode.return_value = key
    event.GetModifiers.return_value = modifiers
    panel._on_topic_status_tab(event)
    for name, control in controls.items():
        assert control.SetFocus.call_count == int(name == destination)
    assert event.Skip.call_count == int(destination is None)


@pytest.mark.parametrize('refresh_during_modal', [False, True])
def test_archive_rejects_same_id_changed_during_confirmation(
        panel, topics, monkeypatch, refresh_during_modal):
    select(panel, 'root-b')
    wx = panel.archive.__func__.__globals__['wx']
    dialog = Mock()

    def rename_during_modal():
        with topics.transaction() as service:
            service.rename('root-b', 'Renamed during confirmation')
        if refresh_during_modal:
            panel.refresh(selected='root-b')
        return 1

    dialog.ShowModal.side_effect = rename_during_modal
    for name, value in (('MessageDialog', Mock(return_value=dialog)), ('YES_NO', 2),
                        ('NO_DEFAULT', 4), ('ICON_QUESTION', 8), ('ID_YES', 1)):
        monkeypatch.setattr(wx, name, value, raising=False)
    panel.archive()
    with topics.transaction() as service:
        assert any(row.id == 'root-b' and row.name == 'Renamed during confirmation'
                   for row in service.list_topics())
    dialog.Destroy.assert_called_once()
    assert 'cancelled' in panel.status.GetValue() or 'rejected' in panel.status.GetValue()
