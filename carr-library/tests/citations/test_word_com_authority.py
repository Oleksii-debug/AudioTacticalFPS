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


def test_foreign_or_recreated_capability_and_other_active_document_are_refused(research, tmp_path):
    bridge, app, source, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    with pytest.raises(ValueError, match='capability'):
        bridge.inspect(replace(copy))
    app.document = ControlledDocument(source)
    with pytest.raises(ValueError, match='same connected Word'):
        bridge.change(copy)
    assert not app.document.applied


def test_new_window_with_same_path_and_metadata_is_not_the_connected_document(research, tmp_path):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    app.document = ControlledDocument(copy.path)
    app.document.managed = True
    with pytest.raises(ValueError, match='same connected Word'):
        bridge.change(copy)
    assert not app.document.applied


@pytest.mark.parametrize('items', [
    ({'id': 'arbitrary'},),
    (CitationRequest('foreign-reference'),),
    (CitationRequest('placeholder', '4', locator_reviewed=False),),
])
def test_unknown_or_unreviewed_locator_requests_never_write(research, tmp_path, items):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    if isinstance(items[0], CitationRequest) and items[0].reference_id == 'placeholder':
        items = (replace(items[0], reference_id=research.row.id),)
    with pytest.raises(ValueError):
        bridge.change(copy, items=items, insert=True)
    assert not app.document.applied


def test_rehashed_foreign_metadata_even_with_same_ids_never_gains_authority(research, tmp_path):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    app.document.state['document']['title'] = 'Foreign rehashed replacement'
    assert _read_citation_xml(_citation_xml(app.document.state).decode()) == app.document.state
    with pytest.raises(word.WordRecoveryRequired, match='issued action'):
        bridge.change(copy)
    assert not app.document.applied


def test_copied_or_foreign_preview_cannot_create_a_bridge(research, tmp_path):
    bridge, _, _, _ = prepare(research, tmp_path)
    foreign = BibliographyWorkbench(research.academic)
    foreign.preview()
    with pytest.raises(ValueError, match='current bibliography'):
        word.WordBridge(foreign, bridge.preview, connector=bridge.connector)
    with pytest.raises(ValueError, match='current bibliography'):
        word.WordBridge(research.formatter, replace(bridge.preview), connector=bridge.connector)


def test_saved_docx_must_match_current_issued_formatting_result(research, tmp_path):
    bridge, app, source, _ = prepare(research, tmp_path)
    other_preview = research.formatter.preview(style='ieee')
    other = word.WordBridge(research.formatter, other_preview, connector=bridge.connector)
    with pytest.raises(ValueError, match='current reviewed formatting'):
        other.connect(tmp_path / 'copy.docx')
    assert not app.opens and not (tmp_path / 'copy.docx').exists()

