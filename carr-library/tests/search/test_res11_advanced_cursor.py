"""Reconcile advanced retrieval with the canonical cursor-based federation.

Real local LibraryApp imports, scoped searches and verified source copying.
These tests require the complete source tree; no native desktop claim.
"""
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.search.federated import FederatedSearch, FEDERATED_MODES
from carr_library.ui.federated_search import MODES, SearchCenter, SearchOptions


@pytest.fixture
def corpus(tmp_path):
    app = LibraryApp(tmp_path / 'research')
    one, two, hidden = (app.create_workspace(label) for label in ('UK', 'EN', 'Hidden'))
    for workspace, title, raw, language, edition in (
        (one, 'UA positive', 'залізниця історія архів.', 'uk', 'First'),
        (one, 'UA negative', 'сад і квіти.', 'uk', 'Second'),
        (two, 'EN positive', 'railway history archive.', 'en', 'First'),
        (two, 'EN excluded', 'railway closed history.', 'en', 'Second'),
        (hidden, 'Hidden match', 'railway history залізниця.', 'en', 'First'),
    ):
        app.add_text(workspace, title, raw, language=language, edition=edition)
    return app, (one, two), hidden


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('query,expected', [
    ('railway AND history', {'EN positive', 'EN excluded'}),
    ('railway OR залізниця', {'UA positive', 'EN positive', 'EN excluded'}),
    ('railway AND NOT closed', {'EN positive'}),
    ('railway NEAR/0 history', {'EN positive'}),
])
def test_advanced_routes_use_same_scoped_sources_and_verified_quotes(corpus, paged, query, expected):
    app, selected, hidden = corpus
    service = FederatedSearch(app)
    titles = []
    if paged:
        cursor = None
        for _ in range(20):
            page = service.search_page(selected, query, mode='advanced', cursor=cursor,
                                       limit_per_library=1, library_budget=1)
            for hit in page.session.hits:
                assert hit.workspace in selected and hit.workspace != hidden
                assert hit.result.verified is True
                assert service.copy(hit, 'quote') == hit.result.quote
                titles.append(hit.result.title)
            cursor = page.next_cursor
            if cursor is None:
                break
        else:
            pytest.fail('Advanced cursor did not terminate.')
    else:
        session = service.search(selected, query, mode='advanced')
        for hit in session.hits:
            assert hit.workspace in selected and hit.workspace != hidden
            assert hit.result.verified is True
            assert service.copy(hit, 'quote') == hit.result.quote
            titles.append(hit.result.title)
    assert len(titles) == len(expected)
    assert set(titles) == expected
    assert app._selections == {}


@pytest.mark.parametrize('paged', [False, True])
@pytest.mark.parametrize('query', ['NOT only', '"unclosed'])
def test_invalid_advanced_query_does_not_open_source_or_replace_session(corpus, monkeypatch, paged, query):
    app, selected, _ = corpus
    service = FederatedSearch(app)
    previous = service.search(selected, 'railway')
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid grammar opened a source snapshot.')
    monkeypatch.setattr(LibraryApp, '_search_read', forbidden)
    method = service.search_page if paged else service.search
    with pytest.raises(ValueError):
        method(selected, query, mode='advanced')
    assert service.current is previous


def test_ui_mode_table_keeps_legacy_order_and_admits_advanced():
    assert MODES == FEDERATED_MODES
    assert MODES[:5] == ('phrase', 'word', 'terms', 'thematic', 'semantic')
    options = SearchOptions(('one',), 'railway AND history', mode='advanced')
    assert options.validate(paged=True) is options
    assert options.validate() is options


@pytest.mark.parametrize('cursor', [None, 'previous-cursor'])
def test_failed_new_search_does_not_reuse_old_cursor_but_failed_continuation_can_retry(cursor):
    controller = SearchCenter.__new__(SearchCenter)
    controller._ready = Mock()
    controller._clear_rows = Mock()
    controller._report_error = Mock()
    controller.view = Mock()
    previous = SearchOptions(('one',), 'railway')
    controller.next_cursor, controller.search_options = 'previous-cursor', previous
    controller.search(SearchOptions((), 'railway'), cursor=cursor, paged=True)
    controller._report_error.assert_called_once()
    if cursor is None:
        assert controller.next_cursor is None and controller.search_options is None
        controller.view.set_continuation.assert_called_once_with(False)
    else:
        assert controller.next_cursor == cursor and controller.search_options is previous
        controller.view.set_continuation.assert_not_called()
