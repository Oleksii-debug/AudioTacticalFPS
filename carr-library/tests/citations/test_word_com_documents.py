"""Real current library/CSL/files with an explicitly controlled Word boundary.

These cases qualify the protocol and ownership contracts, never installed Office.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace as N
from zipfile import ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.citations import word_com as word
from carr_library.citations.documents import (
    CitationParagraph, SCHEMA, _PART, _NAMESPACE, _MAX_METADATA, _read_citation_bytes,
    _citation_xml, _read_citation_xml, read_citation_docx, citation_document,
)
from carr_library.citations.word_com import CitationRequest
from carr_library.citations.bibliography_workbench import BibliographyWorkbench, records_for_style
from carr_library.ui.academic_library_dialog import AcademicController


from ._word_com_fixture import (
    ControlledDocument, ControlledApplication, research, prepare, replace_zip,
)


def test_word_renamed_utf16_part_retains_current_schema_and_canonical_checksum(research, tmp_path):
    _, _, _, original = prepare(research, tmp_path)
    saved = _read_citation_bytes(original)
    xml = _citation_xml(saved).decode().replace("encoding='UTF-8'", "encoding='UTF-16'")
    encoded = xml.encode('utf-16')
    assert _read_citation_bytes(replace_zip(original, rename=True, xml=encoded)) == saved
    assert _read_citation_xml(xml) == saved
    with pytest.raises(ValueError, match='unique'):
        _read_citation_bytes(replace_zip(original, duplicate=True))
    with pytest.raises(ValueError, match='ambiguous'):
        _read_citation_bytes(replace_zip(original, addition=(_PART.upper(), encoded)))


@pytest.mark.parametrize('addition', [
    ('word/vbaProject.bin', b'active'),
    ('word/embeddings/object.bin', b'embedded'),
    ('word/header91.xml', b'<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:instrText>DDEAUTO</w:instrText></w:hdr>'),
    ('word/_rels/external.xml.rels', b'<Relationships><Relationship TargetMode="External" Target="https://example.invalid/x"/></Relationships>'),
])
def test_active_or_external_docx_content_refused_before_word_open(research, tmp_path, addition):
    _, _, _, original = prepare(research, tmp_path)
    with pytest.raises(ValueError, match='active|external'):
        word._safe_package(replace_zip(original, addition=addition))


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-16'])
def test_declared_entities_never_enter_native_metadata_codec(encoding):
    xml = ('<?xml version="1.0" encoding="' + encoding + '"?>'
        '<!DOCTYPE citations [<!ENTITY private SYSTEM "file:///not-read">]>'
        '<citations xmlns="' + _NAMESPACE + '" schema="1" sha256="' + '0' * 64 + '">&private;</citations>')
    from carr_library.citations.documents import _read_citation_xml_bytes
    from defusedxml.common import DTDForbidden
    with pytest.raises(DTDForbidden):
        _read_citation_xml_bytes(xml.encode(encoding))


def test_snapshot_checksum_and_xml_byte_budget_are_strict(research, tmp_path):
    _, _, _, original = prepare(research, tmp_path)
    saved = _read_citation_bytes(original)
    xml = _citation_xml(saved).decode()
    assert _read_citation_xml(xml) == saved
    with pytest.raises(ValueError, match='integrity'):
        _read_citation_xml(xml.replace('Original body', 'Tampered body'))
    with pytest.raises(ValueError, match='budget'):
        _read_citation_xml('x' * (_MAX_METADATA + 1))


@pytest.mark.parametrize('path', ['NUL.docx', r'C:\source.docx:stream', r'\\server\source.docx'])
def test_device_stream_and_network_paths_refused_before_any_probe(path):
    with pytest.raises(ValueError, match='local'):
        word._path(path)


def test_offsets_and_current_writer_bookmarks_use_the_exact_existing_contract(research, tmp_path):
    assert word._units('A😀Б') == 4 and word._plain('<i>A😀Б</i>') == 'A😀Б'
    _, _, _, original = prepare(research, tmp_path)
    saved = _read_citation_bytes(original)
    name = word._original_bookmark(saved, 'citation-1')
    with ZipFile(BytesIO(original)) as archive:
        assert name.encode() in archive.read('word/document.xml')
    assert name == word._bookmark('citation-1')


