"""Real Windows Save As modal; owned foreground and OS-injected keys only.

Synthetic files, independent client, no product install or physical/NVDA claim.
"""
import json
import ntpath
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace


def unicode_input_keys(text):
    """Preserve complete UTF-16 units for actual SendInput Unicode events."""
    units = text.encode('utf-16-le')
    keys = []
    for offset in range(0, len(units), 2):
        unit = int.from_bytes(units[offset:offset+2], 'little')
        keys.extend(((0, unit, 4), (0, unit, 6)))
    return keys


def checked_text_entry(target, *, clear, send_text, read_value, wait, clock=time.monotonic):
    """Bound input and require each observed prefix; do not repair lost text."""
    if type(target) is not str or not 1 <= len(target) <= 8192 or '\x00' in target:
        raise ValueError('A bounded synthetic filename value is required.')
    deadline, observed, checks = clock() + 20, None, 0

    def require(expected):
        nonlocal observed, checks
        def exact():
            nonlocal observed
            observed = read_value()
            return observed == expected
        try:
            remaining = deadline - clock()
            if (remaining <= 0 or not wait(exact, min(8, remaining))
                    or clock() >= deadline):
                raise TimeoutError('The checked text deadline expired.')
        except TimeoutError as error:
            difference = None
            if type(observed) is str:
                difference = next((index for index, (a, b) in
                    enumerate(zip(expected, observed)) if a != b),
                    min(len(expected), len(observed)) if expected != observed else None)
            def excerpt(value):
                if type(value) is not str:
                    return None
                return value if len(value) <= 32 else value[:16] + '…' + value[-16:]
            diagnostic = {'stage': 'owned filename text entry',
                'expected_length': len(expected), 'expected_value': excerpt(expected),
                'expected_value_truncated': len(expected) > 32,
                'observed_length': len(observed) if type(observed) is str else None,
                'observed_value': excerpt(observed),
                'observed_value_truncated': type(observed) is str and len(observed) > 32,
                'first_differing_index': difference, 'target_length': len(target),
                'completed_checks': checks}
            raise TimeoutError('Native filename text did not match: '
                               + json.dumps(diagnostic, ensure_ascii=True)) from error
        checks += 1

    clear()
    require('')
    chunks = 0
    for offset in range(0, len(target), 32):
        if clock() >= deadline:
            raise TimeoutError('Native filename text entry expired before the next chunk.')
        chunk = target[offset:offset + 32]
        send_text(chunk)
        require(target[:offset + len(chunk)])
        chunks += 1
    return {'text_entry': 'SendInput, checked Unicode chunks',
            'text_entry_checks': checks, 'text_entry_chunks': chunks,
            'typed_path_chars': len(target),
            'typed_path_utf16_units': len(target.encode('utf-16-le')) // 2}


def directory_observation_matches(record, *, pid, directory):
    """Require the actual owned address edit, distinct from File name."""
    if (type(record) is not dict or type(pid) is not int or pid <= 0
            or type(directory) is not str or not ntpath.isabs(directory)):
        return False
    for key in ('filename_runtime_id', 'address_runtime_id'):
        value = record.get(key)
        if (type(value) is not list or not 2 <= len(value) <= 16
                or any(type(item) is not int for item in value)):
            return False
    value = record.get('address_value')
    name = record.get('address_name')
    return (type(record.get('address_pid')) is int and record['address_pid'] == pid
        and type(record.get('address_control_type')) is int and record['address_control_type'] == 50004
        and record.get('address_focused') is True
        and record['filename_runtime_id'] != record['address_runtime_id']
        and type(name) is str and bool(name)
        and (record.get('address_automation_id') == '41477'
             or name.strip().rstrip(':').casefold() == 'address')
        and type(value) is str and ntpath.isabs(value)
        and ntpath.normcase(ntpath.normpath(value)) == ntpath.normcase(ntpath.normpath(directory)))


def picker_client(pid, owner, title, mode, target, *, checked_text=False, directory=None):
    import ctypes as c
    from ctypes import wintypes as w
    import comtypes.client
    from comtypes import GUID

    if directory is not None:
        selected = Path(directory).resolve(strict=True)
        if (not checked_text or not selected.is_dir()
                or len(str(selected).encode('utf-16-le')) // 2 > 259):
            raise ValueError('Checked native navigation needs one bounded existing directory.')
        directory = str(selected)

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

    try:
        if mode == 'accept':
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
            def value():
                element = filename()
                if element is None:
                    return None
                pattern = element.GetCurrentPattern(10002)
                if not pattern:
                    return None
                return pattern.QueryInterface(library.IUIAutomationValuePattern).CurrentValue

            if checked_text:
                def clear():
                    chord(0x11, ord('A'))
                    press(0x08)
                if directory is not None:
                    filename_runtime = list(edit.GetRuntimeId())
                    navigation = checked_text_entry(directory, clear=clear,
                        send_text=lambda text: send(unicode_input_keys(text)),
                        read_value=value, wait=wait)
                    wait(lambda: value() == directory)
                    press(0x0D)
                    # Alt+D exposes the address edit after real folder
                    # navigation. Its identity must differ from File name.
                    chord(0x12, ord('D'))
                    address = {}
                    def address_ready():
                        if foreground() != hwnd:
                            return False
                        element = automation.GetFocusedElement()
                        address.update(filename_runtime_id=filename_runtime,
                            address_runtime_id=list(element.GetRuntimeId()),
                            address_pid=element.CurrentProcessId,
                            address_control_type=element.CurrentControlType,
                            address_focused=bool(element.CurrentHasKeyboardFocus),
                            address_name=str(element.CurrentName),
                            address_automation_id=str(element.CurrentAutomationId))
                        if (element.CurrentControlType != 50004
                                or element.CurrentProcessId != pid
                                or not element.CurrentHasKeyboardFocus):
                            return False
                        pattern = element.GetCurrentPattern(10002)
                        if not pattern:
                            return False
                        address['address_value'] = pattern.QueryInterface(
                            library.IUIAutomationValuePattern).CurrentValue
                        return directory_observation_matches(address, pid=pid, directory=directory)
                    try:
                        wait(address_ready)
                    except TimeoutError as error:
                        diagnostic = {key: (item[:32] if type(item) is str else item)
                                      for key, item in address.items()}
                        diagnostic['expected_directory'] = directory[:32]
                        raise TimeoutError('Owned native directory was not observed: '
                            + json.dumps(diagnostic, ensure_ascii=True)) from error
                    records['directory_navigation'] = dict(navigation, **address,
                        typed_directory=directory, keyboard='File name Enter; Alt+D address observation')
                    chord(0x12, ord('N'))
                    edit = wait(filename)
                    records['filename_name'] = edit.CurrentName
                    records['filename_automation_id'] = edit.CurrentAutomationId
                records.update(checked_text_entry(target, clear=clear,
                    send_text=lambda text: send(unicode_input_keys(text)),
                    read_value=value, wait=wait))
            else:
                # Preserve the already qualified single-path Save As route.
                chord(0x11, ord('A'))
                send(unicode_input_keys(target))

            wait(lambda: value() == target)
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
    arguments, directory = sys.argv[2:], None
    if len(arguments) >= 2 and arguments[-2] == '--directory':
        directory = arguments[-1]
        arguments = arguments[:-2]
    checked_text = bool(arguments and arguments[-1] == '--checked-text')
    arguments = arguments[:-1] if checked_text else arguments
    if len(arguments) != 5:
        raise SystemExit('Expected owned PID, owner, title, mode and target.')
    raise SystemExit(picker_client(int(arguments[0]), int(arguments[1]), *arguments[2:],
                                  checked_text=checked_text, directory=directory))


import os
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

    def inspect():
        dialog = modal()
        proc = None
        try:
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
            assert simulator.Char(ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            assert pump(lambda: proc.poll() is not None, 45), 'picker client deadline'
            out, err = proc.communicate(timeout=3)
            assert proc.returncode == 0, (out, err)
            receipt = json.loads(out)
            assert receipt['picker_closed'] and receipt['mode'] == mode
            records.append(receipt)
            if mode == 'accept':
                assert pump(lambda: target.exists() and wx.Window.FindFocus() == status)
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
            else:
                assert pump(lambda: wx.Window.FindFocus() == transcript)
                assert transcript.GetValue() == changed and review.row(0) == row
                assert not review.dirty and review.output == old and not target.exists()
                # The remaining edit is committed to the existing copy only by explicit Ctrl+S.
                assert simulator.Char(ord('S'), wx.MOD_CONTROL)
                assert pump(lambda: wx.Window.FindFocus() == status
                            and json.loads(old.read_text(encoding='utf-8'))[0]['text'] == changed)
                assert simulator.Char(wx.WXK_ESCAPE)
        except BaseException as exc:
            errors.append(repr(exc))
            if dialog is not None and dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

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
        print(json.dumps(dict(language=language, mode=mode, observations=records,
              physical_keyboard='NOT_RUN', actual_nvda='NOT_RUN',
              installed_application='NOT_RUN'), ensure_ascii=True))
    finally:
        timer.Stop()
        watchdog.Stop()
        frame.Destroy()
        app.Yield()
        del activation
