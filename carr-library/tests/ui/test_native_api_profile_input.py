"""Portable admission for the real Windows profile probe's keyboard batches."""
import ctypes
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui import native_dialog_text


_spec = importlib.util.spec_from_file_location('native_api_profile_probe',
    Path(__file__).with_name('probe_native_api_profile_restore.py'))
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def test_alt_i_submits_both_releases_in_the_same_native_batch():
    send = Mock(side_effect=lambda events: len(events))
    assert probe._send_key_chord(send, 0x49, alt=True)
    send.assert_called_once_with([(0x12, 0), (0x49, 0), (0x49, 2), (0x12, 2)])


@pytest.mark.parametrize('key,extended,expected', [
    (0x09, False, [(0x09, 0), (0x09, 2)]),
    (0x0D, False, [(0x0D, 0), (0x0D, 2)]),
    (0x1B, False, [(0x1B, 0), (0x1B, 2)]),
    (0x25, True, [(0x25, 1), (0x25, 3)]),
])
def test_dialog_keys_have_matching_native_up_edges(key, extended, expected):
    send = Mock(side_effect=lambda events: len(events))
    assert probe._send_key_chord(send, key, extended=extended)
    send.assert_called_once_with(expected)


@pytest.mark.parametrize('accepted', [0, 1, 2, 3])
def test_partial_chord_never_retries_key_down_and_releases_attempted_keys(accepted):
    send = Mock(side_effect=[accepted, 2])
    with pytest.raises(RuntimeError, match=f'accepted {accepted} of 4 events'):
        probe._send_key_chord(send, 0x49, alt=True)
    assert send.call_count == 2
    assert send.call_args_list[1].args == ([(0x49, 2), (0x12, 2)],)


@pytest.mark.parametrize('release_failure', [0, OSError('release failed')])
def test_release_failure_does_not_hide_primary_keyboard_error(release_failure):
    primary = OSError('initial submission failed')
    send = Mock(side_effect=[primary, release_failure])
    with pytest.raises(OSError, match='initial submission failed') as caught:
        probe._send_key_chord(send, 0x49, alt=True)
    assert caught.value is primary and primary.__notes__
    assert send.call_args_list[-1].args == ([(0x49, 2), (0x12, 2)],)


def test_native_input_union_uses_windows_abi_and_wx_left_maps_to_extended_vk():
    send = Mock(side_effect=lambda count, inputs, size: count)
    desktop = SimpleNamespace(api=SimpleNamespace(SendInput=send))
    wx = SimpleNamespace(MOD_ALT=1, WXK_RETURN=13, WXK_ESCAPE=27, WXK_LEFT=314, WXK_TAB=9)
    keyboard = probe._WindowsKeyboard(desktop, wx)
    assert keyboard.Char(wx.WXK_LEFT, before_send=lambda: None)
    count, inputs, size = send.call_args.args
    assert size == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
    assert keyboard.input_type.payload.offset == (8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4)
    assert count == 2 and [(item.type, item.payload.ki.wVk, item.payload.ki.dwFlags)
                          for item in inputs] == [(1, 0x25, 1), (1, 0x25, 3)]
    assert all(item.payload.ki.wScan == 0 and item.payload.ki.dwExtraInfo == 0 for item in inputs)


@pytest.mark.parametrize('key,modifiers', [(999, 0), (13, 2)])
def test_unknown_key_or_modifier_is_rejected_before_native_input(key, modifiers):
    send = Mock()
    desktop = SimpleNamespace(api=SimpleNamespace(SendInput=send))
    wx = SimpleNamespace(MOD_ALT=1, WXK_RETURN=13, WXK_ESCAPE=27, WXK_LEFT=314, WXK_TAB=9)
    keyboard = probe._WindowsKeyboard(desktop, wx)
    with pytest.raises(AssertionError):
        keyboard.Char(key, modifiers, before_send=lambda: None)
    send.assert_not_called()


