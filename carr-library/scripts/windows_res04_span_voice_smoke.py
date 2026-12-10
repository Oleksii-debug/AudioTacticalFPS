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


SPEECH_NAMES = {
    'en': ('Speech settings for selected text...', 'Speech settings for selected text',
           'Speech rate from -10 to 10', 'Speech pitch from -10 to 10',
           'Speech volume from 0 to 100 percent', 'Selected text and voice capabilities',
           'Apply speech settings', 'Reset speech settings', 'Unavailable for this voice (disabled):'),
    'uk': ('Параметри мовлення виділеного тексту...', 'Параметри мовлення виділеного тексту',
           'Швидкість мовлення від -10 до 10', 'Висота мовлення від -10 до 10',
           'Гучність мовлення від 0 до 100 відсотків', 'Виділений текст і можливості голосу',
           'Застосувати параметри мовлення', 'Скинути параметри мовлення', 'Недоступні для цього голосу (вимкнені):'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--phase', choices=('assign', 'speech_assign', 'speech_reopen', 'reopen'), required=True)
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
              'speech_settings': args.phase.startswith('speech_'), 'speech_dialogs': [],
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

        active_save = None

        def save_observation(action):
            # Synthetic fixture only; observations never substitute for the Save predicate.
            focus_window = wx.Window.FindFocus()
            path = controller.project_path
            saved_digest = None
            file_error = None
            try:
                if path is not None and path.is_file() and path.stat().st_size <= 1024 * 1024:
                    saved_digest = sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                file_error = str(exc)
            return {'focus_name': focus_window.GetName() if focus_window else None,
                    'focus_class': type(focus_window).__name__ if focus_window else None,
                    'save_focused': focused(action), 'save_enabled': action.IsEnabled(),
                    'foreground_owned': owned(dialog), 'status_text': studio.status.GetValue(),
                    'modal_titles': [window.GetTitle() for window in wx.GetTopLevelWindows()
                                     if isinstance(window, wx.Dialog) and window.IsModal() and window.IsShown()],
                    'project_path': str(path) if path is not None else None,
                    'controller_dirty': controller.dirty, 'editor': editor_receipt(),
                    'busy': studio.busy, 'close_pending': studio.close_pending,
                    'saved_sha256': saved_digest, 'file_error': file_error}

        def save():
            nonlocal active_save
            action = button(names[5])
            attempt = {'button_name': action.GetName(), 'command_events': []}
            report.setdefault('save_attempts', []).append(attempt)
            active_save = (action, attempt)

            def observe_command(event):
                # Allow the original bound handler to process the real event.
                try:
                    attempt['command_events'].append({'event_id': event.GetId(),
                        'elapsed_monotonic': time.monotonic()})
                finally:
                    event.Skip()

            action.Bind(wx.EVT_BUTTON, observe_command)
            try:
                yield from focus(dialog, action)
                attempt['before_key'] = save_observation(action)
                yield from press(dialog, wx.WXK_SPACE)
                attempt['after_key'] = save_observation(action)
                yield from wait(lambda: controller.project_path is not None and not controller.dirty
                                and not studio.editing_dirty, 'ordinary managed save completes')
                attempt['settled'] = save_observation(action)
                check('managed project exists', controller.project_path.is_file())
                check('saved immutable source exact', json.loads(controller.project_path.read_text(
                    encoding='utf-8'))['draft']['source_text'] == SOURCE)
            finally:
                action.Unbind(wx.EVT_BUTTON, handler=observe_command)
                active_save = None

        speech_names = SPEECH_NAMES[args.language]

        def speech_modal():
            return next((w for w in wx.GetTopLevelWindows() if isinstance(w, wx.Dialog)
                         and w.IsModal() and w.IsShown() and w.GetParent() == dialog
                         and w.GetTitle() == speech_names[1]), None)

        def named(window, label, kind):
            matches = [c for c in children(window) if isinstance(c, kind) and c.GetName() == label]
            check('one exact named speech control: ' + label, len(matches) == 1)
            return matches[0]

        def set_native_number(window, control, value):
            yield from focus(window, control)
            yield from press(window, ord('A'), wx.MOD_CONTROL)
            yield from press(window, wx.WXK_BACK)
            for char in str(value):
                yield from press(window, ord(char))
            yield from wait(lambda: str(control.GetValue()) == str(value),
                            'native keyboard enters requested speech number')

        def speech_dialog(*, initial, reset=False, cancel=False, unassigned=False):
            action = button(speech_names[0])
            yield from focus(dialog, action)
            yield from press(dialog, wx.WXK_SPACE)
            yield from wait(lambda: speech_modal() is not None, 'ordinary native speech modal opens')
            window = speech_modal()
            check('speech modal has localized accessible name', window.GetName() == speech_names[1])
            rate = named(window, speech_names[2], wx.SpinCtrl)
            pitch = named(window, speech_names[3], wx.SpinCtrl)
            volume = named(window, speech_names[4], wx.TextCtrl)
            context = named(window, speech_names[5], wx.TextCtrl)
            apply = named(window, speech_names[6], wx.Button)
            reset_button = named(window, speech_names[7], wx.Button)
            if unassigned:
                from carr_library.ui.span_speech import voice_metadata
                row = voice_metadata(controller.voice, studio.voice_rows)
                if 'engine' not in row:
                    row = dict(row, engine=controller.voice.split(':', 1)[0])
            else:
                row = next(row for row in studio.voice_rows
                           if row['id'] == controller.span_voices.selections[0].voice)
            check('selected SAPI inventory declares actual rate and volume controls',
                  row['engine'] in ('sapi5', 'sapi5-32')
                  and 'rate' in row['controls'] and 'volume' in row['controls'] and 'pitch' not in row['controls'])
            check('native speech controls match advertised SAPI capabilities',
                  rate.IsEnabled() and volume.IsEnabled() and pitch.IsShown() and not pitch.IsEnabled())
            check('native speech context explains unavailable pitch and exact selected text',
                  bool(context.GetWindowStyleFlag() & wx.TE_READONLY)
                  and FIRST in context.GetValue() and row['name'] in context.GetValue()
                  and speech_names[8] in context.GetValue() and speech_names[3] in context.GetValue())
            values = lambda: (rate.GetValue(), pitch.GetValue(), volume.GetValue())
            check('native speech fields show exact saved values', values() == initial)
            entry = {'initial': list(values()), 'rate_enabled': rate.IsEnabled(),
                     'pitch_enabled': pitch.IsEnabled(), 'volume_enabled': volume.IsEnabled(),
                     'context': context.GetValue(), 'reset': reset, 'cancel': cancel,
                     'unassigned': unassigned}
            report['speech_dialogs'].append(entry)
            if reset:
                yield from focus(window, reset_button)
                yield from press(window, wx.WXK_SPACE)
                yield from wait(lambda: values() == (0, 0, '100'), 'native Reset displays exact default settings')
            else:
                yield from focus(window, rate)
                yield from press(window, wx.WXK_UP)
                yield from press(window, wx.WXK_UP)
                yield from wait(lambda: rate.GetValue() == 2, 'native rate spin increases twice from zero')
                yield from set_native_number(window, volume, 50)
            entry['after_edit'] = list(values())
            if cancel:
                yield from press(window, wx.WXK_ESCAPE)
            else:
                yield from focus(window, apply)
                yield from press(window, wx.WXK_SPACE)
            yield from wait(lambda: speech_modal() is None and not studio.busy,
                            'native speech modal settles through ordinary handler')

        def review_saved_speech_manager():
            before = controller.to_dict()
            before_bytes = controller.project_path.read_bytes()
            yield from focus(dialog, button(names[2]))
            yield from press(dialog, wx.WXK_SPACE)
            yield from wait(lambda: modal(names[3]) is not None, 'saved speech manager opens')
            choice = modal(names[3])
            lists = [c for c in children(choice) if isinstance(c, wx.ListBox)]
            check('saved speech manager exposes one native choice list', len(lists) == 1)
            listing = lists[0]
            check('saved speech manager exposes one assignment and remove-all row', listing.GetCount() == 2)
            selected = controller.span_voices.selections[0]
            expected = ('Rate 2; pitch 0; volume 50%' if args.language == 'en'
                        else 'Швидкість 2; висота 0; гучність 50%')
            entry = listing.GetString(1)
            report['speech_manager_entry'] = entry
            check('saved speech manager reads exact localized language rate pitch and volume',
                  entry.endswith(' — ' + selected.voice + ' — ' + selected.language + ' — ' + expected))
            yield from focus(choice, listing)
            yield from press(choice, wx.WXK_ESCAPE)
            yield from wait(lambda: modal(names[3]) is None and not studio.busy,
                            'saved speech manager cancel settles')
            check('saved speech manager cancel preserves assignment and saved bytes',
                  controller.to_dict() == before and controller.project_path.read_bytes() == before_bytes)

        def select_saved_speech_span():
            baseline = controller.to_dict()
            yield from focus(dialog, studio.script)
            yield from press(dialog, wx.WXK_HOME, wx.MOD_CONTROL)
            check('speech reopen native Control+Home reaches exact source start',
                  selected_source_offsets(studio.script, SOURCE) == (0, 0))
            previous = -1
            receipts = []
            for _ in range(len(FIRST) + 1):
                receipt = selection_receipt()
                receipts.append(receipt)
                start, end = receipt['source']
                if start != 0 or not previous < end <= len(FIRST):
                    raise AssertionError('Speech reopen keyboard selection stalled or passed exact source span.')
                if end == len(FIRST):
                    break
                previous = end
                yield from press(dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
            report['speech_reopen_selection'] = receipts
            check('speech reopen keyboard selection preserves exact emoji and CRLF offsets',
                  selected_source_offsets(studio.script, SOURCE) == (0, len(FIRST)))
            check('speech reopen selection leaves saved project unchanged', controller.to_dict() == baseline)

        def assign_speech_settings():
            baseline = controller.to_dict()
            before = controller.project_path.read_bytes()
            selected = controller.span_voices.selections[0]
            yield from speech_dialog(initial=(0, 0, '100'), cancel=True)
            check('speech Cancel preserves complete saved project and bytes',
                  controller.to_dict() == baseline and controller.project_path.read_bytes() == before)
            yield from speech_dialog(initial=(0, 0, '100'))
            changed = controller.span_voices.selections[0]
            check('native speech Apply retains exact voice language and offsets',
                  (changed.voice, changed.language, changed.start, changed.end, changed.source_start, changed.source_end)
                  == (selected.voice, selected.language, selected.start, selected.end,
                      selected.source_start, selected.source_end))
            check('native speech Apply sets typed rate pitch volume',
                  (changed.rate, changed.pitch, changed.volume) == (2, 0, 0.5))
            plan = controller.plan()
            line = next(line for scene in plan.scenes for line in scene.events
                        if line.source_start == 0 and line.source_end == len(FIRST))
            role = next(role for role in plan.roles if role.name == line.role)
            check('selected production role receives native speech settings and language',
                  (role.voice, role.language, role.rate, role.pitch, role.volume)
                  == (changed.voice, changed.language, 2, 0, 0.5))
            check('speech Apply preserves immutable source and project defaults',
                  controller.draft.source_text == SOURCE and controller.script == SOURCE and not controller.draft.edits
                  and controller.voice == original_voice and controller.language == original_language)
            report['speech_saved_record'] = controller.span_voices.to_dict()
            yield from save()
            saved = json.loads(controller.project_path.read_text(encoding='utf-8'))
            check('ordinary Save retains exact nested version-three speech record',
                  saved['version'] == 5 and saved['span_voices'] == report['speech_saved_record']
                  and saved['span_voices']['version'] == 3)

        def reopen_speech_settings():
            record = controller.span_voices
            before = controller.project_path.read_bytes()
            selected = record.selections[0]
            report['speech_saved_record'] = record.to_dict()
            check('independent process reopens exact version-three speech settings',
                  record.to_dict()['version'] == 3 and json.loads(before)['span_voices'] == record.to_dict()
                  and (selected.rate, selected.pitch, selected.volume) == (2, 0, 0.5))
            yield from review_saved_speech_manager()
            yield from select_saved_speech_span()
            baseline = controller.to_dict()
            yield from speech_dialog(initial=(2, 0, '50'), reset=True, cancel=True)
            check('native Reset then Cancel preserves nondefault saved speech record',
                  controller.to_dict() == baseline and controller.project_path.read_bytes() == before)
            yield from speech_dialog(initial=(2, 0, '50'), reset=True)
            changed = controller.span_voices.selections[0]
            check('native Reset Apply preserves voice language source and exact offsets',
                  (changed.voice, changed.language, changed.start, changed.end, changed.source_start, changed.source_end)
                  == (selected.voice, selected.language, selected.start, selected.end,
                      selected.source_start, selected.source_end)
                  and controller.draft.source_text == SOURCE and controller.script == SOURCE)
            check('native explicit Reset reaches exact defaults and version two',
                  (changed.rate, changed.pitch, changed.volume) == (0, 0, 1.0)
                  and controller.span_voices.to_dict()['version'] == 2)
            yield from save()
            check('ordinary Save after Reset retains exact selected language record',
                  json.loads(controller.project_path.read_text(encoding='utf-8'))['span_voices']
                  == controller.span_voices.to_dict())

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
                yield from speech_dialog(initial=(0, 0, '100'), reset=True, unassigned=True)
                check('unassigned default Apply keeps saved project freely editable and unchanged',
                      controller.span_voices is None and not controller.dirty and not studio.editing_dirty
                      and controller.to_dict() == baseline and controller.project_path.read_bytes() == baseline_bytes)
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
            elif args.phase in ('speech_assign', 'speech_reopen'):
                selected = controller.span_voices.selections[0]
                available_languages = next(row.get('languages') or () for row in studio.voice_rows
                                           if row['id'] == selected.voice)
                check('speech phase retains reviewed declared language and actual inventory',
                      selected.language is not None and selected.language in available_languages)
                report['selected_language'] = selected.language
                report['project_language'] = controller.language
                report['speech_input_record'] = controller.span_voices.to_dict()
                report['speech_input_sha256'] = sha256(controller.project_path.read_bytes()).hexdigest()
                if args.phase == 'speech_assign':
                    check('independent speech phase starts from exact saved version-two language record',
                          controller.span_voices.to_dict()['version'] == 2
                          and json.loads(controller.project_path.read_bytes())['span_voices']
                          == controller.span_voices.to_dict())
                    yield from select_saved_speech_span()
                    yield from assign_speech_settings()
                else:
                    yield from reopen_speech_settings()
                report['speech_output_record'] = controller.span_voices.to_dict()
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
                if active_save is not None:
                    try:
                        action, attempt = active_save
                        attempt['failure_observation'] = save_observation(action)
                        attempt['pending_predicate'] = pending[1] if pending is not None else None
                    except BaseException:
                        report['save_observation_error'] = traceback.format_exc()
                try:
                    gen.close()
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
