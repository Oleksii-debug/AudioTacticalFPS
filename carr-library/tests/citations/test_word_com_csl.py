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


@pytest.mark.parametrize('style', ['apa', 'chicago-note'])
def test_actual_csl_insert_edit_refresh_keep_current_interchange_and_stable_occurrences(research, tmp_path, style):
    bridge, app, source, original = prepare(research, tmp_path, style=style)
    copy = bridge.connect(tmp_path / 'copy.docx')
    inserted = bridge.change(copy, items=(CitationRequest(research.other.id, '12',
                              locator_reviewed=True),), insert=True)
    new_id = inserted.citation_ids[-1]
    assert inserted.citation_ids[0] == 'citation-1' and new_id != 'citation-1'
    edited = bridge.change(copy, occurrence_id=new_id,
        items=(CitationRequest(research.row.id, '14', locator_reviewed=True),))
    refreshed = bridge.change(copy)
    assert refreshed.citation_ids == edited.citation_ids == inserted.citation_ids
    state = app.document.state
    assert state['clusters'][-1]['items'][0]['locator'] == '14'
    assert 'locator_evidence' not in state['clusters'][-1]
    assert state['quotation_verified'] is state['visible_edits_verified'] is False
    assert len(app.document.applied) == 3
    assert any('😀' in row['text'] for row in state['document']['paragraphs'])
    assert source.read_bytes() == original and copy.path.read_bytes() == original
    if state['style']['kind'] == 'note':
        assert [row['note_index'] for row in state['clusters']] == [1, 2, 3]
    # It is the same schema and renderer accepted by the existing document code.
    word._validated(state, lambda: False)
    assert all(value.quotation_verified is False for value in (inserted, edited, refreshed))


