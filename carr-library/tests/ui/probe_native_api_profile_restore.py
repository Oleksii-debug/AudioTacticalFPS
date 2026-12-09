"""Actual Windows keyboard probe for the production profile import dialog.

Run explicitly: pytest tests/ui/probe_native_api_profile_restore.py. The six
desktop cases use real wx file and review dialogs in an owned temporary profile.
Only the selected file path is prepared with native FileDialog.SetPath; Alt+I,
file acceptance/cancellation, review refusal/acceptance and closing use keyboard
input. This does not cover typing a path, NVDA, a real account or model execution.
A skipped desktop case is NOT_RUN, never native acceptance evidence.
"""
from dataclasses import asdict, replace
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from threading import Event, Lock, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui.native_res14_connections_smoke import consent_button
from tests.ui.native_dialog_text import AccessibleDialogText


def _allow_foreground_to(pid):
    """Transfer existing OS permission only to an exact owned-family PID.

This never changes foreground/focus, injects a key or alters Windows' lock.
Windows may decline it; every later input still requires the exact real target.
"""
    from ctypes import wintypes
    assert type(pid) is int and 0 < pid < 0xFFFFFFFF and pid != os.getpid()
    api = ctypes.WinDLL('user32', use_last_error=True)
    api.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    api.AllowSetForegroundWindow.restype = wintypes.BOOL
    return bool(api.AllowSetForegroundWindow(pid))


def _run_owned_child(command, *, environment, timeout):
    """Start one probe and pass the launcher's existing foreground permission."""
    started = monotonic()
    child = subprocess.Popen(command, env=environment, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    try:
        allowed = _allow_foreground_to(child.pid)
        output, error = child.communicate(timeout=max(.001, timeout - (monotonic() - started)))
    except BaseException as primary:
        try:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=1)
        except BaseException as cleanup_error:
            primary.add_note('Owned child cleanup failed: ' + type(cleanup_error).__name__
                             + ': ' + str(cleanup_error))
        raise
    finally:
        for stream in (child.stdout, child.stderr):
            if stream is not None:
                stream.close()
    transfer = json.dumps(dict(event='launcher-foreground-permission',
        launcher_pid=os.getpid(), child_pid=child.pid, allowed=allowed))
    return subprocess.CompletedProcess(command, child.returncode, output, transfer + '\n' + error)


def _return_foreground_permission(desktop, host_handle):
    """Before retiring its window, the child grants only its real parent PID."""
    target = desktop.snapshot()
    if target['foreground'] != host_handle or target['pid'] != os.getpid():
        return False
    return _allow_foreground_to(os.getppid())


def _require_owned(state, handle, *, owner=None, title=None, control=None, focus=None):
    assert state['foreground'] == handle, 'The probe does not own the foreground window.'
    assert state['pid'] == os.getpid(), 'The foreground belongs to another process.'
    if owner is not None:
        assert owner in state['owners'], 'The native dialog has a different owner.'
    if title is not None:
        assert state['title'] == title, 'The foreground is a different native dialog.'
    assert state['focus_inside'], 'Keyboard focus is outside the expected dialog.'
    if control is not None:
        assert state['control'] == control, 'The expected native button does not have focus.'
    if focus is not None:
        assert state['focus'] == focus, 'The expected semantic button does not have focus.'


def _press_owned(desktop, simulator, handle, key, *, owner=None, title=None,
                 control=None, focus=None, modifiers=0):
    """Check the exact native target immediately before every simulated key."""
    def require_target():
        _require_owned(desktop.snapshot(), handle, owner=owner, title=title,
                       control=control, focus=focus)

    require_target()
    assert simulator.Char(key, modifiers, before_send=require_target), \
        'Windows did not accept the simulated key.'


