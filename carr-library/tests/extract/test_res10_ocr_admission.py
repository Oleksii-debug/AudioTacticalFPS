"""Admission regression tests: real PDF bytes, native parser entry boundary."""
from hashlib import sha256

import pytest
from pypdf import PdfWriter
import pypdfium2 as pdfium

from carr_library.extract import page_ocr


@pytest.mark.parametrize('field,value', [
    ('dpi', 300.0), ('dpi', 300.5), ('dpi', '300'),
    ('timeout', True), ('timeout', 30.0), ('timeout', 2.5),
    ('timeout', '30'), ('max_pixels', True), ('max_pixels', 100.0),
    ('max_pixels', 100.5), ('max_pixels', '100'),
])
def test_reject_noninteger_resource_settings(field, value):
    with pytest.raises(ValueError, match='invalid resource limit'):
        page_ocr.Config(**{field: value})


@pytest.mark.parametrize('values', [
    {'dpi': 72, 'timeout': 1, 'max_pixels': 1},
    {'dpi': 400, 'timeout': 120, 'max_pixels': 20_000_000},
    {'dpi': 300, 'timeout': 30, 'max_pixels': 500_000},
])
def test_exact_integer_limits_remain_valid(values):
    config = page_ocr.Config(**values)
    assert all(page_ocr.config_dict(config)[key] == value for key, value in values.items())


@pytest.mark.parametrize('index', [False, True, 0, -1, 1.0, '1'])
def test_invalid_index_rejected_before_source_open(tmp_path, index):
    with pytest.raises(ValueError, match='invalid physical index'):
        page_ocr.extract_page(tmp_path / 'відсутній.pdf', index)


def _pdf(path, pages=1, encrypted=False):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt('synthetic-password')
    with path.open('wb') as out:
        writer.write(out)
    return path


@pytest.mark.parametrize('pages,encrypted,index,message', [
    (1, True, 1, 'encrypted or oversized PDF'),
    (0, False, 1, 'encrypted or oversized PDF'),
    (1001, False, 1, 'encrypted or oversized PDF'),
    (1, False, 2, 'invalid physical index'),
])
def test_refuse_pdf_before_second_parser(tmp_path, monkeypatch, pages, encrypted, index, message):
    path = _pdf(tmp_path / 'джерело.pdf', pages=pages, encrypted=encrypted)
    original = sha256(path.read_bytes()).hexdigest()
    def forbidden(*args, **kwargs):
        pytest.fail('unsupported PDF reached native parser')
    monkeypatch.setattr(pdfium, 'PdfDocument', forbidden)
    with pytest.raises(ValueError, match=message):
        page_ocr.extract_page(path, index)
    assert sha256(path.read_bytes()).hexdigest() == original


def test_valid_pdf_passes_exact_bytes_and_index(tmp_path, monkeypatch):
    path = _pdf(tmp_path / 'нове видання.pdf', pages=2)
    digest = sha256(path.read_bytes()).hexdigest()
    def inspect(reader, doc, physical_index, config, asset_digest, *, deadline):
        assert len(reader.pages) == len(doc) == 2
        assert physical_index == 2 and asset_digest == digest
        return 'sentinel'
    monkeypatch.setattr(page_ocr, '_extract_page_document', inspect)
    assert page_ocr.extract_page(path, 2) == 'sentinel'
    assert sha256(path.read_bytes()).hexdigest() == digest