def owned_keyboard(state, send):
    desktop = SimpleNamespace(api=SimpleNamespace(SendInput=send), snapshot=lambda: state)
    wx = SimpleNamespace(MOD_ALT=1, WXK_RETURN=13, WXK_ESCAPE=27, WXK_LEFT=314, WXK_TAB=9)
    return desktop, probe._WindowsKeyboard(desktop, wx)


def owned_state():
    return dict(foreground=10, pid=os.getpid(), owners=(20,),
                title='Owned dialog', focus_inside=True, control=7)


@pytest.mark.parametrize('submission_failure', [1, OSError('native submission failed')])
def test_recovery_release_refuses_lost_foreground_and_retains_primary_failure(submission_failure):
    state = owned_state()

    def submit(count, inputs, size):
        state['foreground'] = 99
        if isinstance(submission_failure, OSError):
            raise submission_failure
        return submission_failure

    send = Mock(side_effect=submit)
    desktop, keyboard = owned_keyboard(state, send)
    with pytest.raises((RuntimeError, OSError)) as caught:
        probe._press_owned(desktop, keyboard, 10, ord('I'), owner=20,
                           title='Owned dialog', control=7, modifiers=1)
    if isinstance(submission_failure, OSError):
        assert caught.value is submission_failure
    else:
        assert str(caught.value) == 'Native keyboard accepted 1 of 4 events.'
    assert ('Native key release failed: AssertionError: '
            'The probe does not own the foreground window.') in caught.value.__notes__
    # No release-only batch may enter the now-foreign foreground.
    send.assert_called_once()


def test_native_call_rechecks_ownership_after_initial_key_admission():
    state = owned_state()
    send = Mock()
    desktop, keyboard = owned_keyboard(state, send)
    desktop.snapshot = Mock(side_effect=[state, dict(state, foreground=99),
                                        dict(state, foreground=99)])
    with pytest.raises(AssertionError, match='does not own the foreground'):
        probe._press_owned(desktop, keyboard, 10, ord('I'), owner=20,
                           title='Owned dialog', control=7, modifiers=1)
    send.assert_not_called()


def test_owned_partial_submission_rechecks_and_sends_only_release_edges():
    send = Mock(side_effect=[1, 2])
    desktop, keyboard = owned_keyboard(owned_state(), send)
    desktop.snapshot = Mock(wraps=desktop.snapshot)
    with pytest.raises(RuntimeError, match='accepted 1 of 4 events'):
        probe._press_owned(desktop, keyboard, 10, ord('I'), owner=20,
                           title='Owned dialog', control=7, modifiers=1)
    assert desktop.snapshot.call_count == 3  # admission, native batch, releases
    assert send.call_count == 2
    count, inputs, size = send.call_args.args
    assert count == 2
    assert [(item.payload.ki.wVk, item.payload.ki.dwFlags) for item in inputs] == [
        (0x49, 2), (0x12, 2)]


@pytest.mark.parametrize('focus', [42, 43, None])
def test_zero_id_choices_still_require_the_exact_semantic_focus(focus):
    state = dict(owned_state(), control=0, focus=focus)
    send = Mock(side_effect=lambda count, inputs, size: count)
    desktop, keyboard = owned_keyboard(state, send)
    if focus == 42:
        probe._press_owned(desktop, keyboard, 10, 13, owner=20,
                           title='Owned dialog', focus=42)
        send.assert_called_once()
    else:
        with pytest.raises(AssertionError, match='semantic button'):
            probe._press_owned(desktop, keyboard, 10, 13, owner=20,
                               title='Owned dialog', focus=42)
        send.assert_not_called()


def test_semantic_focus_is_rechecked_before_native_submission():
    state = dict(owned_state(), control=0, focus=42)
    send = Mock()
    desktop, keyboard = owned_keyboard(state, send)
    desktop.snapshot = Mock(side_effect=[state, dict(state, focus=43),
                                        dict(state, focus=43)])
    with pytest.raises(AssertionError, match='semantic button'):
        probe._press_owned(desktop, keyboard, 10, 13, owner=20,
                           title='Owned dialog', focus=42)
    send.assert_not_called()


