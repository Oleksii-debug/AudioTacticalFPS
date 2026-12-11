"""Qualification-only actual Windows keyboard dialogue/span-voice route.

Uses the established role-stem foreground-owned keyboard harness. Only the
initial synthetic source and initial focus are fixture setup. Selection,
choice, cancellation, numbered role correction, review, approval, removal,
Ctrl+S, reopening from Saved library projects and closing use injected OS keys.
A separate fresh process also reads the saved controller, without a file-picker claim. No speech inference, physical
keyboard, NVDA speech, model quality or final installation is claimed.
"""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

from windows_audio_effects_smoke import verify_implementation_origin


def run(language, output):
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    import wx
    import carr_library
    from carr_library.audio.models import digest
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.studio_labels import studio_text

    assert wx.Platform == '__WXMSW__'
    checks, actions, failures, timers, saved = [], [], [], [], []
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    state = {'complete': False, 'active': True}
    tr = lambda message, **values: studio_text(language, message, **values)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    def failure():
        error = traceback.format_exc()
        failures.append(error)
        print('FAIL: ' + error, flush=True)
        (output / 'failure-partial.json').write_text(json.dumps({
            'status':'FAIL','language':language,'checks':checks,'keyboard_events':actions,
            'errors':failures,'saved_projects':saved},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def dismiss():
        # Unwind one currently running modal loop per callback. Ending the
        # parent while its child still owns the loop raises wxAssertionError.
        for window in reversed(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window.IsModal():
                try:
                    window.EndModal(wx.ID_CANCEL)
                except BaseException:
                    failure()
                timers.append(wx.CallLater(40, dismiss))
                return

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failure()
            dismiss()
            return True

    gui = ProbeApp(False)
    frame = wx.Frame(None, title='Synthetic dialogue and selected-text voice keyboard fixture')
    frame.ui_language = language
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p

    def owned(dialog):
        focus = wx.Window.FindFocus()
        return (focus is not None and wx.GetTopLevelParent(focus) == dialog
                and foreground() == dialog.GetHandle())

    def focused(control):
        focus = wx.Window.FindFocus()
        while focus is not None:
            if focus == control:
                return True
            focus = focus.GetParent()
        return False

    def focus_name():
        focus = wx.Window.FindFocus()
        return None if focus is None else focus.GetName()

    def key(dialog, code, modifiers=wx.MOD_NONE):
        assert owned(dialog), 'Refuse input outside the owned foreground dialog.'
        assert simulator.Char(code, modifiers), 'Windows refused keyboard input.'
        actions.append({'key': code, 'modifiers': modifiers, 'before': focus_name()})

    def wait(predicate, label, timeout=8):
        yield predicate, label, timeout

    def seek(dialog, target, label, limit=80):
        for _ in range(limit):
            if focused(target) and owned(dialog):
                check(label, True)
                return
            prior = wx.Window.FindFocus()
            key(dialog, wx.WXK_TAB)
            yield from wait(lambda: owned(dialog) and wx.Window.FindFocus() != prior,
                            'Tab changes owned native focus')
            actions[-1]['after'] = focus_name()
        raise AssertionError('Tab traversal did not reach: ' + label)

    def descendants(window):
        pending, result = list(window.GetChildren()), []
        while pending:
            child = pending.pop()
            result.append(child)
            if len(result) > 512:
                raise AssertionError('Unexpected control inventory.')
            pending.extend(child.GetChildren())
        return result

    source = ('Олена сказала: «Тихіше».\nLena whispered, “Stay here.”\n'
              'Keep 😀 the original source.')
    expected_script = ('Narrator: Олена сказала:\nActor: Тихіше.\n'
                       'Narrator: Lena whispered, “Stay here.”\n'
                       'Narrator: Keep 😀 the original source.')
    try:
        with TemporaryDirectory(prefix='res12-dialogue-span-keys-') as folder:
            root = Path(folder) / 'library'
            root.mkdir()
            original = Path(folder) / 'original.txt'
            original.write_bytes(source.encode('utf-8'))
            original_hash = hashlib.sha256(original.read_bytes()).hexdigest()
            controller = StudioController(private_root=root)
            controller.new(source, input_kind='narration')
            studio = AudioStudioDialog(frame, controller)
            from carr_library.ui.live_reading import selected_source_offsets
            controls = {}
            for name in ('Voice for selected text...', 'Manage selected-text voices...',
                         'Review local dialogue suggestions...', 'Saved library projects'):
                matches = [item for item in descendants(studio.dialog)
                           if isinstance(item, wx.Button) and item.GetName() == tr(name)]
                check('one exact localized action: ' + name,
                      len(matches) == 1 and matches[0].GetLabel() == tr(name))
                controls[name] = matches[0]

            def modals():
                return [window for window in wx.GetTopLevelWindows()
                        if isinstance(window, wx.Dialog) and window.IsModal()
                        and window.GetParent() is studio.dialog]

            def text(dialog, value):
                assert owned(dialog), 'Refuse typing outside the owned foreground dialog.'
                assert value.isascii(), 'The keyboard fixture types only ASCII role names.'
                assert simulator.Text(value.encode('ascii')), 'Windows refused typed role text.'
                actions.append({'text': value, 'before': focus_name()})

            def press(button, label):
                yield from seek(studio.dialog, button, label)
                key(studio.dialog, wx.WXK_SPACE)
                yield from wait(lambda: len(modals()) == 1 and owned(modals()[0]),
                                'Space opens one owned modal: ' + label)

            def accept_choice(dialog, index):
                lists = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)]
                check('one actual native choice list', len(lists) == 1)
                choice = lists[0]
                check('requested choice is in the actual native list', 0 <= index < choice.GetCount())
                yield from seek(dialog, choice, 'Tab reaches the choice list', limit=12)
                key(dialog, wx.WXK_HOME)
                yield from wait(lambda: choice.GetSelection() == 0, 'Home selects first choice')
                for position in range(1, index + 1):
                    key(dialog, wx.WXK_DOWN)
                    yield from wait(lambda p=position: choice.GetSelection() == p,
                                    'Down selects actual choice ' + str(position))
                ok = dialog.FindWindow(wx.ID_OK)
                check('enabled native OK action', isinstance(ok, wx.Button) and ok.IsEnabled())
                yield from seek(dialog, ok, 'Tab reaches native OK', limit=12)
                key(dialog, wx.WXK_SPACE)

            def select_first_word():
                yield from seek(studio.dialog, studio.script, 'Tab reaches the literal narration')
                key(studio.dialog, wx.WXK_HOME, wx.MOD_CONTROL)
                yield from wait(lambda: studio.script.GetSelection() == (0, 0),
                                'Ctrl+Home starts at the original text')
                for length in range(1, len('Олена') + 1):
                    key(studio.dialog, wx.WXK_RIGHT, wx.MOD_SHIFT)
                    yield from wait(lambda n=length: selected_source_offsets(studio.script, source) == (0, n),
                                    'Shift+Right selects complete original characters ' + str(length))
                check('actual keyboard selection is exactly the original first word',
                      source[slice(*selected_source_offsets(studio.script, source))] == 'Олена')

            def choose_voice(cancel=False, cancel_language=False):
                yield from select_first_word()
                button = controls['Voice for selected text...']
                yield from press(button, 'Tab reaches selected-text voice action')
                dialog = modals()[0]
                check('localized voice choice title', isinstance(dialog, wx.SingleChoiceDialog)
                      and dialog.GetName() == tr('Voice for selected text'))
                rows = tuple(item for item in studio.voice_rows if item.get('available', True))
                lists = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)]
                check('native choice preserves the actual available local voice inventory',
                      len(lists) == 1 and tuple(lists[0].GetStrings()) == tuple(
                          f"{item['name']} — {', '.join(item.get('languages') or ())} — {item['id']}"
                          for item in rows))
                candidates = [i for i, item in enumerate(rows)
                              if item['id'].startswith('sapi5:') and item['id'] != 'sapi5:default']
                check('an actual installed concrete SAPI5 voice is available', bool(candidates))
                selected_voice = rows[candidates[0]]['id']
                state['selected_voice'] = selected_voice
                if cancel:
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: not modals() and owned(studio.dialog) and focused(button),
                                    'Escape cancels voice choice and restores originating focus')
                else:
                    yield from accept_choice(dialog, candidates[0])
                    yield from wait(lambda: len(modals()) == 1 and owned(modals()[0])
                                    and isinstance(modals()[0], wx.SingleChoiceDialog)
                                    and modals()[0].GetName() == tr('Language for selected text'),
                                    'voice choice opens separate explicit language approval')
                    language_dialog = modals()[0]
                    languages = tuple(dict.fromkeys(rows[candidates[0]].get('languages') or ()))
                    lists = [item for item in descendants(language_dialog) if isinstance(item, wx.ListBox)]
                    check('language choices retain inheritance and only actually declared languages',
                          bool(languages) and len(lists) == 1 and tuple(lists[0].GetStrings()) ==
                          (tr('Project language ({code})', code=controller.language), *languages))
                    if cancel_language:
                        key(language_dialog, wx.WXK_ESCAPE)
                        yield from wait(lambda: not modals() and owned(studio.dialog) and focused(button),
                                        'Escape cancels second approval and restores originating focus')
                        check('cancelled language approval never commits a partial voice assignment',
                              controller.span_voices is None and controller.voice == 'sapi5:default'
                              and controller.language == 'en' and controller.script == source)
                        return
                    state['selected_language'] = languages[0]
                    yield from accept_choice(language_dialog, 1)
                    yield from wait(lambda: not modals() and owned(studio.dialog)
                                    and focused(studio.status) and studio.status.GetValue() ==
                                    tr('Selected-text voice and language assigned. Save the project to retain them.'),
                                    'voice and language assignment confirm localized status and focus')
                    record = controller.span_voices
                    check('only the exact selected word receives concrete voice and declared language',
                          record is not None and len(record.selections) == 1
                          and (record.selections[0].start, record.selections[0].end,
                               record.selections[0].voice, record.selections[0].language) ==
                              (0, 5, selected_voice, state['selected_language'])
                          and record.to_dict()['version'] == 2
                          and controller.voice == 'sapi5:default' and controller.language == 'en'
                          and controller.script == source and controller.draft.source_text == source)

            def save_and_reopen(label):
                key(studio.dialog, ord('S'), wx.MOD_CONTROL)
                yield from wait(lambda: controller.project_path is not None
                                and controller.project_path.is_file() and not controller.dirty,
                                'Ctrl+S durably commits ' + label)
                path = controller.project_path
                payload = path.read_bytes()
                expected_plan = digest(controller.plan().to_dict())
                expected_record = (controller.span_voices.to_dict()
                                   if controller.span_voices is not None else None)
                child = """import hashlib, json, sys
from pathlib import Path
import carr_library
from carr_library.audio.models import digest
from carr_library.ui.audio_studio import StudioController
assert Path(carr_library.__file__).resolve().parent == Path(sys.argv[5]).resolve()
c = StudioController(private_root=Path(sys.argv[1]))
c.open(Path(sys.argv[2]))
assert hashlib.sha256(c.draft.source_text.encode('utf-8')).hexdigest() == sys.argv[3]
assert digest(c.plan().to_dict()) == sys.argv[4] and not c.dirty
print(json.dumps({'status':'PASS','input_kind':c.input_kind,
 'span_voices':c.span_voices.to_dict() if c.span_voices else None}, ensure_ascii=False))
"""
                result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', child,
                    str(root), str(path), original_hash, expected_plan,
                    str(Path(carr_library.__file__).resolve().parent)], check=False,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    encoding='utf-8', timeout=15)
                if result.returncode:
                    print(result.stderr[-4000:], flush=True)
                check('fresh process reopens exact source, plan and selected voices: ' + label,
                      result.returncode == 0 and json.loads(result.stdout) == {
                          'status':'PASS','input_kind':controller.input_kind,'span_voices':expected_record})
                check('independent reopen does not modify the saved project: ' + label,
                      path.read_bytes() == payload)
                artifact = label + '.json'
                (output / artifact).write_bytes(payload)
                saved.append({'label':label,'artifact':artifact,
                              'sha256':hashlib.sha256(payload).hexdigest(),
                              'source_sha256':original_hash,'plan_digest':expected_plan,
                              'fresh_process':'PASS','span_voices':expected_record,
                              'input_kind':controller.input_kind})
                expected_kind = controller.input_kind
                yield from press(controls['Saved library projects'],
                                 'Tab reaches ordinary saved library projects')
                dialog = modals()[0]
                check('ordinary native library project picker is visible',
                      isinstance(dialog, wx.SingleChoiceDialog)
                      and dialog.GetTitle() == tr('Library audio projects'))
                lists = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)]
                check('only the exact saved synthetic project is offered', len(lists) == 1
                      and lists[0].GetCount() == 1
                      and controller.title in lists[0].GetString(0))
                yield from accept_choice(dialog, 0)
                yield from wait(lambda: not modals() and owned(studio.dialog)
                                and focused(studio.status) and studio.status.GetValue() ==
                                tr('Library audio project opened. Its output stays with this library.'),
                                'native saved-project reopening confirms localized status and focus')
                reopened_record = (controller.span_voices.to_dict() if controller.span_voices else None)
                check('native ordinary reopen preserves exact original, plan and word voice: ' + label,
                      controller.draft.source_text == source and controller.input_kind == expected_kind
                      and digest(controller.plan().to_dict()) == expected_plan
                      and reopened_record == expected_record and not controller.dirty
                      and controller.project_path.read_bytes() == payload)
                saved[-1]['native_saved_library_reopen'] = 'PASS'

            def remove_voice(cancel=False):
                previous = controller.span_voices
                button = controls['Manage selected-text voices...']
                yield from press(button, 'Tab reaches saved voice management')
                dialog = modals()[0]
                check('localized voice management title', isinstance(dialog, wx.SingleChoiceDialog)
                      and dialog.GetName() == tr('Manage selected-text voices'))
                lists = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)]
                check('one saved word and explicit remove-all choice are visible', len(lists) == 1
                      and lists[0].GetCount() == 2
                      and lists[0].GetString(0) == tr('Remove all selected-text voices')
                      and 'Олена' in lists[0].GetString(1)
                      and state['selected_voice'] in lists[0].GetString(1)
                      and state['selected_language'] in lists[0].GetString(1))
                if cancel:
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: not modals() and owned(studio.dialog) and focused(button),
                                    'Escape cancels removal and restores originating focus')
                    check('cancel keeps the exact saved voice record', controller.span_voices == previous)
                else:
                    yield from accept_choice(dialog, 1)
                    yield from wait(lambda: not modals() and owned(studio.dialog)
                                    and focused(studio.status) and studio.status.GetValue() ==
                                    tr('Selected-text voice assignment removed. Save the project.'),
                                    'single-range removal confirms localized status and focus')
                    check('explicit removal preserves literal original and default voice',
                          controller.span_voices is None and controller.script == source
                          and controller.draft.source_text == source and controller.voice == 'sapi5:default')

            def review_dialogue(cancel_at=None):
                if studio.notebook.GetSelection() == 0:
                    yield from seek(studio.dialog, studio.script,
                                    'Tab reaches Script page before keyboard page change')
                    key(studio.dialog, wx.WXK_TAB, wx.MOD_CONTROL)
                    yield from wait(lambda: studio.notebook.GetSelection() == 1
                                    and owned(studio.dialog),
                                    'Ctrl+Tab opens Preparation page through native keyboard')
                check('dialogue review action is on the visible Preparation page',
                      studio.notebook.GetSelection() == 1)
                button = controls['Review local dialogue suggestions...']
                yield from press(button, 'Tab reaches local source-dialogue review')
                dialog = modals()[0]
                check('localized source-dialogue review title',
                      dialog.GetTitle() == tr('Review local dialogue suggestions'))
                source_label = tr('Source lines and suggested roles; literary dashes do not identify a speaker.')
                role_label = tr('One role per numbered source line. Leave a row empty to keep its original narration.')
                reviews = [item for item in descendants(dialog)
                           if isinstance(item, wx.TextCtrl) and item.GetName() == source_label]
                fields = [item for item in descendants(dialog)
                          if isinstance(item, wx.TextCtrl) and item.GetName() == role_label]
                check('separate accessible exact original proposals and editable numbered roles',
                      len(reviews) == 1 and len(fields) == 1
                      and reviews[0].GetValue().splitlines() == [
                          '1. Dialogue: Олена сказала: «Тихіше».',
                          '2. Dialogue: Lena whispered, “Stay here.”']
                      and fields[0].GetValue().splitlines() == ['1: Dialogue','2: Dialogue'])
                if cancel_at == 'review':
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: not modals() and owned(studio.dialog), 'Escape cancels source review')
                    check('cancelled source review leaves original narration unchanged',
                          controller.script == source and controller.input_kind == 'narration')
                    return
                field = fields[0]
                yield from seek(dialog, field, 'Tab reaches numbered role corrections', limit=12)
                key(dialog, ord('A'), wx.MOD_CONTROL)
                text(dialog, '1: Actor')
                key(dialog, wx.WXK_RETURN)
                text(dialog, '2:')
                yield from wait(lambda: field.GetValue().splitlines() == ['1: Actor','2:'],
                                'native keyboard accepts first role and rejects second row explicitly')
                ok = dialog.FindWindow(wx.ID_OK)
                yield from seek(dialog, ok, 'Tab reaches source-review OK', limit=12)
                key(dialog, wx.WXK_SPACE)
                yield from wait(lambda: len(modals()) == 1 and owned(modals()[0])
                                and modals()[0].GetTitle() == tr('Reviewed structured dialogue copy'),
                                'review exposes independent structured copy before application')
                preview = modals()[0]
                text_controls = [item for item in descendants(preview) if isinstance(item, wx.TextCtrl)]
                check('preview preserves attribution and rejected complete original quotation',
                      len(text_controls) == 1 and text_controls[0].GetValue() == expected_script
                      and controller.script == source and controller.input_kind == 'narration')
                key(preview, wx.WXK_ESCAPE)
                yield from wait(lambda: len(modals()) == 1 and owned(modals()[0])
                                and isinstance(modals()[0], wx.SingleChoiceDialog),
                                'preview closes into separate explicit approval')
                approval = modals()[0]
                yield from accept_choice(approval, 1 if cancel_at == 'approval' else 0)
                yield from wait(lambda: not modals() and owned(studio.dialog),
                                'explicit source approval settles')
                if cancel_at == 'approval':
                    check('declined final approval leaves source and reading copy unchanged',
                          controller.script == source and controller.input_kind == 'narration'
                          and controller.draft.source_text == source)
                else:
                    yield from wait(lambda: focused(studio.status) and studio.status.GetValue() ==
                                    tr('Reviewed dialogue copy applied. Assign local role voices and save the project.'),
                                    'applied dialogue confirms exact localized status and focus')
                    check('only reviewed derived dialogue changes, original remains exact',
                          controller.script == expected_script and controller.input_kind == 'script'
                          and controller.draft.source_text == source and controller.span_voices is None)

            def sequence():
                yield from wait(lambda: not studio.busy and owned(studio.dialog),
                                'Studio actual local voice discovery settled', timeout=30)
                # Explicit initial-focus fixture; subsequent route uses OS keys.
                studio.notebook.SetSelection(0)
                studio.script.SetFocus()
                yield from wait(lambda: owned(studio.dialog) and focused(studio.script), 'owned initial script focus')
                yield from choose_voice(cancel=True)
                check('cancel creates no override and preserves exact original',
                      controller.span_voices is None and controller.script == source)
                yield from choose_voice(cancel_language=True)
                yield from choose_voice()
                yield from save_and_reopen('word-voice-assigned')
                yield from remove_voice(cancel=True)
                yield from remove_voice()
                yield from save_and_reopen('word-voice-removed')
                yield from review_dialogue(cancel_at='review')
                yield from review_dialogue(cancel_at='approval')
                yield from review_dialogue()
                yield from save_and_reopen('reviewed-dialogue')
                check('retained original file bytes remain exact after all routes',
                      original.read_bytes() == source.encode('utf-8'))
                check('all imported application modules are from exact checkout',
                      verify_implementation_origin(source=True))
                key(studio.dialog, wx.WXK_ESCAPE)
                state['complete'] = True

            gen, current, deadline = sequence(), None, 0
            overall = monotonic() + 180
            def poll():
                nonlocal current, deadline
                if not state['active']:
                    return
                try:
                    if monotonic() > overall:
                        raise TimeoutError('Overall native dialogue/span keyboard deadline.')
                    if current is None:
                        current = next(gen)
                        deadline = monotonic() + current[2]
                    if current[0]():
                        check(current[1], True)
                        current = None
                    elif monotonic() >= deadline:
                        # The fixture contains no user inputs. Preserve the actual
                        # status on failure so a focused autosave notification can
                        # be distinguished from an absent or stale assignment.
                        raise TimeoutError(current[1] + '; current focus: ' + str(focus_name())
                                           + '; focused status: ' + str(focused(studio.status))
                                           + '; status value: ' + repr(studio.status.GetValue()[:320])
                                           + '; pending edit: ' + str(studio.editing_dirty)
                                           + '; span present: ' + str(controller.span_voices is not None))
                except StopIteration:
                    return
                except BaseException:
                    failure()
                    dismiss()
                    return
                timers.append(wx.CallLater(40, poll))
            timers.append(wx.CallLater(40, poll))
            studio.show()
            check('ordinary Escape closes completed Studio', state['complete'] and studio.closed and not failures)
    except BaseException:
        failure()
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()
        dismiss()
        frame.Destroy()
        gui.Yield()
    imported = {}
    for name, module in tuple(sys.modules.items()):
        path = getattr(module, '__file__', None)
        if name.startswith('carr_library') and path and Path(path).suffix == '.py':
            imported[name] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    report = {'status':'FAIL' if failures else 'PASS','language':language,
              'checks':checks,'keyboard_events':actions,'errors':failures,'saved_projects':saved,
              'actual_selected_voice':state.get('selected_voice'),
              'actual_selected_language':state.get('selected_language'),
              'runtime_module_sha256':imported,'probe_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'physical_keyboard':'NOT_RUN','uia_msaa':'NOT_RUN','nvda':'NOT_RUN',
              'signal_rendering':'NOT_RUN','reopen':'ORDINARY_NATIVE_SAVED_LIBRARY_AND_FRESH_PROCESS_CONTROLLER',
              'fixture':'SYNTHETIC_SOURCE_AND_INITIAL_FOCUS_ONLY'}
    (output / 'receipt.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en','uk'), required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.language, args.output))
