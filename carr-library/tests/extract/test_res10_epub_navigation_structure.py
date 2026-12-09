"""Synthetic ZIP members exercise the existing EPUB navigation parser directly."""
from hashlib import sha256
from zipfile import ZipFile

import pytest
from carr_library.extract.epub_ordered import EpubError, _Budget, _navigation


CHAPTER = 'Ґанок і ľalia — джерело'
PATH = 'OPS/розділ.xhtml'
NAV = 'OPS/зміст.xhtml'
NCX = 'OPS/зміст.ncx'
LINK = 'розділ.xhtml#місце'
LI = f'<li><a href="{LINK}">Розділ ľ</a></li>'
POINT = f'<navPoint><navLabel><text>Розділ ľ</text></navLabel><content src="{LINK}"/></navPoint>'
PAGE = f'<pageTarget><navLabel><text>7</text></navLabel><content src="{LINK}"/></pageTarget>'


def parse_navigation(tmp_path, *, toc='', pages='', ncx=False, repeat=False):
    if ncx:
        name, media, props, ncx_id = NCX, 'application/x-dtbncx+xml', [], 'nav'
        xml = f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{toc}</navMap>'
        if pages:
            xml += f'<pageList>{pages}</pageList>'
        xml += '</ncx>'
    else:
        name, media, props, ncx_id = NAV, 'application/xhtml+xml', ['nav'], None
        xml = ('<html xmlns="http://www.w3.org/1999/xhtml" '
               'xmlns:epub="http://www.idpf.org/2007/ops"><body>'
               f'<nav epub:type="toc"><ol>{toc}</ol></nav>')
        if pages:
            xml += f'<nav epub:type="page-list" hidden=""><ol>{pages}</ol></nav>'
        xml += '</body></html>'
    target = tmp_path / 'книга ľ.epub'
    with ZipFile(target, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip')
        archive.writestr(name, xml)
        archive.writestr(PATH, f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{CHAPTER}</body></html>')
    digest = sha256(target.read_bytes()).digest()
    items = {'nav': (name, media, props), 'chapter': (PATH, 'application/xhtml+xml', [])}
    order = [('chapter', PATH, True)] * (2 if repeat else 1)
    parsed = {PATH: (CHAPTER, '', [], [], {'місце': 7})}
    warnings = set()
    budget = _Budget()
    with target.open('rb') as raw, ZipFile(raw) as archive:
        rows = _navigation(archive, items, ncx_id, order, parsed, _Budget(), warnings,
                           navigation_budget=budget)
    assert sha256(target.read_bytes()).digest() == digest
    return rows, warnings, budget


@pytest.mark.parametrize('bad', ['пропущено' + LI, LI + 'пропущено', LI + 'пропущено' + LI,
    f'<li><span>Частина</span><ol>пропущено{LI}</ol></li>',
    f'<li><span>Частина</span><ol>{LI}пропущено</ol></li>'])
def test_xhtml_rejects_unrepresented_list_text(tmp_path, bad):
    with pytest.raises(EpubError, match='contents list structure'):
        parse_navigation(tmp_path, toc=bad)


@pytest.mark.parametrize('bad', ['сторінка' + LI, LI + 'сторінка', LI + 'сторінка' + LI])
def test_page_list_rejects_unrepresented_list_text(tmp_path, bad):
    with pytest.raises(EpubError, match='contents list structure'):
        parse_navigation(tmp_path, toc=LI, pages=bad)


@pytest.mark.parametrize('tag', ['navPoint', 'pageTarget'])
@pytest.mark.parametrize('malformed', ['nested_label', 'nested_content', 'content_text'])
def test_ncx_rejects_noncanonical_label_or_target(tmp_path, tag, malformed):
    row = POINT if tag == 'navPoint' else PAGE
    if malformed == 'nested_label':
        row = row.replace('</text>', '<b>підміна</b></text>')
    elif malformed == 'nested_content':
        row = row.replace('/>', '><extra/></content>')
    else:
        row = row.replace('/>', '>підміна</content>')
    with pytest.raises(EpubError, match='NCX (label text|target)'):
        parse_navigation(tmp_path, toc=row if tag == 'navPoint' else POINT,
                         pages=row if tag == 'pageTarget' else '', ncx=True)


@pytest.mark.parametrize('ncx', [False, True])
def test_valid_unicode_navigation_and_page_hint(tmp_path, ncx):
    if ncx:
        rows, warnings, budget = parse_navigation(tmp_path, toc='\n' + POINT + '\n', pages=PAGE, ncx=True)
    else:
        rows, warnings, budget = parse_navigation(tmp_path, toc='\n  ' + LI + '\n',
            pages=f'\n<li><a href="{LINK}">7</a></li>\n')
    assert rows == ([dict(title='Розділ ľ', ordinal=1, offset=7, depth=0)],
                    [dict(title='7', ordinal=1, offset=7, depth=0)])
    assert 'page_list_labels_unverified' in warnings
    assert budget.navigation_count == 2


@pytest.mark.parametrize('ncx', [False, True])
def test_repeated_spine_does_not_invent_unique_target(tmp_path, ncx):
    rows, warnings, _ = parse_navigation(tmp_path, toc=POINT if ncx else LI, ncx=ncx, repeat=True)
    assert rows == ([], [])
    assert 'embedded_contents_ambiguous_spine' in warnings


def test_nested_xhtml_group_and_whitespace(tmp_path):
    rows, _, _ = parse_navigation(tmp_path, toc=f'\n<li><span>Частина</span><ol>\n {LI}\n</ol></li>\n')
    assert rows[0] == [dict(title='Частина', ordinal=None, offset=None, depth=0, heading_only=True),
                       dict(title='Розділ ľ', ordinal=1, offset=7, depth=1)]


def test_ncx_content_whitespace_is_harmless(tmp_path):
    rows, _, _ = parse_navigation(tmp_path, toc=POINT.replace('/>', '>\n  </content>'), ncx=True)
    assert rows[0][0]['offset'] == 7


@pytest.mark.parametrize('toc,pages', [
    (POINT + '<wrapper>' + POINT + '</wrapper>', ''),
    (POINT, PAGE + '<wrapper>' + PAGE + '</wrapper>'),
    (POINT + PAGE, ''),
    (POINT, PAGE + POINT),
    (POINT.replace('</navLabel>', POINT + '</navLabel>'), ''),
    (POINT, PAGE.replace('</pageTarget>', PAGE + '</pageTarget>')),
])
def test_ncx_rejects_misplaced_descriptors(tmp_path, toc, pages):
    with pytest.raises(EpubError, match='descriptors are misplaced'):
        parse_navigation(tmp_path, toc=toc, pages=pages, ncx=True)


@pytest.mark.parametrize('toc,pages', [
    ('текст' + POINT, ''), (POINT + 'текст', ''),
    (POINT, 'текст' + PAGE), (POINT, PAGE + 'текст'),
    (POINT.replace('<navLabel>', 'текст<navLabel>'), ''),
    (POINT.replace('</text>', '</text>текст'), ''),
    (POINT, PAGE.replace('</navLabel>', '</navLabel>текст')),
])
def test_ncx_rejects_unrepresented_structural_text(tmp_path, toc, pages):
    with pytest.raises(EpubError, match='unrepresented text'):
        parse_navigation(tmp_path, toc=toc, pages=pages, ncx=True)


def test_ncx_valid_nested_points_preserve_exact_offsets(tmp_path):
    rows, _, budget = parse_navigation(
        tmp_path, toc=POINT.replace('</navPoint>', '\n' + POINT + '\n</navPoint>'),
        pages=PAGE, ncx=True)
    assert rows[0] == [dict(title='Розділ ľ', ordinal=1, offset=7, depth=0),
                       dict(title='Розділ ľ', ordinal=1, offset=7, depth=1)]
    assert rows[1] == [dict(title='7', ordinal=1, offset=7, depth=0)]
    assert budget.navigation_count == 3


def test_ncx_valid_nav_map_label_is_not_a_descriptor(tmp_path):
    rows, _, budget = parse_navigation(
        tmp_path, toc='\n<navLabel><text>Зміст</text></navLabel>\n' + POINT + '\n',
        pages=PAGE, ncx=True)
    assert rows[0] == [dict(title='Розділ ľ', ordinal=1, offset=7, depth=0)]
    assert rows[1] == [dict(title='7', ordinal=1, offset=7, depth=0)]
    assert budget.navigation_count == 2
