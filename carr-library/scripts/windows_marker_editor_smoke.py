"""Real Windows marker form and current Studio history/backup acceptance.

Synthetic content only. Actual PCM/cache proof is a separate required suite.
The form is driven by native wx command events on separate event turns.
"""
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback

ACTIONS = ["add","edit","no-op","cancel","remove-no","remove-yes","restored"]
EXPECTED_CHECKS = ["add: owned named controls","add: exact native result","add: modal Destroy acknowledged","edit: owned named controls","edit: exact native result","edit: modal Destroy acknowledged","no-op: owned named controls","no-op: exact native result","no-op: modal Destroy acknowledged","cancel: owned named controls","cancel: exact native result","cancel: modal Destroy acknowledged","remove-no: owned named controls","remove-no: exact native result","remove-no: modal Destroy acknowledged","remove-yes: owned named controls","remove-yes: exact native result","remove-yes: modal Destroy acknowledged","restored: owned named controls","restored: exact native result","restored: modal Destroy acknowledged","invalid marker position retains modal","marker numeric field keeps native focus","remove-no: native question defaults to No","remove-no: explicit native answer","remove-yes: native question defaults to No","remove-yes: explicit native answer","saved baseline has no marker metadata","native add uses one saved draft revision","native edit retains marker identity and one revision","native no-op keeps saved bytes and history","native cancel keeps saved bytes and history","native No keeps saved bytes and history","native Yes removes only marker metadata","normal undo restores the saved marker","read-only backup verification preserves source project","complete library restore preserves marker plan and history","restored native form preserves selected marker","restored current draft undo and redo remain valid","parent Destroy event and HWND closure acknowledged"]


class NativeQuestions:
    """Use only a visible question owned by the captured current marker modal."""
    def __init__(self):
        self.api = ctypes.WinDLL('user32', use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        for name in ('IsWindow', 'IsWindowVisible', 'IsWindowEnabled'):
            function = getattr(self.api, name)
            function.argtypes, function.restype = [wintypes.HWND], wintypes.BOOL
        self.api.GetFocus.argtypes, self.api.GetFocus.restype = [], wintypes.HWND
        self.api.SetActiveWindow.argtypes, self.api.SetActiveWindow.restype = [wintypes.HWND], wintypes.HWND
        self.api.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.api.GetWindow.restype = wintypes.HWND
        self.api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.api.GetWindowThreadProcessId.restype = wintypes.DWORD
        for name in ('GetWindowTextW', 'GetClassNameW'):
            function = getattr(self.api, name)
            function.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            function.restype = ctypes.c_int
        self.api.IsChild.argtypes, self.api.IsChild.restype = [wintypes.HWND, wintypes.HWND], wintypes.BOOL
        self.api.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]
        self.api.EnumWindows.restype = wintypes.BOOL
        self.api.EnumChildWindows.argtypes = [wintypes.HWND, self.callback, wintypes.LPARAM]
        self.api.EnumChildWindows.restype = wintypes.BOOL
        self.api.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.api.SendMessageW.restype = wintypes.LPARAM

    def own_process(self, handle):
        process = wintypes.DWORD()
        self.api.GetWindowThreadProcessId(handle, ctypes.byref(process))
        return process.value == os.getpid()

    def owner_reaches(self, handle, expected):
        owner = self.api.GetWindow(handle, 4)
        for _ in range(16):
            if not owner or owner == expected:
                return owner == expected
            owner = self.api.GetWindow(owner, 4)
        return False

    def question(self, modal_handle):
        if not modal_handle or not self.api.IsWindow(modal_handle):
            return None
        matches, errors = [], []
        visited = 0

        @self.callback
        def visit(handle, unused):
            nonlocal visited
            try:
                visited += 1
                if visited > 4096:
                    raise AssertionError('The native top-level window bound was exceeded.')
                if not self.api.IsWindowVisible(handle) or not self.own_process(handle):
                    return True
                title = ctypes.create_unicode_buffer(256)
                count = self.api.GetWindowTextW(handle, title, len(title))
                if (0 < count < len(title) - 1 and title.value == 'Remove scene marker'
                        and self.owner_reaches(handle, modal_handle)):
                    matches.append(handle)
                return True
            except BaseException as error:
                errors.append(error)
                return False

        self.api.EnumWindows(visit, 0)
        if errors:
            raise errors[0]
        if len(matches) > 1:
            raise AssertionError('More than one current owned marker question exists.')
        return matches[0] if matches else None

    def button(self, question, label):
        if label not in ('Yes', 'No'):
            raise ValueError('Only the explicit native Yes or No button is admitted.')
        if not question or not self.api.IsWindow(question) or not self.own_process(question):
            return None
        matches, errors = [], []
        visited = 0

        @self.callback
        def visit(child, unused):
            nonlocal visited
            try:
                visited += 1
                if visited > 128:
                    raise AssertionError('The marker question has too many descendants.')
                if (not self.api.IsChild(question, child) or not self.api.IsWindowVisible(child)
                        or not self.api.IsWindowEnabled(child)):
                    return True
                if not self.own_process(child):
                    raise AssertionError('The marker question has a foreign descendant.')
                kind = ctypes.create_unicode_buffer(64)
                if self.api.GetClassNameW(child, kind, len(kind)) <= 0:
                    raise OSError(ctypes.get_last_error(), 'Cannot inspect the native button class.')
                if kind.value != 'Button':
                    return True
                text = ctypes.create_unicode_buffer(64)
                count = self.api.GetWindowTextW(child, text, len(text))
                if 0 < count < len(text) - 1 and text.value in (label, '&' + label):
                    matches.append(child)
                return True
            except BaseException as error:
                errors.append(error)
                return False

        self.api.EnumChildWindows(question, visit, 0)
        if errors:
            raise errors[0]
        if len(matches) > 1:
            raise AssertionError('The marker question has ambiguous ' + label + ' buttons.')
        if not matches:
            return None
        button = matches[0]
        if not self.api.IsWindow(button) or not self.api.IsChild(question, button):
            raise AssertionError('The selected native question button disappeared.')
        return button

    def answer(self, modal_handle, question, label):
        if self.question(modal_handle) != question:
            raise AssertionError('The captured marker question changed before the explicit answer.')
        button = self.button(question, label)
        if button is None:
            raise AssertionError('The explicit native marker answer is unavailable.')
        self.api.SetActiveWindow(question)
        self.api.SendMessageW(button, 0x00F5, 0, 0)


