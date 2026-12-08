"""Real Windows Save As modal; owned foreground and OS-injected keys only.

Synthetic files, independent client, no product install or physical/NVDA claim.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace


# Cumulative one-shot UIA calls on the independently verified focused Edit.
# The historical repeated UIA route remains an unmodified positive comparator.
_UIA_STAGES = ('module', 'object', 'focus', 'pid', 'type', 'focus-state',
               'id', 'name', 'pattern', 'query', 'value')


def picker_client(pid, owner, title, mode, target):
    import ctypes as c
    from ctypes import wintypes as w
    provider = os.environ.get('RES13_PICKER_FILENAME_PROVIDER', 'uia')
    stage = ('value' if provider == 'uia-hwnd' else
             provider.removeprefix('uia-stage-') if provider.startswith('uia-stage-') else None)
    if provider not in ('uia', 'uia-mta', 'win32') and stage not in _UIA_STAGES:
        raise ValueError('Unknown independent filename provider')
    apartment = None
    if provider in ('uia', 'uia-mta') or stage:
        # The independent client owns no UI. Measure the actual apartment,
        # not just the requested comtypes initialization flag.
        if 'comtypes' in sys.modules:
            raise RuntimeError('COM was imported before selecting the apartment')
        sys.coinit_flags = 0 if provider == 'uia-mta' else 2
        import comtypes.client
        from comtypes import GUID

        ole = c.WinDLL('ole32')
        ole.CoGetApartmentType.argtypes = [c.POINTER(c.c_int), c.POINTER(c.c_int)]
        ole.CoGetApartmentType.restype = c.c_long
        kind, qualifier = c.c_int(-1), c.c_int(-1)
        hr = ole.CoGetApartmentType(c.byref(kind), c.byref(qualifier))
        assert hr == 0, ('CoGetApartmentType failed', hr)
        expected = (1,) if provider == 'uia-mta' else (0, 3)
        assert kind.value in expected, ('Unexpected COM apartment', kind.value)
        apartment = dict(type=kind.value, qualifier=qualifier.value,
                         requested_flag=sys.coinit_flags)

    u = c.WinDLL('user32', use_last_error=True)
    u.GetForegroundWindow.restype = w.HWND
    u.GetWindow.argtypes = [w.HWND, w.UINT]
    u.GetWindow.restype = w.HWND
    u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    u.IsWindow.argtypes = [w.HWND]
    u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    u.SendInput.argtypes = [w.UINT, c.c_void_p, c.c_int]
    u.SendInput.restype = w.UINT

    class Mouse(c.Structure):
        _fields_ = [('dx', w.LONG), ('dy', w.LONG), ('data', w.DWORD),
                    ('flags', w.DWORD), ('time', w.DWORD), ('extra', w.WPARAM)]

    class Key(c.Structure):
        _fields_ = [('vk', w.WORD), ('scan', w.WORD), ('flags', w.DWORD),
                    ('time', w.DWORD), ('extra', w.WPARAM)]

    class Hardware(c.Structure):
        _fields_ = [('message', w.DWORD), ('low', w.WORD), ('high', w.WORD)]

    class Payload(c.Union):
        _fields_ = [('mouse', Mouse), ('key', Key), ('hardware', Hardware)]

    class Input(c.Structure):
        _fields_ = [('kind', w.DWORD), ('payload', Payload)]

    assert c.sizeof(Input) == (40 if c.sizeof(c.c_void_p) == 8 else 28)

    def owned(hwnd):
        if not hwnd or hwnd == owner:
            return False
        actual = w.DWORD()
        u.GetWindowThreadProcessId(hwnd, c.byref(actual))
        if actual.value != pid:
            return False
        caption = c.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd, caption, len(caption))
        if caption.value != title:
            return False
        ancestor = u.GetWindow(hwnd, 4)  # GW_OWNER
        for _ in range(16):
            if ancestor == owner:
                return True
            if not ancestor:
                break
            ancestor = u.GetWindow(ancestor, 4)
        return False

    def wait(predicate, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            result = predicate()
            if result:
                return result
            time.sleep(.025)
        raise TimeoutError('Owned picker observation timed out')

    def foreground():
        hwnd = u.GetForegroundWindow()
        return hwnd if owned(hwnd) else None

    hwnd = wait(foreground, 15)
    records = dict(title=title, pid=pid, owner=owner, hwnd=int(hwnd),
                   mode=mode, keyboard='SendInput, programmatic')

    def send(keys):
        if foreground() != hwnd:
            raise RuntimeError('Refusing to send keys outside the owned picker')
        batch = (Input * len(keys))()
        for item, (vk, scan, flags) in zip(batch, keys, strict=True):
            item.kind = 1
            item.payload.key = Key(vk, scan, flags, 0, 0)
        if u.SendInput(len(batch), batch, c.sizeof(Input)) != len(batch):
            raise OSError('SendInput did not deliver the complete sequence')

    def chord(mod, key):
        send([(mod, 0, 0), (key, 0, 0), (key, 0, 2), (mod, 0, 2)])

    def press(key):
        send([(key, 0, 0), (key, 0, 2)])

    def win32_filename_reader():
        # Diagnostic comparison: no COM/UIA call into the picker while it is modal.
        class GUIThreadInfo(c.Structure):
            _fields_ = [('cbSize', w.DWORD), ('flags', w.DWORD),
                        ('hwndActive', w.HWND), ('hwndFocus', w.HWND),
                        ('hwndCapture', w.HWND), ('hwndMenuOwner', w.HWND),
                        ('hwndMoveSize', w.HWND), ('hwndCaret', w.HWND),
                        ('rcCaret', w.RECT)]

        u.GetGUIThreadInfo.argtypes = [w.DWORD, c.POINTER(GUIThreadInfo)]
        u.GetGUIThreadInfo.restype = w.BOOL
        u.GetWindowThreadProcessId.restype = w.DWORD
        u.IsChild.argtypes = [w.HWND, w.HWND]
        u.IsChild.restype = w.BOOL
        u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
        u.GetClassNameW.restype = c.c_int
        u.GetDlgCtrlID.argtypes = [w.HWND]
        u.GetDlgCtrlID.restype = c.c_int
        u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                                         w.UINT, w.UINT, c.POINTER(c.c_size_t)]
        u.SendMessageTimeoutW.restype = c.c_ssize_t
        thread = u.GetWindowThreadProcessId(hwnd, None)
        assert thread, 'Owned picker thread missing'

        def focused_edit():
            if foreground() != hwnd:
                return None
            info = GUIThreadInfo()
            info.cbSize = c.sizeof(info)
            if not u.GetGUIThreadInfo(thread, c.byref(info)):
                return None
            edit = info.hwndFocus
            actual = w.DWORD()
            if not edit or not u.IsChild(hwnd, edit):
                return None
            if not u.GetWindowThreadProcessId(edit, c.byref(actual)) or actual.value != pid:
                return None
            name = c.create_unicode_buffer(128)
            if not u.GetClassNameW(edit, name, len(name)) or name.value.casefold() != 'edit':
                return None
            if u.GetDlgCtrlID(edit) != 1001:
                return None
            return edit

        def exact_path():
            edit = focused_edit()
            if not edit:
                return False
            buf = c.create_unicode_buffer(32768)
            result = c.c_size_t()
            # WM_GETTEXT is a system-marshalled message; bounded, no input mutation.
            if not u.SendMessageTimeoutW(edit, 0x000D, len(buf), c.addressof(buf),
                                         0x0002, 500, c.byref(result)):
                return False
            return (result.value == len(target.encode('utf-16-le')) // 2 and
                    buf.value == target and focused_edit() == edit)

        return focused_edit, exact_path

    records['filename_provider'] = provider
    records['com_apartment'] = apartment
    records['uia_stage_calls'] = []
    records['uia_stage_values'] = {}

    def staged_uia():
        # A Win32 read has already established the exact UTF-16 value and
        # ownership. Every stage is a single prefix of the same COM sequence.
        # Do not retry COM calls or suppress exceptions: the parent log is
        # independently checked for 0x8001010d even if pytest exits zero.
        assert stage in _UIA_STAGES and exact_path()
        limit = _UIA_STAGES.index(stage) + 1
        calls, values = records['uia_stage_calls'], records['uia_stage_values']

        def call(name, operation):
            assert name == _UIA_STAGES[len(calls)]
            start = time.monotonic_ns()
            result = operation()
            calls.append(dict(name=name, elapsed_ns=time.monotonic_ns() - start))
            return result

        library = call('module', lambda: comtypes.client.GetModule('UIAutomationCore.dll'))
        if limit >= 2:
            automation = call('object', lambda: comtypes.client.CreateObject(
                GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'), interface=library.IUIAutomation))
            assert automation
        if limit >= 3:
            if provider == 'uia-hwnd':
                verified_hwnd = focused_edit()
                assert verified_hwnd and exact_path()
                element = call('focus', lambda: automation.ElementFromHandle(verified_hwnd))
                assert focused_edit() == verified_hwnd
                records['uia_element_acquisition'] = 'ElementFromHandle'
            else:
                element = call('focus', automation.GetFocusedElement)
                records['uia_element_acquisition'] = 'GetFocusedElement'
            assert element
        if limit >= 4:
            values['pid'] = int(call('pid', lambda: element.CurrentProcessId))
            assert values['pid'] == pid
        if limit >= 5:
            values['type'] = int(call('type', lambda: element.CurrentControlType))
            assert values['type'] == 50004
        if limit >= 6:
            values['focus-state'] = bool(call('focus-state', lambda: element.CurrentHasKeyboardFocus))
            assert values['focus-state']
        if limit >= 7:
            values['id'] = str(call('id', lambda: element.CurrentAutomationId))
            assert values['id'] == '1001'
        if limit >= 8:
            values['name'] = str(call('name', lambda: element.CurrentName))
            assert values['name'].strip().rstrip(':').casefold() == 'file name'
        if limit >= 9:
            pattern = call('pattern', lambda: element.GetCurrentPattern(10002))
            assert pattern
        if limit >= 10:
            value_pattern = call('query', lambda: pattern.QueryInterface(library.IUIAutomationValuePattern))
            assert value_pattern
        if limit >= 11:
            values['value'] = str(call('value', lambda: value_pattern.CurrentValue))
            assert values['value'] == target
        assert exact_path(), 'UIA stage changed the focused filename'
        assert [x['name'] for x in calls] == list(_UIA_STAGES[:limit])

    try:
        if mode == 'accept' and provider in ('uia', 'uia-mta'):
            library = comtypes.client.GetModule('UIAutomationCore.dll')
            automation = comtypes.client.CreateObject(
                GUID('{ff48dba4-60ef-4201-aa87-54103eef594e}'),
                interface=library.IUIAutomation)
            # Windows' own File name accelerator; not a product menu command.
            chord(0x12, ord('N'))

            def filename():
                if foreground() != hwnd:
                    return None
                element = automation.GetFocusedElement()
                if (element.CurrentProcessId != pid or
                        element.CurrentControlType != 50004 or
                        not element.CurrentHasKeyboardFocus):
                    return None
                identity = str(element.CurrentAutomationId)
                name = str(element.CurrentName).strip().rstrip(':').casefold()
                if identity != '1001' and name != 'file name':
                    return None
                return element

            edit = wait(filename)
            records['filename_name'] = edit.CurrentName
            records['filename_automation_id'] = edit.CurrentAutomationId
        elif mode == 'accept':
            filename, exact_path = win32_filename_reader()
            chord(0x12, ord('N'))
            edit = wait(filename)
            records['filename_hwnd'] = int(edit)
            records['filename_control_id'] = 1001

        if mode == 'accept':
            chord(0x11, ord('A'))
            units = target.encode('utf-16-le')
            keys = []
            for offset in range(0, len(units), 2):
                unit = int.from_bytes(units[offset:offset+2], 'little')
                keys.extend(((0, unit, 4), (0, unit, 6)))
            send(keys)

            if provider in ('uia', 'uia-mta'):
                def exact_path():
                    element = filename()
                    if element is None:
                        return False
                    pattern = element.GetCurrentPattern(10002)
                    if not pattern:
                        return False
                    value = pattern.QueryInterface(library.IUIAutomationValuePattern).CurrentValue
                    return value == target

            wait(exact_path)
            if stage:
                staged_uia()
            records['typed_path'] = target
            press(0x0D)
        elif mode == 'cancel':
            press(0x1B)
        else:
            raise ValueError('Unknown picker action')
        wait(lambda: not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd))
        records['picker_closed'] = True
        print(json.dumps(records, ensure_ascii=True), flush=True)
        return 0
    finally:
        # Cleanup is restricted to this exact verified, process-owned dialog.
        if owned(hwnd) and u.IsWindow(hwnd) and u.IsWindowVisible(hwnd):
            if foreground() == hwnd:
                press(0x1B)
                time.sleep(.25)
            if owned(hwnd) and u.IsWindow(hwnd) and u.IsWindowVisible(hwnd):
                u.PostMessageW(hwnd, 0x0010, 0, 0)


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == '--picker-client':
    raise SystemExit(picker_client(int(sys.argv[2]), int(sys.argv[3]), *sys.argv[4:]))


import pytest


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('mode', ['cancel', 'accept'])
def test_native_save_as_modal(tmp_path, language, mode):
    assert sys.platform == 'win32', 'Actual Windows desktop required'
    import wx
    from carr_library.audio.voiceworkshop_review import VoiceWorkshopReview
    from carr_library.ui import voice_corpus_dialog as ui
    from probe_native_voice_corpus import NAMES

    assert Path(ui.__file__).resolve().is_relative_to(Path.cwd().resolve() / 'src')
    app = wx.GetApp() or wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = wx.Frame(None, title='Synthetic Save As host', size=(900, 750))
    frame.ui_language = language
    frame.Show()
    frame.Raise()
    app.Yield()
    simulator = wx.UIActionSimulator()
    audio = tmp_path / 'Audio'
    audio.mkdir()
    original = tmp_path / 'Candidate.json'
    old = tmp_path / 'Reviewed.json'
    target = tmp_path / 'New копія {literal}.json'
    row = dict(id='sample-1', session='session', speaker='Speaker',
               language_id='en-us', text='Verbatim words', review_status='pending',
               audio_path=str(audio / 'Original.wav'),
               speaker_verified=False, text_verified=False, clean_verified=False)
    original.write_text(json.dumps([row]), encoding='utf-8')
    source_bytes = original.read_bytes()
    review = VoiceWorkshopReview(original, audio)
    review.save(old)
    old_bytes = old.read_bytes()
    names = NAMES[language]
    title = ('Зберегти нову перевірену копію VoiceWorkshop' if language == 'uk'
             else 'Save a new reviewed VoiceWorkshop copy')
    changed = 'Exact unsaved text Україна {literal}'
    errors, records = [], []

    def modal():
        return next((w for w in wx.GetTopLevelWindows()
                     if isinstance(w, wx.Dialog) and w.GetTitle() == names[0]
                     and w.IsModal() and w.IsShown()), None)

    def pump(predicate, seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.Yield()
            if predicate():
                return True
            wx.MilliSleep(15)
        return bool(predicate())

    def abort():
        errors.append('native save-as watchdog')
        dialog = modal()
        if dialog:
            dialog.EndModal(wx.ID_CANCEL)

    # Do not dispatch the Save As command from inside a nested app.Yield().
    # The independent picker process runs while the ordinary modal event loop
    # dispatches the keyboard event. Poll only through scheduled callbacks.
    proc = poll_timer = dialog = transcript = status = receipt = None
    deadline = None
    phase = 'picker'

    def fail(exc):
        errors.append(repr(exc))
        if dialog is not None and dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    def schedule_poll():
        nonlocal poll_timer
        assert time.monotonic() < deadline, 'picker or focus deadline'
        poll_timer = wx.CallLater(25, poll)

    def poll():
        nonlocal receipt, phase
        try:
            if phase == 'picker':
                if proc.poll() is None:
                    schedule_poll()
                    return
                if receipt is None:
                    out, err = proc.communicate(timeout=3)
                    assert proc.returncode == 0, (out, err)
                    receipt = json.loads(out)
                    assert receipt['picker_closed'] and receipt['mode'] == mode
                    assert receipt['filename_provider'] == os.environ.get('RES13_PICKER_FILENAME_PROVIDER', 'uia')
                    provider = receipt['filename_provider']
                    apartment = receipt['com_apartment']
                    if provider == 'uia-mta':
                        assert apartment['type'] == 1 and apartment['requested_flag'] == 0
                    elif provider in ('uia', 'uia-hwnd') or provider.startswith('uia-stage-'):
                        assert apartment['type'] in (0, 3) and apartment['requested_flag'] == 2
                    else:
                        assert apartment is None
                    calls = receipt['uia_stage_calls']
                    if (provider.startswith('uia-stage-') or provider == 'uia-hwnd') and mode == 'accept':
                        stage = 'value' if provider == 'uia-hwnd' else provider.removeprefix('uia-stage-')
                        if provider == 'uia-hwnd':
                            assert receipt['uia_element_acquisition'] == 'ElementFromHandle'
                        assert [x['name'] for x in calls] == list(_UIA_STAGES[:_UIA_STAGES.index(stage) + 1])
                        assert all(type(x['elapsed_ns']) is int and x['elapsed_ns'] >= 0 for x in calls)
                    else:
                        assert calls == []
                    records.append(receipt)
                if mode == 'accept':
                    if not (target.exists() and wx.Window.FindFocus() == status):
                        schedule_poll()
                        return
                    assert receipt['typed_path'] == str(target)
                    assert review.output == target and not review.dirty
                    assert json.loads(target.read_text(encoding='utf-8'))[0]['text'] == changed
                    assert str(target) in status.GetValue()
                    # Independently confirm the complete saved-path status.
                    from probe_literature_matrix_providers import observe
                    targets = [dict(control=names[5], hwnd=int(status.GetHandle()),
                                    value_pattern='multiline', expected_value=status.GetValue())]
                    observed, = observe(app, targets, 10)
                    for provider in ('uia', 'msaa'):
                        value = observed[provider]['value_observation']
                        assert value['result'] == 'OBSERVED' and value['complete'] is True
                        assert value['value'].replace('\r\n', '\n') == status.GetValue()
                    records.append(observed)
                    assert simulator.Char(wx.WXK_ESCAPE)
                    return
                if wx.Window.FindFocus() != transcript:
                    schedule_poll()
                    return
                assert transcript.GetValue() == changed and review.row(0) == row
                assert not review.dirty and review.output == old and not target.exists()
                # Only a separate explicit Ctrl+S may commit the remaining edit.
                phase = 'saved-old'
                assert simulator.Char(ord('S'), wx.MOD_CONTROL)
                schedule_poll()
                return
            assert phase == 'saved-old'
            if not (wx.Window.FindFocus() == status
                    and json.loads(old.read_text(encoding='utf-8'))[0]['text'] == changed):
                schedule_poll()
                return
            assert simulator.Char(wx.WXK_ESCAPE)
        except BaseException as exc:
            fail(exc)

    def inspect():
        nonlocal proc, dialog, transcript, status, deadline
        try:
            dialog = modal()
            assert dialog is not None
            controls = {w.GetName(): w for w in dialog.GetChildren()
                        if isinstance(w, wx.TextCtrl)}
            transcript, status = controls[names[4]], controls[names[5]]
            transcript.ChangeValue(changed)
            transcript.SetFocus()
            assert pump(lambda: wx.Window.FindFocus() == transcript)
            proc = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', str(Path(__file__).resolve()),
                '--picker-client', str(os.getpid()), str(int(dialog.GetHandle())), title, mode, str(target)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
            deadline = time.monotonic() + 45
            assert simulator.Char(ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            schedule_poll()
        except BaseException as exc:
            fail(exc)

    timer = wx.CallLater(120, inspect)
    watchdog = wx.CallLater(90000, abort)
    try:
        ui.show_voice_corpus_review(SimpleNamespace(dialog=frame, operation_progress=None), review)
        assert not errors, errors
        assert original.read_bytes() == source_bytes
        if mode == 'accept':
            assert old.read_bytes() == old_bytes
            reopened = VoiceWorkshopReview(target, audio, continue_copy=True)
        else:
            assert not target.exists()
            reopened = VoiceWorkshopReview(old, audio, continue_copy=True)
        assert reopened.row(0)['text'] == changed
        assert pump(lambda: modal() is None)
        evidence = dict(language=language, mode=mode, observations=records,
                        physical_keyboard='NOT_RUN', actual_nvda='NOT_RUN',
                        installed_application='NOT_RUN')
        receipt_dir = os.environ.get('RES13_PICKER_RECEIPT_DIR')
        if receipt_dir:
            destination = Path(receipt_dir) / f'{language}-{mode}.json'
            with destination.open('x', encoding='utf-8') as stream:
                json.dump(evidence, stream, ensure_ascii=True, indent=2)
        print(json.dumps(evidence, ensure_ascii=True))
    finally:
        timer.Stop()
        watchdog.Stop()
        if poll_timer is not None:
            poll_timer.Stop()
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        frame.Destroy()
        app.Yield()
        del activation
