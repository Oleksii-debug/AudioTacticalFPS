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

