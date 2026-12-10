"""Actual Windows selected-text voice controls and independent process reopen.

Uses the ordinary Studio, installed local voice inventory, native rich edit,
owned injected keyboard, native choice dialogs and managed save. No model,
renderer, voice catalog, controller or modal is substituted. Physical operator,
NVDA speech and acoustic quality are separate, unexecuted requirements.
"""
import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback

from windows_audio_effects_smoke import verify_implementation_origin

SOURCE = 'First 🌿 voice sample.\r\nДругий незмінний голос.'
FIRST = SOURCE.split('\r\n')[0]
NAMES = {
    'en': ('Voice for selected text...', 'Voice for selected text',
           'Manage selected-text voices...', 'Manage selected-text voices',
           'Remove all selected-text voices', 'Save project', 'Close Audio Studio'),
    'uk': ('Голос для виділеного тексту...', 'Голос для виділеного тексту',
           'Керувати голосами виділеного тексту...', 'Керування голосами виділеного тексту',
           'Видалити всі окремі голоси виділеного тексту', 'Зберегти проєкт', 'Закрити аудіостудію'),
}
LANGUAGE_NAMES = {
    'en': ('Language for selected text', 'Project language ({code})'),
    'uk': ('Мова виділеного тексту', 'Мова проєкту ({code})'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--phase', choices=('assign', 'reopen'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = {'status': 'FAIL', 'language': args.language, 'phase': args.phase,
              'pid': os.getpid(), 'source_commit': subprocess.check_output(
                  ['git', 'rev-parse', 'HEAD'], text=True).strip(),
              'harness_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
              'source_sha256': sha256(SOURCE.encode('utf-8')).hexdigest(),
              'checks': [], 'keyboard_events': [], 'choice_dialogs': [], 'errors': [],
              'physical_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN',
              'neural_synthesis': 'NOT_RUN', 'human_listening': 'NOT_RUN'}
    timers = []
    finished = False
    close_requested = False
    studio = None
    frame = None
    gui = None

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        report['checks'].append(label)
        print('PASS: ' + label, flush=True)

    try:
        from carr_library.native_runtime import activate_bundled_runtime
        activate_bundled_runtime()
        import wx
        from carr_library.application import LibraryApp
        from carr_library.audio.managed import ManagedProjects
        from carr_library.operations import ResourceBroker
        from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.live_reading import selected_source_offsets
        check('actual Windows native wx', wx.Platform == '__WXMSW__')

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                report['errors'].append(traceback.format_exc())
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                return False

        gui = ProbeApp(False)
        library = LibraryApp(root)
        frame = DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        controller = StudioController(private_root=root)
        if args.phase == 'assign':
            check('fresh library has no saved Studio project', not ManagedProjects(root).projects())
            controller.new(SOURCE, title='Selected text voice qualification',
                           source_id='public-native-span-fixture/1')
        else:
            projects = ManagedProjects(root).projects()
            check('independent process sees exactly one saved project', len(projects) == 1)
            controller.open(projects[0][1])
            check('reopened original source unchanged', controller.draft.source_text == SOURCE)
            check('reopened exact selected source offsets', controller.span_voices is not None
                  and len(controller.span_voices.selections) == 1
                  and (controller.span_voices.selections[0].start,
                       controller.span_voices.selections[0].end,
                       controller.span_voices.selections[0].source_start,
                       controller.span_voices.selections[0].source_end) == (0, len(FIRST), 0, len(FIRST)))
        original_voice = controller.voice
        original_language = controller.language
        studio = AudioStudioDialog(frame, controller)
        dialog = studio.dialog
        simulator = wx.UIActionSimulator()
        user = ctypes.windll.user32
        user.GetForegroundWindow.restype = ctypes.c_void_p
        user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        held_keys = []

        def children(window):
            for child in window.GetChildren():
                yield child
                yield from children(child)

        def focused(control):
            focus = wx.Window.FindFocus()
            while focus is not None:
                if focus == control:
                    return True
                focus = focus.GetParent()
            return False

        def owned(window):
            handle = user.GetForegroundWindow()
            pid = ctypes.c_ulong()
            user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            return bool(handle and handle == window.GetHandle() and pid.value == os.getpid()
                        and wx.Window.FindFocus() is not None
                        and wx.GetTopLevelParent(wx.Window.FindFocus()) == window)

        def press(window, code, modifiers=wx.MOD_NONE):
            if modifiers not in (wx.MOD_NONE, wx.MOD_CONTROL, wx.MOD_SHIFT):
                raise ValueError('The probe only needs plain, Control or Shift keys.')
            modifier = {wx.MOD_CONTROL: wx.WXK_CONTROL, wx.MOD_SHIFT: wx.WXK_SHIFT}.get(modifiers)
            keys = ([modifier] if modifier is not None else []) + [code]
            for key in keys:
                check('native keyboard is owned by exact foreground window', owned(window))
                held_keys.append(key)
                accepted = simulator.KeyDown(key)
                report['keyboard_events'].append({'event': 'key_down', 'key': key,
                                                 'accepted': bool(accepted)})
                check('Windows accepted injected key-down', accepted)
                # Return to the genuine MSW event loop before the next edge.
                # Char() can queue its releases before native edit dispatch.
                yield from wait(lambda: True, 'native key-down dispatched')
            for key in reversed(keys):
                accepted = simulator.KeyUp(key)
                report['keyboard_events'].append({'event': 'key_up', 'key': key,
                                                 'accepted': bool(accepted)})
                check('Windows accepted injected key-up', accepted)
                held_keys.remove(key)
                yield from wait(lambda: True, 'native key-up dispatched')

        def release_keys():
            for key in reversed(held_keys):
                try:
                    accepted = simulator.KeyUp(key)
                    report['keyboard_events'].append({'event': 'key_up', 'key': key,
                        'accepted': bool(accepted), 'cleanup': True})
                    if not accepted:
                        report['errors'].append('Owned native key release was rejected: ' + str(key))
                except BaseException:
                    report['errors'].append(traceback.format_exc())
            held_keys.clear()

        def selection_receipt():
            start, end = studio.script.GetSelection()
            focus = wx.Window.FindFocus()
            return {'native': [start, end], 'source': selected_source_offsets(studio.script, SOURCE),
                    'selected': studio.script.GetRange(start, end),
                    'native_value': studio.script.GetValue(),
                    'script_has_focus': focused(studio.script),
                    'foreground_owned': owned(dialog),
                    'focus_name': focus.GetName() if focus is not None else None,
                    'focus_handle': int(focus.GetHandle()) if focus is not None else None}

        def editor_receipt():
            return {'title': studio.title.GetValue(), 'language': studio.language.GetValue(),
                    'voice_selection': studio.voice.GetSelection(),
                    'input_kind_selection': studio.input_kind.GetSelection(),
                    'output': studio.output.GetValue(), 'script_dirty': studio._script_dirty,
                    'editing_dirty': studio.editing_dirty}

        def wait(predicate, label, timeout=30):
            yield predicate, label, timeout

        def focus(window, control):
            window.Raise()
            control.SetFocus()
            yield from wait(lambda: focused(control) and owned(window), 'native focus settles')

        names = NAMES[args.language]
        language_title, inherited_label = LANGUAGE_NAMES[args.language]
        def button(label):
            matches = [c for c in children(dialog) if isinstance(c, wx.Button) and c.GetName() == label]
            check('one named native button: ' + label, len(matches) == 1)
            return matches[0]

        def modal(title):
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.SingleChoiceDialog)
                         and w.IsModal() and w.IsShown() and w.GetParent() == dialog
                         and w.GetTitle() == title), None)

        def choose(button_label, title, *, index, cancel=False):
            action = button(button_label)
            yield from focus(dialog, action)
            yield from press(dialog, wx.WXK_SPACE)
            yield from respond_choice(title, index=index, cancel=cancel)

        def respond_choice(title, *, index, cancel=False):
            yield from wait(lambda: modal(title) is not None, 'ordinary native choice modal opens')
            choice = modal(title)
            check('choice modal has localized accessible name', choice.GetName() == title)
            lists = [c for c in children(choice) if isinstance(c, wx.ListBox)]
            check('native choice contains one real list', len(lists) == 1)
            listing = lists[0]
            choices = [listing.GetString(position) for position in range(listing.GetCount())]
            report['choice_dialogs'].append({'title': title, 'choices': choices,
                                            'index': index, 'cancel': cancel})
            check('requested choice is present', 0 <= index < listing.GetCount())
            if title == names[3]:
                check('remove-all row is localized', listing.GetString(0) == names[4])
                check('manager exposes saved explicit language', controller.span_voices is not None
                      and controller.span_voices.selections[0].language is not None
                      and listing.GetString(1).endswith(' — ' + controller.span_voices.selections[0].voice
                                                       + ' — ' + controller.span_voices.selections[0].language))
            if title == language_title:
                declared = list(dict.fromkeys(studio.voice_rows[0].get('languages') or ()))
                check('native language choices match actual selected local voice',
                      bool(declared) and choices == [inherited_label.format(code=controller.language), *declared])
            yield from focus(choice, listing)
            yield from press(choice, wx.WXK_HOME)
            for _ in range(index):
                yield from press(choice, wx.WXK_DOWN)
            yield from wait(lambda: listing.GetSelection() == index, 'keyboard selects exact choice row')
            yield from press(choice, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
            yield from wait(lambda: modal(title) is None and not studio.busy,
                            'native choice settles through ordinary handler')

        def save():
            yield from focus(dialog, button(names[5]))
            yield from press(dialog, wx.WXK_SPACE)
            yield from wait(lambda: controller.project_path is not None and not controller.dirty
                            and not studio.editing_dirty, 'ordinary managed save completes')
            check('managed project exists', controller.project_path.is_file())
            check('saved immutable source exact', json.loads(controller.project_path.read_text(
                encoding='utf-8'))['draft']['source_text'] == SOURCE)

        def sequence():
            nonlocal finished, close_requested
            yield from wait(lambda: dialog.IsModal() and not studio.busy and not frame.working and studio.voice_rows,
                            'ordinary installed local voice discovery completes')
            check('source implementation origins', verify_implementation_origin(source=True))
            check('source and reading copy remain exact', controller.draft.source_text == SOURCE
                  and controller.script == SOURCE and not controller.draft.edits)
            check('actual discovered voice identifiers', all(type(row['id']) is str and row['id']
                  for row in studio.voice_rows))
            report['discovered_voices'] = [{'id': row['id'], 'name': row['name'],
                    'languages': row.get('languages', [])} for row in studio.voice_rows]
            if args.phase == 'assign':
                # An unsaved fresh draft can gain its managed output location
                # during normal autosave while the keyboard selects the span.
                # Settle that ordinary persistence before freezing a baseline.
                report['before_baseline_editor'] = editor_receipt()
                yield from save()
                baseline = controller.to_dict()
                baseline_bytes = controller.project_path.read_bytes()
                check('managed baseline bytes exactly match the clean complete project',
                      baseline_bytes == (json.dumps(baseline, ensure_ascii=False, sort_keys=True,
                          indent=2, allow_nan=False) + '\n').encode('utf-8')
                      and not controller.dirty and not studio.editing_dirty and not studio._script_dirty)
                check('managed baseline preserves original source and project defaults',
                      controller.draft.source_text == SOURCE and controller.script == SOURCE
                      and not controller.draft.edits and controller.span_voices is None
                      and controller.voice == original_voice and controller.language == original_language)
                report['baseline_project_sha256'] = sha256(baseline_bytes).hexdigest()
                report['baseline_project'] = baseline
                report['baseline_editor'] = editor_receipt()
                yield from focus(dialog, studio.script)
                yield from press(dialog, wx.WXK_HOME, wx.MOD_CONTROL)
                report['selection_after_home'] = selection_receipt()
                check('native Control+Home reaches exact source start',
                      selected_source_offsets(studio.script, SOURCE) == (0, 0))
                # This RichEdit's Shift+End can include the paragraph mark.
                # Advance with actual keyboard gestures to an exact source
                # boundary, independent of wrapping or newline representation.
                report['selection_steps'] = []
                previous = -1
                for _ in range(len(FIRST) + 1):
                    receipt = selection_receipt()
                    report['selection_steps'].append(receipt)
                    start, end = receipt['source']
                    if start != 0 or not previous < end <= len(FIRST):
                        raise AssertionError('Native keyboard selection stalled or passed the exact source span.')
                    if end == len(FIRST):
                        break
                    previous = end
                    yield from press(dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
                check('keyboard selection preserves emoji and CRLF source offsets',
                      selected_source_offsets(studio.script, SOURCE) == (0, len(FIRST)))
                check('keyboard selection leaves full project unchanged', controller.to_dict() == baseline)
                report['before_cancel_editor'] = editor_receipt()
                yield from choose(names[0], names[1], index=0, cancel=True)
                report['after_cancel_project'] = controller.to_dict()
                report['after_cancel_editor'] = editor_receipt()
                report['cancel_changed_fields'] = [key for key in baseline.keys() | report['after_cancel_project'].keys()
                    if baseline.get(key) != report['after_cancel_project'].get(key)]
                check('cancel leaves full project unchanged', controller.to_dict() == baseline)
                check('cancel leaves saved baseline bytes unchanged', controller.project_path.read_bytes() == baseline_bytes)
                yield from choose(names[0], names[1], index=0)
                yield from respond_choice(language_title, index=1, cancel=True)
                check('cancel second language review leaves full project unchanged', controller.to_dict() == baseline)
                check('cancel language review leaves saved baseline bytes unchanged',
                      controller.project_path.read_bytes() == baseline_bytes)
                yield from choose(names[0], names[1], index=0)
                yield from respond_choice(language_title, index=0)
                inherited = controller.span_voices
                check('native inherited-language choice retains version-one behavior', inherited is not None
                      and len(inherited.selections) == 1 and inherited.selections[0].language is None
                      and inherited.to_dict()['version'] == 1
                      and 'language' not in inherited.to_dict()['selections'][0])
                inherited_snapshot = controller.to_dict()
                yield from choose(names[0], names[1], index=0)
                yield from respond_choice(language_title, index=1, cancel=True)
                check('cancel fixed-language replacement preserves inherited assignment',
                      controller.to_dict() == inherited_snapshot)
                yield from choose(names[0], names[1], index=0)
                yield from respond_choice(language_title, index=1)
                record = controller.span_voices
                check('assignment binds actual installed voice and exact source span', record is not None
                      and len(record.selections) == 1 and record.selections[0].voice == studio.voice_rows[0]['id']
                      and (record.selections[0].start, record.selections[0].end) == (0, len(FIRST)))
                check('selected text assignment leaves default voice unchanged', controller.voice == original_voice)
                selected_language = studio.voice_rows[0]['languages'][0]
                check('explicit selected language belongs to actual installed voice',
                      record.selections[0].language == selected_language
                      and record.to_dict()['version'] == 2
                      and controller.language == original_language)
                report['selected_language'] = selected_language
                report['project_language'] = controller.language
                report['selected_record'] = record.to_dict()
                check('selection changes no immutable original or reading text', controller.draft.source_text == SOURCE
                      and controller.script == SOURCE and not controller.draft.edits)
                yield from save()
                check('saved project includes versioned selected voice record',
                      json.loads(controller.project_path.read_text(encoding='utf-8'))['version'] == 5)
                saved = json.loads(controller.project_path.read_text(encoding='utf-8'))
                check('ordinary save retains exact nested version-two language record',
                      saved['span_voices'] == record.to_dict())
            else:
                before = controller.project_path.read_bytes()
                record = controller.span_voices
                check('reopened voice is still in actual inventory', record.selections[0].voice
                      in {row['id'] for row in studio.voice_rows})
                selected = record.selections[0]
                available_languages = next(row.get('languages') or () for row in studio.voice_rows
                                           if row['id'] == selected.voice)
                check('independent reopen retains explicit declared language',
                      selected.language in available_languages and record.to_dict()['version'] == 2
                      and json.loads(before)['span_voices'] == record.to_dict())
                report['selected_language'] = selected.language
                report['project_language'] = controller.language
                report['selected_record'] = record.to_dict()
                yield from choose(names[2], names[3], index=1, cancel=True)
                check('cancel removal preserves record and saved bytes', controller.span_voices == record
                      and controller.project_path.read_bytes() == before and not controller.dirty)
                yield from choose(names[2], names[3], index=1)
                check('exact chosen assignment removed', controller.span_voices is None and controller.dirty)
                check('removal preserves original text and default voice', controller.draft.source_text == SOURCE
                      and controller.script == SOURCE and controller.voice == original_voice)
                check('removal preserves project language', controller.language == original_language)
                yield from save()
                check('saved project omits removed assignments', 'span_voices' not in json.loads(
                      controller.project_path.read_text(encoding='utf-8')))
            report['saved_project_sha256'] = sha256(controller.project_path.read_bytes()).hexdigest()
            check('no model or audio leases created', ResourceBroker.for_app(root).snapshot()['leases'] == [])
            yield from focus(dialog, button(names[6]))
            close_requested = True
            yield from press(dialog, wx.WXK_SPACE)
            yield from wait(lambda: studio.closed, 'ordinary Studio close retires owners')
            finished = True

        gen = sequence()
        pending = None
        deadline = 0
        overall = time.monotonic() + 180

        def poll():
            nonlocal pending, deadline
            try:
                if report['errors']:
                    raise RuntimeError('Native event loop reported a failure.')
                if time.monotonic() >= overall:
                    raise TimeoutError('Selected-text native sequence exceeded 180 seconds.')
                if pending is None:
                    pending = next(gen)
                    deadline = time.monotonic() + pending[2]
                if pending[0]():
                    check(pending[1], True)
                    pending = None
                elif time.monotonic() >= deadline:
                    raise TimeoutError(pending[1])
            except StopIteration:
                return
            except BaseException:
                report['errors'].append(traceback.format_exc())
                release_keys()
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                return
            timers.append(wx.CallLater(50, poll))

        def run():
            nonlocal pending
            try:
                timers.append(wx.CallLater(50, poll))
                studio.show()
                # The modal can return on the final key-up before its dispatch
                # receipt or the ordinary-close predicate gets another tick.
                if close_requested and studio.closed and not report['errors']:
                    for _ in range(4):
                        if pending is None:
                            pending = next(gen, None)
                        if pending is None:
                            break
                        if pending[1] not in ('native key-up dispatched', 'ordinary Studio close retires owners'):
                            raise AssertionError('Studio closed before its requested native close gesture.')
                        check(pending[1], pending[0]())
                        pending = None
                check('complete requested native sequence', finished and not report['errors'])
                check('no source import substitution after interaction', verify_implementation_origin(source=True))
                check('no outstanding resource leases after close', ResourceBroker.for_app(root).snapshot()['leases'] == [])
            except BaseException:
                report['errors'].append(traceback.format_exc())
            finally:
                release_keys()
                for timer in timers:
                    timer.Stop()
                frame.Close()
                gui.ExitMainLoop()

        wx.CallAfter(run)
        gui.MainLoop()
        owned_threads = [thread for thread in threading.enumerate()
                         if thread is not threading.current_thread() and thread.name.startswith('audio-studio')]
        for thread in owned_threads:
            thread.join(2)
        remaining = [thread.name for thread in owned_threads if thread.is_alive()]
        check('Studio discovery executor retired', not remaining)
        report['module_sha256'] = {name: sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name, module in tuple(sys.modules.items()) if name.startswith('carr_library.')
            and getattr(module, '__file__', None) and Path(module.__file__).is_file()}
        report['status'] = 'PASS' if finished and not report['errors'] else 'FAIL'
    except BaseException:
        report['errors'].append(traceback.format_exc())
    finally:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False), flush=True)
    if report['status'] != 'PASS':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
