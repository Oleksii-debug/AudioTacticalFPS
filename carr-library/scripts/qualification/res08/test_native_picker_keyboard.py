"""Shell folder navigation is not acceptance; exercise the real keyboard driver.

This source contract models Win32 dialog messages only. The separate Windows
probe still has to observe the real shell, native focus, NVDA and audio.
"""
import ast
import ctypes
from ctypes import wintypes
import os
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest


SOURCE = Path(__file__).resolve().parents[2] / 'windows_res08_native_picker_export.py'
TITLE = 'Choose the parent of a new export folder'
TARGET = r'C:\Owned\Експорт UI Ω'


class Function:
    """Python callable accepting the FFI signatures assigned by the driver."""
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class FolderDialog:
    """Enter navigates; only Space on the focused Select Folder accepts."""
    owner, hwnd, edit, accept = 100, 101, 102, 103

    def __init__(self, *, visible=True, enabled=True, foreign=False,
                 navigation=True, tab_moves=True):
        self.visible, self.enabled, self.foreign = visible, enabled, foreign
        self.navigation, self.tab_moves = navigation, tab_moves
        self.focus = self.edit
        self.open = True
        self.text = ''
        self.accepted = False
        self.closed_on_failure = False
        self.keyboard = []
        self.clock = 0.0
        self.api = SimpleNamespace(**{
            name: Function(getattr(self, name)) for name in (
                'GetForegroundWindow', 'GetWindow', 'GetWindowThreadProcessId',
                'GetGUIThreadInfo', 'GetWindowTextW', 'GetClassNameW', 'IsChild',
                'IsWindowVisible', 'IsWindowEnabled', 'GetDlgItem', 'GetDlgCtrlID',
                'PostMessageW', 'SendInput')})

    def GetForegroundWindow(self):
        return self.hwnd if self.open else self.owner

    def GetWindow(self, hwnd, relation):
        assert relation == 4
        return self.owner if hwnd == self.hwnd and self.open else 0

    def GetWindowThreadProcessId(self, hwnd, pid):
        pid._obj.value = os.getpid() + int(self.foreign and hwnd == self.accept)
        return 1

    def GetGUIThreadInfo(self, thread, info):
        assert thread == 1
        info._obj.hwndFocus = self.focus
        return 1

    def GetWindowTextW(self, hwnd, buffer, length):
        text = {self.hwnd: TITLE if self.open else '',
                self.edit: self.text, self.accept: 'Select &Folder'}.get(hwnd, '')
        assert len(text) < length
        buffer.value = text
        return len(text)

    def GetClassNameW(self, hwnd, buffer, length):
        text = {self.hwnd: '#32770', self.edit: 'Edit', self.accept: 'Button'}[hwnd]
        buffer.value = text
        return len(text)

    def IsChild(self, hwnd, child):
        return int(self.open and hwnd == self.hwnd and child in (self.edit, self.accept))

    def IsWindowVisible(self, hwnd):
        return int(self.open and (hwnd != self.accept or self.visible))

    def IsWindowEnabled(self, hwnd):
        return int(self.open and (hwnd != self.accept or self.enabled))

    def GetDlgItem(self, hwnd, identifier):
        return self.accept if self.open and hwnd == self.hwnd and identifier == 1 else 0

    def GetDlgCtrlID(self, hwnd):
        return 1 if hwnd == self.accept else 0

    def PostMessageW(self, hwnd, message, wparam, lparam):
        assert (hwnd, message, wparam, lparam) == (self.hwnd, 0x0010, 0, 0)
        self.closed_on_failure = True
        self.open = False
        return 1

    def SendInput(self, count, events, size):
        assert self.open and count == len(events) and size > 0
        for event in events:
            key = event.ki
            if key.dwFlags == 4:
                assert self.focus == self.edit
                self.text += chr(key.wScan)
            elif key.dwFlags == 0:
                if key.wVk == 0x0D:
                    assert self.focus == self.edit and self.text == TARGET
                    self.keyboard.append('ENTER_NAVIGATION')
                    if self.navigation:
                        self.text = PureWindowsPath(TARGET).name
                elif key.wVk == 0x09:
                    self.keyboard.append('TAB')
                    if self.tab_moves:
                        self.focus = self.accept
                elif key.wVk == 0x20:
                    self.keyboard.append('SPACE')
                    assert self.focus == self.accept and self.visible and self.enabled
                    assert not self.foreign and self.text == PureWindowsPath(TARGET).name
                    self.accepted = True
                    self.open = False
        return count

    def sleep(self, seconds):
        self.clock += seconds


def load_driver(dialog, source=SOURCE):
    tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
    definition = next(node for node in tree.body
                      if isinstance(node, ast.FunctionDef) and node.name == 'drive_owned_pickers')
    fake_ctypes = SimpleNamespace(**{name: getattr(ctypes, name) for name in (
        'c_size_t', 'c_ssize_t', 'c_int', 'Structure', 'Union', 'POINTER',
        'byref', 'sizeof', 'create_unicode_buffer')})
    fake_ctypes.WinDLL = lambda name, **kwargs: dialog.api

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    namespace = dict(ctypes=fake_ctypes, wintypes=wintypes, os=os,
                     Path=PureWindowsPath, require=require,
                     monotonic=lambda: dialog.clock, sleep=dialog.sleep)
    exec(compile(ast.Module(body=[definition], type_ignores=[]), str(source), 'exec'), namespace)
    return namespace['drive_owned_pickers']


def test_folder_enter_navigates_then_owned_keyboard_accepts():
    dialog = FolderDialog()
    receipts = []
    load_driver(dialog)(dialog.owner, [('folder', TITLE, TARGET)], receipts, lambda: 10)
    assert dialog.keyboard == ['ENTER_NAVIGATION', 'TAB', 'SPACE']
    assert dialog.accepted and not dialog.closed_on_failure
    assert len(receipts) == 1 and receipts[0]['settled'] is True
    assert receipts[0]['edit_readback'] == TARGET
    assert receipts[0]['navigation_edit_readback'] == PureWindowsPath(TARGET).name
    assert receipts[0]['confirmation']['focused_hwnd'] == dialog.accept


@pytest.mark.parametrize('options,message', [
    ({'visible': False}, 'expected owned IDOK'),
    ({'enabled': False}, 'expected owned IDOK'),
    ({'foreign': True}, 'expected owned IDOK'),
    ({'navigation': False}, 'navigation did not settle'),
    ({'tab_moves': False}, 'Tab did not move owned focus'),
])
def test_folder_refuses_to_accept_without_native_navigation_and_owned_button(options, message):
    dialog = FolderDialog(**options)
    receipts = []
    with pytest.raises(AssertionError, match=message):
        load_driver(dialog)(dialog.owner, [('folder', TITLE, TARGET)], receipts, lambda: 10)
    assert not dialog.accepted and 'SPACE' not in dialog.keyboard
    assert dialog.closed_on_failure
    assert len(receipts) == 1 and receipts[0]['settled'] is False
