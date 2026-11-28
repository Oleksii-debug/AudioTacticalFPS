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


@pytest.mark.parametrize('change', ['bytes', 'equal-bytes-inode', 'host-window'])
def test_actual_create_only_checkpoint_rechecks_original_bytes_identity_and_window(
        research, tmp_path, monkeypatch, change):
    bridge, app, source, original = prepare(research, tmp_path)
    actual_writer = word.write_binary_export
    def changed(*args, **kwargs):
        if change == 'bytes':
            source.write_bytes(b'new external source bytes')
        elif change == 'equal-bytes-inode':
            replacement = tmp_path / 'replacement.docx'
            replacement.write_bytes(original)
            replacement.replace(source)
        else:
            app.document.window += 1
        return actual_writer(*args, **kwargs)
    monkeypatch.setattr(word, 'write_binary_export', changed)
    with pytest.raises(ValueError, match='original Word document changed'):
        bridge.connect(tmp_path / 'copy.docx')
    assert not (tmp_path / 'copy.docx').exists() and not app.opens


@pytest.mark.parametrize('reason', ['selection', 'reference', 'workspace', 'document', 'window'])
def test_stale_source_selection_scope_or_host_prevents_mutation(research, tmp_path, reason):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    if reason == 'selection':
        app.document.selection_supported = False
    elif reason == 'reference':
        app.document.before_paragraphs = lambda: research.academic.update(research.row, {'title': 'Changed'})
    elif reason == 'workspace':
        app.document.before_paragraphs = lambda: research.app.archive_workspace(research.formatter.controller.workspace)
    elif reason == 'window':
        app.document.before_paragraphs = lambda: setattr(app.document, 'window', app.document.window + 1)
    else:
        app.document.before_paragraphs = lambda: setattr(app.document, 'generation', app.document.generation + 1)
    with pytest.raises(ValueError):
        bridge.change(copy, items=(CitationRequest(research.row.id),), insert=True)
    assert not app.document.applied


def test_changed_linked_source_revokes_saved_locator_review_and_does_not_rebind(research, tmp_path):
    bridge, app, source, original = prepare(research, tmp_path, locator=True)
    copy = bridge.connect(tmp_path / 'copy.docx')
    bridge.change(copy, occurrence_id=copy.original_citation_ids[0],
        items=(CitationRequest(research.row.id, '8', locator_reviewed=True),))
    before_actions = len(app.document.applied)
    new_source = research.app.add_text(research.formatter.controller.workspace, 'Another source', 'Other original bytes.')
    research.academic.update(research.row, {'edition_id': new_source['edition']})
    with pytest.raises(ValueError, match='references changed'):
        bridge.change(copy)
    assert len(app.document.applied) == before_actions and source.read_bytes() == original
    assert app.document.state['clusters'][0]['items'][0]['locator'] == '8'


