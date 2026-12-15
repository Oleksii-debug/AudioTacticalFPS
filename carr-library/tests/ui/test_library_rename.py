"""Real library metadata with synthetic modal callbacks; no native/NVDA claim."""

import shutil

import pytest

from carr_library.application import LibraryApp
from tests.ui.test_desktop_handlers import classes
from tests.ui.test_library_lifecycle import desktop


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_rename_keeps_literal_values_and_preserves_saved_content(desktop, language):
    value, env = desktop
    value.ui_language = language
    workspace = value.active[0]
    topic = value.library.create_topic(workspace, 'Saved topic')
    value.library.add_text(workspace, 'Original', 'Source words remain unchanged.')
    hit, = value.library.search(workspace, 'Source words')
    saved = value.library.save_hit(workspace, topic, hit.ref, hit.revision, 'Saved {note}')
    name, description = 'Нова & literal {name}', 'Unchanged typography — {description}'
    env['text_dialog'].side_effect = name, description
    value.rename_library(None)
    reopened = LibraryApp(value.library.root)
    row, = reopened.workspaces()
    assert (row.id, row.name, row.description) == (workspace, name, description)
    evidence = reopened.get_notebook_hit(workspace, topic, saved).evidence
    assert evidence.note == 'Saved {note}' and evidence.anchors[0].quote == 'Source words'
    first, second = env['text_dialog'].call_args_list
    assert first.args[1:] == (value._library_text('Rename library'),
                              value._library_text('Library name'), 'Current library')
    assert second.args[1:] == (value._library_text('Describe library'),
                               value._library_text('Library description (optional)'), '')
    assert second.kwargs == {'multiline': True}
    value.refresh_scopes.assert_called_once()
    value._confirm.assert_not_called()


@pytest.mark.parametrize('stage', ['name', 'description'])
def test_rename_cannot_change_same_identity_in_a_different_library_folder(desktop, tmp_path, stage):
    value, env = desktop
    original = value.library
    workspace = value.active[0]
    other = LibraryApp(shutil.copytree(original.root, tmp_path / 'restored-copy'))
    before = original.workspaces()
    assert other.workspaces() == before

    def dialog(*args, **kwargs):
        if bool(kwargs.get('multiline')) == (stage == 'description'):
            value.library = other
        return 'Must not be saved'

    env['text_dialog'].side_effect = dialog
    value.rename_library(None)
    assert value.active == (workspace, None)
    assert original.workspaces() == other.workspaces() == before
    assert env['text_dialog'].call_count == (1 if stage == 'name' else 2)
    value.refresh_scopes.assert_not_called()
    value.choice.SetFocus.assert_not_called()
    assert 'not renamed' in value.report.call_args.args[0]


@pytest.mark.parametrize('stage', ['name', 'description'])
@pytest.mark.parametrize('change', ['metadata', 'archived'])
def test_rename_preserves_a_concurrent_library_change(desktop, stage, change):
    value, env = desktop
    workspace = value.active[0]
    expected = None

    def dialog(*args, **kwargs):
        nonlocal expected
        if bool(kwargs.get('multiline')) == (stage == 'description'):
            if change == 'metadata':
                value.library.rename_workspace(workspace, 'Concurrent name', 'Concurrent description')
            else:
                value.library.archive_workspace(workspace)
            expected = value.library.workspaces(include_archived=True)
        return 'Stale input'

    env['text_dialog'].side_effect = dialog
    value.rename_library(None)
    assert value.library.workspaces(include_archived=True) == expected
    assert env['text_dialog'].call_count == (1 if stage == 'name' else 2)
    value.refresh_scopes.assert_not_called()
    assert 'not renamed' in value.report.call_args.args[0]


@pytest.mark.parametrize('state', ['working', 'busy', '_closing'])
def test_rename_does_not_open_a_modal_while_working_or_closing(desktop, state):
    value, env = desktop
    setattr(value, state, True)
    before = value.library.workspaces()
    value.rename_library(None)
    assert value.library.workspaces() == before
    env['text_dialog'].assert_not_called()
    if state == '_closing':
        value.report.assert_not_called()


@pytest.mark.parametrize('stage', ['name', 'description'])
def test_rename_cancel_preserves_dirty_note_and_returns_its_focus(desktop, stage):
    value, env = desktop
    before = value.library.workspaces()
    value._dirty.return_value = True
    env['text_dialog'].side_effect = [None] if stage == 'name' else ['New name', None]
    value.rename_library(None)
    assert value.library.workspaces() == before
    value._restore_note_focus.assert_called_once()
    value.refresh_scopes.assert_not_called()
    value._confirm.assert_not_called()


def test_rename_view_failure_reports_the_committed_change(desktop):
    value, env = desktop
    env['text_dialog'].side_effect = 'Committed name', 'Committed description'
    value.refresh_scopes.side_effect = RuntimeError('view unavailable {literal}')
    value.rename_library(None)
    row, = LibraryApp(value.library.root).workspaces()
    assert (row.name, row.description) == ('Committed name', 'Committed description')
    assert 'was renamed, but' in value.report.call_args.args[0]
    assert 'view unavailable {literal}' in value.report.call_args.args[0]
