"""Real search/catalog services through desktop handlers with control doubles.

Native wx, keyboard input and NVDA are separate qualification scopes.
"""
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.catalog.read_views import browse_editions
from carr_library.ui.edition_search import edition_search_summary, search_selected_edition
from carr_library.ui.search_labels import search_caption
from tests.ui.test_search_paging import panel, finish, submit


@pytest.fixture
def scoped(panel):
    app, workspace = panel.bound_library, panel.bound_workspace
    assert app.add_text(workspace, 'Other edition', 'Railway unrelated edition.')['state'] == 'complete'
    with app.catalog_transaction(workspace) as catalog:
        rows = browse_editions(catalog)
    selected = next(row for row in rows if row.title == 'Paging original')
    other = next(row for row in rows if row.title == 'Other edition')
    panel.edition_scope, panel.clear_edition = Mock(), Mock()
    panel.go = Mock()
    panel.field_labels = {'Search words or phrase': Mock()}
    panel._selected_edition = None
    panel.frame.busy = False
    panel.frame.active = (workspace, None)
    panel.frame._workspace = lambda: workspace
    catalog = SimpleNamespace(workspace=workspace, ready=True,
        rows={row.edition_id: row for row in rows},
        _selection=lambda: (None, None, selected.edition_id),
        transaction=lambda: app.catalog_transaction(workspace))
    book = SimpleNamespace(GetPageCount=lambda: 2,
        GetPage=lambda index: (panel, catalog)[index], ChangeSelection=Mock())
    panel.frame.book = book
    return SimpleNamespace(panel=panel, catalog=catalog, book=book, selected=selected, other=other)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_catalog_action_uses_exact_edition_and_preserves_query_and_filters(scoped, language):
    panel = scoped.panel
    panel.frame.ui_language = language
    panel.filters = {'language': Mock()}
    panel.filters['language'].GetValue.return_value = ''
    assert search_selected_edition(panel.frame)
    assert panel._selected_edition == scoped.selected
    scoped.book.ChangeSelection.assert_called_once_with(0)
    panel.query.SetFocus.assert_called_once_with()
    panel.query.ChangeValue.assert_not_called()
    panel.filters['language'].ChangeValue.assert_not_called()
    panel.retrieval.SetSelection.assert_not_called()
    summary = panel.edition_scope.ChangeValue.call_args.args[0]
    assert scoped.selected.title in summary
    assert ('Видання:' if language == 'uk' else 'Edition:') in summary
    assert scoped.selected.edition_id not in summary
    assert scoped.selected.title in panel.query.SetName.call_args.args[0]
    panel.clear_edition.Enable.assert_called_with(True)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('reset', ['clear', 'library'])
def test_selected_query_updates_and_resets_the_same_native_label(scoped, language, reset, monkeypatch):
    from carr_library.ui import literal_static_text
    literal_update = Mock(wraps=literal_static_text.set_literal_static_text)
    monkeypatch.setattr(literal_static_text, 'set_literal_static_text', literal_update)
    from carr_library.ui import accessible_edit_name
    native_name = Mock(wraps=accessible_edit_name.set_accessible_edit_name)
    monkeypatch.setattr(accessible_edit_name, 'set_accessible_edit_name', native_name)
    panel = scoped.panel
    panel.frame.ui_language = language
    label = panel.field_labels['Search words or phrase']
    query = panel.query.GetValue()
    assert search_selected_edition(panel.frame)
    expected = search_caption('Search words or phrase in selected edition: {title}', language).format(
        title=scoped.selected.title)
    label.SetLabelText.assert_called_once_with(expected)
    literal_update.assert_called_once_with(label, expected)
    panel.query.SetName.assert_called_once_with(expected)
    native_name.assert_called_once_with(panel.query, expected)
    assert panel._selected_edition == scoped.selected
    panel.query.SetFocus.reset_mock()

    if reset == 'clear':
        panel.clear_selected_edition()
        panel.query.SetFocus.assert_called_once_with()
    else:
        panel.set_workspace('another-workspace')
        panel.query.SetFocus.assert_not_called()

    expected = search_caption('Search words or phrase', language)
    assert panel.field_labels['Search words or phrase'] is label
    label.SetLabelText.assert_called_with(expected)
    literal_update.assert_called_with(label, expected)
    native_name.assert_called_with(panel.query, expected)
    panel.query.SetName.assert_called_with(expected)
    assert panel._selected_edition is None
    panel.query.ChangeValue.assert_not_called()
    assert panel.query.GetValue() == query


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_literal_source_title_does_not_become_a_native_mnemonic(scoped, language, monkeypatch):
    from carr_library.ui import literal_static_text
    literal_update = Mock(wraps=literal_static_text.set_literal_static_text)
    monkeypatch.setattr(literal_static_text, 'set_literal_static_text', literal_update)
    from carr_library.ui import accessible_edit_name
    native_name = Mock(wraps=accessible_edit_name.set_accessible_edit_name)
    monkeypatch.setattr(accessible_edit_name, 'set_accessible_edit_name', native_name)
    panel = scoped.panel
    panel.frame.ui_language = language
    row = replace(scoped.selected, title='Однакова назва — Prameň & AT&T {title}')
    panel.set_selected_edition(row)
    expected = search_caption('Search words or phrase in selected edition: {title}', language).format(
        title=row.title)
    label = panel.field_labels['Search words or phrase']
    label.SetLabelText.assert_called_once_with(expected)
    label.SetLabel.assert_not_called()
    literal_update.assert_called_once_with(label, expected)
    panel.query.SetName.assert_called_once_with(expected)
    native_name.assert_called_once_with(panel.query, expected)
    assert panel._selected_edition == row


