"""No hidden package reading occurrences or ambiguous flat descriptors."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest
from carr_library.extract.epub_ordered import EpubError, _Budget, _package

OCF = 'urn:oasis:names:tc:opendocument:xmlns:container'
OPF = 'http://www.idpf.org/2007/opf'
ROOT = '<rootfile full-path="OPS/книга.opf" media-type="application/oebps-package+xml"/>'
ITEM = '<item id="one" href="розділ-ľ.xhtml" media-type="application/xhtml+xml"/>'
REF = '<itemref idref="one"/>'


def probe(roots=ROOT, manifest=ITEM, spine=REF, container_extra='', package_extra=''):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('META-INF/container.xml', f'<container xmlns="{OCF}"><rootfiles>{roots}</rootfiles>{container_extra}</container>')
        archive.writestr('OPS/книга.opf', f'<package xmlns="{OPF}" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Ґанок ľ</dc:title></metadata><manifest>{manifest}</manifest><spine>{spine}</spine>{package_extra}</package>')
        archive.writestr('OPS/розділ-ľ.xhtml', 'Ґанок ľ')
    source = stream.getvalue()
    try:
        with ZipFile(BytesIO(source)) as archive:
            return _package(archive, _Budget(), set())
    finally:
        assert sha256(stream.getvalue()).digest() == sha256(source).digest()


@pytest.mark.parametrize('kwargs', [
    {'roots': ROOT + '<wrapper>' + ROOT + '</wrapper>'},
    {'roots': ROOT + '<unexpected/>'},
    {'roots': 'lost' + ROOT},
    {'roots': ROOT + 'lost'},
    {'roots': ROOT.replace('/>', '>lost</rootfile>')},
    {'container_extra': '<wrapper>' + ROOT + '</wrapper>'},
    {'container_extra': '<wrapper><rootfiles/></wrapper>'},
    {'manifest': 'lost' + ITEM},
    {'manifest': ITEM + 'lost'},
    {'manifest': ITEM.replace('/>', '>lost</item>')},
    {'manifest': ITEM.replace('/>', '><item id="two" href="other.xhtml"/></item>')},
    {'package_extra': '<wrapper>' + ITEM + '</wrapper>'},
    {'package_extra': '<wrapper><manifest/></wrapper>'},
    {'spine': 'lost' + REF},
    {'spine': REF + 'lost'},
    {'spine': REF.replace('/>', '>lost</itemref>')},
    {'spine': REF.replace('/>', '>' + REF + '</itemref>')},
    {'package_extra': '<wrapper>' + REF + '</wrapper>'},
    {'package_extra': '<wrapper><spine/></wrapper>'},
])
def test_ambiguous_descriptor_rejected(kwargs):
    with pytest.raises(EpubError, match='structure'):
        probe(**kwargs)


def test_unicode_and_repeated_spine_preserved():
    package, items, order, hints, ncx = probe(roots='\n' + ROOT + '\n', manifest='\n' + ITEM + '\n', spine=REF + '\n' + REF)
    assert package == 'OPS/книга.opf'
    assert items['one'][0] == 'OPS/розділ-ľ.xhtml'
    assert order == [('one', 'OPS/розділ-ľ.xhtml', True)] * 2
    assert hints['titles'] == ['Ґанок ľ']
    assert ncx is None


def test_foreign_namespace_metadata_and_supplementary_spine_preserved():
    _, _, order, _, _ = probe(spine=REF.replace('/>', ' linear="no"/>'), package_extra='<ext:manifest xmlns:ext="urn:synthetic"><ext:item>metadata</ext:item></ext:manifest>')
    assert order == [('one', 'OPS/розділ-ľ.xhtml', False)]


def test_direct_multiple_rootfiles_existing_error_preserved():
    with pytest.raises(EpubError, match='renditions'):
        probe(roots=ROOT + ROOT)
