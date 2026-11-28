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


def test_uncertain_committed_host_action_blocks_replay_then_exact_inspection_recovers(research, tmp_path):
    bridge, app, source, original = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    actual_apply = app.document.apply
    def lost_ack(*args, **kwargs):
        actual_apply(*args, **kwargs)
        raise OSError('Controlled lost COM acknowledgement after actual state change')
    app.document.apply = lost_ack
    with pytest.raises(word.WordRecoveryRequired, match='Do not repeat'):
        bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True)
    assert bridge.recovery_required and len(app.document.applied) == 1
    with pytest.raises(word.WordRecoveryRequired, match='Inspect'):
        bridge.change(copy)
    assert len(app.document.applied) == 1
    inspected = bridge.inspect(copy)
    assert len(inspected.citation_ids) == 3 and not bridge.recovery_required
    assert source.read_bytes() == original and copy.path.read_bytes() == original


def test_partial_host_action_stays_blocked_without_automatic_undo_or_retry(research, tmp_path):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    def partial(*args, **kwargs):
        app.document.state['rendered']['entries'][0] = 'Partial native state'
        raise RuntimeError('Controlled partial host mutation')
    app.document.apply = partial
    with pytest.raises(word.WordRecoveryRequired):
        bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True)
    assert bridge.recovery_required
    with pytest.raises(word.WordRecoveryRequired, match='issued action'):
        bridge.inspect(copy)
    assert bridge.recovery_required and not app.document.applied


def test_late_cancellation_after_confirmed_host_write_is_completed_not_rollback(research, tmp_path):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    cancelled = []
    actual_apply = app.document.apply
    def completed(*args, **kwargs):
        actual_apply(*args, **kwargs)
        cancelled.append(True)
    app.document.apply = completed
    result = bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True,
                           cancelled=lambda: bool(cancelled))
    assert result.status == 'complete' and result.changed and not bridge.recovery_required
    assert len(app.document.applied) == 1


def test_explicit_inspect_accepts_exact_prior_snapshot_after_user_native_undo(research, tmp_path):
    bridge, app, _, _ = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    before = deepcopy(app.document.state)
    bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True)
    # Controlled Word boundary only: actual Office Undo is separately qualified.
    app.document.state = before
    assert bridge.inspect(copy).citation_ids == ('citation-1', 'citation-2')
    assert not bridge.recovery_required


def test_library_revocation_inside_apply_preserves_original_and_requires_inspection(research, tmp_path):
    bridge, app, source, original = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    actual_apply = app.document.apply
    def revoked(*args, **kwargs):
        research.app.archive_workspace(research.formatter.controller.workspace)
        return actual_apply(*args, **kwargs)
    app.document.apply = revoked
    with pytest.raises(word.WordRecoveryRequired):
        bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True)
    assert not app.document.applied and source.read_bytes() == original
    assert bridge.recovery_required


def test_advisory_progress_cannot_change_real_publication_outcome(research, tmp_path, monkeypatch):
    from carr_library import progress
    def unavailable(**kwargs):
        raise RuntimeError('Observer detached')
    monkeypatch.setattr(progress, 'current_progress', lambda: N(update=unavailable))
    bridge, app, source, original = prepare(research, tmp_path)
    copy = bridge.connect(tmp_path / 'copy.docx')
    result = bridge.change(copy, items=(CitationRequest(research.other.id),), insert=True)
    assert result.changed and len(app.document.applied) == 1 and source.read_bytes() == original


