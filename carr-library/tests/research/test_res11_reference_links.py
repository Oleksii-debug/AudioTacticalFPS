import pytest
from carr_library.research.academic_library import _DEFAULTS, _validate, normalize_doi


@pytest.mark.parametrize('url', [
    r'https://example.org\publication',
    r'https://example.org/path\chapter',
    r'https://example.org\@other.example/path',
    'https://example.org:abc/path',
    'https://example.org:65536/path',
    'https://example.org:-1/path',
    'https://user:password@example.org/path',
    'file:///local/private.txt',
])
def test_invalid_reference_link(url):
    with pytest.raises(ValueError):
        _validate(dict(_DEFAULTS, title='Дослідження', url=url))


@pytest.mark.parametrize('url', [
    '', 'https://example.org/праця?edition=2#p10',
    'http://example.org:8080/a', 'https://[::1]:443/a',
    'https://example.org/a%5Cb', 'https://example.org/path?',
])
def test_valid_reference_link_preserved(url):
    fields = dict(_DEFAULTS, title='Дослідження', authors=('Іван Франко',), url=url)
    assert _validate(fields) == fields


@pytest.mark.parametrize('value', [
    'https://doi.org/10.1234/Example?',
    'https://doi.org/10.1234/Example#',
    'https://doi.org/10.1234/Example?#',
    r'https://doi.org/10.1234/Example\Part',
    'https://doi.org/10.1234/Example?query=1',
    'https://doi.org/10.1234/Example#p1',
    'https://doi.org/10.1234/Example%GG',
])
def test_ambiguous_resolver_rejected(value):
    with pytest.raises(ValueError):
        normalize_doi(value)


@pytest.mark.parametrize(('value', 'expected'), [
    ('https://doi.org/10.1234/Example%3F', '10.1234/example?'),
    ('https://doi.org/10.1234/Example%23', '10.1234/example#'),
    ('https://doi.org/10.1234/Example%5CPart', r'10.1234/example\part'),
    ('10.1234/Example?', '10.1234/example?'),
    ('doi:10.1234/Ä%23', '10.1234/Ä%23'),
    ('https://dx.doi.org/10.1234/%C3%84', '10.1234/Ä'),
    ('https://doi.org/10.1234/%C3%A4', '10.1234/ä'),
])
def test_exact_doi_suffix_preserved(value, expected):
    assert normalize_doi(value) == expected
