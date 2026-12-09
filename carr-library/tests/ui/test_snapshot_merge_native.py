"""Actual Windows native controls and complete local restore; synthetic inputs.

Paths are prepared by the fixture. The real buttons, checkbox, default-negative
confirmation and member selector receive owned native keyboard events. This is
not physical keyboard, NVDA or an installation qualification.
"""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
from time import monotonic

import pytest


def native():
    assert sys.platform == 'win32', 'Actual Windows native wx is required.'
    import wx
    return wx, wx.GetApp() or wx.App(False)


def frame_for(wx, app, language, library=None):
    frame = wx.Frame(None, title='Synthetic snapshot collection qualification', size=(840, 680))
    frame.ui_language = language
    frame.library = library
    frame._closing = False
    app.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    wx.YieldIfNeeded()
    return frame


def press(wx, dialog, key):
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    foreground = user32.GetForegroundWindow()
    assert int(foreground or 0) == int(dialog.GetHandle()), 'Native input requires this exact foreground dialog.'
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
    import os
    assert pid.value == os.getpid(), 'Native input requires this owned process.'
    simulator = wx.UIActionSimulator()
    assert simulator.KeyDown(key)
    assert simulator.KeyUp(key)


def modal(wx, parent):
    return next((window for window in wx.GetTopLevelWindows()
                 if isinstance(window, wx.Dialog) and window.IsModal()
                 and window.GetParent() is parent), None)


def driven(wx, parent, operation, step, timeout=70):
    errors, finished = [], False
    deadline = monotonic() + timeout
    timer = wx.Timer(parent)
    def tick(event):
        try:
            assert monotonic() < deadline, 'Native collection journey exceeded its deadline.'
            step()
        except BaseException as error:
            errors.append(error)
            timer.Stop()
            # Failure cleanup only; no manufactured result is accepted.
            for window in reversed(wx.GetTopLevelWindows()):
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
    parent.Bind(wx.EVT_TIMER, tick, timer)
    timer.Start(120)
    try:
        value = operation()
    finally:
        timer.Stop()
        parent.Unbind(wx.EVT_TIMER, handler=tick, source=timer)
        wx.YieldIfNeeded()
    if errors:
        raise errors[0]
    return value


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_default_negative_confirmation_and_escape(language):
    wx, app = native()
    from carr_library.ui.snapshot_merge import confirm_collection, _UK
    frame = frame_for(wx, app, language)
    seen = []
    try:
        def step():
            dialog = modal(wx, frame)
            if dialog is None or seen:
                return
            negative = dialog.FindWindowById(wx.ID_CANCEL)
            positive = dialog.FindWindowById(wx.ID_YES)
            assert negative.HasFocus()
            assert positive.GetLabel() == (_UK['Keep both and create collection'] if language == 'uk'
                                           else 'Keep both and create collection')
            assert dialog.GetEscapeId() == wx.ID_CANCEL
            seen.append(True)
            press(wx, dialog, wx.WXK_RETURN)
        assert driven(wx, frame, lambda: confirm_collection(frame, 'Synthetic explicit conflict'), step) is False
        assert seen == [True]
        print(json.dumps(dict(language=language, default_negative=True, owned_native_return=True, nvda='NOT_RUN')))
    finally:
        frame.Destroy()
        wx.YieldIfNeeded()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_explicit_keep_both_activation(language):
    wx, app = native()
    from carr_library.ui.snapshot_merge import confirm_collection
    frame = frame_for(wx, app, language)
    seen = []
    try:
        def step():
            dialog = modal(wx, frame)
            if dialog is None or seen:
                return
            assert dialog.FindWindowById(wx.ID_CANCEL).HasFocus()
            positive = dialog.FindWindowById(wx.ID_YES)
            positive.SetFocus()
            assert positive.HasFocus()
            seen.append(True)
            press(wx, dialog, wx.WXK_SPACE)
        assert driven(wx, frame, lambda: confirm_collection(frame, 'Keep both exact histories'), step) is True
        assert seen == [True]
        print(json.dumps(dict(language=language, explicit_keep_both=True, owned_native_space=True, nvda='NOT_RUN')))
    finally:
        frame.Destroy()
        wx.YieldIfNeeded()


