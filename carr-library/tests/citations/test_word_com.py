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


def test_actual_current_schema_copy_preserves_original_and_retained_source(research, tmp_path):
    retained = research.app.assets.resolve(research.source['asset']).read_bytes()
    bridge, app, source, original = prepare(research, tmp_path)
    target = tmp_path / 'copy.docx'
    copy = bridge.connect(target)
    assert copy.original == source and copy.original_sha256 == sha256(original).hexdigest()
    assert source.read_bytes() == target.read_bytes() == original
    assert app.opens == [target] and app.document.adopted == 1
    inspected = bridge.inspect(copy)
    assert inspected.citation_ids == ('citation-1', 'citation-2')
    assert inspected.quotation_verified is False and inspected.saved_to_disk is False
    assert research.app.assets.resolve(research.source['asset']).read_bytes() == retained
    assert b'Private notes' not in original
    assert 'Private notes' not in json.dumps(app.document.state)
    assert app.document.state['schema'] == SCHEMA and 'references' not in app.document.state


def test_copy_collision_unsaved_and_initial_cancel_have_no_open_or_overwrite(research, tmp_path):
    bridge, app, source, original = prepare(research, tmp_path)
    target = tmp_path / 'copy.docx'
    target.write_bytes(b'foreign file')
    with pytest.raises(FileExistsError):
        bridge.connect(target)
    assert target.read_bytes() == b'foreign file'
    app.document.saved = False
    with pytest.raises(ValueError, match='Save'):
        bridge.connect(tmp_path / 'unsaved.docx')
    app.document.saved = True
    with pytest.raises(InterruptedError):
        bridge.connect(tmp_path / 'cancelled.docx', cancelled=lambda: True)
    assert not app.opens and source.read_bytes() == original
    assert not (tmp_path / 'unsaved.docx').exists()
    assert not (tmp_path / 'cancelled.docx').exists()