def settle_windows(application, native_loop, predicate, *, seconds=5):
    """Pump only outside event callbacks; observe actual destruction, not a flag."""
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        application.ProcessPendingEvents()
        native_loop.ProcessIdle()
        application.Yield()
        if predicate():
            return
        sleep(.005)
    raise TimeoutError('An owned native marker window did not settle.')


def drive_editor(wx, application, native_loop, native, frame, controller, action, record):
    from carr_library.ui.audio_markers import show_marker_editor

    editor = controller.marker_editor(controller.marker_snapshot())
    plan = editor.plan
    selected_id = plan.markers[0].id if plan.markers else None
    state = {'active': True, 'phase': 'opening', 'ready': None, 'submitted': False,
             'modal_handle': None, 'modal_id': None, 'destroyed': False, 'question_answered': False}
    timers, failures = [], []
    deadline = monotonic() + 15

    def current():
        controller._assert_marker_snapshot(editor.fingerprint)

    def fail(error):
        failures.append(error)
        state['active'] = False
        handle = state['modal_handle']
        try:
            question = native.question(handle)
            if question is not None and native.button(question, 'No') is not None:
                native.answer(handle, question, 'No')
        except BaseException as cleanup_error:
            print('Native marker question cleanup:', type(cleanup_error).__name__, str(cleanup_error), flush=True)
        ready = state['ready']
        if ready is not None:
            dialog = ready[0]
            if dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)

    def schedule(callback=None):
        if state['active']:
            timers.append(wx.CallLater(25, poll if callback is None else callback))

    def destroyed(event):
        if event.GetId() == state['modal_id']:
            state['destroyed'] = True
        event.Skip()

    def ready(dialog, controls, buttons, status):
        if not state['active']:
            return
        state['modal_handle'] = int(dialog.GetHandle())
        state['modal_id'] = dialog.GetId()
        dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        state['ready'] = (dialog, controls, buttons, status)

    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled(), 'An enabled actual marker button is required.'
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event), 'The native marker event was not handled.'

    def question_poll():
        if not state['active'] or state['question_answered']:
            return
        try:
            if monotonic() >= deadline:
                raise TimeoutError('The actual marker question did not become ready.')
            question = native.question(state['modal_handle'])
            if question is None:
                schedule(question_poll)
                return
            no, yes = native.button(question, 'No'), native.button(question, 'Yes')
            if no is None or yes is None or native.api.GetFocus() != no:
                schedule(question_poll)
                return
            record(action + ': native question defaults to No')
            answer = 'Yes' if action == 'remove-yes' else 'No'
            state['question_answered'] = True
            native.answer(state['modal_handle'], question, answer)
            record(action + ': explicit native answer')
        except BaseException as error:
            fail(error)

    def poll():
        if not state['active']:
            return
        try:
            if monotonic() >= deadline:
                raise TimeoutError('Native marker form timed out: ' + action + '/' + state['phase'])
            if state['ready'] is None:
                schedule()
                return
            dialog, controls, buttons, status = state['ready']
            if not dialog.IsModal() or not dialog.IsShown():
                schedule()
                return
            assert dialog.GetParent() is frame and native.own_process(state['modal_handle'])
            current()
            if state['phase'] == 'opening':
                assert dialog.GetName() == 'Scene markers'
                assert {name: controls[name].GetName() for name in controls} == {
                    'scene': 'Marker scene', 'marker': 'Existing scene marker',
                    'label': 'Marker name', 'position': 'Position in scene, seconds'}
                assert status.GetName() == 'Scene marker editing status'
                assert {name: buttons[name].GetName() for name in buttons} == {
                    'add': 'Add scene marker', 'edit': 'Save marker settings', 'remove': 'Remove scene marker'}
                if selected_id is None:
                    assert controls['marker'].GetSelection() == -1
                    assert not buttons['edit'].IsEnabled() and not buttons['remove'].IsEnabled()
                else:
                    assert controls['marker'].GetSelection() == 0
                    assert controls['label'].GetValue() == plan.markers[0].label
                    assert buttons['edit'].IsEnabled() and buttons['remove'].IsEnabled()
                record(action + ': owned named controls')
                if action == 'add':
                    controls['label'].SetValue('Review \u041f\u0435\u0440\u0448\u0430 \u010falej')
                    controls['position'].SetValue('-1')
                    press(buttons['add'])
                    assert dialog.IsShown() and status.GetValue() != 'No audio is changed by a marker edit.'
                    record('invalid marker position retains modal')
                    controls['position'].SetValue('.12501')
                    controls['position'].SetFocus()
                    state['phase'] = 'focus'
                    schedule()
                    return
                if action == 'edit':
                    controls['label'].SetValue('Reviewed marker')
                    controls['position'].SetValue('1.25')
                elif action == 'cancel':
                    controls['label'].SetValue('Unaccepted change')
                elif action in ('remove-no', 'remove-yes'):
                    state['phase'] = 'question'
                    schedule(question_poll)
                    press(buttons['remove'])
                    if failures:
                        return
                    assert state['question_answered']
                    if action == 'remove-no':
                        assert dialog.IsShown()
                        state['phase'] = 'cancel-after-no'
                        schedule()
                        return
                    assert not dialog.IsShown()
                    state['submitted'] = True
                    return
            elif state['phase'] == 'focus':
                assert wx.Window.FindFocus() is controls['position'], 'The marker numeric field lost native focus.'
                record('marker numeric field keeps native focus')
            elif state['phase'] != 'cancel-after-no':
                raise AssertionError('Unexpected native marker phase: ' + state['phase'])
            chosen = ('edit' if action == 'no-op' else action)
            if action in ('cancel', 'remove-no', 'restored'):
                button = dialog.FindWindowById(wx.ID_CANCEL, dialog)
                assert button.GetName() == 'Close marker editor'
            else:
                button = buttons[chosen]
            press(button)
            assert not dialog.IsShown(), 'The marker operation did not close the accepted modal.'
            state['submitted'] = True
        except BaseException as error:
            fail(error)

    schedule()
    result = None
    primary_failure = None
    try:
        result = show_marker_editor(frame, plan, selected_id=selected_id, current=current, on_ready=ready)
        if failures:
            raise failures[0]
        assert state['submitted'], 'The real marker modal returned before its intended native action.'
        if action in ('cancel', 'remove-no', 'restored'):
            assert result is None
        else:
            expected_action = 'edit' if action == 'no-op' else 'remove' if action == 'remove-yes' else action
            assert result['action'] == expected_action
            if action == 'add':
                assert result == {'action': 'add', 'scene_id': plan.scenes[0].id,
                                  'position': .125, 'label': 'Review \u041f\u0435\u0440\u0448\u0430 \u010falej'}
            elif action in ('edit', 'no-op'):
                assert result['marker_id'] == selected_id
                assert result['position'] == 1.25 and result['label'] == 'Reviewed marker'
            else:
                assert result == {'action': 'remove', 'marker_id': selected_id}
        record(action + ': exact native result')
        return result, editor
    except BaseException as error:
        primary_failure = error
        raise
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()
        try:
            settle_windows(application, native_loop, lambda: bool(
                state['destroyed'] and state['modal_handle']
                and not native.api.IsWindow(state['modal_handle'])))
            record(action + ': modal Destroy acknowledged')
        except BaseException:
            if primary_failure is None:
                raise
            traceback.print_exc()
        state['ready'] = None


