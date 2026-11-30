from copy import deepcopy

import pytest

from carr_library.citations.csl import RenderBudget, _records


BOOK = {'id': 'edition-1', 'type': 'book', 'title': 'Історична пам’ять',
        'issued': {'date-parts': [[2020]]}, 'author': [{'family': 'Коваль'}]}


def checked(**fields):
    record = dict(deepcopy(BOOK), **fields)
    original = deepcopy(record)
    try:
        return _records([record], RenderBudget())
    finally:
        assert record == original


@pytest.mark.parametrize('url', [0, 1, False, None, [],
    'https://example.test\\path', 'https://example.test/a\\b',
    'https://user:secret@example.test/', 'file:///private/source'])
def test_reject_invalid_bibliographic_url(url):
    with pytest.raises(ValueError):
        checked(URL=url)


@pytest.mark.parametrize('url', ['', 'https://example.test/a%5Cb',
    'https://example.test:8443/видання?q=1#page', 'http://[::1]/reference'])
def test_preserve_valid_bibliographic_url(url):
    rows, _, _ = checked(URL=url)
    assert rows[0]['URL'] == url


@pytest.mark.parametrize('creator', [{'literal': ' '}, {'family': '\t'},
    {'given': '\u00a0'}, {'family': ' ', 'given': '\n', 'suffix': 'Jr.'}])
def test_reject_blank_creator(creator):
    with pytest.raises(ValueError):
        checked(author=[creator])


@pytest.mark.parametrize('creator', [{'literal': 'Наукова рада'},
    {'family': 'Šimek', 'given': ' '}, {'given': '李'}])
def test_preserve_meaningful_creator(creator):
    rows, ids, warnings = checked(author=[creator], page='12–19', edition='2')
    assert rows[0]['author'] == [creator]
    assert rows[0]['page'] == '12–19' and rows[0]['edition'] == '2'
    assert ids == {'edition-1'} and not warnings