def _send_key_chord(send, key, *, alt=False, extended=False):
    """Queue both edges in one native call, before any nested modal can run.

    wx UIActionSimulator can yield between key edges. In a modal-producing
    handler that can defer the release until the child dialog returns. SendInput
    inserts one complete batch serially; no wx yield occurs inside this helper.
    """
    flags = 1 if extended else 0  # KEYEVENTF_EXTENDEDKEY
    down = [(0x12, 0)] if alt else []  # VK_MENU (Alt)
    down.append((key, flags))
    releases = [(vk, flag | 2) for vk, flag in reversed(down)]  # KEYEVENTF_KEYUP
    batch = down + releases
    try:
        sent = send(batch)
        if sent != len(batch):
            raise RuntimeError(f'Native keyboard accepted {sent} of {len(batch)} events.')
    except BaseException as error:
        # A partial submission must not strand a modifier. Cleanup sends only
        # releases for this attempted chord, never a new key-down or a click.
        try:
            released = send(releases)
            if released != len(releases):
                error.add_note('Native keyboard could not release every attempted key.')
        except BaseException as release_error:
            error.add_note('Native key release failed: ' + type(release_error).__name__
                           + ': ' + str(release_error))
        raise
    return True


def _input_type():
    """Win32 INPUT union, including mouse size/alignment on both 32/64 bits."""
    class Mouse(ctypes.Structure):
        _fields_ = [('dx', ctypes.c_int32), ('dy', ctypes.c_int32),
                    ('mouseData', ctypes.c_uint32), ('dwFlags', ctypes.c_uint32),
                    ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]

    class Keyboard(ctypes.Structure):
        _fields_ = [('wVk', ctypes.c_uint16), ('wScan', ctypes.c_uint16),
                    ('dwFlags', ctypes.c_uint32), ('time', ctypes.c_uint32),
                    ('dwExtraInfo', ctypes.c_size_t)]

    class Hardware(ctypes.Structure):
        _fields_ = [('uMsg', ctypes.c_uint32), ('wParamL', ctypes.c_uint16),
                    ('wParamH', ctypes.c_uint16)]

    class Payload(ctypes.Union):
        _fields_ = [('mi', Mouse), ('ki', Keyboard), ('hi', Hardware)]

    class Input(ctypes.Structure):
        _fields_ = [('type', ctypes.c_uint32), ('payload', Payload)]

    return Input


class _WindowsKeyboard:
    def __init__(self, desktop, wx):
        self.api = desktop.api
        self.input_type = _input_type()
        self.api.SendInput.argtypes = [ctypes.c_uint32,
            ctypes.POINTER(self.input_type), ctypes.c_int]
        self.api.SendInput.restype = ctypes.c_uint32
        self.alt = wx.MOD_ALT
        self.keys = {ord('I'): (0x49, False), wx.WXK_RETURN: (0x0D, False),
                     wx.WXK_ESCAPE: (0x1B, False), wx.WXK_LEFT: (0x25, True),
                     wx.WXK_TAB: (0x09, False)}

    def _send(self, edges, before_send):
        inputs = (self.input_type * len(edges))()
        for item, (key, flags) in zip(inputs, edges):
            item.type = 1  # INPUT_KEYBOARD
            item.payload.ki.wVk = key
            item.payload.ki.dwFlags = flags
        # A partial submission can return after foreground ownership changed.
        # Revalidate here for every native call, including release-only cleanup.
        before_send()
        return self.api.SendInput(len(inputs), inputs, ctypes.sizeof(self.input_type))

    def Char(self, key, modifiers=0, *, before_send):
        assert modifiers in (0, self.alt) and key in self.keys
        native_key, extended = self.keys[key]
        return _send_key_chord(lambda edges: self._send(edges, before_send), native_key,
                               alt=modifiers == self.alt, extended=extended)


