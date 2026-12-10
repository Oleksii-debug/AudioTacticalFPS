"""Exact-source native selected-word/span voice assignment and persistence.

Uses the production Audio Studio, discovered installed SAPI voices, native
SingleChoiceDialog controls and injected keys restricted to this process's exact
foreground window. It exercises both a word and a line after a supplementary
Unicode character and CRLF, cancellation, managed save, ordinary library reopen,
fresh-process reopen, individual removal and remove-all. No controller, dialog,
voice inventory or persistence method is replaced. This is UI/persistence proof,
not synthesis quality, physical keyboard, NVDA or installed-product acceptance.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
RAW = 'Голос Олени 🌿 збережено дослівно.\r\nSecond line stays unchanged.\fТретя сторінка без змін.'
WORD = 'Голос'
FRAGMENT = 'Second line stays unchanged.'
TITLE = 'Native span source Ω'
SOURCE_ID = 'synthetic-selected-span:revision:1'
EXPECTED = {
    'en': {
        'assign': 'Voice for selected text...',
        'assign_title': 'Voice for selected text',
        'assigned': 'Selected-text voice assigned. Save the project to retain it.',
        'manage': 'Manage selected-text voices...',
        'manage_title': 'Manage selected-text voices',
        'remove_all': 'Remove all selected-text voices',
        'removed': 'Selected-text voice assignment removed. Save the project.',
        'empty': 'No selected-text voice overrides are saved.',
        'save': 'Save project',
        'saved': 'Project saved, including the original and current reading copy.',
        'new': 'New project',
        'library': 'Saved library projects',
        'library_title': 'Library audio projects',
        'library_row': TITLE + ' — project 1',
        'opened': 'Library audio project opened. Its output stays with this library.',
        'close': 'Close Audio Studio',
    },
    'uk': {
        'assign': 'Голос для виділеного тексту...',
        'assign_title': 'Голос для виділеного тексту',
        'assigned': 'Голос виділеного тексту призначено. Збережіть проєкт, щоб зберегти призначення.',
        'manage': 'Керувати голосами виділеного тексту...',
        'manage_title': 'Керування голосами виділеного тексту',
        'remove_all': 'Видалити всі окремі голоси виділеного тексту',
        'removed': 'Призначення голосу виділеного тексту видалено. Збережіть проєкт.',
        'empty': 'Окремі голоси для виділеного тексту не призначено.',
        'save': 'Зберегти проєкт',
        'saved': 'Проєкт збережено разом з оригіналом і поточною копією для читання.',
        'new': 'Новий проєкт',
        'library': 'Збережені проєкти бібліотеки',
        'library_title': 'Аудіопроєкти бібліотеки',
        'library_row': TITLE + ' — проєкт 1',
        'opened': 'Аудіопроєкт бібліотеки відкрито. Його результати залишаються в цій бібліотеці.',
        'close': 'Закрити аудіостудію',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_native(report, timeout, persist_failure):
    import ctypes
    from ctypes import wintypes
    from carr_library.native_runtime import activate_bundled_runtime
    runtime_handle = activate_bundled_runtime()
    import wx
    from carr_library.audio.models import digest
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.live_reading import selected_source_offsets

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    expected = EXPECTED[report['language']]
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetFocus.argtypes = []
    user.GetFocus.restype = wintypes.HWND
    errors, timers = [], []
    active = dict(done=False, case='initialization')
    deadline = monotonic() + timeout

    def dismiss():
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            error = traceback.format_exc()
            errors.append(error)
            persist_failure(error)
            active['done'] = True
            dismiss()
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    report.update(wx=wx.version(), native_keyboard='EXECUTED',
                  control_focus='EXPLICIT_NATIVE_CONTROL_FOCUS_BEFORE_OWNED_KEYS')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(dict(case=active['case'], check=message))

    def wait(predicate, message, seconds=20):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def owned(window):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return bool(handle and pid.value == os.getpid() and handle == int(window.GetHandle()))

    def key(window, code, modifiers=wx.MOD_NONE):
        require(owned(window), 'Native input requires the exact owned foreground window.')
        foreground, focused, pid = user.GetForegroundWindow(), user.GetFocus(), wintypes.DWORD()
        user.GetWindowThreadProcessId(foreground, ctypes.byref(pid))
        require(foreground == int(window.GetHandle()) and pid.value == os.getpid() and focused,
                'The native input owner changed before the injected key.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(case=active['case'], key=code, modifiers=modifiers,
            hwnd=int(window.GetHandle()), foreground_hwnd=int(foreground), focus_hwnd=int(focused),
            process_id=pid.value, expected_process_id=os.getpid()))

    def focus(window, control):
        require(control.IsEnabled() and control.IsShown(), 'The target native control is unavailable.')
        window.Raise()
        control.SetFocus()
        yield from wait(lambda: owned(window) and control.HasFocus(), 'Native control focus did not settle.')

    def children(window):
        pending, result = list(window.GetChildren()), []
        while pending:
            child = pending.pop()
            result.append(child)
            require(len(result) <= 512, 'Unexpected native control inventory.')
            pending.extend(child.GetChildren())
        return result

    with TemporaryDirectory(prefix='span-voice-native-') as temporary:
        private = Path(temporary).resolve(strict=True)
        original = private / 'original-source.txt'
        original.write_bytes(RAW.encode('utf-8'))
        original_hash = sha256(original.read_bytes()).hexdigest()
        library = private / 'library'
        library.mkdir()
        controller = StudioController(private_root=library)
        controller.new(RAW, title=TITLE, source_id=SOURCE_ID)
        baseline = controller.plan()
        default_voice = controller.voice
        initial_edits = controller.draft.edits
        frame = wx.Frame(None, title='Synthetic selected-span native qualification')
        frame.ui_language = report['language']
        app.SetTopWindow(frame)
        frame.Show()
        studio = AudioStudioDialog(frame, controller)
        studio.dialog.SetSize((1200, 900))

        def button(label):
            found = [item for item in children(studio.dialog)
                     if isinstance(item, wx.Button) and item.GetName() == label]
            check('one exact localized native action: ' + label,
                  len(found) == 1 and found[0].GetLabel() == label)
            return found[0]

        def press(label):
            yield from focus(studio.dialog, button(label))
            key(studio.dialog, wx.WXK_SPACE)
            yield

        def modal(title):
            return next((window for window in wx.GetTopLevelWindows()
                         if isinstance(window, wx.Dialog) and window.IsShown() and window.IsModal()
                         and window.GetParent() is studio.dialog and window.GetTitle() == title), None)

        def choice(action, title, labels, index, *, cancel=False, named=True):
            yield from press(action)
            dialog = yield from wait(lambda: modal(title), 'The native chooser did not open: ' + title)
            check('owned native single-choice dialog', isinstance(dialog, wx.SingleChoiceDialog)
                  and (not named or dialog.GetName() == title))
            lists = [item for item in children(dialog) if isinstance(item, wx.ListBox)]
            check('native choice rows match the actual captured records', len(lists) == 1
                  and tuple(lists[0].GetStrings()) == tuple(labels))
            yield from focus(dialog, lists[0])
            key(dialog, wx.WXK_HOME)
            yield
            for _ in range(index):
                key(dialog, wx.WXK_DOWN)
                yield
            check('keyboard selects the intended native record', lists[0].GetSelection() == index)
            key(dialog, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(title) is None, 'The native chooser did not return.')

        def status(name):
            yield from wait(lambda: studio.status.GetValue() == expected[name]
                            and studio.status.HasFocus(), 'Expected focused native result: ' + expected[name])
            check('exact localized result receives native focus', studio.status.GetValue() == expected[name])

        def unchanged(ranges):
            check('all original bytes and source identity remain exact', original.read_bytes() == RAW.encode('utf-8')
                  and sha256(original.read_bytes()).hexdigest() == original_hash
                  and controller.script == RAW and controller.draft.source_text == RAW
                  and controller.draft.source_id == SOURCE_ID and controller.draft.edits == initial_edits)
            check('default project voice remains unchanged', controller.voice == default_voice)
            record = controller.span_voices
            actual = () if record is None else tuple((item.start, item.end, item.source_start,
                                                       item.source_end, item.voice) for item in record.selections)
            check('only explicitly approved exact source spans are assigned', actual == tuple(
                (start, end, start, end, selected_voice) for start, end in ranges))
            if record is not None:
                check('voice annotation binds both original and reading digests',
                      record.source_id == SOURCE_ID and record.source_sha256 == original_hash
                      and record.reading_sha256 == original_hash)
            plan = controller.plan()
            original_events = [event for scene in baseline.scenes for event in scene.events]
            current_events = {event.id: event for scene in plan.scenes for event in scene.events}
            untouched = [event for event in original_events if not any(
                start < event.source_end and event.source_start < end for start, end in ranges)]
            check('untouched plan events retain exact synthesis/cache identity', bool(untouched)
                  and all(current_events.get(event.id) == event for event in untouched))

        def fresh_reopen():
            child = """import json, sys
