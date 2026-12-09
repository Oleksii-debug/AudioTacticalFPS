"""Pure CLI selection admission; no library, engine or output authority."""
from copy import deepcopy

import pytest

from carr_library.audio import book_cli as cli


def request(**updates):
    row = {'edition': 'джерело', 'options': {},
           'role': {'name': 'Narrator', 'voice': 'fixture:uk', 'language': 'uk'}}
    row.update(updates)
    return {'schema': 'carr-book-capture-request/1', 'title': 'Книга', 'books': [row]}


@pytest.mark.parametrize('updates', [
    {'edition': ' '}, {'edition': 'bad\0id'}, {'edition': '\ud800'},
    {'topic': ' '}, {'revision': '\ud800'},
    {'first': 3, 'last': 2}, {'chapter': 1, 'first': 1}, {'chapter': 1, 'last': 1},
    {'format': 'unknown'}, {'format': None}, {'format': []},
    {'sample_rate': 24000.0}, {'sample_rate': True}, {'sample_rate': 12345},
    {'role': {'name': 'Other', 'voice': 'fixture:uk', 'language': 'uk'}},
    {'options': {'mode': 'bookmarks'}},
    {'bookmark_ids': ['one']},
    {'options': {'mode': 'bookmarks'}, 'bookmark_ids': ['one', 'one']},
    {'options': {'mode': 'bookmarks'}, 'bookmark_ids': [str(i) for i in range(257)]},
    {'options': {'mode': 'bookmarks'}, 'bookmark_ids': ['bad\0id']},
    {'options': {'mode': 'bookmarks'}, 'bookmark_ids': ['\ud800']},
])
def test_invalid_capture_never_passes_inert_admission(updates):
    with pytest.raises(ValueError):
        cli._selection(request(**updates))


@pytest.mark.parametrize('title', [' ' * 513 + 'a', 'bad\0title', '\ud800'])
def test_batch_title_is_bounded_before_source_reads(title):
    value = request()
    value['title'] = title
    with pytest.raises(ValueError):
        cli._selection(value)


@pytest.mark.parametrize('updates', [
    {}, {'first': 1, 'last': 1}, {'chapter': 1},
    {'format': 'mp3', 'sample_rate': 44100},
    {'options': {'mode': 'bookmarks'}, 'bookmark_ids': [str(i) for i in range(256)]},
])
def test_valid_capture_keeps_order_and_exact_input(updates):
    value = request(**updates)
    original = deepcopy(value)
    title, rows = cli._selection(value)
    assert title == 'Книга' and rows[0]['edition'] == 'джерело'
    assert rows[0]['role'].voice == 'fixture:uk'
    assert value == original


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5, 6, 7])
def test_selection_cancelled_at_distinct_boundaries(stop_at):
    value = request(options={'mode': 'bookmarks'}, bookmark_ids=['a', 'b', 'c'])
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError):
        cli._selection(value, cancelled=cancelled)
    assert calls == stop_at
