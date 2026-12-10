"""Actual topic restore handlers and SQLite; native dialog display is substituted."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from test_topic_reordering import panel, topics


def chooser(panel, monkeypatch, *, selected=0, accepted=True, during=None):
    wx = panel.restore.__globals__['wx']
    observed = {}
    monkeypatch.setattr(wx, 'ID_OK', 5100, raising=False)

    class Choice:
        def __init__(self, parent, message, title, labels):
            observed.update(parent=parent, message=message, title=title, labels=labels)

        def ShowModal(self):
            if during is not None:
                during()
            return wx.ID_OK if accepted else 5101

        def GetSelection(self):
            return selected

        def Destroy(self):
            observed['destroyed'] = True

    monkeypatch.setattr(wx, 'SingleChoiceDialog', Choice, raising=False)
    return observed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_restore_archived_section_selects_original_id_and_reports_in_language(panel, topics, monkeypatch, language):
    panel.ui_language = language
    before = topics.rows()
    observed = chooser(panel, monkeypatch)
    panel.restore()
    assert observed['labels'] == ['1. root-a / Archived section']
    assert observed['title'] == ('Відновити архівовану тему' if language == 'uk' else 'Restore archived topic')
    assert observed['destroyed']
    assert panel._selected() == 'archived' and panel.tree.focused
    assert not panel.rows['archived'].archived
    assert panel.status.SetValue.call_args.args[0] == (
        'Тему відновлено. Раніше активні розділи знову доступні.' if language == 'uk' else
        'Topic restored. Previously active sections are available again.')
    assert tuple(row for row in topics.rows() if row[1] != 'archived') == tuple(
        row for row in before if row[1] != 'archived')


def test_restore_chooser_omits_children_of_archived_parent_until_parent_is_restored(panel, topics, monkeypatch):
    with topics.transaction() as service:
        service.archive('root-a')
    observed = chooser(panel, monkeypatch)
    panel.restore()
    assert observed['labels'] == ['1. root-a']
    assert panel._selected() == 'root-a'
    assert 'grandchild' in panel.rows and 'archived' not in panel.rows
    observed = chooser(panel, monkeypatch)
    panel.restore()
    assert observed['labels'] == ['1. root-a / Archived section']
    assert panel._selected() == 'archived'


def test_same_named_archived_topics_are_chosen_by_id_not_name(panel, topics, monkeypatch):
    with topics.transaction() as service:
        service.create('twin', 'Archived section', parent='root-a', position=31)
        service.archive('twin')
    observed = chooser(panel, monkeypatch, selected=1)
    panel.restore()
    assert observed['labels'] == ['1. root-a / Archived section', '2. root-a / Archived section']
    assert panel._selected() == 'twin' and 'archived' not in panel.rows


@pytest.mark.parametrize('change', ['parent_rename', 'parent_archive', 'topic_rename',
                                  'already_restored', 'workspace', 'owner_library', 'owner_root'])
def test_restore_revalidates_chooser_context_before_mutation(panel, topics, monkeypatch, change):
    owner = SimpleNamespace(library=SimpleNamespace(root='first-root'), active=('a', None))
    panel.GetParent = lambda: owner

    def during():
        if change == 'workspace':
            topics.active = 'b'
        elif change == 'owner_library':
            owner.library = SimpleNamespace(root='second-root')
        elif change == 'owner_root':
            owner.library.root = 'second-root'
        else:
            with topics.transaction() as service:
                if change == 'parent_rename':
                    service.rename('root-a', 'Changed parent')
                elif change == 'parent_archive':
                    service.archive('root-a')
                else:
                    service.restore('archived')
                    if change == 'topic_rename':
                        service.rename('archived', 'Changed elsewhere')
                        service.archive('archived')
        observed['after_change'] = topics.rows()

    observed = chooser(panel, monkeypatch, during=during)
    panel.restore()
    assert topics.rows() == observed['after_change']
    assert observed['destroyed']
    assert panel.status.SetValue.call_args.args[0] == 'Topic or library changed. Refresh topics before restoring.'


def test_restore_cancel_and_empty_list_do_not_change_database(panel, topics, monkeypatch):
    before, changes = topics.rows(), topics.db.total_changes
    observed = chooser(panel, monkeypatch, accepted=False)
    panel.restore()
    assert observed['destroyed'] and topics.rows() == before and topics.db.total_changes == changes
    with topics.transaction() as service:
        service.restore('archived')
    panel.ui_language = 'uk'
    observed = chooser(panel, monkeypatch)
    before, changes = topics.rows(), topics.db.total_changes
    panel.restore()
    assert not observed and topics.rows() == before and topics.db.total_changes == changes
    assert panel.status.SetValue.call_args.args[0] == 'Немає архівованих тем, доступних для відновлення.'


def test_archived_active_scope_explains_how_to_open_library_for_restore(panel, topics, monkeypatch):
    @contextmanager
    def active_topic_transaction():
        with topics.transaction() as service:
            service._visible('root-a')
            yield service

    panel.transaction = active_topic_transaction
    panel.ui_language = 'uk'
    with topics.transaction() as service:
        service.archive('root-a')
    before = topics.rows()
    observed = chooser(panel, monkeypatch)
    panel.restore()
    assert not observed and topics.rows() == before
    assert panel.status.SetValue.call_args.args[0] == (
        'Теми недоступні. Відкрийте бібліотеку без вибору дослідницької теми й повторіть відновлення.')