def test_selected_edition_remains_exact_across_next_previous_and_research_scope(scoped):
    panel = scoped.panel
    assert search_selected_edition(panel.frame)
    first = finish(panel)
    first_quotes = tuple(row.quote for row in first.results)
    assert len(first.results) == 100 and first.scope_editions == 1
    second = finish(panel, 'next')
    assert len(second.results) == 100 and second.scope_editions == 1
    previous = finish(panel, 'previous')
    assert tuple(row.quote for row in previous.results) == first_quotes
    finish(panel, 'next')
    final = finish(panel, 'next')
    assert len(final.results) == 5 and final.complete
    all_quotes = tuple(row.quote for page in (first, second, final) for row in page.results)
    assert len(set(all_quotes)) == 205
    assert 'Railway unrelated edition.' not in all_quotes


def test_clear_scope_withdraws_pending_result_and_allows_other_edition(scoped):
    panel = scoped.panel
    assert search_selected_edition(panel.frame)
    operation, complete, failure = submit(panel)
    old_page = operation()
    panel.clear_selected_edition()
    status_count = panel.status.ChangeValue.call_count
    complete(old_page)
    failure(ValueError('old request'))
    assert panel.status.ChangeValue.call_count == status_count
    assert panel._selected_edition is None and not panel.results
    assert panel._navigation().number == 0
    panel.clear_edition.Enable.assert_called_with(False)
    panel.query.SetName.assert_called_with('Search words or phrase')
    pages = [finish(panel)]
    while pages[-1].next_cursor:
        pages.append(finish(panel, 'next'))
    assert {row.quote for page in pages for row in page.results} == {
        *(f'Railway source segment {number:04d}.' for number in range(205)),
        'Railway unrelated edition.',
    }


def test_library_change_clears_exact_scope_and_old_cursor(scoped):
    panel = scoped.panel
    assert search_selected_edition(panel.frame)
    finish(panel)
    assert panel._navigation().next_cursor
    panel.set_workspace('other-workspace')
    assert panel._selected_edition is None and not panel.results
    assert panel._navigation().next_cursor is None
    panel.clear_edition.Enable.assert_called_with(False)
    panel.on_search(None)
    assert 'Select a library' in panel.status.ChangeValue.call_args.args[0]


@pytest.mark.parametrize('mode', ['phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced'])
def test_every_search_mode_passes_the_explicit_source_id(scoped, mode):
    panel = scoped.panel
    assert search_selected_edition(panel.frame)
    panel.retrieval.GetSelection.return_value = panel.MODES.index(mode)
    original = panel.bound_library.search_page
    panel.bound_library.search_page = Mock(wraps=original)
    operation, _, _ = submit(panel)
    operation()
    assert panel.bound_library.search_page.call_args.kwargs['edition_id'] == scoped.selected.edition_id