@pytest.mark.parametrize('changed', [
    {}, {'foreground': 12}, {'pid': -1}, {'owners': (99,)},
    {'title': 'Unrelated window'}, {'focus_inside': False}, {'control': 6},
])
def test_native_input_guard_never_sends_to_an_unowned_target(changed):
    state = dict(foreground=10, pid=os.getpid(), owners=(20, 30),
                 title='Owned review', focus_inside=True, control=7)
    state.update(changed)
    desktop = SimpleNamespace(snapshot=lambda: state)
    simulator = Mock()
    simulator.Char.return_value = True
    if changed:
        with pytest.raises(AssertionError):
            _press_owned(desktop, simulator, 10, 13, owner=20,
                         title='Owned review', control=7)
        simulator.Char.assert_not_called()
    else:
        _press_owned(desktop, simulator, 10, 13, owner=20,
                     title='Owned review', control=7)
        simulator.Char.assert_called_once()
        assert simulator.Char.call_args.args == (13, 0)
        assert set(simulator.Char.call_args.kwargs) == {'before_send'}
        simulator.Char.call_args.kwargs['before_send']()


class _WindowsDesktop:
    """Read native ownership/focus; close only this probe's owned windows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.api = ctypes.WinDLL('user32', use_last_error=True)
        api = self.api
        api.GetForegroundWindow.argtypes = []
        api.GetForegroundWindow.restype = wintypes.HWND
        api.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        api.GetWindow.restype = wintypes.HWND
        api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        api.GetWindowThreadProcessId.restype = wintypes.DWORD
        api.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        api.GetWindowTextLengthW.restype = ctypes.c_int
        api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        api.GetWindowTextW.restype = ctypes.c_int
        api.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        api.IsChild.restype = wintypes.BOOL
        api.IsWindowVisible.argtypes = [wintypes.HWND]
        api.IsWindowVisible.restype = wintypes.BOOL
        api.IsWindowEnabled.argtypes = [wintypes.HWND]
        api.IsWindowEnabled.restype = wintypes.BOOL
        api.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        api.GetAncestor.restype = wintypes.HWND
        api.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        api.GetClassNameW.restype = ctypes.c_int
        api.SetForegroundWindow.argtypes = [wintypes.HWND]
        api.SetForegroundWindow.restype = wintypes.BOOL
        api.GetDlgCtrlID.argtypes = [wintypes.HWND]
        api.GetDlgCtrlID.restype = ctypes.c_int
        api.GetAsyncKeyState.argtypes = [ctypes.c_int]
        api.GetAsyncKeyState.restype = ctypes.c_int16
        api.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM]
        api.PostMessageW.restype = wintypes.BOOL
        self.callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND,
                                               wintypes.LPARAM)
        api.EnumWindows.argtypes = [self.callback_type, wintypes.LPARAM]
        api.EnumWindows.restype = wintypes.BOOL
        api.EnumChildWindows.argtypes = [wintypes.HWND, self.callback_type,
                                       wintypes.LPARAM]
        api.EnumChildWindows.restype = wintypes.BOOL

        class GUIThreadInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                        ('hwndActive', wintypes.HWND), ('hwndFocus', wintypes.HWND),
                        ('hwndCapture', wintypes.HWND), ('hwndMenuOwner', wintypes.HWND),
                        ('hwndMoveSize', wintypes.HWND), ('hwndCaret', wintypes.HWND),
                        ('rcCaret', wintypes.RECT)]

        self.info_type = GUIThreadInfo
        self.dword = wintypes.DWORD
        api.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUIThreadInfo)]
        api.GetGUIThreadInfo.restype = wintypes.BOOL

    def process(self, handle):
        pid = self.dword()
        thread = self.api.GetWindowThreadProcessId(handle, self.ctypes.byref(pid))
        return thread, pid.value

    def activate_owned(self, handle):
        """Request initial focus only for this process's visible native dialog."""
        assert handle, 'The initial owned dialog has no native handle.'
        thread, pid = self.process(handle)
        assert thread and pid == os.getpid(), 'Cannot activate an unowned native dialog.'
        assert self.api.IsWindowVisible(handle), 'Cannot activate a hidden native dialog.'
        return bool(self.api.SetForegroundWindow(handle))

    def owners(self, handle):
        result = []
        handle = self.api.GetWindow(handle, 4)  # GW_OWNER
        while handle and handle not in result:
            result.append(handle)
            handle = self.api.GetWindow(handle, 4)
        return tuple(result)

    def text(self, handle):
        value = self.ctypes.create_unicode_buffer(self.api.GetWindowTextLengthW(handle) + 1)
        self.api.GetWindowTextW(handle, value, len(value))
        return value.value

    def snapshot(self, *, include_title=True):
        handle = self.api.GetForegroundWindow()
        thread, pid = self.process(handle)
        info = self.info_type()
        info.cbSize = self.ctypes.sizeof(info)
        ok = thread and self.api.GetGUIThreadInfo(thread, self.ctypes.byref(info))
        focus = info.hwndFocus if ok else None
        return dict(foreground=handle, pid=pid, owners=self.owners(handle),
                    title=(self.text(handle) if pid == os.getpid() else '<foreign process>')
                        if include_title else '<watchdog: no cross-thread text request>',
                    focus_inside=bool(focus and (focus == handle or self.api.IsChild(handle, focus))),
                    focus=focus,
                    control=self.api.GetDlgCtrlID(focus) if focus else None,
                    held_keys=[name for name, key in (('Alt', 0x12), ('I', 0x49),
                        ('Enter', 0x0D), ('Escape', 0x1B), ('Left', 0x25), ('Tab', 0x09))
                        if self.api.GetAsyncKeyState(key) & 0x8000])

    def child_text(self, handle):
        values = []

        @self.callback_type
        def capture(child, ignored):
            values.append(self.text(child))
            return True

        self.api.EnumChildWindows(handle, capture, 0)
        return '\n'.join(values)

    def consent_controls(self, handle):
        """Observe the exact owned dialog; zero IDs do not identify a choice."""
        assert self.process(handle)[1] == os.getpid()
        rows = []

        @self.callback_type
        def capture(child, ignored):
            kind = self.ctypes.create_unicode_buffer(256)
            self.api.GetClassNameW(child, kind, len(kind))
            rows.append(dict(hwnd=child, id=self.api.GetDlgCtrlID(child),
                caption=self.text(child), **{'class': kind.value},
                owned=self.process(child)[1] == os.getpid()
                      and self.api.GetAncestor(child, 2) == handle,
                visible=bool(self.api.IsWindowVisible(child)),
                enabled=bool(self.api.IsWindowEnabled(child))))
            return True

        self.api.EnumChildWindows(handle, capture, 0)
        return rows

    def visible_owned(self, owner):
        handles = []

        @self.callback_type
        def capture(handle, ignored):
            if (self.api.IsWindowVisible(handle) and self.process(handle)[1] == os.getpid()
                    and owner in self.owners(handle)):
                handles.append(handle)
            return True

        self.api.EnumWindows(capture, 0)
        return handles

    def close_owned(self, handle, owner, *, refuse=False):
        # Cleanup never sends keys or closes another process's window, even if
        # another application took focus while this test was running.
        assert self.process(handle)[1] == os.getpid() and owner in self.owners(handle)
        if refuse:
            button = consent_button(self.consent_controls(handle), affirmative=False)
            assert self.api.IsChild(handle, button)
            # A YES_NO dialog has no Cancel and can ignore WM_CLOSE. Refuse by
            # its actual No button only during failure cleanup (BM_CLICK).
            assert self.api.PostMessageW(button, 0x00F5, 0, 0)
            return
        assert self.api.PostMessageW(handle, 0x0010, 0, 0)  # WM_CLOSE


