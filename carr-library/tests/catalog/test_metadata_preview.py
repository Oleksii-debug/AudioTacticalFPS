from dataclasses import FrozenInstanceError
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from docx import Document

from carr_library.catalog.metadata_preview import MetadataUnavailable, preview_metadata

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def snapshot(data, mime):
    return SimpleNamespace(data=data, mime=mime, size=len(data), digest=sha256(data).hexdigest())


def pdf(metadata=None, encrypted=False):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    if metadata:
        writer.add_metadata(metadata)
    if encrypted:
        writer.encrypt("synthetic password")
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def docx(title, author, language):
    document = Document()
    document.core_properties.title = title
    document.core_properties.author = author
    document.core_properties.language = language
    document.add_paragraph("Synthetic fixture")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_same_title_different_authors_and_sources():
    a = snapshot(pdf({"/Title": "Дослідження", "/Author": "Автор А"}), PDF)
    b = snapshot(pdf({"/Title": "Дослідження", "/Author": "Autor B"}), PDF)
    p, q = preview_metadata(a), preview_metadata(b)
    assert p.title == q.title == "Дослідження"
    assert (p.author, q.author) == ("Автор А", "Autor B")
    assert p.asset_sha256 == a.digest and q.asset_sha256 == b.digest
    assert p.asset_sha256 != q.asset_sha256
    assert p.language is q.language is None
    assert p.verification == q.verification == "unverified"
    with pytest.raises(FrozenInstanceError):
        p.verification = "verified"


def test_missing_metadata_is_not_inferred():
    result = preview_metadata(snapshot(pdf(), PDF))
    assert result.title is result.author is result.language is None
    assert result.verification == "unverified"


def test_docx_unicode_hints_and_original_bytes():
    asset = snapshot(docx("Výskum", "Автор", "uk-UA"), DOCX)
    before = asset.data
    result = preview_metadata(asset)
    assert (result.title, result.author, result.language) == ("Výskum", "Автор", "uk-UA")
    assert result.origin == "docx_core_properties"
    assert result.asset_sha256 == asset.digest and asset.data == before
    assert result.verification == "unverified"


@pytest.mark.parametrize("title", ["   ", "a\nb", "x" * 4097])
def test_unsafe_or_empty_hint_is_unknown(title):
    result = preview_metadata(snapshot(pdf({"/Title": title}), PDF))
    assert result.title is None


@pytest.mark.parametrize("mime,data", [(PDF, b"damaged PDF"), (DOCX, b"damaged ZIP"), (PDF, pdf(encrypted=True)), ("text/plain", b"text")], ids=[None, None, "encrypted-pdf", None])
def test_reject_unsupported_damaged_encrypted(mime, data):
    with pytest.raises(MetadataUnavailable):
        preview_metadata(snapshot(data, mime))


@pytest.mark.parametrize("field,value", [("digest", "0" * 64), ("size", 1), ("data", bytearray(b"x"))])
def test_snapshot_integrity(field, value):
    asset = snapshot(pdf(), PDF)
    setattr(asset, field, value)
    with pytest.raises(MetadataUnavailable, match="invalid asset snapshot"):
        preview_metadata(asset)


def _with_extra_part(data, name, payload):
    from zipfile import ZipFile, ZIP_DEFLATED

    stream = BytesIO(data)
    with ZipFile(stream, 'a', compression=ZIP_DEFLATED) as archive:
        archive.writestr(name, payload)
    return stream.getvalue()


@pytest.mark.parametrize('name', ['docProps/core.xml', 'DOCPROPS/CORE.XML',
                                 '../unreferenced.xml', 'xl/workbook.xml'])
def test_docx_preview_requires_unambiguous_admitted_container(name, monkeypatch):
    from zipfile import ZipFile
    from carr_library.catalog.office_archive import validate_office
    import docx as parser

    original = docx('Ґанок', 'Žan', 'uk')
    with ZipFile(BytesIO(original)) as archive:
        core = archive.read('docProps/core.xml')
    if name == 'docProps/core.xml':
        with pytest.warns(UserWarning, match='Duplicate name'):
            data = _with_extra_part(original, name, core)
    else:
        data = _with_extra_part(original, name, core)
    asset = snapshot(data, DOCX)
    with pytest.raises(ValueError):
        validate_office(data, '.docx')
    calls = []
    actual = parser.Document
    def observed(*args, **kwargs):
        calls.append(True)
        return actual(*args, **kwargs)
    monkeypatch.setattr(parser, 'Document', observed)
    with pytest.raises(MetadataUnavailable, match='embedded metadata could not be read'):
        preview_metadata(asset)
    assert not calls
    assert asset.data == data and asset.digest == sha256(data).hexdigest()


def test_docx_preview_enforces_expanded_member_limit(monkeypatch):
    import docx as parser
    from carr_library.catalog.office_archive import MAX_MEMBER, validate_office

    original = docx('Výskum', 'Автор', 'sk')
    data = _with_extra_part(original, 'unreferenced.bin', b'x' * (MAX_MEMBER + 1))
    assert len(data) < 128 * 1024
    with pytest.raises(ValueError, match='expansion limit'):
        validate_office(data, '.docx')
    asset = snapshot(data, DOCX)
    calls = []
    actual = parser.Document
    def observed(*args, **kwargs):
        calls.append(True)
        return actual(*args, **kwargs)
    monkeypatch.setattr(parser, 'Document', observed)
    with pytest.raises(MetadataUnavailable, match='embedded metadata could not be read'):
        preview_metadata(asset)
    assert not calls
    assert asset.data == data and asset.digest == sha256(data).hexdigest()


@pytest.mark.parametrize('flag', [1, 16])
def test_docx_preview_rejects_encrypted_or_unsupported_unreferenced_part(flag, monkeypatch):
    import struct
    import docx as parser
    from zipfile import ZipFile
    from carr_library.catalog.office_archive import validate_office

    name = 'unreferenced.bin'
    data = bytearray(_with_extra_part(docx('Title', 'Author', 'en'), name, b'synthetic'))
    with ZipFile(BytesIO(data)) as archive:
        offset = archive.getinfo(name).header_offset
        central = archive.start_dir
        for info in archive.infolist():
            if info.filename == name:
                break
            name_len, extra_len, comment_len = struct.unpack_from('<3H', data, central + 28)
            central += 46 + name_len + extra_len + comment_len
    for pos in (offset + 6, central + 8):
        flags, = struct.unpack_from('<H', data, pos)
        struct.pack_into('<H', data, pos, flags | flag)
    data = bytes(data)
    with pytest.raises(ValueError, match='encrypted|unsupported'):
        validate_office(data, '.docx')
    asset = snapshot(data, DOCX)
    calls = []
    actual = parser.Document
    def observed(*args, **kwargs):
        calls.append(True)
        return actual(*args, **kwargs)
    monkeypatch.setattr(parser, 'Document', observed)
    with pytest.raises(MetadataUnavailable, match='embedded metadata could not be read'):
        preview_metadata(asset)
    assert not calls
    assert asset.data == data and asset.digest == sha256(data).hexdigest()


@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
def test_docx_preview_preserves_archive_control_signals(signal, monkeypatch):
    from carr_library.catalog import office_archive

    def stop(*args, **kwargs):
        raise signal('synthetic stop')
    monkeypatch.setattr(office_archive, 'validate_office', stop)
    asset = snapshot(docx('Title', 'Author', 'en'), DOCX)
    with pytest.raises(signal, match='synthetic stop'):
        preview_metadata(asset)
