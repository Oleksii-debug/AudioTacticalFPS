"""Portable admission for the real Windows profile probe's keyboard batches."""
import ctypes
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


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
