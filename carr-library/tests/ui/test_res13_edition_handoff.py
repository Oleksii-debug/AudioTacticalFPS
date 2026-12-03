"""Reject stale keyboard-driven edition handoffs with synthetic control doubles."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui import edition_search


@pytest.mark.parametrize('phase,change', [
    ('entry', 'closing'),
    ('transaction', 'closing'), ('transaction', 'working'),
    ('transaction', 'busy'), ('transaction', 'catalog'),
    ('transaction', 'workspace'), ('transaction', 'unready'),
    ('transaction', 'row'), ('transaction', 'selection'),
    ('switch', 'closing'), ('switch', 'busy'),
    ('switch', 'library'), ('switch', 'search'),
    ('switch', 'binding'), ('switch', 'row'),
])
def test_stale_handoff_never_sets_scope(monkeypatch, phase, change):
    frame, book, search, catalog, current, mutate = scenario(monkeypatch)
    if phase == 'entry':
        mutate(change)
    elif phase == 'transaction':
        @contextmanager
        def transaction():
            yield None
            mutate(change)
        catalog.transaction = transaction
    else:
        book.ChangeSelection.side_effect = lambda _: mutate(change)
    assert edition_search.search_selected_edition(frame) is False
    search.set_selected_edition.assert_not_called()
    if phase != 'switch':
        book.ChangeSelection.assert_not_called()
    if change == 'closing':
        frame.report.assert_not_called()
    else:
        frame.report.assert_called_once()


def scenario(monkeypatch):
    library, current = object(), object()
    workspace = 'workspace'
    search = SimpleNamespace(bound_library=library, bound_workspace=workspace,
                             bound_topic=None, set_selected_edition=Mock())
    @contextmanager
    def transaction():
        yield None
    catalog = SimpleNamespace(workspace=workspace, ready=True, rows={'id': current},
                              _selection=lambda: (None, None, 'id'), transaction=transaction)
    pages = [search, catalog]
    book = SimpleNamespace(GetPageCount=lambda: len(pages), GetPage=lambda i: pages[i],
                           ChangeSelection=Mock())
    frame = SimpleNamespace(working=False, busy=False, _closing=False,
                            library=library, active=(workspace, None), book=book,
                            _workspace=lambda: workspace, report=Mock(), ui_language='en')
    monkeypatch.setattr(edition_search, 'get_edition', lambda service, identity: current)

    def mutate(change):
        if change in ('working', 'busy'):
            setattr(frame, change, True)
        elif change == 'closing':
            frame._closing = True
        elif change == 'catalog':
            pages[1] = object()
        elif change == 'workspace':
            catalog.workspace = 'other'
        elif change == 'unready':
            catalog.ready = False
        elif change == 'row':
            catalog.rows['id'] = object()
        elif change == 'selection':
            catalog._selection = lambda: (None, None, 'other')
        elif change == 'library':
            frame.library = object()
        elif change == 'search':
            pages[0] = object()
        elif change == 'binding':
            search.bound_topic = 'other'
        else:
            raise AssertionError(change)
    return frame, book, search, catalog, current, mutate


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_valid_handoff_keeps_exact_row(monkeypatch, language):
    frame, book, search, catalog, current, _ = scenario(monkeypatch)
    frame.ui_language = language
    assert edition_search.search_selected_edition(frame) is True
    book.ChangeSelection.assert_called_once_with(0)
    search.set_selected_edition.assert_called_once_with(current)
    frame.report.assert_not_called()