from pathlib import Path
project, commit, private, saved, expected = sys.argv[1:]
sys.path.insert(0, str(Path(project) / 'scripts'))
from windows_incremental_backup_smoke import source_checkout, source_module_proof
context = source_checkout(Path(project) / 'src', commit)
sys.path.insert(0, str(context['source']))
from carr_library.audio.models import digest
from carr_library.ui.audio_studio import StudioController
controller = StudioController(private_root=Path(private))
controller.open(Path(saved))
assert not controller.dirty
assert digest(controller.to_dict()) == expected
modules = source_module_proof(context, [n for n in sys.modules if n == 'carr_library' or n.startswith('carr_library.')])
print(json.dumps(dict(status='PASS', source_commit=commit, source_tree=context['tree'],
    source_modules=modules, saved_value_sha256=expected, plan_sha256=digest(controller.plan().to_dict()))))
"""
            result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', child, str(ROOT),
                report['source_commit'], str(controller.private_root), str(controller.project_path),
                digest(controller.to_dict())], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding='utf-8', timeout=20, check=False)
            require(result.returncode == 0, 'Fresh-process reopen failed:\n' + result.stderr[-4000:])
            value = json.loads(result.stdout)
            check('fresh process reopens the exact saved source-bound project', value['status'] == 'PASS'
                  and value['source_commit'] == report['source_commit']
                  and value['plan_sha256'] == digest(controller.plan().to_dict()))
            report['fresh_process_reopens'].append(dict(case=active['case'], **value))

        def save():
            yield from press(expected['save'])
            yield from status('saved')
            check('ordinary native Save project publishes a durable managed file',
                  controller.project_path is not None and controller.project_path.is_file()
                  and not controller.dirty and not studio.editing_dirty)
            fresh_reopen()

        def select(fragment=False):
            yield from focus(studio.dialog, studio.script)
            key(studio.dialog, wx.WXK_HOME, wx.MOD_CONTROL)
            yield
            if fragment:
                key(studio.dialog, wx.WXK_DOWN)
                yield
                key(studio.dialog, wx.WXK_HOME)
                yield
                for _ in FRAGMENT:
                    key(studio.dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
                    yield
                wanted = FRAGMENT
            else:
                for _ in WORD:
                    key(studio.dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
                    yield
                wanted = WORD
            yield
            offsets = (RAW.index(wanted), RAW.index(wanted) + len(wanted))
            check('keyboard selection preserves exact literal source offsets',
                  studio.script.GetStringSelection() == wanted
                  and selected_source_offsets(studio.script, RAW) == offsets)
            report['selections'].append(dict(case=active['case'], selected=wanted,
                source_start=offsets[0], source_end=offsets[1], native_selection=list(studio.script.GetSelection())))
            return offsets

        def removal_rows():
            return [expected['remove_all']] + [
                f'{item.start}–{item.end}: {controller.script[item.start:item.end][:80]} — {item.voice}'
                for item in controller.span_voices.selections]

        selected_voice = None

        def scenario():
            nonlocal selected_voice
            yield from wait(lambda: not studio.busy, 'Real local voice discovery did not finish.', 45)
            rows = tuple((item['id'], item['name'], tuple(item.get('languages') or ()))
                         for item in studio.voice_rows if item.get('available', True))
            choices = [f"{name} — {', '.join(languages)} — {voice}" for voice, name, languages in rows]
            index = next((i for i, row in enumerate(rows)
                          if row[0].startswith('sapi5:') and row[0] != default_voice), None)
            check('real installed concrete SAPI voice is available', index is not None)
            selected_voice = rows[index][0]
            report['voice_inventory'] = [dict(id=voice, name=name, languages=languages)
                                         for voice, name, languages in rows]
            report['selected_voice'] = selected_voice
            active['case'] = 'word_cancel'
            word_range = yield from select()
            before = controller.to_dict()
            yield from choice(expected['assign'], expected['assign_title'], choices, index, cancel=True)
            check('cancel creates no voice annotation or other project mutation', controller.to_dict() == before)
            unchanged(())

            active['case'] = 'word_assign'
            yield from select()
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from status('assigned')
            unchanged((word_range,))
            yield from save()

            active['case'] = 'fragment_assign'
            fragment_range = yield from select(fragment=True)
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from status('assigned')
            unchanged((word_range, fragment_range))
            yield from save()
            saved_path, saved_value = controller.project_path, controller.to_dict()

            active['case'] = 'ordinary_library_reopen'
            yield from press(expected['new'])
            yield from wait(lambda: controller.script == '' and controller.project_path is None,
                            'New project did not clear the current managed project.')
            yield from choice(expected['library'], expected['library_title'], [expected['library_row']],
                              0, named=False)
            yield from status('opened')
            check('ordinary native library chooser reopens the exact project',
                  controller.project_path == saved_path and controller.to_dict() == saved_value
                  and not controller.dirty and not studio.editing_dirty)
            unchanged((word_range, fragment_range))

            active['case'] = 'removal_cancel'
            before = controller.to_dict()
            yield from choice(expected['manage'], expected['manage_title'], removal_rows(), 0, cancel=True)
            check('cancel removal preserves every saved annotation', controller.to_dict() == before)
            unchanged((word_range, fragment_range))

            active['case'] = 'remove_one'
            yield from choice(expected['manage'], expected['manage_title'], removal_rows(), 1)
            yield from status('removed')
            unchanged((fragment_range,))
            yield from save()

            active['case'] = 'remove_all'
            yield from choice(expected['manage'], expected['manage_title'], removal_rows(), 0)
            yield from status('removed')
            unchanged(())
            check('removing all annotations restores the complete original production plan',
                  controller.plan() == baseline)
            yield from save()
            active['case'] = 'empty_management'
            yield from press(expected['manage'])
            yield from status('empty')
            check('empty management leaves the saved project clean', not controller.dirty
                  and not studio.editing_dirty and modal(expected['manage_title']) is None)
            report['original_sha256'] = original_hash
            report['source_fixture'] = dict(source_id=SOURCE_ID, source_text=RAW)
            report['unaffected_plan_events'] = 'PASS'
            active['case'] = 'close'
            yield from press(expected['close'])
            yield from wait(lambda: studio.closed, 'Ordinary native close did not finish.')

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'Native selected-span qualification exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                error = traceback.format_exc()
                errors.append(error)
                persist_failure(error)
                active['done'] = True
                dismiss()
                return
            timers.append(wx.CallLater(30, drive))

        try:
            timers.append(wx.CallLater(50, drive))
            studio.show()
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            require(len(report['fresh_process_reopens']) == 4, 'Every saved assignment/removal must reopen.')
            require(active['case'] == 'close' and studio.closed, 'The complete native sequence did not finish.')
        finally:
            active['done'] = True
            procedure.close()
            for timer in timers:
                timer.Stop()
            dismiss()
            frame.Destroy()
            app.Yield()
            del activation
            del runtime_handle


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
        scope='independent literal narration: native selected-word/span voice assignment and persistence',
        checks=[], keyboard_events=[], selections=[], fresh_process_reopens=[],
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_listening='NOT_RUN',
        synthesis='NOT_RUN', rendered_cache_reuse='NOT_RUN', language_quality='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    settled = Event()

    def persist():
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def persist_failure(error):
        report['status'] = 'FAIL'
        report.setdefault('error', error)
        persist()

    def watchdog():
        if not settled.wait(args.timeout + 30):
            persist_failure('The actual native selected-span probe exceeded its watchdog.')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This source probe requires Windows and isolated Python -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'The native timeout must be between 1 and 300 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The selected-span probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(report, args.timeout, persist_failure)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [name for name in sys.modules
            if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
        report['source_admission_sha256'] = sha256((ROOT / 'scripts/windows_incremental_backup_smoke.py').read_bytes()).hexdigest()
        report['status'] = 'PASS'
    except Exception:
        persist_failure(traceback.format_exc())
    finally:
        settled.set()
    persist()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
