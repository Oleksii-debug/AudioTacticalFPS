"""Byte-level limits for the held PDF parser streams."""
from array import array
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf.generic import NumberObject

from carr_library.ingest import file_pdf


@pytest.fixture
def bounded(monkeypatch):
    monkeypatch.setattr(file_pdf, 'MAX_READ_BYTES', 8)
    source = BytesIO(b'abcdefghij\nklm')
    return source, file_pdf._BoundedReader(source, lambda: False)


@pytest.mark.parametrize('kind', ['wide-array', 'wide-view', 'multidimensional'])
def test_readinto_rejects_oversized_byte_capacity(bounded, kind):
    source, reader = bounded
    buffers = {
        'wide-array': array('I', [0, 0, 0]),
        'wide-view': memoryview(array('I', [0, 0, 0])),
        'multidimensional': memoryview(bytearray(12)).cast('B', shape=(3, 4)),
    }
    with pytest.raises(ValueError, match='oversized'):
        reader.readinto(buffers[kind])
    assert source.tell() == 0


@pytest.mark.parametrize('kind', ['wide-array', 'wide-view', 'multidimensional', 'bytes'])
def test_readinto_accepts_exact_byte_capacity(bounded, kind):
    source, reader = bounded
    buffers = {
        'wide-array': array('I', [0, 0]),
        'wide-view': memoryview(array('I', [0, 0])),
        'multidimensional': memoryview(bytearray(8)).cast('B', shape=(2, 4)),
        'bytes': bytearray(8),
    }
    buffer = buffers[kind]
    assert reader.readinto(buffer) == 8
    assert memoryview(buffer).tobytes() == b'abcdefgh'
    assert source.tell() == 8


@pytest.mark.parametrize('size', [-1.0, Decimal('-1'), -1+0j, False, '1', -2, 9])
def test_readline_rejects_non_integral_or_out_of_range_request(bounded, size):
    source, reader = bounded
    with pytest.raises(ValueError, match='non-integral|oversized individual'):
        reader.readline(size)
    assert source.tell() == 0


class _IndexDefault:
    def __index__(self):
        return -1


@pytest.mark.parametrize('size', [-1, NumberObject(-1), _IndexDefault()])
def test_readline_accepts_integral_default(size, monkeypatch):
    monkeypatch.setattr(file_pdf, 'MAX_READ_BYTES', 8)
    source = BytesIO(b'abc\ndef')
    reader = file_pdf._BoundedReader(source, lambda: False)
    assert reader.readline(size) == b'abc\n'
    assert source.tell() == 4


def test_default_readline_remains_bounded(bounded):
    source, reader = bounded
    with pytest.raises(ValueError, match='oversized line'):
        reader.readline()
    assert source.tell() == 9


def test_readline_number_object_and_zero(bounded):
    source, reader = bounded
    assert reader.readline(NumberObject(0)) == b''
    assert reader.readline(NumberObject(2)) == b'ab'
    assert source.tell() == 2


def test_readinto_empty(bounded):
    source, reader = bounded
    assert reader.readinto(bytearray()) == 0
    assert source.tell() == 0


def test_actual_two_parser_compatibility(tmp_path):
    from pypdf import PdfReader, PdfWriter
    import pypdfium2 as pdfium

    path = tmp_path / 'Контрольний príklad.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=200)
    writer.add_blank_page(width=300, height=400)
    writer.write(path)
    original = path.read_bytes()
    with path.open('rb') as first, path.open('rb') as second:
        reader = PdfReader(file_pdf._BoundedReader(first, lambda: False))
        try:
            with pdfium.PdfDocument(file_pdf._BoundedReader(second, lambda: False)) as doc:
                assert len(reader.pages) == len(doc) == 2
                for i, size in enumerate([(100, 200), (300, 400)]):
                    page = doc[i]
                    try:
                        assert page.get_size() == size
                        assert tuple(reader.pages[i].mediabox[2:]) == size
                    finally:
                        page.close()
        finally:
            reader.close()
    assert path.read_bytes() == original
