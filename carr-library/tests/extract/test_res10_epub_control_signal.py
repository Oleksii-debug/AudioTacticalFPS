"""Preserve control signals without disclosing ordinary archive/parser errors."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZIP_STORED

import pytest
from carr_library.extract import epub_ordered as epub


SCRIPTS = (
    'Ґанок і українська книжка', 'Ľúbezný príbeh čitateľa',
    'English archival evidence', 'Zażółć gęślą jaźń',
    'Příliš žluťoučký kůň', 'Français : œuvre et élève',
    'Deutsch: Größe und Straße', 'Ελληνικό κείμενο',
    'العربية نص الكتاب', 'עברית טקסט ספר',
    '日本語の文章', '中文文献資料',
    '한국어 문서', 'हिन्दी पुस्तक', 'ไทย หนังสือ', 'e\u0301 et a\u0308',
)


def book(text, *, revision=1, ncx=False, repeat=False, encoded=False, reverse=False):
    from urllib.parse import quote
    member = 'розділ ľ.xhtml'
    anchor = 'місцеľ'
    target = member + '#' + anchor
    if encoded:
        target = quote(member, safe='') + '#' + quote(anchor, safe='')
    manifest_path = quote(member, safe='') if encoded else member
    marker = f'{text} / revision {revision}'
    chapter = ('<html xmlns="http://www.w3.org/1999/xhtml"><body>'
               f'<p>{marker}</p><h2 id="{anchor}">Section</h2>'
               '<p>Exact <em>source</em> phrase.</p></body></html>')
    if ncx:
        nav_path, nav_media, nav_props, toc_attr = 'toc.ncx', 'application/x-dtbncx+xml', '', ' toc="nav"'
        navigation = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>'
                      f'<navPoint><navLabel><text>Section</text></navLabel><content src="{target}"/>'
                      '</navPoint></navMap></ncx>')
    else:
        nav_path, nav_media, nav_props, toc_attr = 'toc.xhtml', 'application/xhtml+xml', ' properties="nav"', ''
        navigation = ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
                      f'<body><nav epub:type="toc"><ol><li><a href="{target}">Section</a></li></ol></nav></body></html>')
    package = (f'<package xmlns="http://www.idpf.org/2007/opf" version="{"2.0" if ncx else "3.0"}">'
               f'<manifest><item id="chapter" href="{manifest_path}" media-type="application/xhtml+xml"/>'
               f'<item id="nav" href="{nav_path}" media-type="{nav_media}"{nav_props}/></manifest>'
               f'<spine{toc_attr}>' + '<itemref idref="chapter"/>' * (2 if repeat else 1) + '</spine></package>')
    container = ('<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/>'
                 '</rootfiles></container>')
    entries = [('META-INF/container.xml', container), ('OPS/book.opf', package),
               ('OPS/' + member, chapter), ('OPS/' + nav_path, navigation)]
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as archive:
        archive.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
        for name, value in (reversed(entries) if reverse else entries):
            archive.writestr(name, value)
    return buffer.getvalue(), marker


@pytest.mark.parametrize('boundary', ['validate_office', '_package', '_encryption', '_chapter', '_navigation', '_xml'])
@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
@pytest.mark.parametrize('ncx', [False, True])
def test_control_signal_preserves_identity(monkeypatch, boundary, signal, ncx):
    original, _ = book(SCRIPTS[0], ncx=ncx)
    failure = signal('synthetic stop')
    calls = []
    def stop(*args, **kwargs):
        calls.append(True)
        raise failure
    monkeypatch.setattr(epub, boundary, stop)
    with pytest.raises(signal) as error:
        epub.extract_epub(original)
    assert error.value is failure and calls == [True]


@pytest.mark.parametrize('boundary', ['validate_office', '_package', '_encryption', '_chapter', '_navigation', '_xml'])
@pytest.mark.parametrize('signal', [OSError, RuntimeError])
@pytest.mark.parametrize('ncx', [False, True])
def test_ordinary_failure_remains_sanitized(monkeypatch, boundary, signal, ncx):
    original, _ = book(SCRIPTS[0], ncx=ncx)
    def fail(*args, **kwargs):
        raise signal('private synthetic path')
    monkeypatch.setattr(epub, boundary, fail)
    with pytest.raises(ValueError, match='^EPUB archive or XML is invalid or unsupported\\.$') as error:
        epub.extract_epub(original)
    assert 'private synthetic path' not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize('text', SCRIPTS)
@pytest.mark.parametrize('revision', [1, 2])
@pytest.mark.parametrize('ncx', [False, True])
@pytest.mark.parametrize('encoded', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('repeat', [False, True])
def test_unicode_epub_geometry_and_original_identity(tmp_path, text, revision, ncx, encoded, reverse, repeat):
    data, marker = book(text, revision=revision, ncx=ncx, encoded=encoded, reverse=reverse, repeat=repeat)
    path = tmp_path / 'Бібліотека ľ' / 'Книга ґ.epub'
    path.parent.mkdir()
    path.write_bytes(data)
    expected = marker + '\nSection\nExact source phrase.'
    result = epub.extract_epub(path.read_bytes())
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(data).hexdigest()
    assert len(result['records']) == (2 if repeat else 1)
    for ordinal, row in enumerate(result['records'], 1):
        assert row['raw_text'] == expected
        assert row['text_sha256'] == sha256(expected.encode('utf-8')).hexdigest()
        assert row['logical_locator']['spine_index'] == ordinal
        assert row['logical_locator']['href'] == 'OPS/розділ ľ.xhtml'
        assert row['physical_index'] is None and row['printed_label'] is None
        assert row['printed_label_verified'] is False
        assert row['headings'] == [dict(title='Section', offset=len(marker) + 1, level=2)]
    if repeat:
        assert result['toc'] == []
        assert 'embedded_contents_ambiguous_spine' in result['warnings']
    else:
        assert result['toc'] == [dict(title='Section', ordinal=1, offset=len(marker) + 1, depth=0)]
    assert path.read_bytes() == data


@pytest.mark.parametrize('text', SCRIPTS)
@pytest.mark.parametrize('ncx', [False, True])
@pytest.mark.parametrize('encoded', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('damage', ['missing', 'duplicate', 'hidden', 'conflicting'])
def test_invalid_navigation_anchor_never_selects_another_occurrence(text, ncx, encoded, reverse, damage):
    data, _ = book(text, ncx=ncx, encoded=encoded, reverse=reverse)
    replacements = {
        'missing': 'id="інше"',
        'duplicate': 'id="місцеľ"',
        'hidden': 'id="місцеľ" hidden=""',
        'conflicting': 'id="місцеľ" xml:id="інше"',
    }
    buffer = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(buffer, 'w') as changed:
        for info in original.infolist():
            value = original.read(info)
            if info.filename == 'OPS/розділ ľ.xhtml':
                chapter = value.decode('utf-8')
                if damage == 'duplicate':
                    chapter = chapter.replace('<p>Exact', '<p id="місцеľ">Exact')
                else:
                    chapter = chapter.replace('id="місцеľ"', replacements[damage])
                value = chapter.encode('utf-8')
            changed.writestr(info, value)
    with pytest.raises(epub.EpubError, match='navigation anchor is missing or ambiguous'):
        epub.extract_epub(buffer.getvalue())
