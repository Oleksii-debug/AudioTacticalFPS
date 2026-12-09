"""Only a simple, unambiguous local font-obfuscation declaration is accepted."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest
from carr_library.extract.epub_ordered import EpubError, _Budget, _encryption

IDPF = 'http://www.idpf.org/2008/embedding'
ADOBE = 'http://ns.adobe.com/pdf/enc#RC'
FONT = 'OPS/шрифт-ľ.otf'
CHAPTER = 'OPS/розділ.xhtml'
METHOD = f'<EncryptionMethod Algorithm="{IDPF}"/>'
REFERENCE = f'<CipherReference URI="{FONT}"/>'
DATA = f'<CipherData>{REFERENCE}</CipherData>'
ENTRY = f'<EncryptedData>{METHOD}{DATA}</EncryptedData>'


def probe(body):
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as archive:
        archive.writestr(FONT, b'not rendered: synthetic font bytes')
        archive.writestr(CHAPTER, 'Ґанок і ľalia')
        if body is not None:
            archive.writestr('META-INF/encryption.xml',
                '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                'xmlns:e="http://www.w3.org/2001/04/xmlenc#">'
                + body + '</encryption>')
    original = buffer.getvalue()
    warnings = set()
    try:
        with ZipFile(BytesIO(original)) as archive:
            _encryption(archive, 'OPS/package.opf',
                {'font': (FONT, 'font/otf', []), 'chapter': (CHAPTER, 'application/xhtml+xml', [])},
                [('chapter', CHAPTER, True)], _Budget(), warnings)
    finally:
        assert sha256(buffer.getvalue()).digest() == sha256(original).digest()
    return warnings


def enc(body):
    # Fixtures use the XML Encryption namespace for all unprefixed descriptors.
    return body.replace('<EncryptedData', '<e:EncryptedData').replace('</EncryptedData', '</e:EncryptedData').replace('<EncryptionMethod', '<e:EncryptionMethod').replace('</EncryptionMethod', '</e:EncryptionMethod').replace('<CipherData', '<e:CipherData').replace('</CipherData', '</e:CipherData').replace('<CipherReference', '<e:CipherReference').replace('</CipherReference', '</e:CipherReference')


@pytest.mark.parametrize('body', [
    'unrepresented' + ENTRY,
    ENTRY + 'unrepresented',
    ENTRY.replace(DATA, f'<CipherData>{REFERENCE}<e:CipherValue>AAAA</e:CipherValue></CipherData>'),
    ENTRY.replace(DATA, f'<CipherData>{REFERENCE}<e:Other/></CipherData>'),
    ENTRY.replace(REFERENCE, f'<CipherReference URI="{FONT}"><e:Transforms/></CipherReference>'),
    ENTRY.replace(METHOD, f'<EncryptionMethod Algorithm="{IDPF}"><e:Other/></EncryptionMethod>'),
    ENTRY.replace(METHOD, METHOD + '<e:EncryptedData/>'),
    ENTRY.replace(METHOD, METHOD + 'unrepresented'),
    ENTRY.replace(REFERENCE, REFERENCE + 'unrepresented'),
    ENTRY.replace(REFERENCE, f'<CipherReference URI="{FONT}">unrepresented</CipherReference>'),
    ENTRY.replace(METHOD + DATA, DATA + METHOD),
])
def test_ambiguous_encryption_rejected(body):
    with pytest.raises(EpubError, match='encryption declaration is unsupported'):
        probe(enc(body))


@pytest.mark.parametrize('algorithm', [IDPF, ADOBE])
def test_simple_local_font_obfuscation(algorithm):
    assert probe(enc('\n ' + ENTRY.replace(IDPF, algorithm) + '\n ')) == {'obfuscated_fonts_not_rendered'}


def test_no_encryption():
    assert probe(None) == set()


@pytest.mark.parametrize('body, message', [
    (ENTRY.replace(FONT, CHAPTER), 'Encrypted EPUB content'),
    (ENTRY.replace(IDPF, 'urn:unsupported'), 'Only unused obfuscated'),
    (ENTRY + ENTRY, 'Only unused obfuscated'),
])
def test_existing_rejections_preserved(body, message):
    with pytest.raises(EpubError, match=message):
        probe(enc(body))
