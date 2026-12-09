"""Actual desktop handlers and SQLite lifecycle; synthetic dialogs, not native/NVDA proof."""

from concurrent.futures import Future
from pathlib import Path
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from tests.ui.test_desktop_handlers import classes, frame


@pytest.fixture
def desktop(classes, tmp_path):
    value = frame(classes)
    value.ui_language = 'en'
    value.library = LibraryApp(tmp_path / 'library')
    workspace = value.library.create_workspace('Current library')
    value.active = workspace, None
    value._dirty = Mock(return_value=False)
    value._restore_note_focus = Mock()
    value._confirm = Mock(return_value=True)
    value._drop = Mock()
    value.remember_data_dir = Mock()
    value.choice.GetSelection.return_value = 0
    value.choice.SetSelection.side_effect = lambda index: setattr(value.choice.GetSelection, 'return_value', index)

    def refresh():
        value.scopes = [(w, t) for w, t, _ in value.library.list_scopes()]
        if value.active not in value.scopes:
            value.active = None

    def open_selected():
        if value._confirm():
            value.active = value.scopes[value.choice.GetSelection()]
        else:
            value._restore_note_focus()

    # Only the native notebook construction is substituted. The real controller
    # chooses its row, applies the real services, and checks its resulting scope.
    value.refresh_scopes = Mock(side_effect=refresh)
    value.open_selected = Mock(side_effect=open_selected)
    refresh()
    wx = classes[0]['wx']
    wx.ID_CANCEL, wx.ID_YES, wx.CANCEL, wx.DD_DIR_MUST_EXIST = 2, 3, 16, 32
    chooser = wx.SingleChoiceDialog.return_value
    chooser.ShowModal.return_value = wx.ID_OK
    chooser.GetSelection.return_value = 0
    wx.MessageDialog = Mock(return_value=Mock())
    wx.MessageDialog.return_value.ShowModal.return_value = wx.ID_YES
    wx.DirDialog = Mock(return_value=Mock())
    wx.DirDialog.return_value.ShowModal.return_value = wx.ID_OK
    return value, classes[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_create_archive_restore_reopen_preserves_original_source_and_saved_note(desktop, language):
    value, env = desktop
    value.ui_language = language
    name, description = 'Research & Українська {raw}', 'Literal description {title} — 10.1234/Example'
    env['text_dialog'].side_effect = name, description
    value.new_library(None)
    workspace = value.active[0]
    row = next(row for row in value.library.workspaces() if row.id == workspace)
    assert (row.name, row.description) == (name, description)
    title = 'Нова бібліотека' if language == 'uk' else 'New library'
    assert env['text_dialog'].call_args_list[0].args[1:] == (
        title, 'Назва бібліотеки' if language == 'uk' else 'Library name')
    assert env['text_dialog'].call_args_list[1].kwargs == {'multiline': True}
    value.report.assert_not_called()
    # A successful open keeps the search panel's focus rather than stealing it.
    value.choice.SetFocus.assert_not_called()
    topic = value.library.create_topic(workspace, 'Preserved topic')
    text = 'Unchanged original source text.'
    value.library.add_text(workspace, 'Source title', text, authors=('Original author',))
    hit, = value.library.search(workspace, text)
    evidence = value.library.save_hit(workspace, topic, hit.ref, hit.revision, 'Saved note — {note}')
    value.archive_library(None)
    assert all(row.id != workspace for row in value.library.workspaces())
    archived = next(row for row in value.library.workspaces(include_archived=True) if row.id == workspace)
    assert archived.archived and (archived.name, archived.description) == (name, description)
    assert value.active is None
    value.unarchive_library(None)
    assert value.active == (workspace, None)
    reopened = LibraryApp(value.library.root)
    restored_hit, = reopened.search(workspace, text)
    assert restored_hit.quote == hit.quote == text
    saved = reopened.get_notebook_hit(workspace, topic, evidence).evidence
    assert saved.note == 'Saved note — {note}'
    assert saved.anchors[0].quote == text
    assert len(reopened.workspaces()) == 2
    assert env['wx'].MessageDialog.call_args.args[1] == value._library_text(
        'Archive library "{name}"? Its sources and notes will be preserved.', name=name)
    env['wx'].MessageDialog.return_value.SetYesNoCancelLabels.assert_called_once_with(
        value._library_text('Archive'), value._library_text('Keep library'), value._library_text('Cancel'))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_duplicate_restore_announces_identity_and_restores_exact_chosen_row(desktop, language):
    value, env = desktop
    value.ui_language = language
    identities = [value.library.create_workspace('Same {name}') for _ in range(2)]
    for identity in identities:
        value.library.archive_workspace(identity)
    rows = [row for row in value.library.workspaces(include_archived=True) if row.archived]
    env['wx'].SingleChoiceDialog.return_value.GetSelection.return_value = 1
    value.unarchive_library(None)
    labels = env['wx'].SingleChoiceDialog.call_args.args[3]
    assert len(set(labels)) == 2
    for label, row in zip(labels, rows):
        assert row.id in label and row.name in label
        assert ('бібліотека' if language == 'uk' else 'library') in label
    assert value.active == (rows[1].id, None)
    assert {row.id for row in value.library.workspaces(include_archived=True) if row.archived} == {rows[0].id}
    env['wx'].SingleChoiceDialog.return_value.Destroy.assert_called_once()


@pytest.mark.parametrize('index', [-1, 2, True, 0.0, '0', None])
def test_invalid_restore_index_cannot_restore_another_library(desktop, index):
    value, env = desktop
    archived = value.library.create_workspace('Archived')
    value.library.archive_workspace(archived)
    env['wx'].SingleChoiceDialog.return_value.GetSelection.return_value = index
    before = value.library.workspaces(include_archived=True)
    value.unarchive_library(None)
    assert value.library.workspaces(include_archived=True) == before
    assert 'Choose one archived library.' in value.report.call_args.args[0]
    value.open_selected.assert_not_called()


@pytest.mark.parametrize('stage', ['name', 'description'])
@pytest.mark.parametrize('mutation', ['library', 'root', 'topic', 'busy', 'closing'])
def test_new_library_cannot_write_after_modal_context_changes(desktop, tmp_path, stage, mutation):
    value, env = desktop
    original = value.library
    other = LibraryApp(tmp_path / 'other')
    before = original.workspaces()

    def change():
        if mutation == 'library':
            value.library = other
        elif mutation == 'root':
            original.root = tmp_path / 'changed-root'
        elif mutation == 'topic':
            value.active = value.active[0], 'another-topic'
        else:
            setattr(value, '_closing' if mutation == 'closing' else 'working', True)

    def dialog(*args, **kwargs):
        if bool(kwargs.get('multiline')) == (stage == 'description'):
            change()
        return 'Literal input'

    env['text_dialog'].side_effect = dialog
    original_root = original.root
    value.new_library(None)
    original.root = original_root
    assert original.workspaces() == before and not other.workspaces()
    assert env['text_dialog'].call_count == (1 if stage == 'name' else 2)
    value.open_selected.assert_not_called()
    value.choice.SetFocus.assert_not_called()


@pytest.mark.parametrize('handler', ['new_library', 'archive_library', 'unarchive_library', 'open_library_folder'])
@pytest.mark.parametrize('state', ['working', 'busy', '_closing'])
def test_busy_or_closing_lifecycle_does_not_open_a_modal(desktop, handler, state):
    value, env = desktop
    setattr(value, state, True)
    before = value.library.workspaces(include_archived=True)
    getattr(value, handler)(None)
    assert value.library.workspaces(include_archived=True) == before
    env['text_dialog'].assert_not_called()
    for name in ('MessageDialog', 'SingleChoiceDialog', 'DirDialog'):
        getattr(env['wx'], name).assert_not_called()
    if state == '_closing':
        value.report.assert_not_called()


@pytest.mark.parametrize('handler', ['new_library', 'archive_library', 'unarchive_library', 'open_library_folder'])
def test_cancel_returns_to_unsaved_note_without_writing(desktop, handler):
    value, env = desktop
    archived = value.library.create_workspace('Archived')
    value.library.archive_workspace(archived)
    before = value.library.workspaces(include_archived=True)
    value._dirty.return_value = True
    env['text_dialog'].return_value = None
    for name in ('MessageDialog', 'SingleChoiceDialog', 'DirDialog'):
        getattr(env['wx'], name).return_value.ShowModal.return_value = env['wx'].ID_CANCEL
    getattr(value, handler)(None)
    assert value.library.workspaces(include_archived=True) == before
    value._restore_note_focus.assert_called_once()
    value.choice.SetFocus.assert_not_called()
    value._confirm.assert_not_called()


@pytest.mark.parametrize('stage', ['archive-question', 'unsaved-note-question'])
@pytest.mark.parametrize('mutation', ['scope', 'metadata'])
def test_archive_rechecks_identity_and_metadata_after_every_confirmation(desktop, stage, mutation):
    value, env = desktop
    workspace = value.active[0]

    def change():
        if mutation == 'scope':
            value.active = workspace, 'another-topic'
        else:
            value.library.rename_workspace(workspace, 'Changed after prompt')

    if stage == 'archive-question':
        env['wx'].MessageDialog.return_value.ShowModal.side_effect = lambda: (change(), env['wx'].ID_YES)[1]
    else:
        value._confirm.side_effect = lambda: (change(), True)[1]
    value.archive_library(None)
    assert next(row for row in value.library.workspaces(include_archived=True) if row.id == workspace).archived is False
    value.refresh_scopes.assert_not_called()
    assert 'not archived' in value.report.call_args.args[0]


def test_archive_refusal_preserves_dirty_note_and_live_scope(desktop):
    value, _ = desktop
    before = value.library.workspaces()
    active = value.active
    value._dirty.return_value = True
    value._confirm.return_value = False
    value.archive_library(None)
    assert value.library.workspaces() == before and value.active == active
    value._restore_note_focus.assert_called_once()
    value.refresh_scopes.assert_not_called()


@pytest.mark.parametrize('handler', ['new_library', 'unarchive_library'])
def test_committed_result_is_retained_when_dirty_note_prevents_open(desktop, handler):
    value, env = desktop
    active = value.active
    value._dirty.return_value = True
    value._confirm.return_value = False
    env['text_dialog'].side_effect = 'Created', 'Description'
    if handler == 'unarchive_library':
        identity = value.library.create_workspace('Restored')
        value.library.archive_workspace(identity)
    getattr(value, handler)(None)
    assert value.active == active
    assert len(value.library.workspaces()) == 2
    committed = 'was created.' if handler == 'new_library' else 'was restored.'
    assert committed in value.report.call_args.args[0]
    value._restore_note_focus.assert_called()


@pytest.mark.parametrize('handler,committed', [('new_library', 'created'), ('archive_library', 'archived'), ('unarchive_library', 'restored')])
def test_postcommit_view_failure_is_not_reported_as_failed_write(desktop, handler, committed):
    value, env = desktop
    env['text_dialog'].side_effect = 'Created', 'Description'
    if handler == 'unarchive_library':
        identity = value.library.create_workspace('Restored')
        value.library.archive_workspace(identity)
    value.refresh_scopes.side_effect = RuntimeError('view unavailable {literal}')
    getattr(value, handler)(None)
    assert f'was {committed}, but' in value.report.call_args.args[0]
    assert 'view unavailable {literal}' in value.report.call_args.args[0]
    if handler == 'archive_library':
        assert all(row.archived for row in value.library.workspaces(include_archived=True))
    else:
        assert len(value.library.workspaces()) == 2


@pytest.mark.parametrize('mutation', ['scope', 'metadata', 'already-restored'])
def test_restore_revalidates_chosen_archived_row_after_dialog(desktop, mutation):
    value, env = desktop
    identity = value.library.create_workspace('Archived')
    value.library.archive_workspace(identity)
    restore = Mock(wraps=value.library.restore_workspace)

    def change():
        if mutation == 'scope':
            value.active = value.active[0], 'another-topic'
        else:
            # Another controller may restore/rename the row while a modal runs.
            value.library.restore_workspace(identity)
            if mutation == 'metadata':
                value.library.rename_workspace(identity, 'Changed')
                value.library.archive_workspace(identity)
        value.library.restore_workspace = restore
        return env['wx'].ID_OK

    env['wx'].SingleChoiceDialog.return_value.ShowModal.side_effect = change
    value.unarchive_library(None)
    restore.assert_not_called()
    value.open_selected.assert_not_called()
    assert 'not restored' in value.report.call_args.args[0]


def test_folder_picker_rejects_context_change_before_any_validation(desktop, tmp_path):
    value, env = desktop
    value._open_data_root = Mock()
    def change():
        value.active = value.active[0], 'different-topic'
        return env['wx'].ID_OK
    dialog = env['wx'].DirDialog.return_value
    dialog.ShowModal.side_effect = change
    dialog.GetPath.return_value = str(tmp_path)
    value.open_library_folder(None)
    value._open_data_root.assert_not_called()
    dialog.GetPath.assert_not_called()
    dialog.Destroy.assert_called_once()


def test_folder_worker_cannot_replace_scope_changed_after_validation(desktop, tmp_path):
    value, env = desktop
    path = tmp_path / 'selected-folder'
    candidate = LibraryApp(path)
    env['LibraryApp'].return_value = candidate
    old = value.library
    future = Future()
    value.executor.submit.return_value = future
    assert value._open_data_root(path)
    prepared = value.executor.submit.call_args.args[0]()
    value.active = value.active[0], 'different-topic'
    future.set_result(prepared)
    # The existing desktop job runner queues its real result callback.
    env['wx'].CallAfter.__self__.pop(0)()
    assert value.library is old
    value._drop.assert_not_called()
    value.remember_data_dir.assert_not_called()
    assert 'opening was cancelled' in value.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_existing_folder_dialog_and_completed_open_are_localized(desktop, tmp_path, language):
    value, env = desktop
    value.ui_language = language
    path = tmp_path / 'Українська {path}'
    candidate = LibraryApp(path)
    old = value.library
    value.active = None
    dialog = env['wx'].DirDialog.return_value
    dialog.GetPath.return_value = str(path)
    env['LibraryApp'].return_value = candidate
    future = Future()
    value.executor.submit.return_value = future
    value.open_library_folder(None)
    assert value.library is old and value.working
    assert env['wx'].DirDialog.call_args.args[1] == value._library_text('Choose an existing research-library data folder')
    assert env['wx'].DirDialog.call_args.kwargs['style'] == env['wx'].DD_DIR_MUST_EXIST
    dialog.SetName.assert_called_once_with(value._library_text('Open library folder'))
    future.set_result(value.executor.submit.call_args.args[0]())
    env['wx'].CallAfter.__self__.pop(0)()
    assert value.library is candidate
    assert value.report.call_args.args[0] == value._library_text('Opened library folder: {path}', path=candidate.root)
    value.remember_data_dir.assert_called_once_with(candidate.root)