def main():
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Real Windows wx is required.'}), flush=True)
        return 77
    import wx
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, verify_backup, restore_backup
    from carr_library.ui.audio_studio import StudioController

    checks = []
    def record(label):
        assert label in EXPECTED_CHECKS and label not in checks, label
        checks.append(label)
        print('PASS:', label, flush=True)

    application = wx.App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    native = NativeQuestions()
    frame = None
    frame_handle = frame_id = None
    frame_destroyed = [False]
    failure = None
    details = {}
    def destroyed(event):
        if event.GetId() == frame_id:
            frame_destroyed[0] = True
        event.Skip()

    try:
        frame = wx.Frame(None, title='Resonance native scene marker acceptance')
        frame_handle, frame_id = int(frame.GetHandle()), frame.GetId()
        frame.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        application.SetTopWindow(frame)
        frame.Show()
        with TemporaryDirectory(prefix='carr-native-markers-') as directory:
            root = Path(directory)
            app = LibraryApp(root / 'library')
            studio = StudioController(private_root=app.root)
            initial = '[output sample_rate=48000]\n# First\n[pause .25]\n# Second\n[pause .5]'
            studio.new(initial, title='Synthetic native marker proof', input_kind='script')
            path = studio.save_in_library()
            assert studio.plan().schema_version == 1 and not studio.plan().markers
            record('saved baseline has no marker metadata')

            def execute(action, *, changed):
                request, editor = drive_editor(wx, application, native_loop, native, frame, studio, action, record)
                if request is not None:
                    prepared = studio.prepare_marker_edit(editor, request)
                    assert studio.accept_marker_edit(prepared) is changed
                else:
                    assert changed is False
                return request

            execute('add', changed=True)
            first = studio.plan().markers[0]
            assert first.position == .125 and len(studio.draft.edits) == 1
            assert studio.plan().schema_version == 4 and studio.plan().audio_schema_version == 1
            assert studio.draft.source_text == initial
            studio.save()
            record('native add uses one saved draft revision')

            execute('edit', changed=True)
            current = studio.plan().markers[0]
            assert current.id == first.id and current.scene_id == first.scene_id
            assert current.position == 1.25 and current.label == 'Reviewed marker'
            assert len(studio.draft.edits) == 2
            studio.save()
            record('native edit retains marker identity and one revision')

            saved_bytes, saved_draft = path.read_bytes(), studio.draft.to_dict()
            stamp = path.stat()
            execute('no-op', changed=False)
            assert path.read_bytes() == saved_bytes and studio.draft.to_dict() == saved_draft
            assert (path.stat().st_ino, path.stat().st_mtime_ns) == (stamp.st_ino, stamp.st_mtime_ns)
            record('native no-op keeps saved bytes and history')
            execute('cancel', changed=False)
            assert path.read_bytes() == saved_bytes and studio.draft.to_dict() == saved_draft
            record('native cancel keeps saved bytes and history')
            execute('remove-no', changed=False)
            assert path.read_bytes() == saved_bytes and studio.draft.to_dict() == saved_draft
            record('native No keeps saved bytes and history')
            execute('remove-yes', changed=True)
            assert studio.script == initial and not studio.plan().markers
            assert studio.plan().schema_version == 1 and len(studio.draft.edits) == 3
            studio.save()
            record('native Yes removes only marker metadata')
            assert studio.draft.undo()
            assert studio.plan().markers == (current,) and studio.draft.to_dict() == saved_draft
            studio.save()
            assert path.read_bytes() == saved_bytes
            record('normal undo restores the saved marker')

            snapshot = root / 'complete-library-backup'
            checksum = create_backup(app, snapshot)
            assert isinstance(verify_backup(snapshot, checksum), dict)
            assert path.read_bytes() == saved_bytes and studio.draft.to_dict() == saved_draft
            record('read-only backup verification preserves source project')
            restored_root = restore_backup(snapshot, root / 'restored-library', checksum)
            restored_app = LibraryApp(restored_root)
            reopened = StudioController(private_root=restored_app.root).open(
                restored_root / path.relative_to(app.root))
            assert reopened.plan() == studio.plan() and reopened.draft.to_dict() == saved_draft
            assert reopened.project_path.read_bytes() == saved_bytes
            assert reopened.output_dir != studio.output_dir and reopened.output_dir.is_relative_to(restored_root)
            record('complete library restore preserves marker plan and history')
            result, _ = drive_editor(wx, application, native_loop, native, frame, reopened, 'restored', record)
            assert result is None and reopened.draft.to_dict() == saved_draft
            record('restored native form preserves selected marker')
            assert reopened.draft.undo() and reopened.plan().markers == (first,)
            assert reopened.draft.redo() and reopened.draft.to_dict() == saved_draft
            assert path.read_bytes() == saved_bytes
            record('restored current draft undo and redo remain valid')
            details = {'saved_project_sha256': sha256(saved_bytes).hexdigest(),
                       'backup_manifest_sha256': checksum, 'history_entries': len(saved_draft['edits']),
                       'native_dialogs': len(ACTIONS)}
    except BaseException as error:
        failure = error
        traceback.print_exc()
    finally:
        if frame is not None and frame_handle is not None:
            try:
                if native.api.IsWindow(frame_handle):
                    frame.Destroy()
                settle_windows(application, native_loop, lambda: bool(
                    frame_destroyed[0] and not native.api.IsWindow(frame_handle)))
                record('parent Destroy event and HWND closure acknowledged')
            except BaseException as error:
                traceback.print_exc()
                if failure is None:
                    failure = error
        del activation

    if failure is None and (len(checks) != len(EXPECTED_CHECKS) or set(checks) != set(EXPECTED_CHECKS)):
        failure = AssertionError('The complete native marker check set was not observed.')
    report = {'status': 'PASS' if failure is None else 'FAIL', 'checks': checks, **details,
              'synthetic_content': True, 'actual_pcm_processing': 'SEPARATE_REQUIRED_SUITE',
              'native_file_picker': 'NOT_RUN', 'desktop_worker_dispatch': 'NOT_RUN',
              'physical_keyboard': 'NOT_RUN', 'manual_nvda': 'NOT_RUN',
              'playback_device_acceptance': 'NOT_RUN'}
    if failure is not None:
        report['error'] = {'type': type(failure).__name__, 'message': str(failure)[:2048]}
    print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
    return 0 if failure is None else 1


if __name__ == '__main__':
    raise SystemExit(main())
