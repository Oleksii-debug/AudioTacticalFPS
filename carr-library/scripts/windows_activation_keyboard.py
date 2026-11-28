"""Bounded User32 keyboard observations for the installed activation CI probe.

This helper never imports the tested GUI or sends control commands. It reads
native windows belonging to one retained private Job and uses real SendInput
keyboard events. It is a test input driver, not an accessibility/NVDA claim.
Primary API contracts:
https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput
https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-getguithreadinfo
https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendmessagetimeoutw
"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import os
import time

from carr_library.security._activation_windows import ProcessOwner

P = c.c_size_t
L = c.c_ssize_t
CALLBACK = c.WINFUNCTYPE(w.BOOL, w.HWND, L) if os.name == 'nt' else None


class GUIInfo(c.Structure):
    _fields_ = [('cbSize', w.DWORD), ('flags', w.DWORD),
                ('hwndActive', w.HWND), ('hwndFocus', w.HWND),
                ('hwndCapture', w.HWND), ('hwndMenuOwner', w.HWND),
                ('hwndMoveSize', w.HWND), ('hwndCaret', w.HWND), ('rcCaret', w.RECT)]


class Key(c.Structure):
    _fields_ = [('vk', w.WORD), ('scan', w.WORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('extra', P)]


class Mouse(c.Structure):
    _fields_ = [('dx', w.LONG), ('dy', w.LONG), ('data', w.DWORD),
                ('flags', w.DWORD), ('time', w.DWORD), ('extra', P)]


class Hardware(c.Structure):
    _fields_ = [('message', w.DWORD), ('low', w.WORD), ('high', w.WORD)]


class Body(c.Union):
    _fields_ = [('key', Key), ('mouse', Mouse), ('hardware', Hardware)]


class Input(c.Structure):
    _anonymous_ = ('body',)
    _fields_ = [('kind', w.DWORD), ('body', Body)]


def label(value):
    return value.replace('&', '').split('\t', 1)[0].strip()


class _WithdrawnNativePeer(RuntimeError):
    """A discovered HWND ceased to exist before its read-only observation."""


class OwnedKeyboard:
    """Retain genuine process handles before observing or addressing any peer."""
    def __init__(self, child, *, seconds=1800):
        if os.name != 'nt' or not getattr(child, '_job', None):
            raise RuntimeError('This keyboard acceptance requires a live private Windows Job.')
        self.child, self.deadline = child, time.monotonic() + seconds
        self.owners, self.events = {}, []
        self.api = c.WinDLL('user32', use_last_error=True)
        signatures = {
            'EnumWindows': ([CALLBACK, L], w.BOOL),
            'EnumChildWindows': ([w.HWND, CALLBACK, L], w.BOOL),
            'IsWindow': ([w.HWND], w.BOOL),
            'IsWindowVisible': ([w.HWND], w.BOOL),
            'IsWindowEnabled': ([w.HWND], w.BOOL),
            'IsChild': ([w.HWND, w.HWND], w.BOOL),
            'GetWindowThreadProcessId': ([w.HWND, c.POINTER(w.DWORD)], w.DWORD),
            'GetClassNameW': ([w.HWND, w.LPWSTR, c.c_int], c.c_int),
            'GetGUIThreadInfo': ([w.DWORD, c.POINTER(GUIInfo)], w.BOOL),
            'GetForegroundWindow': ([], w.HWND),
            'SetForegroundWindow': ([w.HWND], w.BOOL),
            'GetWindowRect': ([w.HWND, c.POINTER(w.RECT)], w.BOOL),
            'GetClientRect': ([w.HWND, c.POINTER(w.RECT)], w.BOOL),
            'ClientToScreen': ([w.HWND, c.POINTER(w.POINT)], w.BOOL),
            'SendMessageTimeoutW': ([w.HWND, w.UINT, P, L, w.UINT, w.UINT, c.POINTER(P)], L),
            'SendInput': ([w.UINT, c.POINTER(Input), c.c_int], w.UINT),
            'GetMenu': ([w.HWND], w.HMENU),
            'GetSubMenu': ([w.HMENU, c.c_int], w.HMENU),
            'GetMenuItemCount': ([w.HMENU], c.c_int),
            'GetMenuStringW': ([w.HMENU, w.UINT, w.LPWSTR, c.c_int, w.UINT], c.c_int),
            'GetMenuState': ([w.HMENU, w.UINT, w.UINT], w.UINT),
        }
        for name, (args, result) in signatures.items():
            method = getattr(self.api, name)
            method.argtypes, method.restype = args, result
        self.kernel = c.WinDLL('kernel32', use_last_error=True)
        self.kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, c.POINTER(w.BOOL)]
        self.kernel.IsProcessInJob.restype = w.BOOL

    def tick(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError('The installed activation keyboard scenario exceeded its actual deadline.')

    def wait(self, predicate, description, *, seconds=30):
        end = min(self.deadline, time.monotonic() + seconds)
        while time.monotonic() < end:
            self.tick()
            value = predicate()
            if value:
                return value
            time.sleep(.05)
        raise TimeoutError('Native observation did not settle: ' + description)

    def _identity(self, hwnd):
        self.tick()
        pid = w.DWORD()
        thread = self.api.GetWindowThreadProcessId(hwnd, c.byref(pid))
        if not self.api.IsWindow(hwnd):
            raise _WithdrawnNativePeer('The observed native peer was destroyed.')
        if not thread:
            raise RuntimeError('The live native peer has no observed thread identity.')
        if pid.value not in self.child._process_ids():
            raise RuntimeError('A live native peer PID is outside the retained acceptance Job.')
        owner = self.owners.get(pid.value)
        if owner is None:
            owner = ProcessOwner(int(pid.value))
            self.owners[pid.value] = owner
        belongs = w.BOOL()
        if (not owner.alive() or not self.kernel.IsProcessInJob(
                owner.handle, self.child._job, c.byref(belongs)) or not belongs.value):
            raise RuntimeError('The retained native peer no longer belongs to the private Job.')
        second = w.DWORD()
        if (self.api.GetWindowThreadProcessId(hwnd, c.byref(second)) != thread
                or second.value != pid.value):
            raise RuntimeError('The actual native window identity changed.')
        return int(thread), int(pid.value)

    def note(self, operation, hwnd, **fields):
        if len(self.events) >= 512:
            raise RuntimeError('The native input evidence exceeds its finite event bound.')
        _, pid = self._identity(hwnd)
        self.events.append(dict(operation=operation, hwnd=int(hwnd), pid=pid, **fields))

    def _enumerate(self, parent=None):
        values, errors = [], []
        @CALLBACK
        def visit(hwnd, _):
            try:
                self.tick()
                if len(values) >= 2048:
                    raise RuntimeError('The native window enumeration exceeds its fixed bound.')
                values.append(int(hwnd))
                return True
            except BaseException as error:
                errors.append(error)
                return False
        if parent is None:
            self.api.EnumWindows(visit, 0)
        else:
            self._identity(parent)
            self.api.EnumChildWindows(parent, visit, 0)
        if errors:
            raise errors[0]
        owned = set(self.child._process_ids())
        selected = []
        for hwnd in values:
            pid = w.DWORD()
            if (self.api.IsWindow(hwnd) and self.api.IsWindowVisible(hwnd)
                    and self.api.GetWindowThreadProcessId(hwnd, c.byref(pid))
                    and pid.value in owned):
                try:
                    self._identity(hwnd)
                except _WithdrawnNativePeer:
                    # Enumeration is a discovery snapshot, not retained input
                    # authority. A destroyed candidate will not be addressed.
                    continue
                selected.append(hwnd)
        return selected

    def message(self, hwnd, message, first=0, second=0):
        self._identity(hwnd)
        result = P()
        c.set_last_error(0)
        if not self.api.SendMessageTimeoutW(hwnd, message, first, second, 0x22, 250, c.byref(result)):
            error = c.get_last_error()
            if not self.api.IsWindow(hwnd):
                raise _WithdrawnNativePeer('The observed native peer was destroyed during its read.')
            raise OSError(error, 'The owned native read did not finish within its bound.')
        self._identity(hwnd)
        return int(result.value)

    def text(self, hwnd):
        size = self.message(hwnd, 0x000E)  # WM_GETTEXTLENGTH: read only.
        if not 0 <= size <= 65536:
            raise RuntimeError('The native control text exceeds its read bound.')
        buffer = c.create_unicode_buffer(size + 1)
        count = self.message(hwnd, 0x000D, len(buffer), c.addressof(buffer))
        if count > size:
            raise RuntimeError('The native control text changed beyond the admitted size.')
        return buffer.value

    def class_name(self, hwnd):
        self._identity(hwnd)
        value = c.create_unicode_buffer(256)
        if not self.api.GetClassNameW(hwnd, value, len(value)):
            raise OSError(c.get_last_error(), 'Cannot read the actual native control class.')
        return value.value

    def _windows_with_caption(self, caption):
        values = []
        for hwnd in self._enumerate():
            try:
                observed = self.text(hwnd)
            except _WithdrawnNativePeer:
                continue
            if observed == caption:
                values.append(hwnd)
        return values

    def window(self, caption, *, seconds=30):
        def find():
            values = self._windows_with_caption(caption)
            if len(values) > 1:
                raise RuntimeError('The native dialog title is ambiguous inside the owned Job.')
            return values[0] if values else None
        hwnd = self.wait(find, caption, seconds=seconds)
        self.foreground(hwnd)
        self.note('window', hwnd, caption=caption)
        return hwnd

    def foreground(self, hwnd):
        self._identity(hwnd)
        self.api.SetForegroundWindow(hwnd)
        self.wait(lambda: self.api.GetForegroundWindow() == hwnd, 'owned foreground', seconds=5)
        self._identity(hwnd)

    def focus(self, hwnd):
        thread, _ = self._identity(hwnd)
        state = GUIInfo()
        state.cbSize = c.sizeof(state)
        if not self.api.GetGUIThreadInfo(thread, c.byref(state)):
            raise OSError(c.get_last_error(), 'Cannot read the actual native keyboard focus.')
        focus = int(state.hwndFocus or 0)
        if focus and focus != hwnd and not self.api.IsChild(hwnd, focus):
            raise RuntimeError('Native keyboard focus moved outside the selected owned window.')
        if focus:
            self._identity(focus)
        return focus

    def visible_control(self, hwnd, control):
        self._identity(hwnd)
        self._identity(control)
        if (not self.api.IsChild(hwnd, control) or not self.api.IsWindowVisible(control)
                or not self.api.IsWindowEnabled(control)):
            raise RuntimeError('The real focus target is hidden, disabled or foreign.')
        view, target, origin = w.RECT(), w.RECT(), w.POINT(0, 0)
        if (not self.api.GetClientRect(hwnd, c.byref(view))
                or not self.api.ClientToScreen(hwnd, c.byref(origin))
                or not self.api.GetWindowRect(control, c.byref(target))):
            raise OSError(c.get_last_error(), 'Cannot verify the actual native focus rectangle.')
        if not (target.left >= origin.x and target.top >= origin.y
                and target.right <= origin.x + view.right
                and target.bottom <= origin.y + view.bottom
                and target.right > target.left and target.bottom > target.top):
            raise RuntimeError('The actual focus target is not fully visible in the native viewport.')

    def _send(self, values):
        if not values:
            return
        batch = (Input * len(values))(*values)
        if self.api.SendInput(len(batch), batch, c.sizeof(Input)) != len(batch):
            raise OSError(c.get_last_error(), 'Windows did not accept the exact native keyboard sequence.')

    @staticmethod
    def _key(vk, *, up=False, scan=0, unicode=False):
        value = Input()
        value.kind = 1
        value.key = Key(vk, scan, (2 if up else 0) | (4 if unicode else 0), 0, 0)
        return value

    def press(self, hwnd, key, *, modifiers=()):
        _, pid = self._identity(hwnd)
        if self.api.GetForegroundWindow() != hwnd:
            raise RuntimeError('Refusing keyboard input without the exact owned foreground.')
        if len(self.events) >= 512:
            raise RuntimeError('The native keyboard evidence exceeds its fixed bound.')
        pressed = []
        try:
            for value in (*modifiers, key):
                pressed.append(value)
                self._send([self._key(value)])
        finally:
            if pressed:
                self._send([self._key(item, up=True) for item in reversed(pressed)])
        # The genuine key may already have closed its native window. Preserve
        # the retained identity observed immediately before input, without a
        # post-action call on a dead peer.
        self.events.append(dict(operation='key', hwnd=int(hwnd), pid=pid,
                                virtual_key=key, modifiers=list(modifiers)))

    def focus_control(self, hwnd, control):
        self.foreground(hwnd)
        for _ in range(100):
            self.visible_control(hwnd, control)
            previous = self.focus(hwnd)
            if previous == control:
                self.note('focus', control, caption=label(self.text(control)))
                return
            self.press(hwnd, 9)
            self.wait(lambda: self.focus(hwnd) != previous, 'actual TAB focus transition', seconds=3)
        raise RuntimeError('The target was not reachable through the bounded native Tab order.')

    def control(self, hwnd, caption):
        values = [h for h in self._enumerate(hwnd)
                  if self.class_name(h).casefold() == 'button' and label(self.text(h)) == caption]
        if len(values) != 1:
            raise RuntimeError('The actual named native control is missing or ambiguous: ' + caption)
        return values[0]

    def button(self, hwnd, caption):
        control = self.control(hwnd, caption)
        self.wait(lambda: bool(self.api.IsWindowEnabled(control)), 'actual button enabled', seconds=90)
        self.focus_control(hwnd, control)
        self.press(hwnd, 32)
        return control

    def contains(self, hwnd, required):
        def read():
            controls = [h for h in self._enumerate(hwnd) if 'edit' in self.class_name(h).casefold()]
            texts = [self.text(h) for h in controls]
            matches = [value for value in texts if all(item in value for item in required)]
            return matches[0] if len(matches) == 1 else None
        value = self.wait(read, 'exact reviewed native text', seconds=90)
        self.note('reviewed-text', hwnd, characters=len(value))
        return value

    def choose_file(self, caption, path):
        hwnd = self.window(caption)
        self.press(hwnd, ord('N'), modifiers=(0x12,))  # Actual English File-name mnemonic.
        control = self.wait(lambda: self.focus(hwnd), 'file-name focus')
        if self.class_name(control).casefold() != 'edit':
            raise RuntimeError('The native file chooser did not focus its real filename edit.')
        self.visible_control(hwnd, control)
        self.press(hwnd, ord('A'), modifiers=(0x11,))
        units = str(path).encode('utf-16-le')
        if not 0 < len(units) <= 16384:
            raise RuntimeError('The authored filename exceeds the keyboard input bound.')
        for offset in range(0, len(units), 128):
            if self.focus(hwnd) != control or self.api.GetForegroundWindow() != hwnd:
                raise RuntimeError('The actual filename focus changed while typing.')
            values = []
            for start in range(offset, min(offset + 128, len(units)), 2):
                code = int.from_bytes(units[start:start + 2], 'little')
                values += [self._key(0, scan=code, unicode=True),
                           self._key(0, scan=code, unicode=True, up=True)]
            try:
                self._send(values)
            except BaseException:
                # SendInput can report an odd partial prefix, leaving VK_PACKET
                # pressed. Release every code in this bounded submitted batch;
                # preserve the original input failure if release itself fails.
                releases = [self._key(0, scan=values[index].key.scan, unicode=True, up=True)
                            for index in range(0, len(values), 2)]
                try:
                    self._send(releases)
                except BaseException:
                    pass
                raise
        self.wait(lambda: self.text(control) == str(path), 'exact native filename readback')
        self.note('file-choice', control, authored_path=str(path))
        self.press(hwnd, 13)

    def open_update_menu(self, hwnd):
        self.foreground(hwnd)
        menu = self.api.GetMenu(hwnd)
        if not menu:
            raise RuntimeError('The real installed desktop has no native menu.')
        def captions(selected):
            count = self.api.GetMenuItemCount(selected)
            if not 0 < count <= 100:
                raise RuntimeError('The actual native menu exceeds the review bound.')
            result = []
            for position in range(count):
                text = c.create_unicode_buffer(256)
                self.api.GetMenuStringW(selected, position, text, len(text), 0x400)
                result.append(label(text.value))
            return result
        headings = captions(menu)
        if headings.count('Help') != 1:
            raise RuntimeError('The actual Help menu is unavailable or ambiguous.')
        submenu = self.api.GetSubMenu(menu, headings.index('Help'))
        items = captions(submenu)
        target = 'Check for updates / Update'
        if items.count(target) != 1:
            raise RuntimeError('The actual update command is unavailable or ambiguous.')
        position = items.index(target)
        self.press(hwnd, ord('H'), modifiers=(0x12,))
        def highlighted():
            states = [self.api.GetMenuState(submenu, i, 0x400) for i in range(len(items))]
            if any(state == 0xffffffff for state in states):
                raise RuntimeError('The real Help menu became unavailable.')
            return [i for i, state in enumerate(states) if state & 0x80]
        self.wait(highlighted, 'actual Help menu opening')
        self.press(hwnd, 0x24)  # Home, then acknowledged Down movement.
        self.wait(highlighted, 'actual first Help item')
        for _ in range(len(items) + 1):
            before = highlighted()
            if before == [position]:
                self.press(hwnd, 13)
                return
            self.press(hwnd, 0x28)
            self.wait(lambda: highlighted() != before, 'actual highlighted Help item')
        raise RuntimeError('The current update command was not reached through the native menu.')

    def snapshot(self):
        return [dict(hwnd=h, text=self.text(h), class_name=self.class_name(h))
                for h in self._enumerate()][:30]

    def close(self):
        for owner in self.owners.values():
            owner.close()
        self.owners.clear()