def histories(tmp_path):
    from tests.sync.test_snapshot_collection import make_histories
    return make_histories(tmp_path)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_persisted_member_selector_opens_both_original_identities(tmp_path, language):
    wx, app = native()
    from carr_library.application import LibraryApp
    from carr_library.sync.collection import open_collection
    from carr_library.ui.snapshot_merge import select_collection_member, _UK
    service, values, first, second, workspace, *_ = histories(tmp_path)
    destination = tmp_path / 'Persisted collection'
    service.merge_snapshots(service.preview_merge(values), destination, keep_both=True)
    # Detach both source roots before selecting from the persisted result.
    first.root.rename(tmp_path / 'detached-first')
    second.root.rename(tmp_path / 'detached-second')
    collection = open_collection(destination)
    frame = frame_for(wx, app, language)
    phase = ['choose']
    try:
        def step():
            dialog = modal(wx, frame)
            if dialog is None:
                return
            selected = next(child for child in dialog.GetChildren() if isinstance(child, wx.ListBox))
            button = dialog.FindWindowById(wx.ID_OK)
            if phase[0] == 'choose':
                assert selected.GetName() == (_UK['Complete snapshot histories'] if language == 'uk'
                                               else 'Complete snapshot histories')
                assert selected.GetSelection() == wx.NOT_FOUND and not button.IsEnabled()
                selected.SetFocus()
                press(wx, dialog, wx.WXK_DOWN)
                press(wx, dialog, wx.WXK_DOWN)
                phase[0] = 'open'
            elif phase[0] == 'open':
                assert selected.GetSelection() == 1 and button.IsEnabled()
                button.SetFocus()
                press(wx, dialog, wx.WXK_SPACE)
                phase[0] = 'done'
        chosen = driven(wx, frame, lambda: select_collection_member(frame, destination), step)
        assert phase[0] == 'done' and chosen == collection.members[1].root
        assert LibraryApp(chosen).search(workspace, 'RIGHTONLY')
        assert LibraryApp(collection.members[0].root).search(workspace, 'LEFTONLY')
        print(json.dumps(dict(language=language, persisted_selection=True, source_roots_detached=True,
                              original_workspace=workspace, real_library_open=True, nvda='NOT_RUN')))
    finally:
        frame.Destroy()
        wx.YieldIfNeeded()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_whole_merge_dialog_runs_actual_restore_and_requires_conflict_choice(tmp_path, language):
    wx, app = native()
    from carr_library.application import LibraryApp
    from carr_library.sync.collection import open_collection
    from carr_library.ui.snapshot_merge import SnapshotMergeDialog
    service, values, first, second, workspace, topic, *_ = histories(tmp_path)
    frame = frame_for(wx, app, language, first)
    class PlainPasswords:
        def password(self, parent, **kwargs):
            assert not kwargs.get('required')
            return True, None
    view = SnapshotMergeDialog(frame, service=service, dialogs=PlainPasswords())
    view.first_folder.ChangeValue(str(values[0].folder))
    view.first_token.ChangeValue(values[0].token)
    view.second_folder.ChangeValue(str(values[1].folder))
    view.second_token.ChangeValue(values[1].token)
    destination = tmp_path / 'Native merged collection'
    view.destination.ChangeValue(str(destination))
    state = {'phase': 'verify'}
    try:
        def step():
            if state['phase'] == 'verify':
                assert not view.merge_button.IsEnabled()
                view.verify_button.SetFocus()
                press(wx, view.window, wx.WXK_SPACE)
                state['phase'] = 'wait-preview'
            elif state['phase'] == 'wait-preview' and not view.controller.running:
                assert view.controller.review is not None, view.status.GetValue()
                assert view.controller.review.conflicts[0].database_content_differs
                assert not view.keep.GetValue() and not view.merge_button.IsEnabled()
                view.keep.SetFocus()
                press(wx, view.window, wx.WXK_SPACE)
                state['phase'] = 'create'
            elif state['phase'] == 'create':
                assert view.keep.GetValue() and view.merge_button.IsEnabled()
                view.merge_button.SetFocus()
                press(wx, view.window, wx.WXK_SPACE)
                state['phase'] = 'confirm'
            elif state['phase'] == 'confirm':
                dialog = modal(wx, view.window)
                if dialog is not None:
                    assert dialog.FindWindowById(wx.ID_CANCEL).HasFocus()
                    dialog.FindWindowById(wx.ID_YES).SetFocus()
                    press(wx, dialog, wx.WXK_SPACE)
                    state['phase'] = 'wait-result'
            elif state['phase'] == 'wait-result' and not view.controller.running:
                assert view.controller.result is not None, view.status.GetValue()
                state['receipt'] = dict(view.controller.result)
                assert view.open_button.IsEnabled()
                view.close_button.SetFocus()
                press(wx, view.window, wx.WXK_SPACE)
                state['phase'] = 'done'
        driven(wx, frame, view.show_modal, step, timeout=90)
        assert state['phase'] == 'done' and state['receipt']['verified']
        for original, member in zip((first, second), open_collection(destination).members):
            assert LibraryApp(member.root).evidence(workspace, topic) == original.evidence(workspace, topic)
        assert frame.library is first
        print(json.dumps(dict(language=language, actual_preview=True, explicit_keep_both=True,
                              actual_restored_members=2, exact_evidence=True, source_paths='synthetic fixture',
                              physical_keyboard='NOT_RUN', nvda='NOT_RUN')))
    finally:
        frame.Destroy()
        wx.YieldIfNeeded()
