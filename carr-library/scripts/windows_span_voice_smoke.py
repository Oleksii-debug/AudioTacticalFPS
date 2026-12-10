"""Actual source-only Windows Studio word/span voice assignment and reopen.

Run ``create`` and ``reopen`` in separate processes with the same work directory.
Only the initial authored text and parent window are fixtures. The Studio,
installed SAPI inventory, native chooser, keyboard activation, managed save,
saved-project selection and removal are the unmodified product routes.
No synthesis, playback, physical input, NVDA or acoustic quality is claimed.
"""
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ('Prelude 🌿 and word.\r\nRead word one.\r\n'
          'Another selected phrase remains.\fUnchanged second page with word.\f')
SOURCE_ID = 'authored-native-span-fixture:revision-1'
TITLE = 'Native word and span voices 🌿'
WORD_START = SOURCE.index('word', SOURCE.index('Read '))
WORD_END = WORD_START + len('word')
PHRASE_START = SOURCE.index('selected phrase')
PHRASE_END = PHRASE_START + len('selected phrase')
EXPECTED = {
    'en': {
        'window': 'Audio Studio — Local only',
        'assign_button': 'Voice for selected text...',
        'assign_title': 'Voice for selected text',
        'manage_button': 'Manage selected-text voices...',
        'manage_title': 'Manage selected-text voices',
        'remove_all': 'Remove all selected-text voices',
        'assigned': 'Selected-text voice assigned. Save the project to retain it.',
        'removed': 'Selected-text voice assignment removed. Save the project.',
        'saved': 'Project saved, including the original and current reading copy.',
        'empty': 'Select spoken text before choosing its voice.',
        'open_button': 'Saved library projects',
        'open_title': 'Library audio projects',
        'opened': 'Library audio project opened. Its output stays with this library.',
        'script': 'Editable narration or dialogue script',
        'status': 'Audio Studio status and render progress',
        'ok': 'OK', 'cancel': 'Cancel',
    },
    'uk': {
        'window': 'Аудіостудія — лише локально',
        'assign_button': 'Голос для виділеного тексту...',
        'assign_title': 'Голос для виділеного тексту',
        'manage_button': 'Керувати голосами виділеного тексту...',
        'manage_title': 'Керування голосами виділеного тексту',
        'remove_all': 'Видалити всі окремі голоси виділеного тексту',
        'assigned': 'Голос виділеного тексту призначено. Збережіть проєкт, щоб зберегти призначення.',
        'removed': 'Призначення голосу виділеного тексту видалено. Збережіть проєкт.',
        'saved': 'Проєкт збережено разом з оригіналом і поточною копією для читання.',
        'empty': 'Виділіть текст для озвучування перед вибором голосу.',
        'open_button': 'Збережені проєкти бібліотеки',
        'open_title': 'Аудіопроєкти бібліотеки',
        'opened': 'Аудіопроєкт бібліотеки відкрито. Його результати залишаються в цій бібліотеці.',
        'script': 'Редагований текст начитки або діалогів',
        'status': 'Стан аудіостудії та перебіг рендерингу',
        'ok': 'Гаразд', 'cancel': 'Скасувати',
    },
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def normalized(text):
    return text.replace('\r\n', '\n').replace('\r', '\n')


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def run_native(args, report, persist_failure):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.audio.managed import ManagedProjects
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    expected = EXPECTED[args.language]
    state_path = args.workdir / 'created.json'
    private = args.workdir / 'library'
    if args.phase == 'create':
        private.mkdir(parents=True, exist_ok=False)
        retained = None
    else:
        retained = json.loads(state_path.read_text(encoding='utf-8'))
        require(retained['source_commit'] == args.source_commit and retained['language'] == args.language,
                'Reopen must consume this exact source and locale creation receipt.')
        require(retained['pid'] != os.getpid(), 'Project reopen requires a separate process.')
    controller = StudioController(private_root=private)
    if args.phase == 'create':
        controller.new(SOURCE, title=TITLE, source_id=SOURCE_ID)
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    errors, timers = [], []
    active = {'done': False, 'case': 'initialization'}
    deadline = monotonic() + args.timeout

    def abort(error):
        errors.append(error)
        persist_failure(error)
        active['done'] = True
        for window in reversed(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window and window.IsModal():
                window.EndModal(wx.ID_CANCEL)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            abort(traceback.format_exc())
            return False

    app = ProbeApp(False)
    frame = wx.Frame(None, title='Authored span voice qualification')
    frame.ui_language = args.language
    app.SetTopWindow(frame)
    frame.Show()
    view = AudioStudioDialog(frame, controller)
    simulator = wx.UIActionSimulator()
    report.update(wx=wx.version(), pid=os.getpid(),
                  native_input='OWNED_WINDOW_INJECTED_OS_KEYS',
                  source_fixture='AUTHORED_LITERAL_TEXT_BEFORE_OPENING_REAL_STUDIO',
                  voice_inventory='REAL_CONFIGURED_LOCAL_REGISTRY')

    def check(message, condition):
        require(condition, message)
        report['checks'].append({'case': active['case'], 'check': message})

    def wait(predicate, message, seconds=15):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message + '\nStudio status: ' + view.status.GetValue())

    def owned(window):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return bool(handle and pid.value == os.getpid() and handle == int(window.GetHandle()))

    def key(window, code, modifiers=wx.MOD_NONE):
        require(owned(window), 'Native input requires the exact owned foreground window.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append({'case': active['case'], 'key': code,
            'modifiers': modifiers, 'hwnd': int(window.GetHandle())})

    def focus(window, control):
        window.Raise()
        control.SetFocus()
        yield from wait(lambda: owned(window) and control.HasFocus(), 'Native control focus did not settle.')

    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)

    def button(name):
        matches = [child for child in descendants(view.dialog)
                   if isinstance(child, wx.Button) and child.GetName() == name]
        require(len(matches) == 1, 'Expected exactly one native button: ' + name)
        return matches[0]

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.SingleChoiceDialog) and window
                     and not window.IsBeingDeleted() and window.IsShown() and window.IsModal()
                     and window.GetTitle() == title
                     and window.GetParent().GetHandle() == view.dialog.GetHandle()), None)

    def tab_to(control, *, backwards=False):
        for _ in range(24):
            if control.HasFocus():
                return
            previous = wx.Window.FindFocus()
            previous_handle = previous.GetHandle() if previous else None
            key(view.dialog, wx.WXK_TAB, wx.MOD_SHIFT if backwards else wx.MOD_NONE)
            yield from wait(lambda: (wx.Window.FindFocus() is not None
                and wx.Window.FindFocus().GetHandle() != previous_handle), 'Native Tab traversal did not settle.')
        raise AssertionError('The selected voice action is not reachable within the native tab sequence.')

    def activate(control):
        yield from focus(view.dialog, control)
        key(view.dialog, wx.WXK_SPACE)
        yield

    def select_words(line, prefix, text):
        yield from focus(view.dialog, view.script)
        key(view.dialog, wx.WXK_HOME, wx.MOD_CONTROL)
        yield
        for _ in range(line):
            key(view.dialog, wx.WXK_DOWN)
            yield
        key(view.dialog, wx.WXK_HOME)
        yield
        for _ in prefix:
            key(view.dialog, wx.WXK_RIGHT)
            yield
        for _ in text:
            key(view.dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
            yield
        yield from wait(lambda: view.script.GetStringSelection() == text,
                        'Injected native selection differs from the exact authored word/span.')
        check('native selection is the exact authored text', view.script.GetStringSelection() == text)

    def choose(title, index, *, cancel=False, labels=None, named=True):
        picker = yield from wait(lambda: modal(title), 'The actual native chooser did not open: ' + title)
        if named:
            check('native chooser has its localized accessible name', picker.GetName() == title)
            for identity, caption in ((wx.ID_OK, expected['ok']), (wx.ID_CANCEL, expected['cancel'])):
                check('native chooser button has its localized accessible name',
                      picker.FindWindow(identity).GetName() == caption)
        lists = [child for child in descendants(picker) if isinstance(child, wx.ListBox)]
        require(len(lists) == 1, 'The actual native chooser must expose exactly one list.')
        choices = lists[0]
        if labels is not None:
            check('native chooser exposes the exact ordered choices',
                  [choices.GetString(i) for i in range(choices.GetCount())] == labels)
        require(0 <= index < choices.GetCount(), 'The requested real chooser row is absent.')
        yield from focus(picker, choices)
        key(picker, wx.WXK_HOME)
        yield
        for _ in range(index):
            key(picker, wx.WXK_DOWN)
            yield
        yield from wait(lambda: choices.GetSelection() == index, 'Native arrows did not select the expected row.')
        key(picker, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is None and owned(view.dialog), 'The real chooser did not settle.')

    def save():
        yield from focus(view.dialog, view.script)
        key(view.dialog, ord('S'), wx.MOD_CONTROL)
        yield from wait(lambda: controller.project_path is not None and not controller.dirty
                        and not view.editing_dirty and view.status.GetValue() == expected['saved'],
                        'Native Ctrl+S did not acknowledge a durable project save.')
        check('native save returns the clean localized Studio title', view.dialog.GetTitle() == expected['window'])
        return controller.project_path.read_bytes()

    def literal():
        check('native actions preserve original, reading copy, source identity and every source character',
              controller.draft.source_text == SOURCE and controller.script == SOURCE
              and controller.draft.source_id == SOURCE_ID
              and controller.draft.source_sha256 == sha256(SOURCE.encode('utf-8')).hexdigest()
              and not controller.draft.edits
              and normalized(view.script.GetValue()) == normalized(SOURCE))

    def selections(expected_rows):
        actual = [] if controller.span_voices is None else [asdict(item) for item in controller.span_voices.selections]
        check('saved word/span assignments retain independent exact source offsets and voices', actual == expected_rows)
        literal()

    def row(start, end, voice):
        return dict(start=start, end=end, source_start=start, source_end=end, voice=voice)

    def manage(index, *, cancel=False):
        record = controller.span_voices
        labels = [expected['remove_all']] + [
            f'{item.start}–{item.end}: {SOURCE[item.start:item.end][:80]} — {item.voice}'
            for item in record.selections]
        yield from activate(button(expected['manage_button']))
        yield from choose(expected['manage_title'], index, cancel=cancel, labels=labels)
        if not cancel:
            yield from wait(lambda: view.status.GetValue() == expected['removed'], 'Removal was not acknowledged.')

    def scenario():
        yield from wait(lambda: view.dialog.IsModal() and not view.busy and owned(view.dialog),
                        'Real Studio voice discovery did not settle.', seconds=30)
        check('native fields and word/span actions have localized names',
              view.script.GetName() == expected['script'] and view.status.GetName() == expected['status']
              and all(button(expected[name]).GetLabel() == expected[name]
                      for name in ('assign_button', 'manage_button')))
        voices = [item for item in view.voice_rows if item['engine'] == 'sapi5' and item['available']]
        require(len(voices) >= 2 and len({item['id'] for item in voices}) == len(voices),
                'Two distinct actual installed SAPI voices are required; an empty or synthetic inventory cannot pass.')
        report['real_voices'] = voices
        voice_labels = [f"{item['name']} — {', '.join(item.get('languages') or ())} — {item['id']}"
                        for item in view.voice_rows if item.get('available', True)]
        if args.phase == 'create':
            default, alternate = voices[0]['id'], voices[1]['id']
            default_index = next(i for i, item in enumerate(view.voice_rows) if item['id'] == default)
            alternate_index = next(i for i, item in enumerate(view.voice_rows) if item['id'] == alternate)
            active['case'] = 'default_voice_and_original_save'
            yield from focus(view.dialog, view.voice)
            key(view.dialog, wx.WXK_HOME)
            yield
            for _ in range(default_index):
                key(view.dialog, wx.WXK_DOWN)
                yield
            yield from wait(lambda: view.voice.GetSelection() == default_index, 'Native default voice choice did not settle.')
            original_bytes = yield from save()
            literal()
            check('native default choice is an actual installed voice', controller.voice == default)
            original_payload = json.loads(original_bytes)
            check('original project contains no voice overrides', original_payload['version'] == 2
                  and 'span_voices' not in original_payload and controller.span_voices is None)

            active['case'] = 'empty_selection_refusal'
            yield from focus(view.dialog, view.script)
            key(view.dialog, wx.WXK_HOME, wx.MOD_CONTROL)
            yield from wait(lambda: view.script.GetSelection() == (0, 0), 'Native Ctrl+Home did not clear the selection.')
            yield from activate(button(expected['assign_button']))
            yield from wait(lambda: view.status.GetValue() == expected['empty'], 'Empty selection was not refused.')
            check('empty selection does not open a picker or change the saved project',
                  modal(expected['assign_title']) is None and controller.span_voices is None
                  and controller.project_path.read_bytes() == original_bytes)

            active['case'] = 'word_cancel_and_assign'
            yield from select_words(1, 'Read ', 'word')
            assign = button(expected['assign_button'])
            yield from tab_to(assign)
            check('voice action is reachable from the script by Tab', assign.HasFocus())
            yield from tab_to(view.script, backwards=True)
            check('Shift+Tab returns to the selected script text', view.script.HasFocus()
                  and view.script.GetStringSelection() == 'word')
            yield from tab_to(assign)
            key(view.dialog, wx.WXK_SPACE)
            yield from choose(expected['assign_title'], alternate_index, cancel=True, labels=voice_labels)
            selections([])
            check('cancelled assignment leaves the original saved bytes unchanged',
                  controller.project_path.read_bytes() == original_bytes and not controller.dirty)
            yield from activate(assign)
            yield from choose(expected['assign_title'], alternate_index, labels=voice_labels)
            yield from wait(lambda: view.status.GetValue() == expected['assigned'], 'Word voice was not acknowledged.')
            word = row(WORD_START, WORD_END, alternate)
            selections([word])

            active['case'] = 'independent_phrase_assignment'
            yield from select_words(2, 'Another ', 'selected phrase')
            yield from activate(assign)
            yield from choose(expected['assign_title'], alternate_index, labels=voice_labels)
            phrase = row(PHRASE_START, PHRASE_END, alternate)
            selections([word, phrase])

            active['case'] = 'replace_one_assignment_only'
            yield from select_words(1, 'Read ', 'word')
            yield from activate(assign)
            yield from choose(expected['assign_title'], default_index, labels=voice_labels)
            word = row(WORD_START, WORD_END, default)
            selections([word, phrase])
            check('per-word replacement leaves the default voice unchanged', controller.voice == default)
            revised_bytes = yield from save()
            payload = json.loads(revised_bytes)
            check('ordinary native save persists version 5 and both explicit records',
                  payload['version'] == 5 and payload['span_voices']['selections'] == [word, phrase]
                  and payload['draft'] == original_payload['draft'])
            planned = controller.plan()
            selected_events = [event for scene in planned.scenes for event in scene.events
                               if event.source_start >= PHRASE_START and event.source_end <= PHRASE_END]
            role_voices = {role.name: role.voice for role in planned.roles}
            check('ordinary production plan routes the selected phrase to its chosen installed voice',
                  ''.join(event.text for event in selected_events) == 'selected phrase'
                  and all(role_voices[event.role] == alternate for event in selected_events)
                  and planned.original_script == SOURCE)
            write_json(state_path, dict(source_commit=args.source_commit, language=args.language,
                pid=os.getpid(), project=controller.project_path.relative_to(private).as_posix(),
                default_voice=default, alternate_voice=alternate, selections=[word, phrase],
                saved_sha256=sha256(revised_bytes).hexdigest(), source_sha256=sha256(SOURCE.encode()).hexdigest()))
        else:
            active['case'] = 'separate_process_native_project_reopen'
            saved_path = private / retained['project']
            original_bytes = saved_path.read_bytes()
            check('separate process receives the exact saved version 5 bytes',
                  sha256(original_bytes).hexdigest() == retained['saved_sha256']
                  and {retained['default_voice'], retained['alternate_voice']} <= {item['id'] for item in voices})
            check('reopen starts with an empty independent Studio', controller.span_voices is None and not controller.script)
            projects = ManagedProjects(private).projects()
            check('ordinary managed project inventory contains the single saved project',
                  len(projects) == 1 and projects[0][0] == TITLE and projects[0][1] == saved_path)
            yield from activate(button(expected['open_button']))
            yield from choose(expected['open_title'], 0, named=False)
            yield from wait(lambda: view.status.GetValue() == expected['opened'], 'Native saved project reopen did not settle.')
            selections(retained['selections'])
            check('reopen retains the original default voice and does not rewrite saved bytes',
                  controller.voice == retained['default_voice'] and controller.project_path == saved_path
                  and saved_path.read_bytes() == original_bytes and not controller.dirty)

            active['case'] = 'cancel_removal'
            yield from manage(1, cancel=True)
            selections(retained['selections'])
            check('cancelled removal preserves both saved bytes and current project',
                  saved_path.read_bytes() == original_bytes and not controller.dirty)

            active['case'] = 'remove_one_assignment'
            yield from manage(1)
            selections(retained['selections'][1:])
            one_bytes = yield from save()
            one = json.loads(one_bytes)
            check('removing the word independently preserves the phrase in the durable project',
                  one['version'] == 5 and one['span_voices']['selections'] == retained['selections'][1:])

            active['case'] = 'remove_all_assignments'
            yield from manage(0)
            selections([])
            final_bytes = yield from save()
            final = json.loads(final_bytes)
            check('removing all assignments saves the ordinary narration schema without changing source',
                  final['version'] == 2 and 'span_voices' not in final
                  and final['draft'] == json.loads(original_bytes)['draft']
                  and controller.voice == retained['default_voice'])
            fresh = StudioController(private_root=private)
            fresh.open(saved_path)
            check('independent controller reopens the durable removal without resurrecting assignments',
                  fresh.span_voices is None and fresh.script == SOURCE and fresh.draft.source_text == SOURCE
                  and fresh.voice == retained['default_voice'])
            report['creation_pid'] = retained['pid']
            report['final_project_sha256'] = sha256(final_bytes).hexdigest()

        active['case'] = 'ordinary_owned_shutdown'
        check('final project has no pending text edit or operation',
              not view._script_dirty and not view.busy and not controller.dirty and not view.editing_dirty)
        yield from focus(view.dialog, view.script)
        key(view.dialog, wx.WXK_ESCAPE)
        yield from wait(lambda: view.closed, 'Native Escape did not close the saved Studio.')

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
            abort(traceback.format_exc())
            return
        timers.append(wx.CallLater(20, drive))

    try:
        wx.CallAfter(drive)
        view.show()
        # ShowModal may return before the final scheduled observer tick.
        until = min(deadline, monotonic() + 5)
        while not active['done'] and monotonic() < until:
            app.Yield()
            wx.MilliSleep(10)
        require(not errors, '\n'.join(errors))
        require(active['done'] and active['case'] == 'ordinary_owned_shutdown' and view.closed,
                'Native Studio did not complete every required case and ordinary shutdown.')
        check('ordinary shutdown settled the owned Studio worker', not view.busy and view.closed)
    finally:
        active['done'] = True
        procedure.close()
        for timer in timers:
            timer.Stop()
        view.cancelled.set()
        view.executor.shutdown(wait=True, cancel_futures=True)
        frame.Destroy()
        app.Yield()
    check('no native top-level window remains after cleanup', not wx.GetTopLevelWindows())


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--phase', choices=('create', 'reopen'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--workdir', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=120)
    args = parser.parse_args(argv)
    args.workdir = args.workdir.absolute()
    report = dict(status='FAIL', language=args.language, phase=args.phase, source_commit=args.source_commit,
        checks=[], keyboard_events=[], nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_listening='NOT_RUN',
        synthesis='NOT_RUN', playback='NOT_RUN', acoustic_quality='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN')
    finished = Event()

    def persist_failure(error):
        report['status'] = 'FAIL'
        report.setdefault('error', error)
        write_json(args.report, report)

    def watchdog():
        if not finished.wait(args.timeout + 30):
            persist_failure('The actual native selected-span probe exceeded its external watchdog.')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This required source probe runs on Windows with -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'The application must remain uninstalled for this source-only probe.')
        require(0 < args.timeout <= 120, 'Native timeout must remain between 1 and 120 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The selected-span probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(args, report, persist_failure)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
        report['source_admission_sha256'] = sha256((ROOT / 'scripts/windows_incremental_backup_smoke.py').read_bytes()).hexdigest()
        report['status'] = 'PASS'
    except Exception:
        persist_failure(traceback.format_exc())
    finally:
        finished.set()
    write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
