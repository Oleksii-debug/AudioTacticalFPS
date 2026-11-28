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


def test_real_export_has_one_standard_datastore_identity_without_changing_payload(research, tmp_path):
    from defusedxml import ElementTree
    from uuid import UUID
    _, _, _, original = prepare(research, tmp_path)
    namespace = 'http://schemas.openxmlformats.org/officeDocument/2006/customXml'
    with ZipFile(BytesIO(original)) as archive:
        properties = ElementTree.fromstring(archive.read('customXml/carr-citations-props.xml'))
        assert properties.tag == '{%s}datastoreItem' % namespace
        UUID(properties.get('{%s}itemID' % namespace).strip('{}'))
        assert properties[0][0].get('{%s}uri' % namespace) == _NAMESPACE
        links = ElementTree.fromstring(archive.read('customXml/_rels/carr-citations.xml.rels'))
        assert len(links) == 1 and links[0].get('Type').endswith('/customXmlProps')
        assert links[0].get('Target') == 'carr-citations-props.xml'
    assert word._safe_package(original) == _read_citation_bytes(original)


@pytest.mark.parametrize('damage', ['missing', 'duplicate-identity', 'foreign-namespace', 'wrong-schema'])
def test_word_datastore_aliases_and_foreign_namespace_never_reach_open(research, tmp_path, damage):
    from lxml import etree
    _, _, _, original = prepare(research, tmp_path)
    namespace = 'http://schemas.openxmlformats.org/officeDocument/2006/customXml'
    with ZipFile(BytesIO(original)) as archive:
        parts = {info.filename: archive.read(info) for info in archive.infolist()}
    own = etree.fromstring(parts['customXml/carr-citations-props.xml'])
    if damage == 'missing':
        del parts['customXml/_rels/carr-citations.xml.rels']
    elif damage == 'wrong-schema':
        own[0][0].set('{%s}uri' % namespace, 'urn:foreign')
        parts['customXml/carr-citations-props.xml'] = etree.tostring(own)
    else:
        foreign_name = next(name for name in parts if name.startswith('customXml/')
                            and name.count('/') == 1 and name.endswith('.xml')
                            and name != 'customXml/carr-citations-props.xml'
                            and etree.fromstring(parts[name]).tag == '{%s}datastoreItem' % namespace)
        foreign = etree.fromstring(parts[foreign_name])
        if damage == 'duplicate-identity':
            foreign.set('{%s}itemID' % namespace, own.get('{%s}itemID' % namespace))
        else:
            # Default python-docx bibliography custom XML has a real separate
            # datastore part; it cannot masquerade as our citation metadata.
            foreign[0][0].set('{%s}uri' % namespace, _NAMESPACE)
        parts[foreign_name] = etree.tostring(foreign)
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        for name, raw in parts.items():
            archive.writestr(name, raw)
    with pytest.raises(ValueError, match='datastore'):
        word._safe_package(output.getvalue())


def test_current_held_reader_refuses_over_budget_hardlinks_and_initial_cancel(tmp_path, monkeypatch):
    selected = tmp_path / 'selected.docx'
    selected.write_bytes(b'A' * 65)
    monkeypatch.setattr(word, '_MAX_DOCUMENT', 64)
    with pytest.raises(ValueError, match='byte budget'):
        word._read(selected, lambda: False)
    with pytest.raises(InterruptedError):
        word._read(selected, lambda: True)
    selected.write_bytes(b'exact local data')
    import os
    os.link(selected, tmp_path / 'alias.docx')
    with pytest.raises((ValueError, RuntimeError)):
        word._read(selected, lambda: False)
