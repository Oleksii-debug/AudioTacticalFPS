"""Exact-source native selected-word/span voice assignment and persistence.

Uses the production Audio Studio, discovered installed SAPI voices, native
SingleChoiceDialog controls and injected keys restricted to this process's exact
foreground window. It exercises both a word and a line after a supplementary
Unicode character and CRLF, separate voice and language approvals, cancellation,
focused autosave feedback, managed save, ordinary library reopen, fresh-process
reopen, individual removal and remove-all. No controller, dialog,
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
        'language_title': 'Language for selected text',
        'inherit': 'Project language ({code})',
        'assigned': 'Selected-text voice and language assigned. Save the project to retain them.',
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
        'language_title': 'Мова виділеного тексту',
        'inherit': 'Мова проєкту ({code})',
        'assigned': 'Голос і мову виділеного тексту призначено. Збережіть проєкт, щоб зберегти призначення.',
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
        # A child ShowModal suspends its parent's event loop. End only the
        # innermost modal, then let the native loop unwind before touching its
        # parent. A parent-first EndModal can mask the original failure.
        modals = [window for window in wx.GetTopLevelWindows() if window
                  and isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                  and window.IsModal()]
        leaf = next((window for window in modals
                     if not any(other.GetParent() is window for other in modals)), None)
        if leaf is not None:
            leaf.EndModal(wx.ID_CANCEL)
            if len(modals) > 1:
                timers.append(wx.CallLater(40, dismiss))

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            error = traceback.format_exc()
            errors.append(error)
            persist_failure(error)
            active['done'] = True
            dismiss()
            return True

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
        focused = wx.Window.FindFocus()
        return bool(handle and pid.value == os.getpid() and handle == int(window.GetHandle())
                    and focused and wx.GetTopLevelParent(focused) == window)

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
        default_language = controller.language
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
                         if window and isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                         and window.IsShown() and window.IsModal()
                         and window.GetParent() is studio.dialog and window.GetTitle() == title), None)

        def choice(action, title, labels, index, *, cancel=False, named=True):
            yield from press(action)
            yield from respond(title, labels, index, cancel=cancel, named=named)

        def respond(title, labels, index, *, cancel=False, named=True):
            dialog = yield from wait(lambda: modal(title), 'The native chooser did not open: ' + title)
            check('owned native single-choice dialog', isinstance(dialog, wx.SingleChoiceDialog)
                  and (not named or dialog.GetName() == title))
            lists = [item for item in children(dialog) if isinstance(item, wx.ListBox)]
            check('native choice rows match the actual captured records', len(lists) == 1
                  and tuple(lists[0].GetStrings()) == tuple(labels))
            yield from focus(dialog, lists[0])
            key(dialog, wx.WXK_HOME)
            yield from wait(lambda: lists[0].GetSelection() == 0, 'Home did not select the first choice.')
            for position in range(1, index + 1):
                key(dialog, wx.WXK_DOWN)
                yield from wait(lambda: lists[0].GetSelection() == position,
                                'Down did not select the next native choice.')
            check('keyboard selects the intended native record', lists[0].GetSelection() == index)
            report['choice_receipts'].append(dict(case=active['case'], title=title, labels=list(labels),
                selected=index, cancel=cancel, hwnd=int(dialog.GetHandle())))
            key(dialog, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(title) is None, 'The native chooser did not return.')

        def status(name):
            yield from wait(lambda: studio.status.GetValue() == expected[name]
                            and studio.status.HasFocus(), 'Expected focused native result: ' + expected[name])
            check('exact localized result receives native focus', studio.status.GetValue() == expected[name])

        def unchanged(annotations):
            check('all original bytes and source identity remain exact', original.read_bytes() == RAW.encode('utf-8')
                  and sha256(original.read_bytes()).hexdigest() == original_hash
                  and controller.script == RAW and controller.draft.source_text == RAW
                  and controller.draft.source_id == SOURCE_ID and controller.draft.edits == initial_edits)
            check('default project voice remains unchanged', controller.voice == default_voice)
            check('default project language remains unchanged', controller.language == default_language)
            record = controller.span_voices
            ranges = [(start, end) for start, end, _ in annotations]
            actual = () if record is None else tuple((item.start, item.end, item.source_start,
                                                       item.source_end, item.voice, item.language)
                                                      for item in record.selections)
            check('only explicitly approved exact source spans are assigned', actual == tuple(
                (start, end, start, end, selected_voice, language)
                for start, end, language in annotations))
            if record is not None:
                check('voice annotation binds both original and reading digests',
                      record.source_id == SOURCE_ID and record.source_sha256 == original_hash
                      and record.reading_sha256 == original_hash)
                data = record.to_dict()
                version = 2 if any(language is not None for _, _, language in annotations) else 1
                check('inherited v1 and explicitly fixed v2 language records are distinct',
                      data['version'] == version and all(
                          ('language' in row) == (version == 2) and row.get('language') == language
                          for row, (_, _, language) in zip(data['selections'], annotations, strict=True)))
            plan = controller.plan()
            original_events = [event for scene in baseline.scenes for event in scene.events]
            current_events = {event.id: event for scene in plan.scenes for event in scene.events}
            untouched = [event for event in original_events if not any(
                start < event.source_end and event.source_start < end for start, end in ranges)]
            check('untouched plan events retain exact synthesis/cache identity', bool(untouched)
                  and all(current_events.get(event.id) == event for event in untouched))
            roles = {role.name: role for role in plan.roles}
            for start, end, language in annotations:
                selected = [event for event in current_events.values()
                            if event.source_start < end and event.source_end > start]
                check('planned voice and language match the complete approved fragment',
                      ''.join(event.text for event in selected) == RAW[start:end]
                      and all(roles[event.role].voice == selected_voice and
                              roles[event.role].language == (language or default_language)
                              for event in selected))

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

        def save_project():
            yield from press(expected['save'])
            yield from status('saved')
            check('ordinary native Save project publishes a durable managed file',
                  controller.project_path is not None and controller.project_path.is_file()
                  and not controller.dirty and not studio.editing_dirty)
            check('durable project retains every source, voice and language field',
                  json.loads(controller.project_path.read_text(encoding='utf-8')) == controller.to_dict())

        def save():
            yield from save_project()
            fresh_reopen()

        def saved_snapshot():
            require(controller.project_path and controller.project_path.is_file(),
                    'Cancellation requires a durably saved baseline.')
            return dict(project=controller.to_dict(), path=str(controller.project_path),
                        saved_sha256=sha256(controller.project_path.read_bytes()).hexdigest(),
                        editing_dirty=studio.editing_dirty, controller_dirty=controller.dirty,
                        native_script_dirty=studio._script_dirty, generation=studio._save_edit_generation,
                        displayed_script=studio.script.GetValue(), displayed_output=studio.output.GetValue())

        def check_cancel(before, message):
            after = saved_snapshot()
            report['cancellation_receipts'].append(dict(case=active['case'],
                before=digest(before), after=digest(after),
                saved_sha256_before=before['saved_sha256'], saved_sha256_after=after['saved_sha256'],
                changed_fields=sorted(key for key in before if before[key] != after[key])))
            check(message, controller.to_dict() == before['project'] and before == after
                  and not studio.editing_dirty and not controller.dirty)

        def focused_autosave(saved_before):
            # Observe the production timer and durable recovery. Do not fire or
            # suppress it, and never accept recovery-success text as a substitute
            # for the exact assigned-voice-and-language confirmation.
            saved = controller.project_path
            recovery = saved.with_name(saved.name + '.recovery.json')

            def observed():
                require(studio.status.HasFocus() and studio.status.GetValue() == expected['assigned'],
                        'Focused assignment confirmation changed during actual background recovery.')
                return recovery.is_file() and bool(controller._recovery_hash)

            yield from wait(observed, 'The ordinary background timer did not persist the new assignment.')
            raw = recovery.read_bytes()
            payload = json.loads(raw)
            check('focused feedback survives a genuine durable recovery of the assigned voice',
                  sha256(raw).hexdigest() == controller._recovery_hash
                  and payload['kind'] == 'audio-studio-recovery'
                  and payload['base_sha256'] == saved_before['saved_sha256']
                  and payload['project'] == controller.to_dict()
                  and sha256(saved.read_bytes()).hexdigest() == saved_before['saved_sha256']
                  and controller.dirty and studio.editing_dirty and studio.status.HasFocus()
                  and studio.status.GetValue() == expected['assigned'])
            report['focused_autosave'] = dict(status='PASS', confirmation=studio.status.GetValue(),
                recovery_sha256=sha256(raw).hexdigest(), saved_sha256=payload['base_sha256'])

        def select(fragment=False):
            yield from focus(studio.dialog, studio.script)
            key(studio.dialog, wx.WXK_HOME, wx.MOD_CONTROL)
            yield from wait(lambda: selected_source_offsets(studio.script, RAW) == (0, 0),
                            'Ctrl+Home did not reach the exact source start.')
            wanted = FRAGMENT if fragment else WORD
            start = RAW.index(wanted)
            if fragment:
                key(studio.dialog, wx.WXK_DOWN)
                yield from wait(lambda: selected_source_offsets(studio.script, RAW)[0] >= start,
                                'Down did not reach the second literal line after CRLF.')
                key(studio.dialog, wx.WXK_HOME)
                yield from wait(lambda: selected_source_offsets(studio.script, RAW) == (start, start),
                                'Home did not reach the exact second-line boundary.')
            for length in range(1, len(wanted) + 1):
                key(studio.dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
                yield from wait(lambda: selected_source_offsets(studio.script, RAW) == (start, start + length),
                                'Shift+Right did not advance by one complete literal source character.')
            offsets = (start, start + len(wanted))
            check('keyboard selection preserves exact literal source offsets',
                  studio.script.GetStringSelection() == wanted
                  and selected_source_offsets(studio.script, RAW) == offsets)
            report['selections'].append(dict(case=active['case'], selected=wanted,
                source_start=offsets[0], source_end=offsets[1], native_selection=list(studio.script.GetSelection())))
            return offsets

        def removal_rows():
            return [expected['remove_all']] + [
                f'{item.start}–{item.end}: {controller.script[item.start:item.end][:80]} — {item.voice}'
                + ' — ' + (item.language or expected['inherit'].format(code=default_language))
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
            declared = tuple(dict.fromkeys(rows[index][2]))
            check('concrete installed SAPI voice declares selectable languages',
                  bool(declared) and all(type(code) is str and code for code in declared))
            language_choices = [expected['inherit'].format(code=default_language), *declared]
            fixed_language = declared[0]
            report['voice_inventory'] = [dict(id=voice, name=name, languages=languages)
                                         for voice, name, languages in rows]
            report['selected_voice'] = selected_voice
            report['fixed_language'] = fixed_language
            report['project_language'] = default_language
            check('literal voice actions are on the visible native Script page',
                  studio.notebook.GetSelection() == 0 and studio.script.IsShownOnScreen())
            active['case'] = 'stable_managed_baseline'
            # New projects start dirty and normal autosave may legitimately
            # choose their managed output while the first selection is made.
            # Commit before comparing cancellation snapshots; no timers change.
            yield from save_project()
            unchanged(())
            clean = saved_snapshot()
            active['case'] = 'word_cancel'
            word_range = yield from select()
            check('keyboard selection alone cannot mutate a saved project', saved_snapshot() == clean)
            yield from choice(expected['assign'], expected['assign_title'], choices, index, cancel=True)
            check_cancel(clean, 'cancel creates no voice annotation or other project mutation')
            unchanged(())

            active['case'] = 'language_cancel'
            yield from select()
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from respond(expected['language_title'], language_choices, 1, cancel=True)
            check_cancel(clean, 'cancel language approval leaves no partial voice annotation')
            unchanged(())

            active['case'] = 'word_assign'
            yield from select()
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from respond(expected['language_title'], language_choices, 0)
            yield from status('assigned')
            word = (*word_range, None)
            unchanged((word,))
            yield from focused_autosave(clean)
            yield from save()

            active['case'] = 'language_replacement_cancel'
            before = saved_snapshot()
            yield from select()
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from respond(expected['language_title'], language_choices, 1, cancel=True)
            check_cancel(before, 'cancel replacement preserves the saved inherited-language assignment')
            unchanged((word,))

            active['case'] = 'fragment_assign'
            fragment_range = yield from select(fragment=True)
            yield from choice(expected['assign'], expected['assign_title'], choices, index)
            yield from respond(expected['language_title'], language_choices, 1)
            yield from status('assigned')
            fragment = (*fragment_range, fixed_language)
            unchanged((word, fragment))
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
            unchanged((word, fragment))

            active['case'] = 'removal_cancel'
            before = saved_snapshot()
            yield from choice(expected['manage'], expected['manage_title'], removal_rows(), 0, cancel=True)
            check_cancel(before, 'cancel removal preserves every saved annotation')
            unchanged((word, fragment))

            active['case'] = 'remove_one'
            yield from choice(expected['manage'], expected['manage_title'], removal_rows(), 1)
            yield from status('removed')
            unchanged((fragment,))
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
            require(len(report['cancellation_receipts']) == 4, 'Every cancellation must retain its complete baseline.')
            require(report.get('focused_autosave', {}).get('status') == 'PASS',
                    'The focused post-assignment recovery receipt is required.')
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
        scope='independent literal narration: separate native selected-word/span voice and language approvals, focused autosave and persistence',
        source_contract='two-stage voice/language chooser (#3854) and focused-success feedback (#3881)',
        checks=[], keyboard_events=[], selections=[], fresh_process_reopens=[],
        choice_receipts=[], cancellation_receipts=[],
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
