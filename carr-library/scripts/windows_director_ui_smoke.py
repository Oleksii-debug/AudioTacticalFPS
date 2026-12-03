"""Installed native wx director controls and owned-manager execution ordering.

The director boundary is deliberately inert: no model, native server, download
or external service is started. Real DesktopFrame, supervised setup session,
assistant dialogs, reviewed plan and AssistantService create-library execution
are used. Real model inference and NVDA speech require their separate probes.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import faulthandler
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, get_ident
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch


EXPECTED_CHECKS = (
    'localized setup name', 'runtime native label buddy', 'port native label buddy',
    'status native label buddy', 'read-only native status', 'nine distinct mnemonics',
    'idle controls', 'runtime to port focus', 'port to status focus',
    'start on supervised worker', 'health on supervised worker', 'stop on supervised worker',
    'restart through native controls', 'child close retains owned model',
    'preview does not execute', 'owned stop before submit', 'owned stop before resume',
    'actual reviewed library created once', 'restart before cancellation',
    'native Pause during owned stop', 'cancel prevents submit and resume',
    'assistant close releases owned model',
)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    if sys.platform != 'win32':
        raise RuntimeError('This probe requires actual Windows wx; no simulated native PASS is produced.')

    import wx
    from carr_library import application as application_module
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.assistant import director_runtime, director_setup, service as service_module
    from carr_library.ui import assistant_dialog, desktop_app, director_setup as setup_ui
    from carr_library.ui import transcription_dialog, assistant_dialog_labels

    result = {
        'schema': 'carr-native-director-ui/1', 'status': 'FAIL',
        'scope': 'installed-native-wx-owned-director-ui-wiring',
        'execution_platform': sys.platform, 'wx_version': wx.version(),
        'native_widgets': True, 'actual_library_action': False,
        'manager_boundary': 'inert-recording-double',
        'model_inference': 'NOT_RUN', 'model_download': 'NOT_RUN',
        'native_server': 'NOT_RUN', 'nvda_speech': 'NOT_RUN',
        'languages': [], 'installed_origins': {},
    }
    installed = Path(sys.prefix).resolve()
    for module in (application_module, service_module, director_runtime, director_setup,
                   assistant_dialog, desktop_app, setup_ui, transcription_dialog, assistant_dialog_labels):
        origin = Path(module.__file__).resolve()
        if not origin.is_relative_to(installed):
            raise RuntimeError('Native UI probe imported outside the installed environment: ' + module.__name__)
        result['installed_origins'][module.__name__] = {
            'path': str(origin), 'sha256': sha256(origin.read_bytes()).hexdigest(),
        }
    app = wx.App(False)

    def run_language(language, root):
        main_thread = get_ident()
        calls, checks, failures = [], [], []
        call_lock = Lock()
        stop_entered, stop_release = Event(), Event()
        profile = SimpleNamespace(id='a' * 32, name='Inert reviewed director UI fixture', enabled=True)
        endpoint = 'http://127.0.0.1:18089/v1'
        owned = SimpleNamespace(running=False, block_next_stop=False, closed=False)

        def record(name, *, worker=False):
            identity = get_ident()
            if worker and identity == main_thread:
                raise AssertionError(name + ' ran on the GUI thread.')
            with call_lock:
                calls.append({'action': name, 'thread_id': identity})
            return identity

        class RecordingManager:
            @property
            def running(self):
                return owned.running

            def profiles(self):
                return (profile,)

            def start(self, identity, *, cancelled):
                record('start', worker=True)
                if identity != profile.id or cancelled() or owned.closed:
                    raise AssertionError('Start lost the selected owner or accepted cancellation.')
                owned.running = True
                return {'endpoint': endpoint}

            def health(self):
                record('health', worker=True)
                if not owned.running:
                    raise AssertionError('Health was requested without this owned model.')
                return {'endpoint': endpoint}

            def stop(self):
                record('stop', worker=True)
                if owned.block_next_stop:
                    owned.block_next_stop = False
                    stop_entered.set()
                    if not stop_release.wait(10):
                        raise TimeoutError('Native Pause did not release the bounded owned-stop fixture.')
                owned.running = False

            def close(self):
                record('close')
                owned.running = False
                owned.closed = True

            def setup(self, *args, **kwargs):
                raise AssertionError('This UI probe must never download a model.')

            def register(self, *args, **kwargs):
                raise AssertionError('This UI probe must never invent a registered runtime.')

        manager = RecordingManager()
        library = LibraryApp(root)
        frame = desktop_app.DesktopFrame(library, ui_language=language)
        frame.Show()
        assistant_tr = assistant_dialog_labels.assistant_translator(frame)
        observer_service = AssistantService(library)
        controls, root_dialog, phase, timer = {}, [None], [0], [None]
        active, finished = [True], [False]
        deadline = monotonic() + 90
        title = 'Native director ' + language
        cancelled_title = title + ' cancelled'
        setup_window_name = setup_ui.UK['Local director setup and server controls'] if language == 'uk' else 'Local director setup and server controls'

        def tr(message):
            return setup_ui.UK.get(message, message) if language == 'uk' else message

        def label(message):
            return tr(message).replace('&', '')

        def count(action):
            with call_lock:
                return sum(row['action'] == action for row in calls)

        def check(name, condition=True):
            if not condition:
                raise AssertionError(name)
            if name in checks:
                raise AssertionError('Repeated native check: ' + name)
            checks.append(name)

        def named(parent, name):
            control = wx.FindWindowByName(name, parent)
            if control is None:
                raise AssertionError('Missing native control: ' + name)
            return control

        def setup_window():
            return next((window for window in wx.GetTopLevelWindows()
                         if isinstance(window, wx.Dialog) and window.IsShown()
                         and window.IsModal() and window.GetName() == setup_window_name), None)

        def button(window, caption):
            return named(window, label(caption))

        def contains_focus(window):
            focus = wx.Window.FindFocus()
            while focus is not None:
                if focus is window:
                    return True
                focus = focus.GetParent()
            return False

        def abort(error):
            failures.append(type(error).__name__ + ': ' + str(error))
            active[0] = False
            stop_release.set()
            child = setup_window()
            if child is not None:
                child.EndModal(wx.ID_CANCEL)
            if root_dialog[0] is not None and root_dialog[0].IsModal():
                wx.CallAfter(press, controls['close'])
            else:
                wx.CallAfter(app.ExitMainLoop)

        def press(control):
            try:
                if not isinstance(control, wx.Button) or not control.IsEnabled():
                    raise AssertionError('Native action disabled: ' + control.GetName())
                event = wx.CommandEvent(wx.EVT_BUTTON.typeId, control.GetId())
                event.SetEventObject(control)
                if not control.GetEventHandler().ProcessEvent(event):
                    raise AssertionError('Native action was not handled: ' + control.GetName())
            except BaseException as error:
                abort(error)

        def queue_press(control):
            # A setup click enters ShowModal immediately. Queue it so the
            # repeating driver is already armed before the nested event loop.
            wx.CallAfter(press, control)

        def open_setup():
            name = 'Налаштувати локальну модель…' if language == 'uk' else 'Set up local model...'
            queue_press(named(root_dialog[0], name))

        def native_fields(window):
            fields = (
                ('runtime native label buddy', named(window, label('Saved local &runtime'))),
                ('port native label buddy', named(window, label('Loopback &port for a new runtime'))),
                ('status native label buddy', named(window, tr('Local director status'))),
            )
            children = list(window.GetChildren())
            for name, control in fields:
                index = children.index(control)
                previous = children[index - 1] if index else None
                check(name, isinstance(previous, wx.StaticText)
                      and previous.GetLabelText() == control.GetName())
            check('read-only native status', not fields[2][1].IsEditable())
            captions = [control.GetLabel() for control in children
                        if isinstance(control, (wx.StaticText, wx.Button))]
            keys = [match.group(1).casefold() for text in captions
                    if (match := re.search(r'(?<!&)&([^&])', text))]
            check('nine distinct mnemonics', len(keys) == len(set(keys)) == 9)
            return tuple(control for _, control in fields)

        original_submit, original_resume = AssistantService.submit, AssistantService.resume

        def checked_submit(service, *args, **kwargs):
            record('submit', worker=True)
            if owned.running or count('stop') < 2:
                raise AssertionError('Owned director was not stopped before actual submit.')
            return original_submit(service, *args, **kwargs)

        def checked_resume(service, *args, **kwargs):
            record('resume', worker=True)
            if owned.running or count('stop') < 2:
                raise AssertionError('Owned director was not stopped before actual resume.')
            return original_resume(service, *args, **kwargs)

        def manager_factory(bound_root):
            if Path(bound_root).resolve() != root.resolve():
                raise AssertionError('The assistant bound its model to another library.')
            if count('manager-created'):
                raise AssertionError('Reopening setup created a second model owner.')
            record('manager-created')
            return manager

        def drive():
            if not active[0]:
                return
            try:
                if monotonic() >= deadline:
                    detail = controls['review'].GetValue()[:1000] if controls else ''
                    raise TimeoutError('Native director UI phase ' + str(phase[0]) + ': ' + detail)
                if not controls:
                    return
                window = setup_window()
                if phase[0] == 0:
                    phase[0] = 1
                    open_setup()
                elif phase[0] == 1 and window is not None:
                    check('localized setup name', window.GetName() == setup_window_name)
                    runtime, port, status = native_fields(window)
                    check('idle controls', runtime.GetCount() == 1 and port.GetValue() == 18089
                          and button(window, '&Start').IsEnabled()
                          and not button(window, 'S&top server').IsEnabled()
                          and not button(window, '&Check health').IsEnabled())
                    runtime.SetFocus()
                    phase[0] = 2
                    wx.CallAfter(runtime.Navigate, wx.NavigationKeyEvent.IsForward)
                elif phase[0] == 2 and window is not None and contains_focus(named(window, label('Loopback &port for a new runtime'))):
                    check('runtime to port focus')
                    port = named(window, label('Loopback &port for a new runtime'))
                    phase[0] = 3
                    wx.CallAfter(port.Navigate, wx.NavigationKeyEvent.IsForward)
                elif phase[0] == 3 and window is not None and contains_focus(named(window, tr('Local director status'))):
                    check('port to status focus')
                    phase[0] = 4
                    queue_press(button(window, '&Start'))
                elif phase[0] == 4 and window is not None and owned.running and not frame.working and button(window, '&Check health').IsEnabled():
                    check('start on supervised worker', count('start') == 1
                          and endpoint in named(window, tr('Local director status')).GetValue())
                    phase[0] = 5
                    queue_press(button(window, '&Check health'))
                elif phase[0] == 5 and window is not None and count('health') == 1 and not frame.working and button(window, 'S&top server').IsEnabled():
                    check('health on supervised worker')
                    phase[0] = 6
                    queue_press(button(window, 'S&top server'))
                elif phase[0] == 6 and window is not None and not owned.running and not frame.working and not button(window, 'S&top server').IsEnabled():
                    check('stop on supervised worker', count('stop') == 1
                          and tr('The local director is stopped. Saved jobs and accepted results are retained.')
                          in named(window, tr('Local director status')).GetValue())
                    phase[0] = 7
                    queue_press(button(window, '&Start'))
                elif phase[0] == 7 and window is not None and owned.running and not frame.working and button(window, '&Check health').IsEnabled():
                    check('restart through native controls', count('start') == 2)
                    phase[0] = 8
                    queue_press(button(window, 'C&lose'))
                elif phase[0] == 8 and window is None:
                    check('child close retains owned model', owned.running and count('close') == 0)
                    controls['instruction'].SetValue('Create library "' + title + '"')
                    phase[0] = 9
                    queue_press(controls['preview'])
                elif phase[0] == 9 and controls['run'].IsEnabled():
                    check('preview does not execute', not library.workspaces()
                          and not observer_service.jobs() and count('submit') == count('resume') == 0)
                    phase[0] = 10
                    queue_press(controls['run'])
                elif phase[0] == 10 and controls['run'].IsEnabled() and count('resume') == 1:
                    jobs = observer_service.jobs()
                    if len(jobs) != 1 or jobs[0].status != 'complete':
                        raise AssertionError('Actual reviewed native plan did not complete: ' + controls['review'].GetValue())
                    actions = [row['action'] for row in calls]
                    check('owned stop before submit', actions.index('submit') > max(
                        index for index, value in enumerate(actions) if value == 'stop'))
                    check('owned stop before resume', actions.index('resume') > actions.index('submit'))
                    check('actual reviewed library created once', [row.name for row in library.workspaces()] == [title]
                          and count('submit') == 1 and count('resume') == 1 and not owned.running)
                    phase[0] = 11
                    open_setup()
                elif phase[0] == 11 and window is not None:
                    phase[0] = 12
                    queue_press(button(window, '&Start'))
                elif phase[0] == 12 and window is not None and owned.running and not frame.working and button(window, '&Check health').IsEnabled():
                    check('restart before cancellation', count('start') == 3)
                    phase[0] = 13
                    queue_press(button(window, 'C&lose'))
                elif phase[0] == 13 and window is None:
                    controls['instruction'].SetValue('Create library "' + cancelled_title + '"')
                    phase[0] = 14
                    queue_press(controls['preview'])
                elif phase[0] == 14 and controls['run'].IsEnabled():
                    owned.block_next_stop = True
                    phase[0] = 15
                    queue_press(controls['run'])
                elif phase[0] == 15 and stop_entered.is_set():
                    phase[0] = 16
                    def pause_then_release():
                        try:
                            check('native Pause during owned stop', controls['pause'].IsEnabled())
                            press(controls['pause'])
                        finally:
                            stop_release.set()
                    wx.CallAfter(pause_then_release)
                elif phase[0] == 16 and controls['run'].IsEnabled():
                    check('cancel prevents submit and resume', count('submit') == count('resume') == 1
                          and len(observer_service.jobs()) == 1
                          and [row.name for row in library.workspaces()] == [title]
                          and not owned.running
                          and assistant_tr('Assistant stopped before submitting its reviewed plan.') in controls['review'].GetValue())
                    phase[0] = 17
                    queue_press(controls['close'])
            except BaseException as error:
                abort(error)
            finally:
                if active[0]:
                    timer[0] = wx.CallLater(25, drive)

        def ready(dialog, values):
            root_dialog[0] = dialog
            controls.update(values)

        def opened():
            try:
                assistant_dialog.show_assistant(frame, on_ready=ready)
                if phase[0] != 17 or failures:
                    raise AssertionError('Assistant returned before the native UI acceptance finished.')
                check('assistant close releases owned model', count('close') == 1 and owned.closed and not owned.running)
                if tuple(checks) != EXPECTED_CHECKS:
                    raise AssertionError('The native UI check inventory changed.')
                finished[0] = True
            except BaseException as error:
                failures.append(type(error).__name__ + ': ' + str(error))
            finally:
                active[0] = False
                wx.CallAfter(app.ExitMainLoop)

        with ExitStack() as stack:
            stack.enter_context(patch.object(director_runtime, 'ManagedDirector', side_effect=manager_factory))
            stack.enter_context(patch.object(AssistantService, 'submit', checked_submit))
            stack.enter_context(patch.object(AssistantService, 'resume', checked_resume))
            timer[0] = wx.CallLater(25, drive)
            wx.CallAfter(opened)
            faulthandler.dump_traceback_later(100)
            try:
                app.MainLoop()
            finally:
                faulthandler.cancel_dump_traceback_later()
                active[0] = False
                stop_release.set()
                if timer[0] is not None:
                    timer[0].Stop()
                frame._closing = True
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.operation_progress.close()
                frame.Destroy()
        return {'language': language, 'status': 'PASS' if finished[0] and not failures else 'FAIL',
                'checks': checks, 'checks_count': len(checks), 'failures': failures,
                'calls': calls, 'main_thread_id': main_thread}

    try:
        with TemporaryDirectory(prefix='carr-native-director-ui-') as temporary:
            for language in ('en', 'uk'):
                row = run_language(language, Path(temporary) / language)
                result['languages'].append(row)
                if row['status'] != 'PASS':
                    raise AssertionError('Native director UI failed for ' + language + ': ' + '; '.join(row['failures']))
        result.update(status='PASS', actual_library_action=True)
    except BaseException as error:
        result['error'] = type(error).__name__ + ': ' + str(error)
    finally:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