@pytest.mark.parametrize('changes', [{}, {'id': 6}, {'owned': False},
    {'visible': False}, {'enabled': False}, {'caption': 'Yes'}, {'class': 'Static'}])
def test_failed_review_cleanup_closes_only_the_verified_no_button(changes):
    desktop = probe._WindowsDesktop.__new__(probe._WindowsDesktop)
    desktop.process = Mock(return_value=(1, os.getpid()))
    desktop.owners = Mock(return_value=(20,))
    desktop.consent_controls = Mock(return_value=[dict(
        {'hwnd': 42, 'id': 0, 'caption': '&No', 'class': 'Button',
         'owned': True, 'visible': True, 'enabled': True}, **changes)])
    desktop.api = SimpleNamespace(IsChild=Mock(return_value=True),
                                  PostMessageW=Mock(return_value=True))
    if changes:
        with pytest.raises(AssertionError, match='ambiguous'):
            desktop.close_owned(10, 20, refuse=True)
        desktop.api.PostMessageW.assert_not_called()
    else:
        desktop.close_owned(10, 20, refuse=True)
        desktop.api.PostMessageW.assert_called_once_with(42, 0x00F5, 0, 0)


def test_failed_review_cleanup_refuses_duplicate_no_choices():
    desktop = probe._WindowsDesktop.__new__(probe._WindowsDesktop)
    desktop.process = Mock(return_value=(1, os.getpid()))
    desktop.owners = Mock(return_value=(20,))
    row = {'hwnd': 42, 'id': 0, 'caption': '&No', 'class': 'Button',
           'owned': True, 'visible': True, 'enabled': True}
    desktop.consent_controls = Mock(return_value=[row, dict(row, hwnd=43)])
    desktop.api = SimpleNamespace(PostMessageW=Mock())
    with pytest.raises(AssertionError, match='ambiguous'):
        desktop.close_owned(10, 20, refuse=True)
    desktop.api.PostMessageW.assert_not_called()