def test_changed_catalog_row_requires_fresh_selection_without_switching_views(scoped):
    scoped.catalog.rows[scoped.selected.edition_id] = replace(scoped.selected, edition='stale edition')
    panel = scoped.panel
    assert not search_selected_edition(panel.frame)
    assert panel._selected_edition is None
    scoped.book.ChangeSelection.assert_not_called()
    assert 'selected edition changed' in panel.frame.report.call_args.args[0]


@pytest.mark.parametrize('kind', ['busy', 'missing', 'unready', 'library-swapped', 'selection-swapped', 'topic-revoked'])
def test_failed_catalog_handoff_preserves_the_existing_scope(scoped, kind):
    panel = scoped.panel
    panel._selected_edition = scoped.other
    original = scoped.catalog.transaction
    if kind == 'busy':
        panel.frame.working = True
    elif kind == 'missing':
        scoped.catalog._selection = lambda: (None, None, None)
    elif kind == 'unready':
        scoped.catalog.ready = False
    else:
        @contextmanager
        def changed():
            if kind == 'topic-revoked':
                raise ValueError('Topic access revoked')
            with original() as catalog:
                yield catalog
            if kind == 'library-swapped':
                panel.frame.library = object()
            else:
                scoped.catalog._selection = lambda: (None, None, scoped.other.edition_id)
        scoped.catalog.transaction = changed
    assert not search_selected_edition(panel.frame)
    assert panel._selected_edition == scoped.other
    scoped.book.ChangeSelection.assert_not_called()
    panel.frame.report.assert_called_once()


def test_busy_clear_does_not_change_the_current_search_or_query(scoped):
    panel = scoped.panel
    panel._selected_edition = scoped.selected
    panel.frame.working = True
    panel.clear_selected_edition()
    assert panel._selected_edition == scoped.selected
    panel.query.SetFocus.assert_not_called()
    panel.frame.report.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_scope_summary_preserves_source_metadata_literally(scoped, language):
    row = replace(scoped.selected, title='Джерело {title} & text',
        authors=('Автор {authors}',), edition='2026 {edition}', language='uk', volume=None)
    def caption(message, **values):
        return search_caption(message, language).format(**values)
    value = edition_search_summary(row, caption)
    for literal in (row.title, row.authors[0], row.edition):
        assert literal in value
    assert row.edition_id not in value


@pytest.mark.parametrize('language,unknown', [('en', 'Not specified'), ('uk', 'Не зазначено')])
def test_missing_title_has_readable_localized_query_name(scoped, language, unknown):
    panel = scoped.panel
    panel.frame.ui_language = language
    panel._selected_edition = replace(scoped.selected, title=None)
    panel._update_edition_scope()
    assert unknown in panel.query.SetName.call_args.args[0]
    assert 'None' not in panel.query.SetName.call_args.args[0]


def test_new_command_has_stable_identity_without_taking_existing_shortcuts():
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    commands = builtin_commands()
    selected = [command for command in commands if command.command_id == 'research.search_edition']
    assert len(selected) == 1 and selected[0].default_shortcut == ''


def test_existing_custom_keymap_survives_addition_unchanged(tmp_path):
    from carr_library.keyboard_preferences import KeymapStore
    from carr_library.ui.builtin_keyboard_commands import builtin_commands
    from carr_library.ui.command_registry import CommandRegistry
    from carr_library.ui.keyboard_settings import KeyboardManager
    commands = builtin_commands()
    old = CommandRegistry(command for command in commands if command.command_id != 'research.search_edition')
    store = KeymapStore(tmp_path / 'keyboard-shortcuts.json')
    overrides = {'research.search_notes': 'Ctrl+Alt+E', 'library.new': 'Ctrl+Alt+J'}
    store.save(overrides, old)
    before = store.path.read_bytes()
    manager = KeyboardManager(None, store=store, registry=CommandRegistry(commands))
    assert manager.overrides == overrides and not manager.load_notice
    assert manager.shortcut('research.search_notes') == 'Ctrl+Alt+E'
    assert manager.shortcut('research.search_edition') == ''
    assert store.path.read_bytes() == before
