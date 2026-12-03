"""EPUB references must not alias a different retained ZIP member."""
from io import BytesIO
from zipfile import ZipFile
from xml.sax.saxutils import quoteattr

import pytest

from carr_library.extract.epub_ordered import (
    EpubError, _Budget, _navigation_link, _package, _resource, _xml,
)


@pytest.mark.parametrize('href', [
    'chapter.xhtml?', 'chapter.xhtml#', 'chapter.xhtml/.',
    'chapter.xhtml/%2E', 'chapter.xhtml/unused/..',
    'chapter.xhtml/unused/%2e%2E', 'text//chapter.xhtml',
    'text//../chapter.xhtml',
])
def test_primary_reference_does_not_alias_member(href):
    with pytest.raises(EpubError):
        _resource('OPS/book.opf', href)


@pytest.mark.parametrize('href,expected', [
    ('chapter.xhtml', 'OPS/chapter.xhtml'),
    ('./chapter.xhtml', 'OPS/chapter.xhtml'),
    ('text/../chapter.xhtml', 'OPS/chapter.xhtml'),
    ('../Текст%20č.xhtml', 'Текст č.xhtml'),
    ('chapter%23one.xhtml', 'OPS/chapter#one.xhtml'),
    ('chapter%2523.xhtml', 'OPS/chapter%23.xhtml'),
])
def test_valid_relative_resource_identity(href, expected):
    assert _resource('OPS/book.opf', href) == expected


@pytest.mark.parametrize('href', [
    'chapter.xhtml/.#start', 'chapter.xhtml/unused/..#start',
    'text//chapter.xhtml#start', 'chapter.xhtml?#start',
])
def test_navigation_does_not_alias_member(href):
    with pytest.raises(EpubError):
        _navigation_link('OPS/nav.xhtml', href)


@pytest.mark.parametrize('href,expected', [
    ('#розділ', ('OPS/nav.xhtml', 'розділ')),
    ('./chapter.xhtml#%C4%8D', ('OPS/chapter.xhtml', 'č')),
    ('text/../chapter%23one.xhtml#start', ('OPS/chapter#one.xhtml', 'start')),
])
def test_valid_navigation_preserves_file_and_anchor(href, expected):
    assert _navigation_link('OPS/nav.xhtml', href) == expected


def _epub(root='OPS/book.opf', chapter='chapter.xhtml'):
    data = BytesIO()
    with ZipFile(data, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr('META-INF/container.xml', f'''<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path={quoteattr(root)} media-type="application/oebps-package+xml"/></rootfiles></container>''')
        archive.writestr('OPS/book.opf', f'''<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Ґрунт a čítanie</dc:title></metadata><manifest><item id="c" href={quoteattr(chapter)} media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c"/><itemref idref="c" linear="no"/></spine></package>''')
        archive.writestr('OPS/chapter.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml"><body><p id="start">Перше видання.</p></body></html>')
    return data.getvalue()


@pytest.mark.parametrize('root,chapter', [
    ('OPS//book.opf', 'chapter.xhtml'),
    ('OPS/book.opf#', 'chapter.xhtml'),
    ('OPS/book.opf/unused/..', 'chapter.xhtml'),
    ('OPS/book.opf', 'chapter.xhtml?'),
    ('OPS/book.opf', 'chapter.xhtml/.'),
    ('OPS/book.opf', 'text//../chapter.xhtml'),
])
def test_real_zip_package_rejects_aliased_resource(root, chapter):
    data = _epub(root, chapter)
    with ZipFile(BytesIO(data)) as archive, pytest.raises(EpubError):
        _package(archive, _Budget(), set())


def test_real_zip_package_preserves_valid_occurrences():
    data = _epub('./OPS/book.opf', 'text/../chapter.xhtml')
    warnings, budget = set(), _Budget()
    with ZipFile(BytesIO(data)) as archive:
        package, _, order, hints, _ = _package(archive, budget, warnings)
        assert package == 'OPS/book.opf'
        assert order == [('c', 'OPS/chapter.xhtml', True), ('c', 'OPS/chapter.xhtml', False)]
        assert hints['titles'] == ['Ґрунт a čítanie']
        assert hints['verification'] == 'unverified'
        assert 'supplementary_spine_items_included' in warnings
        tree = _xml(archive, order[0][1], budget, chapter=True)
        assert ''.join(tree.itertext()) == 'Перше видання.'