def accessible_text_receipt():
    request = dict(pid=41, hwnd=42, owner=40, title='Owned review')
    name = 'Власна {name} & модель — Ångström 🗣\nhttps://example.com/v1'
    row = dict(pid=41, hwnd=0, type=50020, name=name, enabled=True, offscreen=False)
    receipt = dict(status='NATIVE_DIALOG_TEXT', method='UIA_Name', **request,
                   **{'class': '#32770'}, enabled=True, offscreen=False,
                   text_units=len(name.encode('utf-16-le')) // 2, elements=[row])
    return request, receipt


def test_read_only_native_text_keeps_exact_unicode_and_never_uses_expected_body():
    request, receipt = accessible_text_receipt()
    observed, text = native_dialog_text.admit_dialog_text(json.dumps(receipt).encode(), request)
    assert observed == receipt and text == receipt['elements'][0]['name']
    assert request['title'] not in text
    assert set(request) == {'pid', 'hwnd', 'owner', 'title'}


@pytest.mark.parametrize('changed', [
    {'pid': 43}, {'hwnd': 43}, {'owner': 43}, {'title': 'Foreign review'},
    {'enabled': False}, {'offscreen': True}, {'class': 'Edit'},
    {'method': 'UIA_Invoke'}, {'pid': True}, {'text_units': True},
])
def test_read_only_native_text_refuses_changed_identity_or_non_read_observation(changed):
    request, receipt = accessible_text_receipt()
    receipt.update(changed)
    with pytest.raises(AssertionError, match='does not match the dialog'):
        native_dialog_text.admit_dialog_text(json.dumps(receipt).encode(), request)


@pytest.mark.parametrize('changed', [
    {'pid': 43}, {'pid': True}, {'hwnd': -1}, {'type': 1},
    {'name': None}, {'enabled': 1}, {'offscreen': 0},
])
def test_read_only_native_text_refuses_foreign_or_malformed_virtual_elements(changed):
    request, receipt = accessible_text_receipt()
    receipt['elements'][0].update(changed)
    with pytest.raises(AssertionError, match='Invalid owned accessible text element'):
        native_dialog_text.admit_dialog_text(json.dumps(receipt).encode(), request)


def test_hidden_accessible_names_cannot_satisfy_visible_review_body():
    request, receipt = accessible_text_receipt()
    receipt['elements'][0]['offscreen'] = True
    observed, text = native_dialog_text.admit_dialog_text(json.dumps(receipt).encode(), request)
    assert observed == receipt and text == ''


@pytest.mark.parametrize('fault', ['bytes', 'nodes', 'text', 'length', 'json'])
def test_native_text_admission_has_exact_finite_limits(fault):
    request, receipt = accessible_text_receipt()
    if fault == 'nodes':
        receipt['elements'] *= native_dialog_text.MAX_NODES + 1
    elif fault == 'text':
        receipt['elements'][0]['name'] = '🗣' * (native_dialog_text.MAX_TEXT_UNITS // 2 + 1)
    elif fault == 'length':
        receipt['text_units'] += 1
    output = json.dumps(receipt).encode()
    if fault == 'bytes':
        output = b' ' * (native_dialog_text.MAX_RECEIPT_BYTES + 1)
    elif fault == 'json':
        output = b'not-json'
    with pytest.raises(AssertionError):
        native_dialog_text.admit_dialog_text(output, request)


def test_pending_read_only_helper_returns_to_gui_and_only_its_own_deadline_stops_it(monkeypatch):
    helper = native_dialog_text.AccessibleDialogText.__new__(native_dialog_text.AccessibleDialogText)
    helper.result = None
    helper.process = Mock()
    helper.process.poll.return_value = None
    helper.output, helper.error = Mock(), Mock()
    helper.deadline = 8.0
    monkeypatch.setattr(native_dialog_text, 'monotonic', lambda: 7.9)
    assert helper.poll() is None
    helper.process.wait.assert_not_called()
    helper.process.kill.assert_not_called()
    helper.output.read.assert_not_called()
    monkeypatch.setattr(native_dialog_text, 'monotonic', lambda: 8.0)
    with pytest.raises(AssertionError, match='exceeded eight seconds'):
        helper.poll()
    helper.process.kill.assert_called_once_with()
    helper.process.wait.assert_called_once_with(timeout=1)
    helper.output.close.assert_called_once_with()
    helper.error.close.assert_called_once_with()


def test_read_only_helper_releases_output_even_when_its_own_cleanup_fails():
    helper = native_dialog_text.AccessibleDialogText.__new__(native_dialog_text.AccessibleDialogText)
    helper.process = Mock()
    helper.process.poll.return_value = None
    helper.process.wait.side_effect = TimeoutError('Owned helper did not exit')
    helper.output, helper.error = Mock(), Mock()
    with pytest.raises(TimeoutError, match='Owned helper'):
        helper.close()
    helper.process.kill.assert_called_once_with()
    helper.output.close.assert_called_once_with()
    helper.error.close.assert_called_once_with()


def native_text_client_fixture():
    request, expected = accessible_text_receipt()
    values = expected['elements'][0]
    element = SimpleNamespace(CurrentProcessId=values['pid'], CurrentName=values['name'],
        CurrentNativeWindowHandle=values['hwnd'], CurrentControlType=values['type'],
        CurrentIsEnabled=values['enabled'], CurrentIsOffscreen=values['offscreen'])
    elements = SimpleNamespace(Length=1, GetElement=Mock(return_value=element))
    dialog = SimpleNamespace(CurrentProcessId=request['pid'], CurrentNativeWindowHandle=request['hwnd'],
        CurrentName=request['title'], CurrentClassName='#32770', CurrentIsEnabled=True,
        CurrentIsOffscreen=False, FindAll=Mock(return_value=elements))
    automation = SimpleNamespace(ElementFromHandle=Mock(return_value=dialog),
                                 CreateTrueCondition=Mock(return_value=object()))
    get_owner = Mock(return_value=request['owner'])
    return request, expected, automation, get_owner, dialog, elements, element


def test_native_uia_client_preserves_observed_names_and_checks_identity_after_read():
    request, expected, automation, get_owner, dialog, elements, _ = native_text_client_fixture()
    observed = native_dialog_text._observe_names(request, automation, get_owner)
    assert observed == expected
    assert native_dialog_text.admit_dialog_text(json.dumps(observed).encode(), request)[1] == \
        expected['elements'][0]['name']
    automation.ElementFromHandle.assert_called_once_with(request['hwnd'])
    dialog.FindAll.assert_called_once_with(4, automation.CreateTrueCondition.return_value)
    elements.GetElement.assert_called_once_with(0)
    assert get_owner.call_count == 2


def test_native_uia_virtual_element_retains_the_real_null_pointer_as_zero_handle():
    request, expected, automation, get_owner, _, _, element = native_text_client_fixture()
    # UIA_HWND is a native pointer; ctypes returns None for a virtual control.
    element.CurrentNativeWindowHandle = ctypes.c_void_p().value
    assert element.CurrentNativeWindowHandle is None
    observed = native_dialog_text._observe_names(request, automation, get_owner)
    assert observed == expected and observed['elements'][0]['hwnd'] == 0


@pytest.mark.parametrize('changed', ['foreign_element', 'changed_dialog', 'changed_owner', 'owner_cycle'])
def test_native_uia_client_refuses_foreign_or_replaced_identity_without_returning_names(changed):
    request, _, automation, get_owner, dialog, elements, element = native_text_client_fixture()
    if changed == 'foreign_element':
        element.CurrentProcessId += 1
    elif changed == 'changed_dialog':
        def mutate(index):
            dialog.CurrentName = 'Replaced native window'
            return element
        elements.GetElement.side_effect = mutate
    elif changed == 'changed_owner':
        get_owner.side_effect = [request['owner'], 0]
    else:
        get_owner.return_value = request['hwnd']
    with pytest.raises(AssertionError, match='changed'):
        native_dialog_text._observe_names(request, automation, get_owner)
    if changed == 'owner_cycle':
        dialog.FindAll.assert_not_called()
        assert get_owner.call_count == 2


def test_native_uia_client_refuses_large_collection_before_reading_any_element():
    request, _, automation, get_owner, _, elements, _ = native_text_client_fixture()
    elements.Length = native_dialog_text.MAX_NODES + 1
    with pytest.raises(AssertionError, match='Too many'):
        native_dialog_text._observe_names(request, automation, get_owner)
    elements.GetElement.assert_not_called()


def test_read_only_client_starts_same_isolated_runtime_with_identity_only(monkeypatch):
    request, _ = accessible_text_receipt()
    process = Mock()
    process.poll.return_value = 0
    start = Mock(return_value=process)
    monkeypatch.setattr(native_dialog_text.subprocess, 'Popen', start)
    monkeypatch.setattr(native_dialog_text, 'monotonic', lambda: 10.0)
    helper = native_dialog_text.AccessibleDialogText(**request)
    try:
        args = start.call_args.args[0]
        assert args[:5] == [native_dialog_text.sys.executable, '-I', '-B', '-X', 'utf8']
        assert args[5] == str(Path(native_dialog_text.__file__).resolve())
        assert json.loads(native_dialog_text.base64.b64decode(args[6])) == request
        assert len(args) == 7 and helper.deadline == 18.0
        assert start.call_args.kwargs['stdin'] is native_dialog_text.subprocess.DEVNULL
        assert start.call_args.kwargs['stdout'] is helper.output
        assert start.call_args.kwargs['stderr'] is helper.error
    finally:
        helper.close()
    assert helper.output.closed and helper.error.closed


@pytest.mark.parametrize('foreign', [False, True])
def test_parent_permission_is_returned_only_from_the_real_owned_foreground(monkeypatch, foreign):
    grant = Mock(return_value=True)
    monkeypatch.setattr(probe, '_allow_foreground_to', grant)
    monkeypatch.setattr(probe.os, 'getppid', lambda: 47)
    desktop = SimpleNamespace(snapshot=lambda: dict(
        foreground=999 if foreign else 42, pid=-1 if foreign else os.getpid()))
    assert probe._return_foreground_permission(desktop, 42) is (not foreign)
    if foreign:
        grant.assert_not_called()
    else:
        grant.assert_called_once_with(47)


@pytest.mark.parametrize('pid', [0, -1, 0xFFFFFFFF, True, '42', os.getpid()])
def test_foreground_permission_never_grants_all_processes_or_invalid_identity(pid):
    with pytest.raises(AssertionError):
        probe._allow_foreground_to(pid)


@pytest.mark.parametrize('allowed', [True, False])
def test_exact_started_child_receives_permission_before_communication(monkeypatch, allowed):
    calls = []
    child = Mock(pid=73, returncode=0)
    child.communicate.side_effect = lambda **kwargs: (calls.append(('communicate', kwargs['timeout'])) or ('out', 'err'))
    start = Mock(return_value=child)
    monkeypatch.setattr(probe.subprocess, 'Popen', start)
    monkeypatch.setattr(probe, '_allow_foreground_to', lambda pid: (calls.append(('grant', pid)) or allowed))
    monkeypatch.setattr(probe, 'monotonic', Mock(side_effect=[10.0, 10.1]))
    result = probe._run_owned_child(['owned-child'], environment={'A': 'B'}, timeout=40)
    assert calls == [('grant', 73), ('communicate', 39.9)]
    assert result.returncode == 0 and result.stdout == 'out'
    assert json.loads(result.stderr.splitlines()[0])['allowed'] is allowed
    assert result.stderr.endswith('\nerr')
    child.kill.assert_not_called()
    child.stdout.close.assert_called_once_with()
    child.stderr.close.assert_called_once_with()
    assert start.call_args.kwargs['env'] == {'A': 'B'}


def test_owned_child_timeout_kills_only_that_child_and_retains_original_failure(monkeypatch):
    failure = probe.subprocess.TimeoutExpired('owned-child', 40)
    child = Mock(pid=73)
    child.communicate.side_effect = failure
    child.poll.return_value = None
    monkeypatch.setattr(probe.subprocess, 'Popen', Mock(return_value=child))
    monkeypatch.setattr(probe, '_allow_foreground_to', Mock(return_value=False))
    with pytest.raises(probe.subprocess.TimeoutExpired) as caught:
        probe._run_owned_child(['owned-child'], environment={}, timeout=40)
    assert caught.value is failure
    child.kill.assert_called_once_with()
    child.wait.assert_called_once_with(timeout=1)
    child.stdout.close.assert_called_once_with()
    child.stderr.close.assert_called_once_with()


def test_owned_cleanup_error_cannot_hide_the_original_native_timeout(monkeypatch):
    failure = probe.subprocess.TimeoutExpired('owned-child', 40)
    child = Mock(pid=73)
    child.communicate.side_effect = failure
    child.poll.return_value = None
    child.wait.side_effect = TimeoutError('Owned process cleanup exceeded one second')
    monkeypatch.setattr(probe.subprocess, 'Popen', Mock(return_value=child))
    monkeypatch.setattr(probe, '_allow_foreground_to', Mock(return_value=True))
    with pytest.raises(probe.subprocess.TimeoutExpired) as caught:
        probe._run_owned_child(['owned-child'], environment={}, timeout=40)
    assert caught.value is failure
    assert 'Owned process cleanup exceeded one second' in caught.value.__notes__[0]
    child.stdout.close.assert_called_once_with()
    child.stderr.close.assert_called_once_with()
