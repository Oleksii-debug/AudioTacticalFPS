"""Pinned catalogue and worker report contracts, using existing UI doubles."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_ocr_model_manager import data, manager, select, drain


@pytest.mark.parametrize('change', ['duplicate', 'profile', 'missing', 'new', 'size', 'path', 'blob', 'revision', 'label'])
def test_refresh_retains_reviewed_catalogue_on_identity_drift(manager, data, change):
    select(manager, 'eng', 'ukr')
    original = data.rows['fast']
    row = SimpleNamespace(**vars(original[0]))
    if change == 'duplicate':
        rows = original + (original[0],)
    elif change == 'missing':
        rows = original[1:]
    elif change == 'new':
        row.identifier = 'unreviewed'
        rows = original + (row,)
    else:
        field, value = {'profile': ('profile', 'best'), 'size': ('size', 1),
                        'path': ('relative_path', 'other.traineddata'), 'blob': ('blob_sha1', 'd'*40),
                        'revision': ('revision', 'e'*40), 'label': ('label', 'Other')}[change]
        setattr(row, field, value)
        rows = (row,) + original[1:]
    before = (dict(manager._all['fast']), list(manager.entries.items),
              set(manager.entries.checked), manager.summary.value, data.store.available.call_count)
    manager.catalogue = lambda profile, query='': rows
    manager.refresh()
    assert (manager._all['fast'], manager.entries.items, manager.entries.checked,
            manager.summary.value, data.store.available.call_count) == before
    assert manager._selected['fast'] == {'eng', 'ukr'}
    assert 'catalogue changed' in manager.status.value
    data.store.install.assert_not_called()


def test_failed_profile_change_clears_previous_details_and_keeps_selections(manager, data):
    select(manager, 'eng', 'ukr')
    manager.catalogue = Mock(side_effect=RuntimeError('catalogue unavailable'))
    manager.profile.SetSelection(1)
    manager.profile_changed()
    assert manager._profile == 'best'
    assert not manager.entries.items
    assert '0 models selected' in manager.summary.value
    assert 'No model matches' in manager.details.value
    assert manager._selected['fast'] == {'eng', 'ukr'}
    assert 'catalogue unavailable' in manager.status.value
    manager.catalogue = data.catalogue
    manager.refresh()
    manager.profile.SetSelection(0)
    manager.profile_changed()
    assert manager.entries.checked == {0, 1}


@pytest.mark.parametrize('changes,valid', [
    ({}, True),
    ({'already_present': ()}, True),
    ({'already_present': ('eng', 'ukr'), 'bytes': 0}, True),
    ({'bytes': 3072}, True),
    ({'installed': ('eng', 'eng', 'ukr')}, False),
    ({'installed': ('ukr', 'eng')}, False),
    ({'installed': ['eng', 'ukr']}, False),
    ({'already_present': ('eng', 'eng')}, False),
    ({'already_present': ('ukr', 'eng')}, False),
    ({'already_present': ['eng']}, False),
    ({'already_present': ('unknown',)}, False),
    ({'bytes': 3073}, False),
    ({'bytes': -1}, False),
    ({'bytes': True}, False),
    ({'profile': 'best'}, False),
    ({'revision': 'b'*40}, False),
])
def test_worker_report_identity_and_accounting(manager, data, tmp_path, changes, valid):
    select(manager, 'eng', 'ukr')
    manager.source.SetValue(str(tmp_path))
    report = dict(installed=('eng', 'ukr'), already_present=('eng',), bytes=2048,
                  profile='fast', revision='a'*40)
    report.update(changes)
    data.store.install.side_effect = None
    data.store.install.return_value = SimpleNamespace(**report)
    data.installed['fast'].update(('eng', 'ukr'))
    manager.install_selected()
    manager.executor.run()
    drain(manager)
    assert not manager.pending
    assert all(control.enabled for control in manager.mutable)
    assert (manager.result is not None) is valid
    assert manager.progress.value == (1000 if valid else 0)
    assert ('verified and available' in manager.status.value) is valid


def test_progress_dispatch_failure_does_not_abort_copy_and_next_update_recovers(manager, tmp_path):
    select(manager, 'ukr')
    manager.source.SetValue(str(tmp_path))
    manager.install_selected()
    manager.call_after = Mock(side_effect=RuntimeError('dispatcher unavailable'))
    manager._queue_progress(manager._job, 'ukr', 1, 4)
    assert manager.pending and not manager._progress_scheduled
    manager.call_after = manager.callbacks.append
    manager._queue_progress(manager._job, 'ukr', 3, 4)
    drain(manager)
    assert manager.progress.value == 750
    manager.executor.run()
    drain(manager)
    assert manager.result is not None and manager.progress.value == 1000