@pytest.mark.parametrize('condition', ['accepted', 'os-declined', 'foreign', 'no-thread', 'hidden', 'zero'])
def test_initial_activation_never_targets_a_foreign_hidden_or_dead_window(condition):
    desktop = _WindowsDesktop.__new__(_WindowsDesktop)
    desktop.process = Mock(return_value=(0 if condition == 'no-thread' else 12,
                                        -1 if condition == 'foreign' else os.getpid()))
    desktop.api = SimpleNamespace(IsWindowVisible=Mock(return_value=condition != 'hidden'),
                                  SetForegroundWindow=Mock(return_value=condition != 'os-declined'))
    if condition in {'foreign', 'no-thread', 'hidden', 'zero'}:
        with pytest.raises(AssertionError):
            desktop.activate_owned(0 if condition == 'zero' else 123)
        desktop.api.SetForegroundWindow.assert_not_called()
    else:
        assert desktop.activate_owned(123) is (condition == 'accepted')
        desktop.api.SetForegroundWindow.assert_called_once_with(123)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('decision', ['file_cancel', 'decline', 'confirm'])
def test_native_profile_import_keeps_separate_task_approval(tmp_path, source_child_env,
                                                          language, decision):
    if os.name != 'nt':
        pytest.skip('Actual Windows profile import requires an interactive Windows desktop.')
    pytest.importorskip('wx', reason='Native profile import requires the desktop runtime.')
    # A native modal loop must not hold the entire pytest worker after a broken
    # cleanup path. Only this owned child process can be terminated at 40 seconds.
    try:
        result = _run_owned_child([sys.executable, str(Path(__file__).resolve()),
            str(tmp_path), language, decision],
            environment={**source_child_env, 'PYTHONIOENCODING': 'utf-8'}, timeout=40)
    except subprocess.TimeoutExpired as error:
        progress = tmp_path / 'native-profile-restore-progress.jsonl'
        details = progress.read_text(encoding='utf-8') if progress.exists() else 'No child progress was written.'
        raise AssertionError('Owned native child exceeded 40 seconds. Bounded progress:\n'
                             + details[-24000:]) from error
    (tmp_path / 'owned-child-output.txt').write_text(result.stdout + '\n' + result.stderr, encoding='utf-8')
    assert result.returncode == 0, result.stdout + '\n' + result.stderr
    receipt = json.loads((tmp_path / 'native-profile-restore-receipt.json').read_text(encoding='utf-8'))
    assert receipt == {'status': 'PASS', 'language': language, 'decision': decision,
                       'provider_requests': 0, 'task_approval_inherited': False}


