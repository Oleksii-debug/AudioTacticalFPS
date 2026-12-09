"""Canonical pure Stop remains responsive through actual merged backup reads."""
from threading import Event

import pytest

from carr_library import backup_merge as merge
from carr_library.application import LibraryApp
from tests.storage.test_backup_merge import forks, args, apply, preview, tree_bytes
from tests.ui.test_backup_merge_dialog import wx, frame_for, choose_inputs
from carr_library.ui import backup_merge_dialog as ui


@pytest.mark.parametrize('explicit_stop', [False, True])
def test_content_queries_stay_separate_across_actual_backup_calls(forks, monkeypatch, explicit_stop):
    observed, forwarded, stopped = [], [], Event()
    before = [tree_bytes(path) for path in forks['folders']]
    def observe():
        observed.append(True)
        return False
    for name in ('create_backup', 'verify_backup', 'restore_backup'):
        original = getattr(merge.backup, name)
        def checked(*values, _original=original, **options):
            pure = options['content_cancelled']
            previous = len(observed)
            assert pure() is False
            assert len(observed) == previous
            forwarded.append(_original.__name__)
            return _original(*values, **options)
        monkeypatch.setattr(merge.backup, name, checked)
    options = dict(cancelled=observe)
    if explicit_stop:
        options['content_cancelled'] = stopped.is_set
    review = merge.preview_merge(*args(forks), **options)
    receipt = apply(forks, review, **options)
    assert observed and forwarded.count('restore_backup') == 5
    assert forwarded.count('create_backup') == forwarded.count('verify_backup') == 1
    assert receipt['verified'] and receipt['execution_resumed'] is False
    restored = LibraryApp(forks['destination'])
    assert restored.evidence(forks['workspace'], forks['topic'])[0].note == 'second note Ω'
    assert [tree_bytes(path) for path in forks['folders']] == before


@pytest.mark.parametrize('explicit_stop', [False, True])
def test_pure_stop_is_forwarded_to_private_input_verification(forks, monkeypatch, explicit_stop):
    stopped, observed = Event(), []
    before = [tree_bytes(path) for path in forks['folders']]
    original = merge.backup.restore_backup
    def observe():
        observed.append(True)
        return False
    def restore(*values, **options):
        pure = options['content_cancelled']
        assert pure() is False
        previous = len(observed)
        stopped.set()
        assert pure() is True
        assert len(observed) == previous
        return original(*values, **options)
    monkeypatch.setattr(merge.backup, 'restore_backup', restore)
    options = (dict(cancelled=observe, content_cancelled=stopped.is_set) if explicit_stop
               else dict(cancelled=stopped.is_set))
    with pytest.raises(InterruptedError):
        merge.preview_merge(*args(forks), **options)
    assert stopped.is_set() and not forks['destination'].exists()
    assert [tree_bytes(path) for path in forks['folders']] == before


def test_native_action_forwards_its_owned_pure_query_to_both_operations(forks, wx, monkeypatch):
    frame = frame_for(forks, 'en', monkeypatch)
    choose_inputs(frame, forks, monkeypatch)
    queries = []
    for name in ('preview_merge', 'merge_backups'):
        original = getattr(ui, name)
        def checked(*values, _original=original, **options):
            pure = options['content_cancelled']
            assert pure is options['cancelled'] and pure() is False
            queries.append(pure)
            return _original(*values, **options)
        monkeypatch.setattr(ui, name, checked)
    def select(dialog):
        dialog.choice.SetSelection(2)
        dialog.choice.callbacks[wx.EVT_CHOICE](None)
        dialog.merge.callbacks[wx.EVT_BUTTON](None)
        return dialog.modal_result
    wx.inspect = select
    ui.show_merge_backups(frame)
    _, operation, done = frame.jobs[0]
    done(operation())
    _, operation, done = frame.jobs[1]
    receipt = operation()
    done(receipt)
    assert len(queries) == 2 and receipt['verified']
    frame.cancel_event.set()
    assert all(query() is True for query in queries)
