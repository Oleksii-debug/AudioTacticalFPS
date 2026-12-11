"""Complement the received export-owner regression with copy/commit behavior.

The existing fixture uses actual retained files and the normal exporter with a
synthetic protocol child. No real ASR or native wx/NVDA acceptance is implied.
"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from carr_library import transcription_exports
from tests.ui.test_transcription_dialog import (
    export_view, prepared_environment, real_protocol_child,
)


def replace_review(h, change):
    h.view.report('Successor review stays visible.')
    if change == 'completion':
        h.view.summary['completion_sha256'] = 'f' * 64
    elif change == 'output-metadata':
        h.view.summary['outputs'][0]['bytes'] += 1
    elif change == 'same-bytes-new-review':
        h.view.summary = deepcopy(h.view.summary)
    elif change == 'service':
        h.view.service = SimpleNamespace(library_root=h.view.root)
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', [
    'completion', 'output-metadata', 'same-bytes-new-review', 'service',
])
def test_copy_checkpoint_cancellation_keeps_the_successor_status(export_view, monkeypatch, change):
    h = export_view
    def copy(*args, cancelled, **kwargs):
        assert not cancelled()
        replace_review(h, change)
        assert cancelled()
        raise InterruptedError('The old export stopped before publication.')
    monkeypatch.setattr(transcription_exports, 'export_results', copy)
    h.view.export()
    h.finish()
    assert h.view.status.GetValue() == 'Successor review stays visible.'
    assert not h.view.session.busy and not h.destination.exists()
    assert not list(h.parent.glob('.transcription-export-*'))


@pytest.mark.parametrize('stale', [False, True])
def test_native_folder_error_only_updates_its_current_review(export_view, stale):
    h = export_view
    def fail():
        if stale:
            h.view.new()
            h.view.report('Successor review stays visible.')
        raise OSError('Native folder selection failed.')
    h.hooks['folder'] = fail
    h.view.export()
    assert not h.view.frame.calls
    assert h.visits.count('folder-destroy') == 1
    assert getattr(h.view, '_export_request', None) is None
    if stale:
        assert h.view.status.GetValue() == 'Successor review stays visible.'
    else:
        assert 'A local file could not be accessed:' in h.view.status.GetValue()


def test_late_directory_sync_warning_cannot_overwrite_a_successor_review(export_view, monkeypatch):
    h = export_view
    original = transcription_exports.export_results
    def copy(*args, **kwargs):
        result = original(*args, **kwargs)
        assert result['status'] == 'complete'
        replace_review(h, 'same-bytes-new-review')
        # Exercise only warning delivery after a committed real export.
        raise transcription_exports.PublishedExportError(h.destination)
    monkeypatch.setattr(transcription_exports, 'export_results', copy)
    h.view.export()
    h.finish()
    assert h.destination.is_dir()
    assert h.view.status.GetValue() == 'Successor review stays visible.'
    assert not h.view.session.busy


def test_current_failure_is_visible_and_a_new_explicit_export_can_retry(export_view, monkeypatch):
    h = export_view
    original, calls = transcription_exports.export_results, []
    def copy(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise ValueError('The reviewed transcription changed. Verify the current outputs first.')
        return original(*args, **kwargs)
    monkeypatch.setattr(transcription_exports, 'export_results', copy)
    h.view.export()
    h.finish()
    assert 'Verify the current outputs first.' in h.view.status.GetValue()
    assert not h.view.session.busy and not h.destination.exists()
    assert getattr(h.view, '_export_request', None) is None
    h.view.session.cancel.set()
    h.view.export()
    h.finish()
    assert len(calls) == 2 and h.destination.is_dir()
    assert 'Exported 4 verified files' in h.view.status.GetValue()


def test_stop_after_publication_keeps_success_and_cleanup_notice(export_view, monkeypatch):
    h = export_view
    original = transcription_exports.export_results
    def copy(*args, **kwargs):
        result = original(*args, **kwargs)
        assert result['status'] == 'complete'
        h.view.session.cancel.set()
        result['cleanup_warning'] = 'Owned cleanup needs review.'
        return result
    monkeypatch.setattr(transcription_exports, 'export_results', copy)
    h.view.export()
    h.finish()
    assert h.destination.is_dir()
    assert 'Exported 4 verified files' in h.view.status.GetValue()
    assert h.view.status.GetValue().endswith('Owned cleanup needs review.')