def _exercise_native(tmp_path, monkeypatch, language, decision):
    import wx
    from carr_library import providers
    from carr_library.ui import api_connections
    from carr_library.ui.api_connection_labels import UK
    from carr_library.ui.studio_dialog_language import accessible_caption

    # Entire application profile and export are disposable; no user's library,
    # real account, credential vault, provider or installed application is used.
    root = tmp_path / 'owned-application-profile'
    root.mkdir()
    store = providers.ProfileStore(root / 'api-connections.json')
    existing = store.save(providers.ProviderProfile('retained', 'Retained account',
        'openai-compatible', 'http://127.0.0.1:8080/v1', 'retained-model', ('llm',), local=True))
    source_profiles = (
        replace(existing, id='source-local', name='Власна {name} & модель — Ångström',
                model='reviewed-local-model'),
        providers.ProviderProfile('source-remote', 'Remote {account} & профіль',
            'openai-compatible', 'https://example.com/v1', 'reviewed-remote-model', ('llm',)),
    )
    selected_file = tmp_path / 'reviewed-profiles.json'
    selected_file.write_text(json.dumps({'version': 1,
        'profiles': [asdict(profile) for profile in source_profiles]}, ensure_ascii=False), encoding='utf-8')
    before = store.path.read_bytes()
    source_before = selected_file.read_bytes()

    forbidden = Mock(side_effect=AssertionError('Profile import must not execute a provider or open a vault.'))
    monkeypatch.setattr(providers, 'WindowsCredentialVault', forbidden)
    monkeypatch.setattr(providers.ProviderGateway, 'perform', forbidden)
    monkeypatch.setattr(providers.DirectTransport, 'get', forbidden)
    monkeypatch.setattr(providers.DirectTransport, 'post', forbidden)

    app = wx.App.Get() or wx.App(False)
    host = wx.Frame(None, title='Owned profile import keyboard probe', size=(900, 750))
    host.library = SimpleNamespace(root=root)
    host.ui_language = language
    host.Show()
    host.Raise()
    desktop = _WindowsDesktop()
    simulator = _WindowsKeyboard(desktop, wx)
    label = lambda value: UK.get(value, value) if language == 'uk' else value
    outer_title = label('AI and API connections')
    file_title = label('Import profiles without API keys')
    review_title = label('Review imported connection profiles')
    state = {'phase': 'outer', 'active': True, 'outer': None, 'timer': None,
             'review_seen': False, 'file_receipts': [], 'ticks': 0, 'review_reader': None}
    errors, cleanup_timers = [], []
    started = monotonic()
    deadline = started + 25
    original_file_dialog = wx.FileDialog
    diagnostic_lock, diagnostic_done = Lock(), Event()
    progress_path = tmp_path / 'native-profile-restore-progress.jsonl'
    progress_count = [0]

    def journal(event, **details):
        # Written before a modal-producing key and by an independent watchdog.
        # A stopped wx timer is distinguishable from a wrong native window or
        # stuck modifier even when the parent must terminate the child.
        # A watchdog must not send synchronous WM_GETTEXT to a stalled GUI
        # thread, nor hold the journal lock while observing native state.
        native = desktop.snapshot(include_title=event != 'watchdog')
        with diagnostic_lock:
            if progress_count[0] >= 60:
                return
            progress_count[0] += 1
            record = dict(event=event, elapsed_ms=int((monotonic() - started) * 1000),
                phase=state['phase'], ticks=state['ticks'], native=native, **details)
            line = json.dumps(record, ensure_ascii=False)
            with progress_path.open('a', encoding='utf-8') as stream:
                stream.write(line + '\n')
                stream.flush()
            print(line, file=sys.stderr, flush=True)

    def watch_progress():
        previous = 0
        for at in (12, 24, 32):
            if diagnostic_done.wait(at - previous):
                return
            journal('watchdog')
            previous = at

    watcher = Thread(target=watch_progress, name='owned-native-progress', daemon=True)

    class PreparedNativeFileDialog(original_file_dialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            assert self.GetMessage() == file_title
            self.SetPath(str(selected_file))

        def ShowModal(self):
            # The real native modal runs and returns its real keyboard result.
            journal('file-before-modal', prepared_path=self.GetPath() == str(selected_file))
            result = super().ShowModal()
            state['file_receipts'].append((result, self.GetPath()))
            journal('file-returned', modal_result=result)
            return result

    monkeypatch.setattr(wx, 'FileDialog', PreparedNativeFileDialog)

    def outer_dialog():
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and window.GetParent() is host
                     and window.GetTitle() == outer_title and window.IsModal()), None)

    def cleanup():
        # Unwind the innermost real loop first; its parent's modal loop is
        # suspended until it returns. All handles are checked against this host.
        outer = outer_dialog()
        if outer is None:
            return
        journal('cleanup')
        children = desktop.visible_owned(outer.GetHandle())
        if children:
            inner = max(children, key=lambda handle: len(desktop.owners(handle)))
            desktop.close_owned(inner, outer.GetHandle(), refuse=desktop.text(inner) == review_title)
        else:
            outer.EndModal(wx.ID_CANCEL)
        cleanup_timers.append(wx.CallLater(50, cleanup))

    def press(handle, key, *, owner=None, title=None, control=None, focus=None, modifiers=0):
        journal('key-before', expected_handle=handle, key=key, modifiers=modifiers)
        _press_owned(desktop, simulator, handle, key, owner=owner, title=title,
                     control=control, focus=focus, modifiers=modifiers)
        journal('key-submitted', expected_handle=handle, key=key, modifiers=modifiers)

    def finish(outer):
        rows = store.profiles()
        listing = wx.FindWindowByName(label('Saved provider accounts'), outer)
        status = wx.FindWindowByName(label('Connection status'), outer)
        assert selected_file.read_bytes() == source_before
        assert not (root / 'api-operations.sqlite').exists()
        forbidden.assert_not_called()
        if decision != 'confirm':
            assert store.path.read_bytes() == before and rows == (existing,)
            assert listing.GetCount() == 1
        else:
            assert rows[0] == existing and len(rows) == 3 and listing.GetCount() == 3
            imported = rows[1:]
            assert len({profile.id for profile in rows}) == 3
            assert {profile.id for profile in imported}.isdisjoint(
                {existing.id, *(profile.id for profile in source_profiles)})
            for restored, source in zip(imported, source_profiles):
                assert restored == replace(source, id=restored.id)
                assert restored.credential_ref is None and restored.fingerprint != source.fingerprint
                assert any(restored.name in row for row in listing.GetStrings())
                request = providers.ProviderRequest('llm', 'Synthetic task still awaiting approval.')
                with pytest.raises(providers.ProviderError, match='Review and approve the exact task'):
                    api_connections.ConnectionsController(root).run(
                        restored, request, tmp_path / 'never-created.txt', approved=False)
            expected = label('Imported {count} profiles. No requests were sent. '
                'Reconnect external accounts and review each task before running it.').format(count=2)
            assert status.GetValue() == expected
            assert wx.Window.FindFocus() is status
            assert not (tmp_path / 'never-created.txt').exists()
        assert not (root / 'api-operations.sqlite').exists()
        forbidden.assert_not_called()
        state['phase'] = 'closed'
        press(outer.GetHandle(), wx.WXK_ESCAPE, title=outer_title)

    def drive():
        if not state['active']:
            return
        state['ticks'] += 1
        # Schedule before dispatching a key: its handler can enter a nested real
        # modal loop before returning, which still needs the next timer.
        state['timer'] = wx.CallLater(100, drive)
        try:
            if monotonic() >= deadline:
                raise TimeoutError('Owned native profile import exceeded 25 seconds: ' + state['phase'])
            outer = outer_dialog()
            if outer is None:
                return
            handle = outer.GetHandle()
            phase = state['phase']
            if phase == 'outer':
                state['outer'] = outer
                journal('outer-ready', expected_handle=handle)
                button = wx.FindWindowByName(accessible_caption(label('&Import profiles')), outer)
                assert isinstance(button, wx.Button) and button.AcceptsFocusFromKeyboard()
                assert button.GetLabel() == label('&Import profiles') and button.IsShownOnScreen()
                assert outer.GetEscapeId() == wx.ID_CLOSE
                outer.Raise()
                listing = wx.FindWindowByName(label('Saved provider accounts'), outer)
                listing.SetFocus()
                state['phase'] = 'launch'
            elif phase == 'launch':
                listing = wx.FindWindowByName(label('Saved provider accounts'), outer)
                # Show/Raise and wx focus can precede Windows' foreground
                # activation. Wait within the original scenario deadline,
                # sending no key until the exact owned native dialog is ready.
                target = desktop.snapshot()
                if target['foreground'] != handle or not target['focus_inside']:
                    desktop.activate_owned(handle)
                    listing.SetFocus()
                    return
                assert wx.Window.FindFocus() is listing
                state['phase'] = 'file'
                press(handle, ord('I'), title=outer_title, modifiers=wx.MOD_ALT)
            elif phase == 'file':
                target = desktop.snapshot()
                if target['title'] != file_title:
                    return
                journal('file-ready')
                state['phase'] = 'file_closed' if decision == 'file_cancel' else 'review'
                press(target['foreground'], wx.WXK_ESCAPE if decision == 'file_cancel' else wx.WXK_RETURN,
                      owner=handle, title=file_title)
            elif phase == 'file_closed':
                if desktop.snapshot()['foreground'] != handle:
                    return
                assert [result for result, path in state['file_receipts']] == [wx.ID_CANCEL]
                assert not state['review_seen']
                finish(outer)
            elif phase == 'review':
                target = desktop.snapshot()
                if target['title'] != review_title:
                    return
                journal('review-ready')
                choices = desktop.consent_controls(target['foreground'])
                no_button = consent_button(choices, affirmative=False)
                yes_button = consent_button(choices, affirmative=True)
                assert no_button != yes_button
                _require_owned(target, target['foreground'], owner=handle,
                               title=review_title, focus=no_button)
                assert state['file_receipts'] == [(wx.ID_OK, str(selected_file))]
                state['review_handle'] = target['foreground']
                state['review_no_button'] = no_button
                state['review_yes_button'] = yes_button
                journal('review-native-text', observed=desktop.child_text(target['foreground']))
                state['review_reader'] = AccessibleDialogText(pid=os.getpid(),
                    hwnd=target['foreground'], owner=handle, title=review_title)
                state['phase'] = 'review_text'
            elif phase == 'review_text':
                target = desktop.snapshot()
                _require_owned(target, state['review_handle'], owner=handle,
                    title=review_title, focus=state['review_no_button'])
                observation = state['review_reader'].poll()
                if observation is None:
                    return
                receipt, content = observation
                journal('review-accessible-text', receipt=receipt)
                for profile in source_profiles:
                    assert profile.name in content and profile.model in content and profile.endpoint in content, \
                        'The actual accessible review must retain each exact profile name, model and endpoint.'
                notice = label('Add {count} connection profiles?\n\n{profiles}\n\n'
                    'Existing profiles will be kept. Keys and task approvals are not imported. '
                    'Reconnect external accounts before use. Every task still needs separate approval.')
                assert notice.rsplit('\n\n', 1)[1] in content
                assert store.path.read_bytes() == before
                state['review_seen'] = True
                state['phase'] = 'review_yes' if decision == 'confirm' else 'review_closed'
                # Require the actual default No HWND, including TaskDialog ID
                # zero. Tab selects Yes; exact focus is rechecked before Enter.
                press(target['foreground'], wx.WXK_TAB if decision == 'confirm' else wx.WXK_RETURN,
                      owner=handle, title=review_title, focus=state['review_no_button'])
            elif phase == 'review_yes':
                assert store.path.read_bytes() == before
                state['phase'] = 'review_closed'
                press(state['review_handle'], wx.WXK_RETURN, owner=handle,
                      title=review_title, focus=state['review_yes_button'])
            elif phase == 'review_closed':
                if desktop.snapshot()['foreground'] != handle:
                    return
                assert state['review_seen']
                finish(outer)
        except BaseException as exc:
            errors.append(exc)
            journal('failure', error=type(exc).__name__ + ': ' + str(exc))
            state['active'] = False
            state['timer'].Stop()
            cleanup_timers.append(wx.CallLater(50, cleanup))

    state['timer'] = wx.CallLater(100, drive)
    watcher.start()
    try:
        journal('open-settings')
        api_connections.show_api_connections(host)
        journal('settings-returned')
        state['active'] = False
        state['timer'].Stop()
        if errors:
            raise errors[0]
        assert state['phase'] == 'closed'
        assert len(state['file_receipts']) == 1
        forbidden.assert_not_called()
        (tmp_path / 'native-profile-restore-receipt.json').write_text(json.dumps({
            'status': 'PASS', 'language': language, 'decision': decision,
            'provider_requests': 0, 'task_approval_inherited': False}), encoding='utf-8')
    finally:
        diagnostic_done.set()
        state['active'] = False
        state['timer'].Stop()
        for timer in cleanup_timers:
            timer.Stop()
        try:
            if state['review_reader'] is not None:
                state['review_reader'].close()
        finally:
            # A sequence of separately spawned GUI probes must return its
            # foreground permission to their common launcher before retiring.
            # Granting all processes or activating any foreign HWND is forbidden.
            journal('parent-foreground-permission', parent_pid=os.getppid(),
                allowed=_return_foreground_permission(desktop, host.GetHandle()))
            host.Destroy()
            app.ProcessPendingEvents()
            watcher.join(timeout=1)


if __name__ == '__main__':
    assert os.name == 'nt' and len(sys.argv) == 4
    assert sys.argv[2] in ('en', 'uk') and sys.argv[3] in ('file_cancel', 'decline', 'confirm')
    with pytest.MonkeyPatch.context() as native_patches:
        _exercise_native(Path(sys.argv[1]), native_patches, sys.argv[2], sys.argv[3])
