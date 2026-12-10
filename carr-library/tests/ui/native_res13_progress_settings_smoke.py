"""D16-A: bounded real native progress preferences in an owned synthetic library.
Actual registered EVT_MENU dispatch and native simulated keyboard are distinct.
No NVDA, manual keyboard, voice discovery, synthesis, or final installation.
"""
import argparse
import ctypes
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[2]
NAMES = {
    'en': ('Progress feedback', 'Progress audio mode',
           'Notification interval in seconds, 0.5 to 120',
           'Notification volume, 0 to 1', 'Quiet mode',
           'Progress settings status', 'OK', 'Cancel',
           'Notification interval must be between 0.5 and 120.'),
    'uk': ('Повідомлення про перебіг', 'Режим звукових повідомлень',
           'Інтервал повідомлень у секундах, від 0,5 до 120',
           'Гучність повідомлень, від 0 до 1', 'Тихий режим',
           'Стан налаштувань повідомлень', 'Гаразд', 'Скасувати',
           'Інтервал повідомлень має бути від 0,5 до 120 секунд.'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run(args, report):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted',
            'Only an owned GitHub-hosted Windows desktop is authorized.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use -I -B.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'Uninstalled source only.')
    require(subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                   cwd=ROOT, text=True, timeout=10).strip() == args.source_commit,
            'Unexpected source revision.')
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(Path(__file__).resolve().parent)]
    import wx
    from carr_library.application import LibraryApp
    from carr_library.progress import FILENAME, ProgressPreferences, load_preferences, save_preferences
    from carr_library.ui import desktop_app, operation_progress
    from probe_literature_matrix_providers import observe, ROLES
    from native_federated_provider_smoke import validate_rows
    for module in (desktop_app, operation_progress):
        path = Path(module.__file__).resolve(strict=True)
        require(path.is_relative_to(ROOT / 'src/carr_library'), 'Unexpected module origin.')
        expected = subprocess.check_output(['git', '--no-replace-objects', 'show',
                    args.source_commit + ':carr-library/' + path.relative_to(ROOT).as_posix()],
                    cwd=ROOT, timeout=10)
        require(path.read_bytes() == expected, 'Unexpected loaded product bytes.')

    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    sim = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p
    pid = ctypes.windll.user32.GetWindowThreadProcessId
    pid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    pid.restype = ctypes.c_ulong
    deadline = monotonic() + args.timeout
    names = NAMES[args.language]
    errors, timers = [], []
    frame = None

    def checked(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def pump(predicate, limit=8):
        until = min(deadline, monotonic() + limit)
        while monotonic() < until:
            gui.Yield()
            require(not errors, '\n'.join(errors))
            if predicate():
                return
            wx.MilliSleep(15)
        raise TimeoutError('Native progress settings did not settle.')

    def modal():
        matches = [item for item in wx.GetTopLevelWindows()
                   if isinstance(item, wx.Dialog) and item.IsModal()
                   and item.GetParent() is frame and item.GetTitle() == names[0]]
        require(len(matches) == 1, 'Expected one exact owned progress modal.')
        return matches[0]

    def owned(dialog):
        handle = int(foreground() or 0)
        owner = ctypes.c_ulong()
        require(handle == int(dialog.GetHandle()) and pid(handle, ctypes.byref(owner))
                and owner.value == os.getpid(), 'Refusing native keys outside owned dialog.')

    def press(dialog, key, mods=wx.MOD_NONE):
        owned(dialog)
        require(sim.Char(key, mods), 'Native key was refused.')
        report['keyboard_events'].append(dict(key=key, modifiers=mods))
        gui.Yield()

    def tab_to(dialog, target):
        for _ in range(24):
            if wx.Window.FindFocus() is target:
                return
            press(dialog, wx.WXK_TAB)
        raise AssertionError('Native Tab did not reach requested control.')

    def type_value(dialog, target, value):
        tab_to(dialog, target)
        press(dialog, ord('A'), wx.MOD_CONTROL)
        owned(dialog)
        require(sim.Text(value.encode('ascii')), 'Native text input was refused.')
        report['keyboard_events'].append(dict(text=value))
        pump(lambda: target.GetValue() == value)

    def controls(dialog):
        result = {}
        for index in range(1, 8):
            matches = [child for child in dialog.GetChildren() if child.GetName() == names[index]]
            require(len(matches) == 1, 'Missing or duplicate native name: ' + names[index])
            result[index] = matches[0]
        return result

    def observe_controls(dialog, fields, phase):
        # The exact literal names are independent of the product translator.
        targets = []
        for index, role in ((2, 'text'), (3, 'text'), (4, 'check'), (6, 'button'), (7, 'button')):
            field = fields[index]
            entry = dict(control=str(index), hwnd=int(field.GetHandle()),
                         expected_name=names[index], expected_uia_role=ROLES[role][0],
                         expected_msaa_role=ROLES[role][1],
                         expected_focus=wx.Window.FindFocus() is field)
            if role == 'text':
                entry.update(expected_value=field.GetValue(), expected_readonly=False, value_pattern='value')
            targets.append(entry)
        observation = dict(phase=phase, targets=targets, rows=[], status='FAIL')
        report['providers'].append(observation)
        observation['rows'] = observe(gui, targets, min(15, deadline - monotonic()))
        validate_rows(targets, observation['rows'])
        observation['status'] = 'PASS'
        checked(phase + ': actual UIA/MSAA rows preserve focused control',
                wx.Window.FindFocus() is fields[2])

    with TemporaryDirectory(prefix='res13-progress-owned-') as directory:
        try:
            library = LibraryApp(Path(directory) / 'library')
            workspace = library.create_workspace('Synthetic progress settings')
            initial = ProgressPreferences()
            save_preferences(library.root, initial)
            path = library.root / FILENAME
            initial_bytes = path.read_bytes()
            frame = desktop_app.DesktopFrame(library, ui_language=args.language)
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()
            pump(lambda: frame.active is not None and frame.active[0] == workspace and not frame.working)
            presenter = frame.operation_progress
            checked('initial persisted preferences are loaded, speech off', presenter.preferences == initial)
            item = frame.keyboard_commands.bindings['progress.settings'].item
            checked('actual registered command is enabled', item.IsEnabled())
            report['menu_id'] = item.GetId()

            def exercise(phase):
                def scenario():
                    dialog = None
                    try:
                        dialog = modal()
                        fields = controls(dialog)
                        pump(lambda: wx.Window.FindFocus() is fields[1] and
                             int(foreground() or 0) == int(dialog.GetHandle()))
                        checked(phase + ': mode starts with actual focus and remains Off',
                                fields[1].GetSelection() == 0)
                        tab_to(dialog, fields[2])
                        if phase == 'invalid_cancel':
                            observe_controls(dialog, fields, phase)
                            type_value(dialog, fields[2], '0')
                            tab_to(dialog, fields[6])
                            press(dialog, wx.WXK_SPACE)
                            pump(lambda: dialog.IsModal() and fields[5].GetLabel() == names[8])
                            checked('invalid numeric value shows localized error without publication',
                                    path.read_bytes() == initial_bytes and presenter.preferences == initial)
                            press(dialog, wx.WXK_ESCAPE)
                        elif phase == 'save':
                            type_value(dialog, fields[2], '7.5')
                            type_value(dialog, fields[3], '0.2')
                            tab_to(dialog, fields[4])
                            press(dialog, wx.WXK_SPACE)
                            pump(lambda: fields[4].GetValue())
                            tab_to(dialog, fields[6])
                            press(dialog, wx.WXK_SPACE)
                        else:
                            checked('reopened native dialog presents saved values and quiet state',
                                    float(fields[2].GetValue()) == 7.5
                                    and float(fields[3].GetValue()) == 0.2 and fields[4].GetValue())
                            observe_controls(dialog, fields, phase)
                            press(dialog, wx.WXK_ESCAPE)
                    except BaseException:
                        errors.append(traceback.format_exc())
                        if dialog is not None and dialog.IsModal():
                            dialog.EndModal(wx.ID_CANCEL)

                def watchdog():
                    errors.append('Owned progress modal deadline exceeded.')
                    for dialog in wx.GetTopLevelWindows():
                        if isinstance(dialog, wx.Dialog) and dialog.IsModal() and dialog.GetParent() is frame:
                            dialog.EndModal(wx.ID_CANCEL)

                timer = wx.CallLater(200, scenario)
                stop = wx.CallLater(25000, watchdog)
                timers.extend((timer, stop))
                event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
                event.SetEventObject(frame)
                try:
                    require(frame.GetEventHandler().ProcessEvent(event), 'Registered EVT_MENU was not handled.')
                finally:
                    timer.Stop()
                    stop.Stop()
                require(not errors, '\n'.join(errors))
                checked(phase + ': native dialog released original frame', frame.IsEnabled())

            exercise('invalid_cancel')
            checked('Escape keeps exact original preference bytes', path.read_bytes() == initial_bytes)
            exercise('save')
            saved = ProgressPreferences(interval_seconds=7.5, volume=0.2, quiet=True)
            checked('native save persists exact independent values, no voice selected',
                    load_preferences(library.root) == saved and presenter.preferences == saved)
            saved_bytes = path.read_bytes()
            exercise('reopen')
            checked('reopen and Escape retain exact saved bytes', path.read_bytes() == saved_bytes)
            checked('host workspace identity remains unchanged', frame.active[0] == workspace)
            report['status'] = 'PASS'
        finally:
            for timer in timers:
                timer.Stop()
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.operation_progress.close()
                frame._closing = True
                frame.Destroy()
                gui.Yield()
            del activation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', required=True, choices=('en', 'uk'))
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args()
    report = dict(status='FAIL', source_commit=args.source_commit, language=args.language,
                  menu_dispatch='PROGRAMMATIC_REGISTERED_EVT_MENU', checks=[], keyboard_events=[],
                  providers=[], nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                  actual_voice_discovery='NOT_RUN', synthesis='NOT_RUN', application_install='NOT_RUN')
    try:
        require(30 <= args.timeout <= 120, 'Use bounded timeout.')
        run(args, report)
    except BaseException:
        report['status'] = 'FAIL'
        report['error'] = traceback.format_exc()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
