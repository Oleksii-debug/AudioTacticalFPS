"""Exercise exact EPUB extractor from real synthetic containers, not a catalog import."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest
from carr_library.extract.epub_ordered import EpubError, extract_epub


CONTAINER = ('<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
             '<rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/>'
             '</rootfiles></container>')
CHAPTER = 'OPS/розділ.xhtml'
NAV = 'розділ.xhtml#місце'


def make_book(index=0, *, revision=1, ncx=False, repeat=False, malformed='', encrypted=False):
    marker = f'Ґанок, ľalia, e\u0301 — {index}/{revision}'
    chapter = ('<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Розділ</title></head>'
               f'<body><p>{marker}</p><h2 id="місце">Друга частина</h2>'
               '<p>Точний текст <em>після</em> заголовка.</p>'
               '<p><img src="image.png" alt="Опис ľ"/></p><script>hidden script</script></body></html>')
    if ncx:
        name, kind, props, spine = 'toc.ncx', 'application/x-dtbncx+xml', '', ' toc="nav"'
        point = f'<navPoint><navLabel><text>Друга частина</text></navLabel><content src="{NAV}"/></navPoint>'
        if malformed == 'label':
            point = point.replace('</text>', '<b>інше</b></text>')
        if malformed == 'target':
            point = point.replace('/>', '>інше</content>')
        navigation = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>' + point + '</navMap></ncx>')
    else:
        name, kind, props, spine = 'toc.xhtml', 'application/xhtml+xml', ' properties="nav"', ''
        li = f'<li><a href="{NAV}">Друга частина</a></li>'
        if malformed == 'before':
            li = 'пропущено' + li
        if malformed == 'after':
            li += 'пропущено'
        navigation = ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
                      f'<body><nav epub:type="toc"><ol>{li}</ol></nav></body></html>')
    version = '2.0' if ncx else '3.0'
    order = '<itemref idref="chapter"/>' * (2 if repeat else 1)
    package = (f'<package xmlns="http://www.idpf.org/2007/opf" version="{version}">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Книга ľ</dc:title>'
               '<dc:creator>Автор</dc:creator><dc:language>uk</dc:language></metadata><manifest>'
               '<item id="chapter" href="розділ.xhtml" media-type="application/xhtml+xml"/>'
               f'<item id="nav" href="{name}" media-type="{kind}"{props}/></manifest>'
               f'<spine{spine}>{order}</spine></package>')
    buffer = BytesIO()
    with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
        archive.writestr('META-INF/container.xml', CONTAINER)
        archive.writestr('OPS/book.opf', package)
        archive.writestr(CHAPTER, chapter)
        archive.writestr('OPS/' + name, navigation)
        if encrypted:
            archive.writestr('META-INF/encryption.xml',
                '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                'xmlns:e="http://www.w3.org/2001/04/xmlenc#"><e:EncryptedData>'
                '<e:EncryptionMethod Algorithm="urn:test"/><e:CipherData>'
                '<e:CipherReference URI="OPS/розділ.xhtml"/></e:CipherData></e:EncryptedData></encryption>')
    return buffer.getvalue(), marker


def verify_book(data, marker, *, repeat=False):
    result = extract_epub(data)
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert result['metadata_hints']['verification'] == 'unverified'
    assert result['metadata_hints']['titles'] == ['Книга ľ']
    assert 'source_quotations_unverified' in result['warnings']
    assert len(result['records']) == (2 if repeat else 1)
    for ordinal, row in enumerate(result['records'], 1):
        assert row['raw_text'] == marker + '\nДруга частина\nТочний текст після заголовка.'
        assert row['text_sha256'] == sha256(row['raw_text'].encode('utf-8')).hexdigest()
        assert row['logical_locator']['spine_index'] == ordinal
        assert row['logical_locator']['href'] == CHAPTER
        assert row['physical_index'] is None and row['printed_label'] is None
        assert row['printed_label_verified'] is False
        assert row['alternatives'] == [{'kind': 'image_alt', 'image_index': 1, 'text': 'Опис ľ'}]
        assert row['headings'] == [{'title': 'Друга частина', 'offset': len(marker) + 1, 'level': 2}]
    if repeat:
        assert result['toc'] == []
        assert 'embedded_contents_ambiguous_spine' in result['warnings']
    else:
        assert result['toc'] == [{'title': 'Друга частина', 'ordinal': 1, 'offset': len(marker) + 1, 'depth': 0}]
    return result


@pytest.mark.parametrize('ncx', [False, True])
@pytest.mark.parametrize('repeat', [False, True])
def test_real_epub_extraction_and_source_geometry(tmp_path, ncx, repeat):
    path = tmp_path / 'книга ľ.epub'
    data, marker = make_book(ncx=ncx, repeat=repeat)
    path.write_bytes(data)
    first = verify_book(path.read_bytes(), marker, repeat=repeat)
    assert first == verify_book(path.read_bytes(), marker, repeat=repeat)
    assert path.read_bytes() == data


@pytest.mark.parametrize('ncx,malformed', [(False, 'before'), (False, 'after'), (True, 'label'), (True, 'target')])
def test_full_extractor_rejects_partial_navigation(ncx, malformed):
    data, _ = make_book(ncx=ncx, malformed=malformed)
    with pytest.raises(EpubError):
        extract_epub(data)


@pytest.mark.parametrize('ncx', [False, True])
def test_full_extractor_rejects_encrypted_spine_and_truncated_archive(ncx):
    data, _ = make_book(ncx=ncx, encrypted=True)
    with pytest.raises(EpubError, match='Encrypted EPUB content'):
        extract_epub(data)
    with pytest.raises(ValueError):
        extract_epub(data[:-40])


def test_revision_identity_is_not_collapsed():
    first, a = make_book(23, revision=1)
    second, b = make_book(23, revision=2)
    x, y = verify_book(first, a), verify_book(second, b)
    assert x['provenance']['asset_sha256'] != y['provenance']['asset_sha256']
    assert x['records'][0]['text_sha256'] != y['records'][0]['text_sha256']
    assert x == verify_book(first, a)


def replace_chapter(data, old, new):
    buffer = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(buffer, 'w') as destination:
        for info in source.infolist():
            value = source.read(info)
            if info.filename == CHAPTER:
                value = value.decode('utf-8')
                assert value.count(old) == 1
                value = value.replace(old, new).encode('utf-8')
            destination.writestr(info, value)
    return buffer.getvalue()


@pytest.mark.parametrize('tag', ['hr', 'wbr'])
@pytest.mark.parametrize('inside', ['підміна', '<span>підміна</span>'])
def test_void_breaks_reject_unexpected_chapter_content(tag, inside):
    data, _ = make_book()
    data = replace_chapter(data, 'Точний текст', f'Точний<{tag}>{inside}</{tag}> текст')
    with pytest.raises(EpubError, match='void content contains unexpected text'):
        extract_epub(data)


@pytest.mark.parametrize('break_tag', ['<wbr/>', '<wbr> </wbr>'])
def test_word_break_does_not_inject_whitespace(break_tag):
    data, marker = make_book()
    data = replace_chapter(data, 'Точний текст', f'Точ{break_tag}ний текст')
    verify_book(data, marker)


@pytest.mark.parametrize('break_tag', ['<hr/>', '<hr> </hr>'])
def test_thematic_break_retains_line_boundary(break_tag):
    data, marker = make_book()
    data = replace_chapter(data, 'Точний текст ', f'Точний текст{break_tag}')
    result = extract_epub(data)
    assert result['records'][0]['raw_text'] == marker + '\nДруга частина\nТочний текст\nпісля заголовка.'
    assert result['toc'][0]['offset'] == len(marker) + 1
